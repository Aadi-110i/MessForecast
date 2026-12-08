"""cProfile a console page, to find where the wall-clock actually goes."""

import cProfile
import io
import os
import pstats
import sys

sys.path.insert(0, r"D:\Projects\MessForecast")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]
settings.DEBUG = False

from django.core.cache import cache  # noqa: E402
from django.test import Client  # noqa: E402

from apps.accounts.models import User  # noqa: E402


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "/console/settings/"
    user = User.objects.filter(role=User.Role.MESS_ADMIN).first()
    client = Client()
    client.force_login(user)
    client.get(path)  # warm the connection and the caches

    profiler = cProfile.Profile()
    profiler.enable()
    client.get(path)
    profiler.disable()

    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream).sort_stats("cumulative")
    stats.print_stats(28)
    print(stream.getvalue())


if __name__ == "__main__":
    main()
