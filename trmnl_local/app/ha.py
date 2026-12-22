"""Talks to Home Assistant and the Supervisor with the add-on's Supervisor token."""

import aiohttp


DEFAULT_DASHBOARD = "lovelace"


class HaError(Exception):
    pass


class HaClient:
    def __init__(self, session: aiohttp.ClientSession, token: str,
                 base: str = "http://supervisor") -> None:
        self._session = session
        self._token = token
        self._base = base
        self._headers = {"Authorization": f"Bearer {token}"}

    async def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        async with self._session.request(method, self._base + path, json=body,
                                         headers=self._headers) as resp:
            if resp.status >= 300:
                raise HaError(f"{method} {path} -> HTTP {resp.status}")
            if resp.content_type == "application/json":
                return await resp.json()
            return {}

    async def set_state(self, entity_id: str, state: str, attributes: dict) -> None:
        await self._request("POST", f"/core/api/states/{entity_id}",
                            {"state": state, "attributes": attributes})

    async def get_state(self, entity_id: str) -> str | None:
        """The entity's state, or None if HA doesn't know the entity."""
        async with self._session.get(f"{self._base}/core/api/states/{entity_id}",
                                     headers=self._headers) as resp:
            if resp.status == 404:
                return None
            if resp.status >= 300:
                raise HaError(f"GET /core/api/states/{entity_id} -> HTTP {resp.status}")
            return (await resp.json()).get("state")

    async def fire_event(self, event_type: str, data: dict) -> None:
        await self._request("POST", f"/core/api/events/{event_type}", data)

    async def notify(self, title: str, message: str) -> None:
        await self._request("POST", "/core/api/services/persistent_notification/create",
                            {"title": title, "message": message})

    async def set_pairing_mode(self, on: bool) -> None:
        info = await self._request("GET", "/addons/self/info")
        options = dict(info["data"]["options"])
        options["pairing_mode"] = on
        await self._request("POST", "/addons/self/options", {"options": options})

    async def _ws_auth(self, ws) -> None:
        if (await ws.receive_json()).get("type") != "auth_required":
            raise HaError("unexpected websocket greeting")
        await ws.send_json({"type": "auth", "access_token": self._token})
        if (await ws.receive_json()).get("type") != "auth_ok":
            raise HaError("websocket auth failed")

    async def listen(self, event_type: str):
        """Yields the data of each event_type event until the connection ends."""
        async with self._session.ws_connect(self._base.replace("http", "ws", 1) + "/core/websocket",
                                            heartbeat=30) as ws:
            await self._ws_auth(ws)
            await ws.send_json({"id": 1, "type": "subscribe_events", "event_type": event_type})
            if not (await ws.receive_json()).get("success"):
                raise HaError(f"subscribing to {event_type} failed")
            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    break
                data = msg.json()
                if data.get("type") == "event":
                    yield data["event"].get("data") or {}

    async def dashboard_views(self, dashboard: str) -> list[str]:
        url = self._base.replace("http", "ws", 1) + "/core/websocket"
        async with self._session.ws_connect(url) as ws:
            await self._ws_auth(ws)
            request = {"id": 1, "type": "lovelace/config"}
            if dashboard != DEFAULT_DASHBOARD:  # HA keeps the default dashboard under no url_path
                request["url_path"] = dashboard
            await ws.send_json(request)
            msg = await ws.receive_json()
            if not msg.get("success"):
                error = msg.get("error") or {}
                raise HaError(f"lovelace/config failed: {error.get('code')} ({error.get('message')})")
        views = msg["result"].get("views", [])
        return [v.get("path") or str(i) for i, v in enumerate(views)]
