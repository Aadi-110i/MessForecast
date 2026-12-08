"""Total strength, and the live count of the students who have turned up.

Two numbers the mess office needs at all times:

* **Total strength.** How many students the mess is registered for. Every
  turnout figure in the platform is read against this number, so it has to
  have one definition: the registered strength of the active halls, which is
  what the kitchen prepares against.

* **The live count.** How many students have actually been scanned in. It
  moves every minute the counter is open, and it is what tells an
  administrator whether the mess is busy or empty right now.

The live count counts *distinct students*, not scans. A student who scans
at breakfast and again at lunch has come once this morning, not twice, so
counting scans would double every regular.

The numbers are read in as few queries as the database will allow, because
the database is often a remote one and every query is a round trip.
"""

from __future__ import annotations

import datetime as dt

from django.db.models import Count, Sum
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord, MealService
from apps.catalog.models import DiningHall
from apps.core.constants import MEAL_SERVICE_ORDER, MealType

#: When each meal is served, and the window in which the counter for it is
#: open. The live count is the count for the meal whose window is open now.
MEAL_WINDOWS: dict[str, dict] = {
    MealType.BREAKFAST: {"label": "Breakfast", "time": "8:00 AM", "start": (7, 0), "end": (9, 45)},
    MealType.LUNCH: {"label": "Lunch", "time": "1:00 PM", "start": (12, 0), "end": (14, 45)},
    MealType.DINNER: {"label": "Dinner", "time": "7:00 PM", "start": (18, 30), "end": (21, 0)},
}


def open_meal(when: dt.datetime | None = None) -> str | None:
    """The meal whose counter is open right now, or None.

    None means the mess is between services, or the day is over. The
    screen says so rather than showing a number for a meal that finished
    hours ago.
    """
    moment = when or timezone.localtime()
    minutes = moment.hour * 60 + moment.minute

    for meal, spec in MEAL_WINDOWS.items():
        start = spec["start"][0] * 60 + spec["start"][1]
        end = spec["end"][0] * 60 + spec["end"][1]
        if start <= minutes < end:
            return meal
    return None


def last_meal(when: dt.datetime | None = None) -> str:
    """The most recent meal whose counter has closed."""
    moment = when or timezone.localtime()
    minutes = moment.hour * 60 + moment.minute

    served = []
    for meal, spec in MEAL_WINDOWS.items():
        end = spec["end"][0] * 60 + spec["end"][1]
        if minutes >= end:
            served.append((MEAL_SERVICE_ORDER.get(meal, 9), meal))
    if served:
        return sorted(served)[-1][1]
    return sorted(MEAL_WINDOWS, key=lambda m: MEAL_SERVICE_ORDER.get(m, 9))[0]


def meal_now(when: dt.datetime | None = None) -> str:
    """The meal the day is about: open now, or the one just closed.

    Before the first counter opens it is the first meal of the day, because
    that is the one being prepared. After the last one closes it is the last
    meal, because that is the one the day was about.
    """
    moment = when or timezone.localtime()
    minutes = moment.hour * 60 + moment.minute

    open_now = open_meal(moment)
    if open_now:
        return open_now

    ordered = sorted(MEAL_WINDOWS, key=lambda meal: MEAL_SERVICE_ORDER.get(meal, 9))
    first = ordered[0]
    if minutes < MEAL_WINDOWS[first]["start"][0] * 60 + MEAL_WINDOWS[first]["start"][1]:
        return first
    return last_meal(moment)


def _pct(part: int, whole: int) -> float:
    if not whole:
        return 0.0
    return round(part / whole * 100, 1)


