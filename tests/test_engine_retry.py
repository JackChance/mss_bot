"""Engine-level tests: retry-then-FAIL on persistent no-match, and ERROR handling."""

from __future__ import annotations

import pytest

from mss.torn.client import LogEntry, TornAPIError
from mss.verify.common import VerifyStatus
from mss.verify.engine import VerificationEngine


class FakeClient:
    """Stand-in for TornClient that returns scripted log/attack payloads."""

    def __init__(self, *, log_entries=None, raise_error=False):
        self._log_entries = log_entries or []
        self._raise = raise_error
        self.calls = 0

    async def user_log(self, key, **kwargs):
        self.calls += 1
        if self._raise:
            raise TornAPIError(2, "Incorrect key")
        return self._log_entries


@pytest.fixture
def fast_engine_factory():
    def _make(client):
        # retry_delay 0 so the test doesn't actually sleep
        return VerificationEngine(client, "officer", retries=2, retry_delay=0)

    return _make


async def test_pending_exhausts_retries_then_fails(fast_engine_factory):
    client = FakeClient(log_entries=[])  # never matches
    engine = fast_engine_factory(client)
    out = await engine.verify_bounty("wkey", target_id=222, amount=1000, after_ts=1)
    assert out.status is VerifyStatus.FAIL
    assert client.calls == 3  # initial + 2 retries


async def test_match_short_circuits_retries(fast_engine_factory):
    entries = [LogEntry(id="a", log_type=1, category=1, timestamp=100, title="x", data={"user": 222, "cost_total": 1000})]
    client = FakeClient(log_entries=entries)
    engine = fast_engine_factory(client)
    out = await engine.verify_bounty("wkey", target_id=222, amount=1000, after_ts=1)
    assert out.status is VerifyStatus.PASS
    assert client.calls == 1  # no retries once matched


async def test_api_error_returns_error_status(fast_engine_factory):
    client = FakeClient(raise_error=True)
    engine = fast_engine_factory(client)
    out = await engine.verify_bounty("wkey", target_id=222, amount=1000, after_ts=1)
    assert out.status is VerifyStatus.ERROR
