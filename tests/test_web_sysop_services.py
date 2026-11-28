"""Web SYSOP controls share configuration safely with the core service."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from pybulletin import sysop_control
from pybulletin.auth import hash_password
from pybulletin.config import load_config, update_config
from pybulletin.store.models import Message, PRIV_SYSOP, STATUS_HELD, STATUS_KILLED, STATUS_NEW, User
from pybulletin.web.app import WebApp
from pybulletin.web.server import HTTPRequest


def _request(method: str, path: str, token: str = "", body: dict | None = None):
    return HTTPRequest(
        method=method, path=path, query="",
        headers={"authorization": f"Bearer {token}"} if token else {},
        body=json.dumps(body).encode() if body is not None else b"",
    )


@pytest.fixture
def configured_app(tmp_path, store, monkeypatch):
    base = tmp_path / "pybulletin.toml"
    base.write_text("[node]\nnode_call = 'N0TEST'\n", encoding="utf-8")
    monkeypatch.setattr(sysop_control, "restart_core_later", AsyncMock())
    return WebApp(load_config(str(base)), store), base


@pytest.mark.asyncio
async def test_neighbor_edit_preserves_telnet_feature_change(configured_app):
    app, base = configured_app
    session = await app._sessions.create("N0SYS", PRIV_SYSOP)
    update_config(str(base), lambda cfg: setattr(cfg.forward, "enabled", False))
    response = await app.handle_request(_request(
        "POST", "/api/neighbors", session.token,
        {"call": "B1BBB", "address": "B1BBB", "protocol": "ascii"},
    ))
    assert response.status == 201
    current = load_config(str(base))
    assert not current.forward.enabled
    assert [n.call for n in current.forward.neighbors] == ["B1BBB"]
    await asyncio.sleep(0)
    sysop_control.restart_core_later.assert_awaited_once()


@pytest.mark.asyncio
async def test_neighbor_rejects_invalid_schedule_without_saving(configured_app):
    app, base = configured_app
    session = await app._sessions.create("N0SYS", PRIV_SYSOP)
    response = await app.handle_request(_request(
        "POST", "/api/neighbors", session.token,
        {"call": "W3BBS", "address": "W3BBS", "schedule": "broken"},
    ))
    assert response.status == 400
    assert load_config(str(base)).forward.neighbors == []
    response = await app.handle_request(_request(
        "POST", "/api/neighbors", session.token,
        {"call": "W3BBS", "address": "W3BBS", "reverse_poll_hours": 169},
    ))
    assert response.status == 400
    assert load_config(str(base)).forward.neighbors == []
    response = await app.handle_request(_request(
        "POST", "/api/neighbors", session.token,
        {"call": "W3BBS", "address": "W3BBS", "schedule_timezone": "Mars/Olympus_Mons"},
    ))
    assert response.status == 400
    assert load_config(str(base)).forward.neighbors == []


@pytest.mark.asyncio
async def test_service_change_requires_current_password(configured_app, store):
    app, base = configured_app
    await store.upsert_user(User(
        call="N0SYS", privilege=PRIV_SYSOP,
        password_hash=hash_password("secret123"),
    ))
    session = await app._sessions.create("N0SYS", PRIV_SYSOP)
    bad = await app.handle_request(_request(
        "POST", "/api/sysop/control", session.token,
        {"feature": "FORWARD", "action": "OFF", "password": "wrong"},
    ))
    assert bad.status == 400
    assert load_config(str(base)).forward.enabled

    good = await app.handle_request(_request(
        "POST", "/api/sysop/control", session.token,
        {"feature": "FORWARD", "action": "OFF", "password": "secret123"},
    ))
    assert good.status == 200
    assert not load_config(str(base)).forward.enabled
    await asyncio.sleep(0)
    sysop_control.restart_core_later.assert_awaited_once()


@pytest.mark.asyncio
async def test_public_ui_off_blocks_root_and_direct_index(configured_app):
    app, base = configured_app
    for path in ("/", "/index.html"):
        assert (await app.handle_request(_request("GET", path))).status == 404
    update_config(str(base), lambda cfg: setattr(cfg.public_web, "enabled", True))
    assert (await app.handle_request(_request("GET", "/"))).status == 200


@pytest.mark.asyncio
async def test_service_status_reports_live_and_configured_state(configured_app, monkeypatch):
    app, base = configured_app
    monkeypatch.setattr(sysop_control, "core_running", AsyncMock(return_value=True))
    monkeypatch.setattr(sysop_control, "web_status", AsyncMock(return_value="running, enabled at boot"))
    session = await app._sessions.create("N0SYS", PRIV_SYSOP)
    response = await app.handle_request(_request("GET", "/api/sysop/status", session.token))
    data = json.loads(response.body)
    assert data["core_running"] is True
    assert data["web"] == "running, enabled at boot"
    assert data["radio"] == "disabled"
    assert data["public"] is False


@pytest.mark.asyncio
async def test_sysop_message_hold_release_and_recent_listing(configured_app, store):
    app, _ = configured_app
    session = await app._sessions.create("N0SYS", PRIV_SYSOP)
    ids = [await store.insert_message(Message(from_call="N0SYS", to_call="W1AW", subject=f"Message {n}")) for n in range(3)]
    listing = await app.handle_request(_request("GET", "/api/messages", session.token))
    assert [item["id"] for item in json.loads(listing.body)] == ids[::-1]

    held = await app.handle_request(_request("POST", f"/api/messages/{ids[-1]}/hold", session.token))
    assert held.status == 200
    assert (await store.get_message(ids[-1])).status == STATUS_HELD
    assert (await app.handle_request(_request("POST", f"/api/messages/{ids[-1]}/hold", session.token))).status == 409
    released = await app.handle_request(_request("POST", f"/api/messages/{ids[-1]}/release", session.token))
    assert released.status == 200
    assert (await store.get_message(ids[-1])).status == STATUS_NEW
    assert (await app.handle_request(_request("POST", f"/api/messages/{ids[-1]}/release", session.token))).status == 409

    await store.kill_message(ids[-1])
    assert (await app.handle_request(_request("POST", f"/api/messages/{ids[-1]}/hold", session.token))).status == 409
    assert (await store.get_message(ids[-1])).status == STATUS_KILLED


@pytest.mark.asyncio
async def test_sysop_message_route_preview_tracks_delivery_and_hold(configured_app, store):
    app, base = configured_app
    session = await app._sessions.create("N0SYS", PRIV_SYSOP)
    response = await app.handle_request(_request(
        "POST", "/api/neighbors", session.token,
        {"call": "W3BBS", "address": "W3BBS", "reverse_poll_hours": 24},
    ))
    assert response.status == 201
    assert load_config(str(base)).forward.neighbors[0].reverse_poll_hours == 24
    neighbors = await app.handle_request(_request("GET", "/api/neighbors", session.token))
    assert json.loads(neighbors.body)[0]["reverse_poll_hours"] == 24

    msg_id = await store.insert_message(Message(
        from_call="N0SYS", to_call="W1AW", at_bbs="W3BBS", subject="Route test",
    ))

    async def preview():
        response = await app.handle_request(_request("GET", f"/api/messages/{msg_id}", session.token))
        return json.loads(response.body)["route_preview"]

    queued = await preview()
    assert queued["neighbors"] == [{"call": "W3BBS", "delivered": False}]
    assert "Queued" in queued["reason"]
    await store.mark_delivered(msg_id, "W3BBS")
    delivered = await preview()
    assert delivered["neighbors"][0]["delivered"] is True
    assert "Already delivered" in delivered["reason"]
    await store.hold_message(msg_id)
    assert "Held" in (await preview())["reason"]
