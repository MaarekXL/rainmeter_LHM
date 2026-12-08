"""Map OHM metrics to each device's available sensors."""

import re

from .sensors import key


def pick(device, sensor_type, *names, paths=()):
    candidates = [
        sensor for sensor in device.sensors
        if sensor.type.casefold() == sensor_type.casefold()
        or (not sensor.type and f"/{sensor_type.lower()}/" in sensor.identifier.lower())
    ]
    for name in names:
        found = [sensor for sensor in candidates if key(sensor.name) == key(name)]
        if len(found) == 1:
            return found[0]
    for path in paths:
        found = [sensor for sensor in candidates if sensor.identifier == device.identifier + path]
        if len(found) == 1:
            return found[0]
    return None


def resolve(device):
    p = lambda *args, **kwargs: pick(device, *args, **kwargs)
    if device.kind == "CPU":
        return {
            "usage": p("Load", "CPU Total", "CPU Usage", paths=("/load/0",)),
            "temperature": p("Temperature", "CPU Package", "Core (Tctl/Tdie)", "CPU (Tctl/Tdie)",
                             "CPU (Tdie)", "Core (Tdie)", "CPU Package (TSI)", "Core Max"),
            "ccd": p("Temperature", "CCD1 (Tdie)", "CPU CCD1 (Tdie)"),
            "power": p("Power", "CPU Package", "Package", "Package Power"),
            "voltage": p("Voltage", "Core (SVI3 TFN)", "Core (SVI2 TFN)", "CPU Core Voltage", "Vcore"),
            "clock": p("Clock", "Cores (Average)", "Core Average", "CPU Core #1", "Core #1", "CPU Core"),
        }
    if device.kind == "GPU":
        return {
            "usage": p("Load", "GPU Core", "GPU", paths=("/load/0",)),
            "temperature": p("Temperature", "GPU Core", "GPU", paths=("/temperature/0",)),
            "hotspot": p("Temperature", "GPU Hot Spot", "Hot Spot", "GPU Hotspot"),
            "memory_temperature": p("Temperature", "GPU Memory Junction", "GPU Memory", "Memory Junction"),
            "power": p("Power", "GPU Package", "GPU Power", "GPU Total Board", "GPU Board Power", "GPU Total"),
            "voltage": p("Voltage", "GPU Core", "GPU Voltage", paths=("/voltage/0",)),
            "clock": p("Clock", "GPU Core", "GPU", paths=("/clock/0",)),
            "memory_clock": p("Clock", "GPU Memory"),
            "vram_used": p("SmallData", "GPU Memory Used", "D3D Dedicated Memory Used"),
            "vram_total": p("SmallData", "GPU Memory Total", "D3D Dedicated Memory Total"),
            "memory_load": p("Load", "GPU Memory", "GPU Memory Controller"),
            "render": p("Load", "GPU Render/Compute", "D3D 3D"),
            "media": p("Load", "GPU Media", "D3D Video Codec Engine", "GPU Video Engine"),
            "fan": p("Fan", "GPU Fan", "GPU Fan 1", "GPU Fan #1", paths=("/fan/0", "/fan/1")),
        }
    if device.kind == "SSD":
        return {
            "usage": p("Load", "Used Space", paths=("/load/30",)),
            "free": p("Data", "Free Space", paths=("/data/31",)),
            "total": p("Data", "Total Space", paths=("/data/32",)),
        }
    return {
        "download": p("Throughput", "Download Speed", "Receive Speed", paths=("/throughput/8",)),
        "upload": p("Throughput", "Upload Speed", "Transmit Speed", paths=("/throughput/7",)),
        "usage": p("Load", "Network Utilization", paths=("/load/1",)),
    }


def preview(device):
    sensors = resolve(device)
    names = {
        "CPU": (("usage", "Load"), ("temperature", "Temp."), ("power", "Power")),
        "GPU": (("usage", "Load"), ("temperature", "Temp."), ("vram_used", "VRAM")),
        "SSD": (("usage", "Usage"), ("total", "Capacity")),
        "Network": (("download", "Download"), ("upload", "Upload")),
    }
    values = []
    for name, label in names[device.kind]:
        if sensor := sensors[name]:
            reading = re.sub(r"(?<=\d),(?=\d)", ".", sensor.display)
            values.append(f"{label} {reading}")
    return "  ·  ".join(values) if values else "No supported sensor readings for this device."
