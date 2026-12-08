"""Attendance capture and offline sync.

``sync_attendance_batch`` is the endpoint the tablet calls when connectivity
returns. It must be:

* **Idempotent** - replaying the same batch stores nothing new.
* **Order independent** - a record may arrive before the service it belongs to.
* **Cheap** - a 45 minute window across halls means thousands of rows in one
  burst, so writes go through ``bulk_create`` rather than a query per scan.
"""

from __future__ import annotations

import datetime as dt
import uuid as uuid_lib

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.attendance.models import AttendanceAudit, AttendanceRecord, MealService
from apps.core.caching import bump_reports
from apps.core.constants import CaptureMethod


class AttendanceError(Exception):
    """Raised when a scan cannot be attached to a service."""


def _resolve_service(payload: dict) -> MealService:
    """Find the MealService a scan belongs to, creating it when justified.

    The tablet sends hall + date + meal (it does not know our surrogate keys).
    A service row is created on demand so that a scan is never lost, but only
    when the hall/date/meal combination is unambiguous.

    This is the single-scan path. A batch uses :class:`_ServiceResolver`
    instead, which reads the services once for the whole batch.
    """
    service_id = payload.get("service_id")
    if service_id:
        service = MealService.objects.filter(pk=service_id).first()
        if service is None:
            raise AttendanceError(f"Meal service {service_id} does not exist")
        return service

    hall_id = payload.get("hall_id")
    date = payload.get("date")
    meal = payload.get("meal")
    if not (hall_id and date and meal):
        raise AttendanceError("A scan needs either service_id or hall_id + date + meal")

    try:
        date = dt.date.fromisoformat(str(date))
    except ValueError as exc:
        raise AttendanceError(f"Invalid date {date!r}") from exc

    service, _ = MealService.objects.get_or_create(
        hall_id=hall_id,
        date=date,
        meal=meal,
        defaults={
            "registered_strength": payload.get("registered_strength", 0) or 0,
            "prep_mode": payload.get("prep_mode", "REGISTERED_STRENGTH"),
        },
    )
    return service


class _ServiceResolver:
    """Finds the service for every scan in a batch, in a few queries.

    A scan names the service it belongs to. Reading that name is one query,
    and a batch of three thousand scans that each named their service was
    three thousand queries - which, against a database in another region,
    is minutes of the counter standing still.

    So the services a batch refers to are read **once**, and the batch is
    resolved from that. Two queries for the services, plus one for any
    service the batch introduces and the database does not have yet.

    A scan that names a service which does not exist is still refused. The
    batch is not allowed to invent a service that was never scheduled.
    """

    def __init__(self, payloads):
        self._by_id: dict[int, MealService] = {}
        self._by_slot: dict[tuple, MealService] = {}
        self._created: dict[tuple, MealService] = {}

        wanted_ids: set[int] = set()
        slots: set[tuple] = set()

        for payload in payloads:
            service_id = payload.get("service_id")
            if service_id:
                try:
                    wanted_ids.add(int(service_id))
                except (TypeError, ValueError):
                    pass
                continue

            slot = _slot_of(payload)
            if slot is not None:
                slots.add(slot)

        if wanted_ids:
            self._by_id = {
                service.pk: service
                for service in MealService.objects.filter(pk__in=wanted_ids)
            }

        if slots:
            # The slots are read per hall, so the fetch stays close to what
            # was asked for rather than becoming the cartesian product of
            # every hall, date and meal in the batch.
            by_hall: dict[int, set] = {}
            for hall_id, date, meal in slots:
                by_hall.setdefault(hall_id, set()).add((date, meal))
            for hall_id, hall_slots in by_hall.items():
                dates = {date for date, _meal in hall_slots}
                meals = {meal for _date, meal in hall_slots}
                for service in MealService.objects.filter(
                    hall_id=hall_id, date__in=dates, meal__in=meals
                ):
                    key = (service.hall_id, service.date, service.meal)
                    self._by_slot[key] = service

    def resolve(self, payload: dict) -> MealService:
        """The service a scan belongs to."""
        service_id = payload.get("service_id")
        if service_id:
            try:
                key = int(service_id)
            except (TypeError, ValueError):
                raise AttendanceError(f"Invalid service {service_id!r}")
            service = self._by_id.get(key)
            if service is None:
                raise AttendanceError(f"Meal service {service_id} does not exist")
            return service

        slot = _slot_of(payload)
        if slot is None:
            raise AttendanceError(
                "A scan needs either service_id or hall_id + date + meal"
            )

        service = self._by_slot.get(slot)
        if service is not None:
            return service

        # A service the batch introduces. It is created once and then reused
        # for every other scan in the same slot.
        if slot not in self._created:
            hall_id, date, meal = slot
            service, _ = MealService.objects.get_or_create(
                hall_id=hall_id,
                date=date,
                meal=meal,
                defaults={
                    "registered_strength": payload.get("registered_strength", 0) or 0,
                    "prep_mode": payload.get("prep_mode", "REGISTERED_STRENGTH"),
                },
            )
            self._created[slot] = service
            self._by_slot[slot] = service
        return self._created[slot]


def _slot_of(payload: dict) -> tuple | None:
    """The (hall, date, meal) a scan names, or None when it names nothing."""
    hall_id = payload.get("hall_id")
    date_raw = payload.get("date")
    meal = payload.get("meal")
    if not (hall_id and date_raw and meal):
        return None
    try:
        date = dt.date.fromisoformat(str(date_raw))
    except ValueError:
        return None
    return (hall_id, date, meal)


