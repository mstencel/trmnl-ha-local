"""Paired TRMNL devices, kept in one JSON file under /data."""

import dataclasses
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field


@dataclass
class Device:
    mac: str
    api_key: str
    friendly_id: str  # 6 uppercase hex chars
    view_index: int = 0
    view_since: float = 0.0  # epoch s the current view was first shown
    last_request: float = 0.0  # epoch s of the last /api/display
    headers: dict[str, str] = field(default_factory=dict)  # its last report (battery, Wi-Fi, ...)
    refresh_seconds: int = 0  # the daytime refresh it was last given; 0 = not known yet


class DeviceStore:
    def __init__(self, path: str) -> None:
        self._path = path
        self._devices: dict[str, Device] = {}
        try:
            with open(path, encoding="utf-8") as f:
                for raw in json.load(f):
                    device = Device(**raw)
                    self._devices[device.mac] = device
        except FileNotFoundError:
            pass

    def devices(self) -> list[Device]:
        return list(self._devices.values())

    def get(self, mac: str) -> Device | None:
        return self._devices.get(mac.upper())

    def pair(self, mac: str) -> Device:
        # A re-paired device keeps its friendly id, so its HA entity ids stay the same
        known = self.get(mac)
        device = Device(
            mac=mac.upper(),
            api_key=secrets.token_urlsafe(32),
            friendly_id=known.friendly_id if known else secrets.token_hex(3).upper(),
        )
        self._devices[device.mac] = device
        self._write()
        return device

    def adopt(self, mac: str, api_key: str) -> Device:
        """Registers a device under the key it already has (e.g. after the add-on was reinstalled)."""
        known = self.get(mac)
        device = Device(
            mac=mac.upper(),
            api_key=api_key,
            friendly_id=known.friendly_id if known else secrets.token_hex(3).upper(),
        )
        self._devices[device.mac] = device
        self._write()
        return device

    def authenticate(self, mac: str | None, token: str | None) -> Device | None:
        if not mac or not token:
            return None
        device = self.get(mac)
        if device is None or not hmac.compare_digest(device.api_key.encode(), token.encode()):
            return None
        return device

    def save(self, device: Device) -> None:
        self._devices[device.mac] = device
        self._write()

    def _write(self) -> None:
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump([dataclasses.asdict(d) for d in self._devices.values()], f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._path)
