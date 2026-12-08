"""Read LibreHardwareMonitor data and match it to the device inventory."""

import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


LIMITS = {"CPU": 2, "GPU": 4, "SSD": 8, "Network": 2}
NAMES = {"CPU": "Processor", "GPU": "Graphics Card", "SSD": "SSD", "Network": "Network Adapter"}
PREFIXES = {
    "CPU": {"amdcpu", "intelcpu", "genericcpu", "armcpu", "cpu"},
    "GPU": {"gpu", "gpu-amd", "gpu-intel", "gpu-nvidia"},
    "SSD": {"nvme", "ssd", "hdd", "storage", "ata", "scsi", "usb"},
    "Network": {"nic", "network"},
}
ID_PATTERN = re.compile(r"/[a-zA-Z0-9%_./:-]+")
NUMBER = r"-?[0-9]+(?:[.,][0-9]+)?(?:[eE][+-]?[0-9]+)?"
VIRTUAL_NET = re.compile(
    r"virtual|virtuel|vethernet|vswitch|loopback|filter|scheduler|wfp|vpn|tunnel|"
    r"debugger|débogueur|wan miniport|bluetooth|wireguard|tap-windows|"
    r"wi-fi direct|local area connection\*|réseau local\*",
    re.IGNORECASE,
)


class OHMError(Exception):
    """Error that can be shown in the user interface."""


@dataclass(frozen=True)
class Sensor:
    identifier: str
    name: str
    type: str
    field: str
    raw: str | float | int | None
    display: str

    @property
    def numeric(self):
        if isinstance(self.raw, (int, float)):
            return self.raw
        match = re.match(NUMBER, str(self.raw).strip())
        return float(match[0].replace(",", ".")) if match else None


@dataclass(frozen=True)
class Device:
    identifier: str
    kind: str
    name: str
    sensors: tuple[Sensor, ...]

    @property
    def auto_candidate(self):
        if self.kind == "Network":
            return not VIRTUAL_NET.search(self.name)
        if self.kind == "SSD":
            if self.identifier.startswith(("/nvme/", "/ssd/")):
                return True
            return bool(re.search(r"ssd|solid.state|nvme|970 evo|980 pro|990 pro",
                                  self.name, re.IGNORECASE))
        return True


@dataclass(frozen=True)
class Slot:
    kind: str
    number: int
    hint: str = ""


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def endpoint(port):
    text = str(port).strip()
    if not text.isascii() or not text.isdecimal() or len(text) > 5 or not 1 <= int(text) <= 65535:
        raise OHMError("Enter a port between 1 and 65535.")
    return f"http://127.0.0.1:{int(text)}/data.json"


def get_devices(port):
    url = endpoint(port)
    opener = build_opener(ProxyHandler({}), LocalOnly())
    try:
        with opener.open(url, timeout=5) as response:
            data = response.read(8 * 1024 * 1024 + 1)
    except (OSError, URLError) as exc:
        raise OHMError(
            f"Could not read {url}. Check that the LibreHardwareMonitor web server "
            "is running and that the port is correct."
        ) from exc
    if len(data) > 8 * 1024 * 1024:
        raise OHMError("The LibreHardwareMonitor response exceeds 8 MB.")
    try:
        tree = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise OHMError("The response is not valid LibreHardwareMonitor JSON.") from exc
    try:
        return parse_devices(tree)
    except RecursionError as exc:
        raise OHMError("The LibreHardwareMonitor JSON tree is nested too deeply.") from exc


def children(node):
    items = node.get("Children", [])
    return [child for child in items if isinstance(child, dict)] if isinstance(items, list) else []


def read_sensor(node):
    identifier = node.get("SensorId")
    if not isinstance(identifier, str) or not ID_PATTERN.fullmatch(identifier):
        return None
    field = "RawValue" if "RawValue" in node else "Value"
    return Sensor(identifier, str(node.get("Text") or identifier), str(node.get("Type") or ""),
                  field, node.get(field), str(node.get("Value") or "—"))


def classify(identifier):
    prefix = identifier.split("/")[1].lower()
    return next((kind for kind, choices in PREFIXES.items() if prefix in choices), None)


def parse_devices(tree):
    if not isinstance(tree, dict) or not isinstance(tree.get("Children"), list):
        raise OHMError("The JSON is missing the LibreHardwareMonitor sensor tree.")
    grouped = {}
    labels = {}

    def visit(node, hardware=None, legacy_name=""):
        hardware_id = node.get("HardwareId")
        if isinstance(hardware_id, str) and ID_PATTERN.fullmatch(hardware_id):
            hardware = hardware_id
            labels[hardware] = str(node.get("Text") or hardware)
        # Older feeds provide sensor IDs and the hardware title, but no HardwareId.
        image = str(node.get("ImageURL", ""))
        if image.endswith(("/cpu.png", "/gpu.png", "/hdd.png", "/ssd.png", "/nic.png")):
            legacy_name = str(node.get("Text") or legacy_name)
        item = read_sensor(node)
        if item:
            inferred = item.identifier.rsplit("/", 2)[0]
            owner = hardware if hardware and classify(hardware) and item.identifier.startswith(hardware + "/") else inferred
            if classify(owner):
                labels.setdefault(owner, legacy_name or owner)
                grouped.setdefault(owner, {})[item.identifier] = item
        for child in children(node):
            visit(child, hardware, legacy_name)

    visit(tree)
    if not grouped:
        raise OHMError(
            "No supported devices were found in the JSON. Check that LibreHardwareMonitor "
            "shows sensor readings and that its version provides sensor IDs."
        )
    return tuple(
        Device(identifier, classify(identifier), labels[identifier], tuple(found.values()))
        for identifier, found in grouped.items()
    )


def key(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def suggested_matches(slots, devices):
    result = {}
    used = set()
    for slot in slots:
        hint = key(slot.hint)
        tokens = set(hint.split())
        if not tokens:
            continue
        candidates = [
            item for item in devices
            if item.kind == slot.kind and tokens <= set(key(item.name).split())
        ]
        exact = [item for item in candidates if key(item.name) == hint]
        physical = [item for item in candidates if item.auto_candidate]
        candidates = exact or physical or candidates
        if len(candidates) == 1 and candidates[0].identifier not in used:
            result[slot] = candidates[0]
            used.add(candidates[0].identifier)
    for kind in LIMITS:
        remaining = [slot for slot in slots if slot.kind == kind and slot not in result]
        if not remaining or any(slot.hint.strip() for slot in remaining):
            continue
        available = [
            item for item in devices
            if item.kind == kind and item.auto_candidate and item.identifier not in used
        ]
        if len(remaining) == len(available):
            result.update(zip(remaining, available))
    return result


def choices(devices, kind):
    candidates = sorted((item for item in devices if item.kind == kind),
                        key=lambda item: (not item.auto_candidate, item.name.casefold(), item.identifier))
    counts = Counter(item.name.casefold() for item in candidates)
    result = {}
    for device in candidates:
        name = " ".join(device.name.split())
        if counts[device.name.casefold()] > 1:
            name = f"{name}  ({device.identifier})"
        result[name] = device
    return result
