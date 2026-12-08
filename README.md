# OHM Skin Generator for Rainmeter

OHM reads your local LibreHardwareMonitor feed and generates a Rainmeter skin for the devices you select. Each device type has its own panel. The number in each filename is the number of devices that panel displays.

## Get started

1. Download the [Windows x64 generator](https://github.com/MaarekXL/rainmeter_LHM/releases/latest) and open `OHM-Generator.exe`.
2. Start [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) and enable its web server under **Options → Remote Web Server → Run**. The default port is `8085`.
3. In **Inventory**, choose how many devices to monitor. Add an optional name or model to help match each device.
4. Click **Detect Hardware** and review the proposed matches and sensor readings. If a match needs your input, select the device in **Device Matching**.
5. Click **Review Export**, then **Export OHM Folder**. Choose a destination. If it already contains an `OHM` folder, the generator creates a numbered subfolder for the new export.
6. Copy the exported `OHM` folder to `Documents\Rainmeter\Skins`. Back up your existing OHM folder first if you have one. Refresh [Rainmeter](https://www.rainmeter.net/) and load the panels you want to display.

Keep LibreHardwareMonitor and its web server running to display live readings. Each exported `.ini` reads the local feed directly and runs without a Rainmeter plug-in.

| Inventory | Example export | Maximum |
|---|---|---:|
| 2 processors | `OHM\CPU\CPU2.ini` | 2 physical CPUs |
| 4 graphics cards | `OHM\GPU\GPU4.ini` | 4 GPUs |
| 4 SSDs | `OHM\DISK\SSD4.ini` | 8 SSDs |
| 2 network adapters | `OHM\NETWORK\Network2.ini` | 2 network adapters |

Set a device count to zero to leave that panel out of the export. Detection and available readings depend on the devices and sensors LibreHardwareMonitor exposes in `data.json`. Check the reading in LibreHardwareMonitor first if a device or metric is missing. Virtual network adapters are excluded from automatic selection.

## Build on Windows

The source is in `ohm_generator.py` and the `ohm` package. Use a Python installation with Tkinter to run `python ohm_generator.py`. The standalone build is tested with Python 3.14.

Run `.\build.ps1` from PowerShell to build a standalone executable. The script compiles in a local temporary folder and puts `OHM-Generator.exe` next to the source files.

## Original skin

[`OHM_1.rmskin`](OHM_1.rmskin) and its [screenshot](Screenshot.png) are available for the original fixed-hardware Rainmeter skin, which uses the LibreMeter plug-in.
