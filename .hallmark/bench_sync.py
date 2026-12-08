"""The batch resolver: three thousand scans must not be three thousand queries.

The counter at the door of the mess has to keep up with the queue, and the
queue arrives in batches. Every scan names the service it belongs to, and
reading that name was one query per scan - minutes of the counter standing
still against a database in another region.

The resolver reads the services a batch names **once**.
"""

from __future__ import annotations

import datetime as dt
import os
import time

sys_path = r"D:\Projects\MessForecast"
import sys  # noqa: E402

sys.path.insert(0, sys_path)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from apps.attendance.models import MealService  # noqa: E402
from apps.attendance.services import sync_attendance_batch  # noqa: E402
from apps.catalog.models import DiningHall  # noqa: E402

COUNT = 1000


def main() -> None:
    DiningHall.objects.filter(code="PERFTEST").delete()
    hall = DiningHall.objects.create(
        code="PERFTEST", name="Perf Test Mess", capacity=5000, registered_strength=3000
    )
    today = dt.date.today()
    service = MealService.objects.create(
        hall=hall, date=today, meal="LUNCH", registered_strength=3000, attendance_count=0
    )

    payloads = []
    for index in range(COUNT):
        payloads.append(
            {
                "client_uuid": f"00000000-0000-0000-0000-{index:012d}",
                "service_id": service.pk,
                "hall_id": hall.pk,
                "date": today.isoformat(),
                "meal": "LUNCH",
                "student_identifier": f"P{index:06d}",
                "method": "QR",
                "captured_at": dt.datetime.now().isoformat(),
                "device_id": "perf",
                "captured_offline": False,
            }
        )

    started = time.perf_counter()
    result = sync_attendance_batch(payloads, device_id="perf")
    elapsed = time.perf_counter() - started

    print(f"{COUNT} scans in {elapsed:.2f}s")
    print(f"  created {result['created']}, duplicates {result['duplicates']}, failed {result['failed']}")
    print(f"  {COUNT / elapsed:.0f} scans a second")

    MealService.objects.filter(pk=service.pk).delete()
    DiningHall.objects.filter(pk=hall.pk).delete()


if __name__ == "__main__":
    main()