def _parse_timestamp(value) -> dt.datetime:
    if not value:
        return timezone.now()
    if isinstance(value, dt.datetime):
        return value
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return timezone.now()
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


@transaction.atomic
def sync_attendance_batch(payloads: list[dict], device_id: str = "") -> dict:
    """Store a batch of scans, ignoring any UUID the server already holds.

    Returns a summary with ``created`` and ``duplicates`` counts so the kitchen
    screen can show the operator exactly what happened.
    """
    audit = AttendanceAudit(device_id=device_id or "unknown", received=len(payloads))

    # 1. Collapse duplicate UUIDs inside the batch itself. A tablet that lost
    #    its connection may queue the same scan twice before it ever reaches us.
    by_uuid: dict[uuid_lib.UUID, dict] = {}
    rejected: list[dict] = []
    for payload in payloads:
        raw_uuid = payload.get("client_uuid")
        try:
            key = uuid_lib.UUID(str(raw_uuid))
        except (ValueError, TypeError, AttributeError):
            rejected.append({"client_uuid": str(raw_uuid), "reason": "malformed client_uuid"})
            continue
        by_uuid.setdefault(key, payload)

    if not by_uuid:
        audit.failed = len(rejected)
        audit.detail = {"rejected": rejected[:50]}
        audit.batch_finished_at = timezone.now()
        audit.save()
        return {
            "received": audit.received,
            "created": 0,
            "duplicates": 0,
            "failed": audit.failed,
            "rejected": rejected[:50],
        }

    uuids = list(by_uuid.keys())

    # 2. Which UUIDs do we already hold? This is what makes the operation
    #    idempotent: anything in this set is simply skipped.
    already_stored = set(
        AttendanceRecord.objects.filter(client_uuid__in=uuids).values_list("client_uuid", flat=True)
    )

    # 3. Resolve the service and the student for each accepted scan.
    identifiers = {str(p.get("student_identifier", "")).strip() for p in by_uuid.values()}
    identifiers.discard("")
    students = {}
    if identifiers:
        from apps.accounts.models import User

        for user in User.objects.filter(student_identifier__in=identifiers):
            students[user.student_identifier] = user

    rows: list[AttendanceRecord] = []
    service_ids: set[int] = set()
    # The services the batch names are read once, not once per scan.
    resolver = _ServiceResolver(by_uuid.values())
    for key, payload in by_uuid.items():
        if key in already_stored:
            continue
        try:
            service = resolver.resolve(payload)
        except AttendanceError as exc:
            rejected.append({"client_uuid": str(key), "reason": str(exc)})
            continue

        identifier = str(payload.get("student_identifier", "")).strip()
        student = students.get(identifier)
        method = payload.get("method") or CaptureMethod.QR
        if method not in CaptureMethod.values:
            method = CaptureMethod.QR

        rows.append(
            AttendanceRecord(
                client_uuid=key,
                service=service,
                hall=service.hall,
                meal=service.meal,
                student=student,
                student_identifier=identifier,
                method=method,
                captured_at=_parse_timestamp(payload.get("captured_at")),
                device_id=str(payload.get("device_id", device_id))[:64],
                captured_offline=bool(payload.get("captured_offline", False)),
                synced_at=timezone.now(),
            )
        )
        service_ids.add(service.id)

    # 4. One bulk insert. ignore_conflicts=True is the belt-and-braces guard:
    #    even if two devices race on the same UUID, the unique constraint wins
    #    and the second insert is dropped rather than corrupting the count.
    if rows:
        AttendanceRecord.objects.bulk_create(rows, ignore_conflicts=True, batch_size=1000)

    # 5. Exact accounting: which of the submitted UUIDs exist now that did not
    #    exist before?
    present_now = set(
        AttendanceRecord.objects.filter(client_uuid__in=uuids).values_list("client_uuid", flat=True)
    )
    created = len(present_now - already_stored)
    duplicates = len(present_now & already_stored)

    # 6. Keep the denormalised counter in step.
    if service_ids:
        _refresh_attendance_counts(service_ids)
        # Turnout moved, so every figure derived from it is stale.
        bump_reports()

    audit.created = created
    audit.duplicates = duplicates
    audit.failed = len(rejected)
    audit.detail = {"rejected": rejected[:50]}
    audit.batch_finished_at = timezone.now()
    audit.save()

    return {
        "received": audit.received,
        "created": created,
        "duplicates": duplicates,
        "failed": audit.failed,
        "rejected": rejected[:50],
        "audit_id": audit.id,
    }


def _refresh_attendance_counts(service_ids) -> None:
    """Recompute ``attendance_count`` for the given services from the records."""
    counts = (
        AttendanceRecord.objects.filter(service_id__in=service_ids)
        .values("service_id")
        .annotate(total=Count("id"))
    )
    for row in counts:
        MealService.objects.filter(pk=row["service_id"]).update(attendance_count=row["total"])


def rebuild_attendance_counts() -> int:
    """Recompute every service's counter. Used by the seed and by a repair command."""
    service_ids = list(MealService.objects.values_list("id", flat=True))
    _refresh_attendance_counts(service_ids)
    return len(service_ids)


def attendance_summary(services) -> dict:
    """Aggregate attendance for a queryset of services."""
    from django.db.models import Sum

    totals = services.aggregate(total=Sum("attendance_count"), services=Count("id"))
    return {
        "total_attendance": totals["total"] or 0,
        "services": totals["services"] or 0,
    }
