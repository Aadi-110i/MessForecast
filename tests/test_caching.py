"""The figure cache.

The platform is often run against a database in another region, so the
figures the screens read are held for a short while rather than recomputed
on every visit. Two things have to be true: a figure that has not changed
is not recomputed, and a figure that *has* changed is never served from
the cache.
"""

from __future__ import annotations

from django.test import TestCase

from apps.core.caching import bump_reports, cached_report, report_generation


class CacheTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    def test_the_same_question_is_answered_once(self):
        calls = []

        def producer():
            calls.append(1)
            return {"value": len(calls)}

        first = cached_report("test_cache", producer, "window")
        second = cached_report("test_cache", producer, "window")

        self.assertEqual(first, second)
        self.assertEqual(len(calls), 1)

    def test_a_different_window_is_a_different_answer(self):
        calls = []

        def producer():
            calls.append(1)
            return {"value": len(calls)}

        cached_report("test_cache", producer, "window-a")
        cached_report("test_cache", producer, "window-b")

        self.assertEqual(len(calls), 2)

    def test_a_write_puts_the_figure_back(self):
        """A scan synced, an actual saved, a menu republished."""
        calls = []

        def producer():
            calls.append(1)
            return {"value": len(calls)}

        cached_report("test_cache", producer, "window")
        bump_reports()
        cached_report("test_cache", producer, "window")

        self.assertEqual(len(calls), 2)

    def test_the_generation_moves_forward(self):
        first = report_generation()
        bump_reports()
        second = report_generation()
        self.assertGreater(second, first)

    def test_a_broken_cache_does_not_break_the_screen(self):
        """The cache is best effort. A failure in it must not reach the reader."""
        from unittest import mock

        from django.core.cache import cache

        def broken(*args, **kwargs):
            raise RuntimeError("the cache is down")

        with mock.patch.object(cache, "get", side_effect=broken):
            self.assertEqual(cached_report("test_cache", lambda: {"value": 7}, "w"), {"value": 7})
