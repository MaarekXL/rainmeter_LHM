"""Render self-contained panels for Rainmeter 4.5 and later."""

import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from .metrics import resolve
from .sensors import LIMITS, NUMBER, OHMError, endpoint


FOLDERS = {"CPU": "CPU", "GPU": "GPU", "SSD": "DISK", "Network": "NETWORK"}
PANEL_TITLES = {"CPU": "Processor", "GPU": "Graphics Card", "SSD": "SSD", "Network": "Network"}
FIELDS = {
    "CPU": (
        ("usage", "CPU Load", "%", 100, 0),
        ("temperature", "CPU Temp.", " °C", 100, 0),
        ("ccd", "CCD Temp.", " °C", 100, 0),
        ("power", "Power", " W", 200, 1),
        ("voltage", "Voltage", " V", 1.5, 2),
        ("clock", "CPU Clock", " MHz", 6000, 0),
    ),
    "GPU": (
        ("usage", "GPU Load", "%", 100, 0),
        ("temperature", "GPU Temp.", " °C", 100, 0),
        ("hotspot", "Hot Spot", " °C", 110, 0),
        ("memory_temperature", "Memory Temp.", " °C", 110, 0),
        ("power", "Power", " W", 350, 1),
        ("voltage", "Voltage", " V", 1.5, 3),
        ("clock", "GPU Clock", " MHz", 3500, 0),
        ("memory_clock", "Memory Clock", " MHz", 3500, 0),
        ("memory_load", "Memory Load", "%", 100, 0),
        ("render", "3D Rendering", "%", 100, 0),
        ("media", "Video Engine", "%", 100, 0),
        ("fan", "Fan", " RPM", 4000, 0),
    ),
}


def block(name, **options):
    return "\n".join([f"[{name}]", *(f"{key}={value}" for key, value in options.items())])


def safe_text(text):
    return " ".join(re.sub(r'[#%\[\]";]', " ", text).split())[:100]


def pixel(value):
    return f"(Round({value}*#skinScale#))"


