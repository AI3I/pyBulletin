"""Forward scheduler — iterate configured neighbors, check cron schedule,
dispatch ForwardSession for each neighbor whose window is now open.

Intended to be called from the ``run-forward`` CLI subcommand (one-shot) or
from a long-running periodic task inside ``serve-core``.

Usage (one-shot)::

    scheduler = ForwardScheduler(cfg, store)
    sent, received = await scheduler.run_once()

The scheduler respects each neighbor's ``schedule`` cron expression and timezone.
Disabled neighbors (``enabled = false``) are always skipped.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from .cron import matches as cron_matches, valid as valid_schedule, valid_timezone
from .session import ForwardSession

if TYPE_CHECKING:
    from ..config import AppConfig
    from ..store.store import BBSStore

LOG = logging.getLogger(__name__)


class ForwardScheduler:
    """Runs one forwarding pass across all configured neighbors."""

    def __init__(self, cfg: AppConfig, store: BBSStore, router=None) -> None:
        self._cfg   = cfg
        self._store = store
        self._router = router
        self._session_lock = asyncio.Lock()
        for neighbor in cfg.forward.neighbors:
            if neighbor.enabled and (
                not valid_schedule(neighbor.schedule)
                or not valid_timezone(neighbor.schedule_timezone)
            ):
                LOG.warning(
                    "scheduler: %s has an invalid schedule or timezone; outbound connects disabled",
                    neighbor.call,
                )

    async def connect_now(self, call: str) -> tuple[int, int]:
        """Run one configured peer now, serializing with scheduled sessions."""
        neighbor = next(
            (n for n in self._cfg.forward.neighbors
             if n.enabled and n.call.upper() == call.upper()),
            None,
        )
        if neighbor is None or not self._cfg.forward.enabled:
            raise ValueError(f"enabled forward neighbor {call} not found in core configuration")
        async with self._session_lock:
            try:
                sent, received = await ForwardSession(
                    self._cfg, self._store, neighbor, self._router,
                ).run_outgoing()
                await self._store.record_forward_result(
                    neighbor.call, sent=sent, received=received,
                )
                return sent, received
            except Exception as exc:
                await self._store.record_forward_result(neighbor.call, error=str(exc))
                raise

    async def run_once(self) -> tuple[int, int]:
        """Check all neighbors and forward to those whose schedule matches now.

        Returns (total_sent, total_received) across all sessions.
        """
        fwd = self._cfg.forward
        if not fwd.enabled:
            LOG.info("scheduler: forwarding disabled in config")
            return 0, 0

        neighbors = [n for n in fwd.neighbors if n.enabled]
        if not neighbors:
            LOG.info("scheduler: no enabled neighbors configured")
            return 0, 0

        total_sent = total_received = 0
        now = datetime.now(timezone.utc)
        runtime = {state.call.upper(): state for state in await self._store.list_neighbors()}

        for neighbor in neighbors:
            if not cron_matches(neighbor.schedule, now, timezone_name=neighbor.schedule_timezone):
                LOG.debug("scheduler: %s — schedule %r does not match now, skipping",
                          neighbor.call, neighbor.schedule)
                continue

            pending = await self._store.pending_delivery_counts(neighbors, self._cfg.node.node_call)
            if not pending.get(neighbor.call.upper(), 0):
                hours = neighbor.reverse_poll_hours
                previous = runtime.get(neighbor.call.upper())
                last_attempt = previous.last_connect_at if previous else None
                if hours <= 0 or (last_attempt and (now - last_attempt).total_seconds() < hours * 3600):
                    LOG.debug("scheduler: %s has no pending mail; skipping empty poll", neighbor.call)
                    continue

            LOG.info("scheduler: initiating session with %s", neighbor.call)
            try:
                sent, received = await self.connect_now(neighbor.call)
                total_sent     += sent
                total_received += received
                LOG.info("scheduler: %s — sent %d, received %d",
                         neighbor.call, sent, received)
            except Exception as exc:
                LOG.warning("scheduler: session with %s failed: %s",
                            neighbor.call, exc)

        LOG.info("scheduler: pass complete — sent %d, received %d total",
                 total_sent, total_received)
        return total_sent, total_received
