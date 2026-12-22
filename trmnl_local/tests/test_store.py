import json
import os
import re

import pytest

from app.store import DeviceStore


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "devices.json")


def test_pair_creates_device_with_random_key(path):
    store = DeviceStore(path)
    a = store.pair("AA:BB")
    b = store.pair("CC:DD")
    assert len(a.api_key) >= 32
    assert re.fullmatch(r"[0-9A-F]{6}", a.friendly_id)
    assert a.api_key != b.api_key


def test_pair_again_replaces_key(path):
    store = DeviceStore(path)
    old = store.pair("AA:BB").api_key
    new = store.pair("AA:BB").api_key
    assert new != old
    assert store.authenticate("AA:BB", old) is None
    assert store.authenticate("AA:BB", new) is not None


def test_authenticate(path):
    store = DeviceStore(path)
    d = store.pair("AA:BB")
    assert store.authenticate("AA:BB", d.api_key) is d
    assert store.authenticate("aa:bb", d.api_key) is d
    assert store.authenticate("AA:BB", "wrong") is None
    assert store.authenticate("EE:FF", d.api_key) is None
    assert store.authenticate("AA:BB", None) is None
    assert store.authenticate(None, d.api_key) is None


def test_persists_across_instances(path):
    store = DeviceStore(path)
    d = store.pair("AA:BB")
    d.view_index = 2
    store.save(d)
    again = DeviceStore(path).get("AA:BB")
    assert again.view_index == 2 and again.api_key == d.api_key


def test_missing_file_is_empty_store(tmp_path):
    assert DeviceStore(str(tmp_path / "none.json")).get("AA:BB") is None


def test_save_is_atomic(path, monkeypatch):
    store = DeviceStore(path)
    d = store.pair("AA:BB")
    before = open(path).read()

    def boom(src, dst):
        raise OSError("power lost")

    monkeypatch.setattr(os, "replace", boom)
    d.view_index = 5
    with pytest.raises(OSError):
        store.save(d)
    assert open(path).read() == before
    json.loads(before)


def test_repair_keeps_friendly_id(path):
    store = DeviceStore(path)
    first = store.pair("AA:BB")
    again = store.pair("AA:BB")
    assert again.friendly_id == first.friendly_id
    assert again.api_key != first.api_key


def test_adopt_keeps_presented_key(path):
    store = DeviceStore(path)
    d = store.adopt("aa:bb", "key-from-the-device")
    assert d.mac == "AA:BB" and d.api_key == "key-from-the-device"
    assert DeviceStore(path).authenticate("AA:BB", "key-from-the-device") is not None


def test_adopt_keeps_friendly_id_of_known_device(path):
    store = DeviceStore(path)
    first = store.pair("AA:BB")
    assert store.adopt("AA:BB", "other-key-123").friendly_id == first.friendly_id



def test_headers_persist(path):
    store = DeviceStore(path)
    d = store.pair("AA:BB")
    d.headers = {"Percent-Charged": "80"}
    store.save(d)
    assert DeviceStore(path).get("AA:BB").headers == {"Percent-Charged": "80"}


def test_loads_store_written_before_headers_existed(path):
    with open(path, "w") as f:
        json.dump([{"mac": "AA:BB", "api_key": "k", "friendly_id": "ABCDEF",
                    "view_index": 0, "view_since": 0.0, "last_request": 0.0}], f)
    assert DeviceStore(path).get("AA:BB").headers == {}



def test_unknown_fields_from_a_newer_version_are_ignored(path):
    with open(path, "w") as f:
        json.dump([{"mac": "AA:BB", "api_key": "k", "friendly_id": "ABCDEF", "from_the_future": 1}], f)
    assert DeviceStore(path).get("AA:BB").api_key == "k"


def test_corrupt_file_starts_empty_and_is_kept_aside(path):
    with open(path, "w") as f:
        f.write("{ not json")
    store = DeviceStore(path)
    assert store.devices() == []
    assert open(path + ".corrupt").read() == "{ not json"