class Panel:
    def __init__(self):
        self.measures = []
        self.meters = []
        self.raw = {}

    def calc(self, formula, maximum=100):
        name = f"measure{len(self.measures) + 1}"
        self.measures.append(block(
            name, Measure="Calc", Formula=formula, MaxValue=maximum, MinValue=0,
            DynamicVariables=1, RegExpSubstitute=1,
            Substitute=r'"^\s*-1(?:[.,]0+)?\s*$":"—"',
        ))
        return name

    def capture(self, sensor, prefix, pattern, substitute, regular=False):
        name = f"raw{len(self.measures) + 1}"
        identifier = re.escape(sensor.identifier)
        node = rf'\{{(?=[^{{}}]*"SensorId"\s*:\s*"{identifier}")'
        self.measures.append(block(
            name, Measure="WebParser", URL="[measureOHM]", StringIndex=1, StringIndex2=1,
            RegExp=rf'(?:{node}[^{{}}]*?"{sensor.field}"\s*:\s*{prefix}|\z)({pattern}|(?=\z))',
            LogSubstringErrors=0, RegExpSubstitute=int(regular), Substitute=substitute,
        ))
        return name

    def measure(self, sensor, maximum=100, rate=False):
        if sensor is None:
            return self.calc("-1", maximum)
        if sensor.identifier not in self.raw:
            # The first branch captures a valid number. The second keeps the same
            # child alive when a device is absent or reports an unavailable value.
            raw = self.capture(sensor, r'"?\s*', NUMBER, '",":".","":"-1"')
            self.raw[sensor.identifier] = raw
        raw = self.raw[sensor.identifier]
        if not rate or isinstance(sensor.raw, (int, float)):
            return self.calc(f"([&{raw}])", maximum)
        default = 1 if sensor.field == "RawValue" else 0
        unit = self.capture(
            sensor, rf'"\s*{NUMBER}\s*', r"(?:[kKMGT]i?)?B/s",
            r'"(?i)^B/s$":"1","(?i)^ki?B/s$":"1024","(?i)^Mi?B/s$":"1048576",'
            rf'"(?i)^Gi?B/s$":"1073741824","(?i)^Ti?B/s$":"1099511627776","^$":"{default}"',
            regular=True,
        )
        return self.calc(f"([&{unit}] > 0 ? [&{raw}]*[&{unit}] : -1)", maximum)

    def label(self, style, text, x, y, width, height, **options):
        name = f"meter{len(self.meters) + 1}"
        self.meters.append(block(
            name, Meter="String", MeterStyle=style, X=pixel(x), Y=pixel(y),
            W=pixel(width), H=pixel(height), Text=text, **options,
        ))

    def line(self, x, y, width=220):
        self.meters.append(block(
            f"meter{len(self.meters) + 1}", Meter="Shape", X=pixel(x), Y=pixel(y),
            Shape=f"Line 0,0,{pixel(width)},0 | StrokeWidth (#skinScale#) | Stroke Color #colorSeparator#",
        ))

    def row(self, x, y, name, measures, text, decimals=0, bar=None, autoscale=0):
        self.label("styleLabel", name, x + 10, y, 117, 14)
        options = {
            "MeasureName" + (str(i) if i > 1 else ""): measure
            for i, measure in enumerate(measures, 1)
        }
        self.label("styleValue", text, x + 230, y, 103, 14,
                   NumOfDecimals=decimals, AutoScale=autoscale, Group="Source", Hidden=1, **options)
        if bar:
            self.meters.append(block(
                f"meter{len(self.meters) + 1}", Meter="Bar", BarOrientation="Horizontal",
                BarColor="#colorBar#", SolidColor="#colorBarBackground#", X=pixel(x+10),
                Y=pixel(y+14), W=pixel(220), H=pixel(2), MeasureName=bar, Group="Source", Hidden=1,
            ))
        return y + (22 if bar else 18)

    def device(self, device, label, x, y):
        name = safe_text(label or device.name) or PANEL_TITLES[device.kind]
        self.label("styleTitle", name, x+120, y, 220, 18, ToolTipText=safe_text(device.name))
        y += 24
        self.line(x+10, y)
        y += 7
        values = resolve(device)
        if device.kind == "SSD":
            free = self.measure(values["free"], 100000)
            total = self.measure(values["total"], 100000)
            used = self.calc(f"(Min({total},{free}) < 0 ? -1 : Max(0,{total}-{free}))", 100000)
            usage = (self.measure(values["usage"]) if values["usage"] else
                     self.calc(f"(Min({total}-0.01,{used}) < 0 ? -1 : 100*{used}/Max(0.01,{total}))"))
            y = self.row(x, y, "Used Capacity", [used, total], "%1 / %2 GB", 1)
            return self.row(x, y, "Disk Usage", [usage], "%1%", 1, usage)
        if device.kind == "Network":
            down = self.measure(values["download"], rate=True)
            up = self.measure(values["upload"], rate=True)
            y = self.row(x, y, "Download", [down], "%1B/s", 1, autoscale=2)
            y = self.row(x, y, "Upload", [up], "%1B/s", 1, autoscale=2)
            if values["usage"]:
                usage = self.measure(values["usage"])
                y = self.row(x, y, "Utilization", [usage], "%1%", 1, usage)
            return y
        for field, title, unit, maximum, decimals in FIELDS[device.kind]:
            if values[field] or field in {"usage", "temperature"}:
                reading = self.measure(values[field], maximum)
                y = self.row(x, y, title, [reading], "%1" + unit, decimals, reading)
            if device.kind == "GPU" and field == "memory_clock" and (
                values["vram_used"] or values["vram_total"]
            ):
                used_mb = self.measure(values["vram_used"], 32768)
                total_mb = self.measure(values["vram_total"], 32768)
                used = self.calc(f"({used_mb} < 0 ? -1 : {used_mb}/1024)")
                total = self.calc(f"({total_mb} < 0 ? -1 : {total_mb}/1024)")
                usage = self.calc(
                    f"(Min({used_mb},{total_mb}-1) < 0 ? -1 : 100*{used_mb}/Max(1,{total_mb}))"
                )
                y = self.row(x, y, "VRAM", [used, total], "%1 / %2 GiB", 2, usage)
        return y


