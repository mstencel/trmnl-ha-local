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
