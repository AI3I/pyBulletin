"""Forward schedules must be precise and reject unsafe expressions."""
from datetime import datetime, timezone

from pybulletin.config import load_config
from pybulletin.forward.cron import matches, next_run_minutes, valid, valid_timezone


def test_forward_schedule_matches_only_its_window():
    expr = "0 0,2,4 * * *"
    assert valid(expr)
    assert matches(expr, datetime(2026, 11, 28, 2, 0, tzinfo=timezone.utc))
    assert not matches(expr, datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc))


def test_invalid_schedule_never_triggers_forwarding():
    for expr in ("", "0 0 * *", "garbage * * * *", "0 24 * * *", "*/0 * * * *", "0 5-2 * * *"):
        assert not valid(expr)
        assert not matches(expr)
        assert next_run_minutes(expr) is None


def test_schedule_timezone_uses_local_clock_across_dst():
    expr = "0 0,2,4 * * *"
    assert valid_timezone("America/New_York")
    assert matches(expr, datetime(2026, 1, 1, 5, 0, tzinfo=timezone.utc), timezone_name="America/New_York")
    assert matches(expr, datetime(2026, 7, 1, 4, 0, tzinfo=timezone.utc), timezone_name="America/New_York")
    assert not matches(expr, datetime(2026, 1, 1, 6, 0, tzinfo=timezone.utc), timezone_name="America/New_York")
    assert not valid_timezone("Mars/Olympus_Mons")
    assert not matches(expr, timezone_name="Mars/Olympus_Mons")


def test_new_neighbor_uses_overnight_eastern_but_legacy_cron_stays_utc(tmp_path):
    path = tmp_path / "pybulletin.toml"
    path.write_text('[[forward.neighbor]]\ncall = "W3BBS"\naddress = "W3BBS"\n')
    fresh = load_config(str(path)).forward.neighbors[0]
    assert (fresh.schedule, fresh.schedule_timezone) == (
        "0 0,2,4 * * *", "America/New_York",
    )
    path.write_text('[[forward.neighbor]]\ncall = "W3BBS"\naddress = "W3BBS"\nschedule = "0 */2 * * *"\n')
    legacy = load_config(str(path)).forward.neighbors[0]
    assert (legacy.schedule, legacy.schedule_timezone) == ("0 */2 * * *", "UTC")
