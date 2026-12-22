"""Paired TRMNL devices, kept in one JSON file under /data."""

import dataclasses
import hmac
import json
import os
import logging
import secrets
import shutil
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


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
    shown: str = ""  # the view it was last sent


class DeviceStore:
    def __init__(self, path: str) -> None:
        self._path = path
        self._devices: dict[str, Device] = {}
        known = {f.name for f in dataclasses.fields(Device)}
        try:
            with open(path, encoding="utf-8") as f:
                records = json.load(f)
            for raw in records:  # fields from another version are ignored
                device = Device(**{k: v for k, v in raw.items() if k in known})
                self._devices[device.mac] = device
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, AttributeError):
            # Don't let a damaged file stop the add-on: keep it aside and start with no devices
            shutil.copyfile(path, path + ".corrupt")
            self._devices = {}
            log.error("%s is damaged; kept it as %s.corrupt and started with no paired devices. "
                      "Turn pairing_mode on to reconnect your device.", path, path)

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
