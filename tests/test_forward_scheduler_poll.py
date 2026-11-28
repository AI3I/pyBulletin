"""Scheduled empty polls and manual forwarding have distinct behavior."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pybulletin.config import AppConfig, ForwardNeighborConfig
from pybulletin.forward.scheduler import ForwardScheduler
from pybulletin.store.models import ForwardNeighbor, Message


@pytest.mark.asyncio
async def test_schedule_skips_empty_peer_but_connects_for_queued_mail(store, monkeypatch):
    calls = []

    class FakeSession:
        def __init__(self, cfg, db, neighbor, router):
            self.neighbor = neighbor

        async def run_outgoing(self):
            calls.append(self.neighbor.call)
            return 0, 0

    monkeypatch.setattr("pybulletin.forward.scheduler.ForwardSession", FakeSession)
    cfg = AppConfig()
    cfg.node.node_call = "N0TEST"
    cfg.forward.neighbors = [ForwardNeighborConfig(
        call="W3BBS", address="W3BBS", schedule="* * * * *", schedule_timezone="UTC",
    )]
    scheduler = ForwardScheduler(cfg, store)

    assert await scheduler.run_once() == (0, 0)
    assert calls == []
    await store.insert_message(Message(from_call="N0TEST", to_call="W1AW", at_bbs="W3BBS"))
    await scheduler.run_once()
    assert calls == ["W3BBS"]


@pytest.mark.asyncio
async def test_reverse_poll_interval_and_manual_connect(store, monkeypatch):
    calls = []

    class FakeSession:
        def __init__(self, cfg, db, neighbor, router):
            self.neighbor = neighbor

        async def run_outgoing(self):
            calls.append(self.neighbor.call)
            return 0, 0

    monkeypatch.setattr("pybulletin.forward.scheduler.ForwardSession", FakeSession)
    cfg = AppConfig()
    cfg.node.node_call = "N0TEST"
    cfg.forward.neighbors = [ForwardNeighborConfig(
        call="W3BBS", address="W3BBS", schedule="* * * * *",
        schedule_timezone="UTC", reverse_poll_hours=24,
    )]
    scheduler = ForwardScheduler(cfg, store)

    await scheduler.run_once()
    await scheduler.run_once()
    assert calls == ["W3BBS"]
    await scheduler.connect_now("W3BBS")
    assert calls == ["W3BBS", "W3BBS"]

    await store.upsert_neighbor(ForwardNeighbor(
        call="W3BBS", last_connect_at=datetime.now(timezone.utc) - timedelta(hours=25),
    ))
    await scheduler.run_once()
    assert calls == ["W3BBS", "W3BBS", "W3BBS"]
