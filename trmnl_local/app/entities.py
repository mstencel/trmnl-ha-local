"""Device request headers -> Home Assistant entity states."""

from collections.abc import Mapping


# The report headers the entities are built from; the only ones stored with a device
REPORT_HEADERS = ("Percent-Charged", "Battery-Voltage", "Battery-Charging", "USB-Connected",
                  "RSSI", "FW-Version", "Model", "Width", "Height")


def report(headers: Mapping[str, str]) -> dict[str, str]:
    return {k: headers[k] for k in REPORT_HEADERS if k in headers}


def is_charging(headers: Mapping[str, str]) -> bool:
    return headers.get("Battery-Charging") == "1" or headers.get("USB-Connected") == "true"


def build_entities(friendly_id: str, headers: Mapping[str, str], now_iso: str
                   ) -> list[tuple[str, str, dict]]:
    p = f"trmnl_{friendly_id.lower()}"
    name = f"TRMNL {friendly_id}"
    out: list[tuple[str, str, dict]] = []

    if "Percent-Charged" in headers:
        out.append((f"sensor.{p}_battery", headers["Percent-Charged"], {
            "unit_of_measurement": "%", "device_class": "battery", "state_class": "measurement",
            "friendly_name": f"{name} battery"}))
    if "Battery-Voltage" in headers:
        out.append((f"sensor.{p}_battery_voltage", headers["Battery-Voltage"], {
            "unit_of_measurement": "V", "device_class": "voltage", "state_class": "measurement",
            "friendly_name": f"{name} battery voltage"}))
    if "Battery-Charging" in headers or "USB-Connected" in headers:
        out.append((f"binary_sensor.{p}_charging", "on" if is_charging(headers) else "off", {
            "device_class": "battery_charging", "friendly_name": f"{name} charging"}))
    if "RSSI" in headers:
        out.append((f"sensor.{p}_wifi_signal", headers["RSSI"], {
            "unit_of_measurement": "dBm", "device_class": "signal_strength",
            "state_class": "measurement", "friendly_name": f"{name} Wi-Fi signal"}))
    out.append((f"sensor.{p}_last_seen", now_iso, {
        "device_class": "timestamp", "friendly_name": f"{name} last seen"}))
    if "FW-Version" in headers:
        out.append((f"sensor.{p}_firmware", headers["FW-Version"], {
            "friendly_name": f"{name} firmware"}))
    return out
