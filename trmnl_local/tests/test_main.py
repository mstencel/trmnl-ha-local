import asyncio

from app.cache import ViewCache
from app.config import Settings
from app.ha import HaError
from app.main import refresh_views
from app.renderer import Renderer


class FakeHa:
    def __init__(self, results):
        self.results = list(results)

    async def dashboard_views(self, dashboard):
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


async def test_refresh_views_follows_dashboard():
    views = ["home"]
    ha = FakeHa([["home", "energy"], ["energy"]])
    await refresh_views(ha, "d", views)
    assert views == ["home", "energy"]
    await refresh_views(ha, "d", views)
    assert views == ["energy"]


async def test_refresh_views_keeps_list_on_failure():
    views = ["home"]
    await refresh_views(FakeHa([HaError("down")]), "d", views)
    assert views == ["home"]


async def test_run_forever_survives_errors(monkeypatch):
    r = Renderer(Settings(access_token="t", dashboard="d", render_seconds=0), ViewCache())
    rendered = []
    calls = {"n": 0}

    async def before_cycle():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")

    async def render_all(views):
        rendered.append(views)

    monkeypatch.setattr(r, "render_all", render_all)
    task = asyncio.create_task(r.run_forever(lambda: ["home"], before_cycle))
    for _ in range(20):
        await asyncio.sleep(0)
    task.cancel()
    assert calls["n"] >= 2 and rendered


async def test_refresh_views_logs_why(caplog):
    await refresh_views(FakeHa([HaError("lovelace/config failed: config_not_found")]), "d", [])
    assert "config_not_found" in caplog.text


def test_render_list_adds_night_view_once():
    from app.main import render_list
    assert render_list(["home", "energy"], "night") == ["home", "energy", "night"]
    assert render_list(["home", "night"], "night") == ["home", "night"]
    assert render_list(["home"], "") == ["home"]



async def test_repost_entities_uses_saved_report_and_real_last_seen(tmp_path):
    from app.main import repost_entities
    from app.store import DeviceStore

    class Recorder:
        def __init__(self):
            self.states = {}

        async def set_state(self, entity_id, state, attributes):
            self.states[entity_id] = state

    store = DeviceStore(str(tmp_path / "d.json"))
    d = store.pair("AA:BB")
    d.headers = {"Percent-Charged": "64"}
    d.last_request = 1_800_000_000.0
    store.save(d)
    store.pair("CC:DD")                      # never checked in: nothing to re-send
    ha = Recorder()
    await repost_entities(store, ha)
    p = f"trmnl_{d.friendly_id.lower()}"
    assert ha.states[f"sensor.{p}_battery"] == "64"
    assert ha.states[f"sensor.{p}_last_seen"].startswith("2027-01-15T08:00:00")
    assert len(ha.states) == 2


async def test_run_forever_skips_renders_while_paused(monkeypatch):
    r = Renderer(Settings(access_token="t", dashboard="d", render_seconds=0), ViewCache())
    cycles, rendered = [], []

    async def before_cycle():
        cycles.append(1)

    async def render_all(views):
        rendered.append(views)

    monkeypatch.setattr(r, "render_all", render_all)
    task = asyncio.create_task(r.run_forever(lambda: ["home"], before_cycle, lambda: True))
    for _ in range(20):
        await asyncio.sleep(0)
    task.cancel()
    assert cycles and rendered == []      # views and sensors still refreshed, no screenshots


# --- forced renders ------------------------------------------------------------------------


async def test_render_event_for_one_view():
    from app.main import handle_render_event
    rendered = []

    async def render_view(view):
        rendered.append(view)
    await handle_render_event({"view": "energy"}, ["home", "energy"], render_view)
    assert rendered == ["energy"]


async def test_render_event_without_view_renders_all():
    from app.main import handle_render_event
    rendered = []

    async def render_view(view):
        rendered.append(view)
    await handle_render_event({}, ["home", "energy"], render_view)
    assert rendered == ["home", "energy"]


async def test_render_event_for_unknown_view_renders_nothing(caplog):
    from app.main import handle_render_event
    rendered = []

    async def render_view(view):
        rendered.append(view)
    await handle_render_event({"view": "nope"}, ["home"], render_view)
    assert rendered == [] and "nope" in caplog.text


async def test_listener_reconnects_after_errors():
    from app.main import listen_for_renders
    seen = []

    class FlakyHa:
        def __init__(self):
            self.connects = 0

        async def listen(self, event_type):
            self.connects += 1
            if self.connects == 1:
                raise ConnectionError("HA restarting")
            yield {"view": "home"}

    async def on_event(data):
        seen.append(data)
    ha = FlakyHa()
    task = asyncio.create_task(listen_for_renders(ha, on_event, retry_seconds=0))
    for _ in range(50):
        await asyncio.sleep(0)
    task.cancel()
    assert seen and seen[0] == {"view": "home"} and ha.connects >= 2



async def test_repost_warns_once_while_ha_is_down(tmp_path, caplog):
    from app.main import EntityReposter
    from app.store import DeviceStore

    class DownHa:
        async def set_state(self, *args):
            raise ConnectionError("down")

    store = DeviceStore(str(tmp_path / "d.json"))
    d = store.pair("AA:BB")
    d.headers, d.last_request = {"RSSI": "-60"}, 1.0
    store.save(d)
    reposter = EntityReposter(store, DownHa())
    await reposter.run()
    await reposter.run()
    assert caplog.text.count("Could not re-send") == 1
