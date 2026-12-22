import pytest
from aiohttp import ClientSession, web

from app.ha import HaClient, HaError


@pytest.fixture
async def supervisor(aiohttp_server):
    calls = []
    state = {"options": {"dashboard": "d", "pairing_mode": True}, "status": 200,
             "views": [{"path": "home"}, {"title": "Energy"}],
             "entity_states": {"input_select.trmnl_view": "energy"}}

    async def record(request):
        body = await request.json() if request.can_read_body else None
        calls.append((request.method, request.path, request.headers.get("Authorization"), body))
        if state["status"] != 200:
            return web.Response(status=state["status"])
        if request.method == "GET" and request.path.startswith("/core/api/states/"):
            entity = request.path.rsplit("/", 1)[1]
            if entity not in state["entity_states"]:
                return web.Response(status=404)
            return web.json_response({"entity_id": entity, "state": state["entity_states"][entity]})
        if request.path == "/addons/self/info":
            return web.json_response({"result": "ok", "data": {"options": state["options"]}})
        return web.json_response({"result": "ok"})

    async def websocket(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"type": "auth_required"})
        auth = await ws.receive_json()
        if auth.get("access_token") != "tok":
            await ws.send_json({"type": "auth_invalid"})
            return ws
        await ws.send_json({"type": "auth_ok"})
        msg = await ws.receive_json()
        calls.append(("WS", msg["type"], msg.get("url_path") or msg.get("event_type"), None))
        if msg["type"] == "subscribe_events":
            await ws.send_json({"id": msg["id"], "type": "result", "success": True, "result": None})
            for data in state.get("events", []):
                await ws.send_json({"id": msg["id"], "type": "event",
                                    "event": {"event_type": msg["event_type"], "data": data}})
            await ws.close()
            return ws
        await ws.send_json({"id": msg["id"], "type": "result", "success": True,
                            "result": {"views": state["views"]}})
        await ws.close()
        return ws

    app = web.Application()
    app.router.add_get("/core/websocket", websocket)
    app.router.add_route("*", "/{tail:.*}", record)
    server = await aiohttp_server(app)
    return server, calls, state


@pytest.fixture
async def client(supervisor):
    server, _, _ = supervisor
    async with ClientSession() as session:
        yield HaClient(session, "tok", base=str(server.make_url("")).rstrip("/"))


async def test_set_state_posts_to_core_api(client, supervisor):
    _, calls, _ = supervisor
    await client.set_state("sensor.x", "87", {"unit_of_measurement": "%"})
    assert calls == [("POST", "/core/api/states/sensor.x", "Bearer tok",
                      {"state": "87", "attributes": {"unit_of_measurement": "%"}})]


async def test_notify(client, supervisor):
    _, calls, _ = supervisor
    await client.notify("T", "M")
    assert calls[0][1] == "/core/api/services/persistent_notification/create"
    assert calls[0][3] == {"title": "T", "message": "M"}


async def test_set_pairing_mode_keeps_other_options(client, supervisor):
    _, calls, _ = supervisor
    await client.set_pairing_mode(False)
    assert calls[-1] == ("POST", "/addons/self/options", "Bearer tok",
                         {"options": {"dashboard": "d", "pairing_mode": False}})


async def test_dashboard_views(client, supervisor):
    _, calls, _ = supervisor
    assert await client.dashboard_views("trmnl") == ["home", "1"]
    assert ("WS", "lovelace/config", "trmnl", None) in calls


async def test_http_error_raises(client, supervisor):
    _, _, state = supervisor
    state["status"] = 401
    with pytest.raises(HaError):
        await client.set_state("sensor.x", "1", {})


async def test_default_dashboard_sends_no_url_path(client, supervisor):
    _, calls, _ = supervisor
    await client.dashboard_views("lovelace")
    assert ("WS", "lovelace/config", None, None) in calls



async def test_get_state(client, supervisor):
    assert await client.get_state("input_select.trmnl_view") == "energy"
    assert await client.get_state("input_select.missing") is None


async def test_fire_event(client, supervisor):
    _, calls, _ = supervisor
    await client.fire_event("trmnl_tap", {"direction": "next"})
    assert calls[-1] == ("POST", "/core/api/events/trmnl_tap", "Bearer tok", {"direction": "next"})



async def test_listen_yields_event_data(client, supervisor):
    _, calls, state = supervisor
    state["events"] = [{"view": "home"}, {}]
    received = [data async for data in client.listen("trmnl_render")]
    assert received == [{"view": "home"}, {}]
    assert ("WS", "subscribe_events", "trmnl_render", None) in calls
