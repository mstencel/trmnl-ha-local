from app.entities import build_entities

X_HEADERS = {"Percent-Charged": "87", "Battery-Voltage": "4.01", "Battery-Charging": "0",
             "USB-Connected": "true", "RSSI": "-61", "FW-Version": "1.7.4"}


def by_id(entities):
    return {e[0]: (e[1], e[2]) for e in entities}


def test_entities_from_x_headers():
    e = by_id(build_entities("A1B2C3", X_HEADERS, "2026-12-22T10:00:00+00:00"))
    assert len(e) == 6
    state, attrs = e["sensor.trmnl_a1b2c3_battery"]
    assert state == "87" and attrs["unit_of_measurement"] == "%" and attrs["device_class"] == "battery"
    assert e["sensor.trmnl_a1b2c3_battery_voltage"][0] == "4.01"
    assert e["binary_sensor.trmnl_a1b2c3_charging"][0] == "on"
    assert e["sensor.trmnl_a1b2c3_wifi_signal"][1]["unit_of_measurement"] == "dBm"
    assert e["sensor.trmnl_a1b2c3_last_seen"][0] == "2026-12-22T10:00:00+00:00"
    assert e["sensor.trmnl_a1b2c3_firmware"][0] == "1.7.4"


def test_charging_off_on_battery():
    e = by_id(build_entities("A1", {"Battery-Charging": "0", "USB-Connected": "false"}, "t"))
    assert e["binary_sensor.trmnl_a1_charging"][0] == "off"


def test_charging_from_charging_flag():
    e = by_id(build_entities("A1", {"Battery-Charging": "1"}, "t"))
    assert e["binary_sensor.trmnl_a1_charging"][0] == "on"


def test_entities_skip_missing_headers():
    e = by_id(build_entities("A1", {"RSSI": "-70"}, "t"))
    assert set(e) == {"sensor.trmnl_a1_wifi_signal", "sensor.trmnl_a1_last_seen"}


def test_is_charging():
    from app.entities import is_charging
    assert is_charging({"USB-Connected": "true"}) and is_charging({"Battery-Charging": "1"})
    assert not is_charging({"USB-Connected": "false", "Battery-Charging": "0"})
    assert not is_charging({})