def styles():
    common = dict(FontFace="Segoe UI", FontColor="#colorText#", AntiAlias=1, ClipString=1)
    return [
        block("styleTitle", **common, FontSize="(10*#skinScale#)", FontWeight=700, StringAlign="Center"),
        block("styleLabel", **common, FontSize="(8*#skinScale#)", FontWeight=600, StringAlign="Left"),
        block("styleValue", **common, FontSize="(8*#skinScale#)", FontWeight=600, StringAlign="Right"),
        block("styleStatus", **common, FontSize="(8*#skinScale#)", FontWeight=600, StringAlign="Center"),
    ]


def render(kind, entries, port):
    panel = Panel()
    columns = 2 if len(entries) > (4 if kind == "SSD" else 1) else 1
    width = 240 * columns + 8 * (columns - 1)
    bottom = 8
    names = [safe_text(label or device.name) for device, label in entries]
    repetitions = Counter(name.casefold() for name in names)
    entries = [
        (device, f"{name} · {index}" if repetitions[name.casefold()] > 1 else name)
        for index, ((device, _), name) in enumerate(zip(entries, names), 1)
    ]
    for offset in range(0, len(entries), columns):
        row_bottom = max(
            panel.device(device, label, column * 248, bottom)
            for column, (device, label) in enumerate(entries[offset:offset+columns])
        )
        bottom = row_bottom + 8
    height = bottom + 16
    fixed = [
        block("Rainmeter", Update=1000, AccurateText=1, DynamicWindowSize=1,
              BackgroundMode=2, SolidColor="0,0,0,0"),
        block("Metadata", Name=f"OHM · {PANEL_TITLES[kind]} ({len(entries)})",
              Information="Panel generated for LibreHardwareMonitor", Version="1.0"),
        block("Variables", skinScale=0.75, colorText="245,245,245,225",
              colorBar="235,170,0,255", colorBarBackground="255,255,255,18",
              colorSeparator="255,255,255,35"),
        block(
            "measureOHM", Measure="WebParser", URL=endpoint(port), ProxyServer="/none",
            RegExp=r'(?s)\A\s*(\{.*"Children"\s*:\s*\[.*\})\s*\z', UpdateRate=1,
            OnConnectErrorAction="[!HideMeterGroup Source][!ShowMeter meterSourceStatus][!Redraw]",
            OnRegExpErrorAction="[!HideMeterGroup Source][!ShowMeter meterSourceStatus][!Redraw]",
            FinishAction="[!ShowMeterGroup Source][!HideMeter meterSourceStatus][!Redraw]",
        ),
    ]
    background = block(
        "meterBackground", Meter="Shape",
        Shape=f"Rectangle 0,0,{pixel(width)},{pixel(height)},(4*#skinScale#) | Fill Color 0,0,0,165 | StrokeWidth 0",
    )
    status = block(
        "meterSourceStatus", Meter="String", MeterStyle="styleStatus", X=pixel(width//2),
        Y=pixel(bottom), W=pixel(width-20), H=pixel(14), Text="OHM sensors unavailable",
    )
    return "\n\n".join([*fixed, *panel.measures, *styles(), background, *panel.meters, status]) + "\n"


def export_theme(parent, selections, port):
    grouped = {kind: [] for kind in LIMITS}
    seen = set()
    for slot, device in selections:
        if slot.kind != device.kind or device.identifier in seen:
            raise OHMError("Each row must match a different device of the correct type.")
        if not any(resolve(device).values()):
            raise OHMError(f"No supported sensor readings for {device.name}.")
        grouped[slot.kind].append((device, slot.hint.strip()))
        seen.add(device.identifier)
    if not seen or any(len(entries) > LIMITS[kind] for kind, entries in grouped.items()):
        raise OHMError("The inventory is empty or exceeds the supported device counts.")
    content = {
        Path(FOLDERS[kind]) / f"{kind}{len(entries)}.ini": render(kind, entries, port)
        for kind, entries in grouped.items() if entries
    }

    parent = Path(parent)
    destination = parent / "OHM"
    counter = 2
    while destination.exists():
        destination = parent / f"OHM Export {counter}" / "OHM"
        counter += 1
    with TemporaryDirectory(prefix="OHM-export-", dir=parent) as temporary:
        stage = Path(temporary) / "OHM"
        for relative, text in content.items():
            path = stage / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-16", newline="\r\n")
        destination.parent.mkdir(exist_ok=True)
        stage.rename(destination)
    return destination, tuple(content)