def strength_overview(date: dt.date | None = None, hall=None) -> dict:
    """The strength of the mess and the live count of who has turned up.

    Returns the headline figures, a per-meal breakdown and a per-hall
    breakdown. ``hall`` narrows everything to one hall.
    """
    today = date or timezone.localdate()
    now = timezone.localtime()

    halls = DiningHall.objects.filter(is_active=True).order_by("name")
    if hall is not None:
        halls = halls.filter(pk=hall.pk)
    hall_rows = list(halls)
    hall_ids = [row.pk for row in hall_rows]

    # --- The denominator: the registered strength ------------------------------
    registered = sum(row.registered_strength for row in hall_rows)
    accounts = User.objects.filter(role=User.Role.STUDENT, is_active=True).count()

    # --- The numerator: who has been scanned in --------------------------------
    records = AttendanceRecord.objects.filter(service__date=today)
    if hall_ids:
        records = records.filter(hall_id__in=hall_ids)

    by_meal = {
        row["meal"]: row["distinct"]
        for row in records.values("meal").annotate(distinct=Count("student_identifier", distinct=True))
    }
    by_hall = {
        row["hall_id"]: row["distinct"]
        for row in records.values("hall_id").annotate(
            distinct=Count("student_identifier", distinct=True)
        )
    }

    scanned_today = records.values("student_identifier").distinct().count()

    # The meal whose counter is open right now, and the last one to close.
    # Between services neither is open, and the screen says so rather than
    # showing a live number for a meal that finished hours ago.
    counter_open = open_meal(now)
    live_meal = counter_open or last_meal(now)
    live_count = by_meal.get(live_meal, 0)

    if counter_open:
        headline_label = f"{MEAL_WINDOWS[live_meal]['label']} — scanned in"
        headline_value = live_count
        headline_note = "at the counter right now."
    else:
        headline_label = "Scanned in today"
        headline_value = scanned_today
        headline_note = "the counter is closed; this is the whole day so far."

    # --- Per meal -------------------------------------------------------------
    meal_rows = []
    for meal in sorted(MEAL_WINDOWS, key=lambda m: MEAL_SERVICE_ORDER.get(m, 9)):
        spec = MEAL_WINDOWS[meal]
        scanned = by_meal.get(meal, 0)
        # Each meal is served at every hall, so the strength of a meal is the
        # strength of the halls serving it.
        meal_strength = registered
        meal_rows.append(
            {
                "meal": meal,
                "label": spec["label"],
                "time": spec["time"],
                "scanned": scanned,
                "strength": meal_strength,
                "pct": _pct(scanned, meal_strength),
                "is_live": meal == counter_open,
                "state": _meal_state(meal, now),
            }
        )

    # --- Per hall -------------------------------------------------------------
    hall_breakdown = []
    for row in hall_rows:
        scanned = by_hall.get(row.pk, 0)
        hall_breakdown.append(
            {
                "hall": row,
                "name": row.name,
                "code": row.code,
                "strength": row.registered_strength,
                "scanned": scanned,
                "pct": _pct(scanned, row.registered_strength),
            }
        )

    return {
        "date": today,
        "total_strength": registered,
        "student_accounts": accounts,
        "scanned_today": scanned_today,
        "counter_open": counter_open is not None,
        "live_meal": live_meal,
        "live_label": MEAL_WINDOWS.get(live_meal, {}).get("label", live_meal.title()),
        "live_time": MEAL_WINDOWS.get(live_meal, {}).get("time", ""),
        "live_count": live_count,
        "live_pct": _pct(live_count, registered),
        "today_pct": _pct(scanned_today, registered),
        "headline_label": headline_label,
        "headline_value": headline_value,
        "headline_note": headline_note,
        "meals": meal_rows,
        "halls": hall_breakdown,
        "updated_at": now,
    }


def _meal_state(meal: str, when: dt.datetime) -> str:
    """``served``, ``now`` or ``later`` for one meal."""
    spec = MEAL_WINDOWS.get(meal)
    if spec is None:
        return "later"
    minutes = when.hour * 60 + when.minute
    start = spec["start"][0] * 60 + spec["start"][1]
    end = spec["end"][0] * 60 + spec["end"][1]
    if minutes >= end:
        return "served"
    if minutes >= start:
        return "now"
    return "later"


def strength_by_service(date: dt.date | None = None, hall=None) -> list[dict]:
    """Each service today: how many turned up, against the strength it was
    planned for. This is the live view of the counter, service by service.
    """
    today = date or timezone.localdate()
    services = MealService.objects.filter(date=today).select_related("hall")
    if hall is not None:
        services = services.filter(hall=hall.pk)

    rows = []
    for service in services.order_by("meal", "hall__code"):
        rows.append(
            {
                "service": service,
                "hall": service.hall.name,
                "code": service.hall.code,
                "meal": service.get_meal_display(),
                "meal_key": service.meal,
                "scanned": service.attendance_count,
                "strength": service.registered_strength,
                "pct": _pct(service.attendance_count, service.registered_strength),
            }
        )
    return rows
