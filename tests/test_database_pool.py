"""The database wrapper's patience.

A managed pooler refuses connections when every session is taken. That is
transient, and the request should wait rather than fail.
"""

from __future__ import annotations

from unittest import mock

from django.db.utils import OperationalError
from django.test import SimpleTestCase

from apps.core.db.base import (
    DatabaseWrapper,
    _is_closed_connection,
    _is_network_blip,
    _is_pool_exhausted,
    _is_transient,
)


class PoolExhaustionTests(SimpleTestCase):
    def test_the_pool_full_message_is_recognised(self):
        self.assertTrue(
            _is_pool_exhausted(
                OperationalError(
                    "FATAL: (EMAXCONNSESSION) max clients reached in session mode "
                    "- max clients are limited to pool_size: 15"
                )
            )
        )
        self.assertTrue(_is_pool_exhausted(OperationalError("sorry, too many clients already")))

    def test_a_real_failure_is_not_mistaken_for_a_full_pool(self):
        self.assertFalse(
            _is_pool_exhausted(OperationalError('connection to server at "db" failed: FATAL: password authentication failed'))
        )
        self.assertFalse(_is_pool_exhausted(OperationalError("database does not exist")))

    def test_a_network_blip_is_worth_waiting_out(self):
        """The network between here and the database blips."""
        self.assertTrue(
            _is_network_blip(
                OperationalError(
                    "failed to resolve host 'db.example.com': [Errno 11001] getaddrinfo failed"
                )
            )
        )
        self.assertTrue(
            _is_closed_connection(OperationalError("the connection is closed"))
        )
        self.assertTrue(_is_transient(OperationalError("the connection is closed")))
        self.assertFalse(_is_network_blip(OperationalError("syntax error at or near \"SELCT\"")))

    def test_the_connection_is_asked_for_again(self):
        """A refusal is waited out, and then the connection is taken."""
        wrapper = DatabaseWrapper.__new__(DatabaseWrapper)
        wrapper.pool_retry_attempts = 3
        wrapper.pool_retry_delay = 0
        wrapper.connection = None

        calls = []

        def refuse_once():
            calls.append(1)
            if len(calls) == 1:
                raise OperationalError("FATAL: (EMAXCONNSESSION) max clients reached")
            return "connected"

        with mock.patch(
            "django.db.backends.postgresql.base.DatabaseWrapper.ensure_connection",
            side_effect=refuse_once,
        ):
            result = wrapper.ensure_connection()

        self.assertEqual(result, "connected")
        self.assertEqual(len(calls), 2)

    def test_a_real_failure_is_raised_at_once(self):
        """Retrying a broken database would only make the error arrive later."""
        wrapper = DatabaseWrapper.__new__(DatabaseWrapper)
        wrapper.pool_retry_attempts = 3
        wrapper.pool_retry_delay = 0
        wrapper.connection = None

        calls = []

        def always_fails():
            calls.append(1)
            raise OperationalError("FATAL: password authentication failed for user")

        with mock.patch(
            "django.db.backends.postgresql.base.DatabaseWrapper.ensure_connection",
            side_effect=always_fails,
        ):
            with self.assertRaises(OperationalError):
                wrapper.ensure_connection()

        self.assertEqual(len(calls), 1)

    def test_the_patience_runs_out(self):
        """After the last attempt the error is raised, not hidden."""
        wrapper = DatabaseWrapper.__new__(DatabaseWrapper)
        wrapper.pool_retry_attempts = 2
        wrapper.pool_retry_delay = 0
        wrapper.connection = None

        calls = []

        def always_full():
            calls.append(1)
            raise OperationalError("FATAL: (EMAXCONNSESSION) max clients reached")

        with mock.patch(
            "django.db.backends.postgresql.base.DatabaseWrapper.ensure_connection",
            side_effect=always_full,
        ):
            with self.assertRaises(OperationalError):
                wrapper.ensure_connection()

        self.assertEqual(len(calls), 3)  # the first try, plus two retries
