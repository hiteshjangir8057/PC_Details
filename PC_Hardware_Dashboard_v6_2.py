"""
PC Hardware Dashboard (GUI) - v6.2
----------------------------------
- Stylish Tkinter GUI (no CMD window)
- 3D-style animated loading screen with percentage/stages
- Dark/Light theme, search/filter, copy buttons, smooth motion effects
- Shows full hardware dashboard inside the app
- Save TXT / HTML / JSON (Save As) + Save All
- Scan history + compare (old vs current)
- Opens HTML dashboard in browser too

HOW TO RUN:
    python PC_Hardware_Dashboard.py
    (Tip: use pythonw or rename to .pyw to avoid console flash)

HOW TO MAKE EXE (PyInstaller):
    pip install pyinstaller
    pyinstaller --onefile --noconsole --name "PC_Hardware_Dashboard" PC_Hardware_Dashboard.py

    Output EXE will be in: dist/PC_Hardware_Dashboard.exe

NOTE:
- Windows-only tool (uses PowerShell + WMI/CIM).
- Run as Administrator for full hardware details.
"""

import ctypes
import getpass
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime

# ═══════════════════════════════════════════════════════════════
#  APP CONFIG
# ═══════════════════════════════════════════════════════════════
APP_VERSION = "6.2"
APP_NAME = "PC Hardware Dashboard"
CREATE_NO_WINDOW = 0x08000000
GB = 1024 ** 3

# ═══════════════════════════════════════════════════════════════
#  LOOKUP TABLES
# ═══════════════════════════════════════════════════════════════
SMBIOS_MEM_TYPE = {18: "DDR", 19: "DDR2", 20: "DDR2 FB-DIMM", 24: "DDR3",
                   26: "DDR4", 27: "LPDDR", 28: "LPDDR2", 29: "LPDDR3",
                   30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}
WMI_MEM_TYPE = {20: "DDR", 21: "DDR2", 22: "DDR2 FB-DIMM", 24: "DDR3", 26: "DDR4"}
FORM_FACTOR = {8: "DIMM (Desktop)", 12: "SO-DIMM (Laptop)", 13: "SRIMM"}
ARCH = {0: "x86 (32-bit)", 5: "ARM", 9: "x64 (64-bit)", 12: "ARM64"}
PC_TYPE = {0: "Unspecified", 1: "Desktop", 2: "Laptop / Mobile", 3: "Workstation",
           4: "Enterprise Server", 5: "SOHO Server", 6: "Appliance PC",
           7: "Performance Server"}
CHASSIS = {3: "Desktop", 4: "Low Profile Desktop", 5: "Pizza Box", 6: "Mini Tower",
           7: "Tower", 8: "Portable", 9: "Laptop", 10: "Notebook", 11: "Hand Held",
           13: "All in One", 14: "Sub Notebook", 15: "Space-Saving", 17: "Main Server",
           23: "Rack Mount", 24: "Sealed-Case PC", 30: "Tablet", 31: "Convertible",
           32: "Detachable", 35: "Mini PC", 36: "Stick PC"}
DRIVE_KIND = {2: "Removable (USB)", 3: "Local Fixed Disk", 4: "Network Drive", 5: "CD/DVD"}
MEDIA = {"0": "Unspecified", "3": "HDD", "4": "SSD", "5": "SCM"}
BUS = {"0": "Unknown", "1": "SCSI", "2": "ATAPI", "3": "ATA", "6": "Fibre Channel",
       "7": "USB", "8": "RAID", "9": "iSCSI", "10": "SAS", "11": "SATA", "12": "SD",
       "13": "MMC", "14": "Virtual", "15": "File Backed Virtual",
       "16": "Storage Spaces", "17": "NVMe"}
HEALTH = {"0": "Healthy", "1": "Warning", "2": "Unhealthy", "5": "Unknown"}
BATTERY_STATUS = {1: "Discharging", 2: "On AC Power", 3: "Fully Charged", 4: "Low",
                  5: "Critical", 6: "Charging", 7: "Charging (High)",
                  8: "Charging (Low)", 9: "Charging (Critical)", 11: "Partially Charged"}
SLOT_USAGE = {1: "Other", 2: "Unknown", 3: "Available (Free)", 4: "In Use", 5: "Unavailable"}

CHECKLIST = [
    "Motherboard socket check karein (Intel: LGA1200/LGA1700/LGA1851 | AMD: AM4/AM5)",
    "Motherboard kaunsi RAM support karta hai (DDR3 / DDR4 / DDR5) aur max kitni",
    "GPU ke liye PCIe x16 slot aur cabinet me GPU length clearance",
    "PSU wattage + PCIe power connectors (6/8-pin) physically check karein",
    "M.2 NVMe slot available hai ya nahi (manual / board par dekhein)",
    "BIOS update available hai ya nahi (naye CPU support ke liye)",
    "CPU cooler height aur cabinet size compatibility",
    "Purane data ka backup le lein (upgrade se pehle)",
    "Compatibility double-check: PCPartPicker.com / motherboard CPU support list",
]


# ═══════════════════════════════════════════════════════════════
#  ADMIN ELEVATION (UAC PROMPT)
# ═══════════════════════════════════════════════════════════════
def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_arg(name, default=None):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def quote_arg(a):
    a = str(a)
    if a.endswith("\\"):
        a += "\\"
    return f'"{a}"'


def request_admin(out_dir):
    """UAC popup bhejta hai. YES -> admin window re-launch. Return True if launched."""
    try:
        if getattr(sys, "frozen", False):
            args = ["--elevated", "--outdir", out_dir]
        else:
            args = [os.path.abspath(__file__), "--elevated", "--outdir", out_dir]
        params = " ".join(quote_arg(x) for x in args)
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, params, out_dir, 1)
        return int(ret) > 32
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════════
#  POWERSHELL: SAARA DATA EK HI CALL ME (FAST)
# ═══════════════════════════════════════════════════════════════
PS_SCRIPT = r'''
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

function D($v) {
    if ($null -eq $v) { return $null }
    try { return ([datetime]$v).ToString('dd-MM-yyyy hh:mm tt') } catch { return [string]$v }
}

function Q([string]$Class, [object[]]$Props, [string]$Ns = 'root/cimv2') {
    try {
        $r = Get-CimInstance -Namespace $Ns -ClassName $Class -ErrorAction Stop
        return ,@($r | Select-Object -Property $Props)
    } catch { return ,@() }
}

$d = [ordered]@{}
$d.os = Q 'Win32_OperatingSystem' @('Caption','Version','BuildNumber','OSArchitecture',
    'SerialNumber','SystemDrive','WindowsDirectory','RegisteredUser',
    'TotalVisibleMemorySize','FreePhysicalMemory',
    @{n='InstallDate';e={D $_.InstallDate}}, @{n='LastBootUpTime';e={D $_.LastBootUpTime}})
$d.cs = Q 'Win32_ComputerSystem' @('Manufacturer','Model','SystemType','Name','Domain',
    'TotalPhysicalMemory','NumberOfProcessors','NumberOfLogicalProcessors',
    'PCSystemType','HypervisorPresent')
$d.enclosure = Q 'Win32_SystemEnclosure' @('Manufacturer','SerialNumber',
    @{n='ChassisTypes';e={($_.ChassisTypes -join ',')}})
$d.board = Q 'Win32_BaseBoard' @('Manufacturer','Product','SerialNumber','Version')
$d.bios = Q 'Win32_BIOS' @('Manufacturer','Name','SMBIOSBIOSVersion','SerialNumber',
    'SMBIOSMajorVersion','SMBIOSMinorVersion', @{n='ReleaseDate';e={D $_.ReleaseDate}})
$d.cpu = Q 'Win32_Processor' @('Name','Manufacturer','SocketDesignation','Architecture',
    'NumberOfCores','NumberOfLogicalProcessors','MaxClockSpeed','CurrentClockSpeed',
    'L2CacheSize','L3CacheSize','VirtualizationFirmwareEnabled','ProcessorId','LoadPercentage')
$d.ram = Q 'Win32_PhysicalMemory' @('Manufacturer','PartNumber','SerialNumber','Capacity',
    'Speed','ConfiguredClockSpeed','MemoryType','SMBIOSMemoryType','FormFactor',
    'DeviceLocator','BankLabel')
$d.ramarray = Q 'Win32_PhysicalMemoryArray' @('MemoryDevices','MaxCapacity','MaxCapacityEx','Use')
$d.gpu = Q 'Win32_VideoController' @('Name','AdapterCompatibility','VideoProcessor',
    'DriverVersion', @{n='DriverDate';e={D $_.DriverDate}}, 'AdapterRAM',
    'CurrentHorizontalResolution','CurrentVerticalResolution','CurrentRefreshRate',
    'CurrentBitsPerPixel','Status')
$d.disk = Q 'Win32_DiskDrive' @('Index','Model','InterfaceType','MediaType','Size',
    'SerialNumber','FirmwareRevision','Partitions','Status')
$d.logical = Q 'Win32_LogicalDisk' @('DeviceID','VolumeName','FileSystem','Size',
    'FreeSpace','DriveType')
$d.battery = Q 'Win32_Battery' @('Name','EstimatedChargeRemaining','BatteryStatus',
    'DesignVoltage','Status')
$d.net = Q 'Win32_NetworkAdapter' @('Name','Manufacturer','MACAddress','Speed',
    'NetConnectionID','NetEnabled','PhysicalAdapter')
$d.audio = Q 'Win32_SoundDevice' @('Name','Manufacturer','Status')
$d.usb = Q 'Win32_USBController' @('Name','Manufacturer','Status')
$d.slots = Q 'Win32_SystemSlot' @('SlotDesignation','CurrentUsage','Status')

try {
    $d.pdisk = @(Get-PhysicalDisk -ErrorAction Stop | Select-Object DeviceId, FriendlyName,
        SerialNumber, Size, SpindleSpeed,
        @{n='MediaType';e={[string]$_.MediaType}},
        @{n='BusType';e={[string]$_.BusType}},
        @{n='Health';e={[string]$_.HealthStatus}})
} catch { $d.pdisk = @() }

try {
    $d.part = @(Get-Partition -ErrorAction Stop | Where-Object { $_.DriveLetter } |
        Select-Object DiskNumber, @{n='DriveLetter';e={[string]$_.DriveLetter}})
} catch { $d.part = @() }

$d | ConvertTo-Json -Depth 4 -Compress
'''


def collect_raw():
    """PowerShell script temp file se chalata hai -> JSON dict return."""
    fd, path = tempfile.mkstemp(suffix=".ps1", prefix="hwinfo_")
    os.close(fd)
    try:
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(PS_SCRIPT)
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-File", path],
            capture_output=True, timeout=240, creationflags=CREATE_NO_WINDOW)
        out = r.stdout.decode("utf-8", errors="replace").lstrip("\ufeff").strip()
        start = out.find("{")
        if start == -1:
            err = r.stderr.decode("utf-8", errors="replace")[:400]
            return {}, f"PowerShell se data nahi mila. {err}"
        data, _ = json.JSONDecoder().raw_decode(out[start:])
        return data, None
    except Exception as e:
        return {}, str(e)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# ═══════════════════════════════════════════════════════════════
#  HELPERS
# ═══════════════════════════════════════════════════════════════
def S(v, default="N/A"):
    if v is None:
        return default
    if isinstance(v, bool):
        return "Yes" if v else "No"
    s = " ".join(str(v).split())
    return s if s and s.lower() not in ("null", "none") else default


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def as_int(v, default=0):
    n = num(v)
    return int(n) if n is not None else default


def L(x):
    if x is None:
        return []
    if isinstance(x, dict):
        return [x]
    if isinstance(x, list):
        return [i for i in x if isinstance(i, dict)]
    return []


def first(raw, key):
    lst = L(raw.get(key))
    return lst[0] if lst else {}


def size_str(b):
    n = num(b)
    if not n:
        return "N/A"
    g = n / GB
    return f"{g / 1024:.2f} TB" if g >= 1024 else f"{g:.1f} GB"


def ram_str(b):
    n = num(b)
    if not n:
        return "N/A"
    g = n / GB
    return f"{g:.0f} GB" if abs(g - round(g)) < 0.05 else f"{g:.2f} GB"


def cache_str(kb):
    n = num(kb)
    if not n:
        return "N/A"
    return f"{n / 1024:.1f} MB" if n >= 1024 else f"{n:.0f} KB"


def ghz(mhz):
    n = num(mhz)
    return f"{n / 1000:.2f} GHz" if n else "N/A"


def net_speed(v):
    n = num(v)
    if not n or n >= 1e13:
        return "N/A"
    return f"{n / 1e9:.1f} Gbps" if n >= 1e9 else f"{n / 1e6:.0f} Mbps"


def get_gpu_vram_registry():
    """Registry se accurate VRAM (WMI 4GB par atak jata hai)."""
    res = {}
    try:
        import winreg
        base = (r"SYSTEM\CurrentControlSet\Control\Class"
                r"\{4d36e968-e325-11ce-bfc1-08002be10318}")
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    sub = winreg.EnumKey(root, i)
                    with winreg.OpenKey(root, sub) as k:
                        desc = str(winreg.QueryValueEx(k, "DriverDesc")[0]).strip()
                        val = 0
                        for vn in ("HardwareInformation.qwMemorySize",
                                   "HardwareInformation.MemorySize"):
                            try:
                                v, _ = winreg.QueryValueEx(k, vn)
                                if isinstance(v, bytes):
                                    v = int.from_bytes(v[:8], "little")
                                if int(v) > 0:
                                    val = int(v)
                                    break
                            except (OSError, ValueError):
                                pass
                        if val:
                            res[desc] = max(val, res.get(desc, 0))
                except OSError:
                    continue
    except Exception:
        pass
    return res


def gpu_kind(name):
    n = name.lower()
    if any(x in n for x in ("basic display", "basic render", "remote", "virtual",
                            "vmware", "virtualbox", "parsec", "citrix", "dummy")):
        return "Virtual / Basic Adapter"
    if "nvidia" in n or "geforce" in n or "quadro" in n or " arc" in n:
        return "Dedicated GPU (dGPU)"
    if "intel" in n:
        return "Integrated GPU (iGPU)"
    if "radeon" in n or "amd" in n:
        if any(x in n for x in ("rx ", "rx-", "pro w", "firepro", "r9 ", "r7 ", "hd 7")):
            return "Dedicated GPU (dGPU)"
        return "Integrated GPU (iGPU)"
    return "Unknown"


def classify_disk(w, p):
    """Return (type, bus, label) -> type = SSD / HDD / Unknown."""
    model = (S(w.get("Model"), "") + " " + S(p.get("FriendlyName"), "")).upper()
    media = str(p.get("MediaType") or "").strip()
    media = MEDIA.get(media, media)
    bus = str(p.get("BusType") or "").strip()
    bus = BUS.get(bus, bus) or S(w.get("InterfaceType"), "")
    spin = num(p.get("SpindleSpeed"))
    valid_spin = spin is not None and 0 < spin < 4294967295

    if media in ("SSD", "HDD"):
        t = media
    elif "NVME" in model or bus == "NVMe" or "SSD" in model or "SOLID STATE" in model:
        t = "SSD"
    elif valid_spin:
        t = "HDD"
    else:
        t = "Unknown"

    if bus == "USB":
        label = f"{t} - External USB"
    elif t == "SSD":
        label = ("NVMe SSD (M.2)" if bus == "NVMe"
                 else "SATA SSD" if bus in ("SATA", "ATA", "IDE") else f"SSD ({bus or '?'})")
    elif t == "HDD":
        label = "HDD (Hard Disk)" + (f" - {int(spin)} RPM" if valid_spin else "")
    else:
        label = "Unknown"
    return t, bus or "N/A", label


# ═══════════════════════════════════════════════════════════════
#  BUILD CLEAN INFO (TXT + HTML + GUI dono isi se banenge)
# ═══════════════════════════════════════════════════════════════
def build_info(raw, admin):
    info = {}
    os_, cs = first(raw, "os"), first(raw, "cs")
    enc, mb, bios = first(raw, "enclosure"), first(raw, "board"), first(raw, "bios")

    local_ips = get_local_ips()
    # Uptime from Last Boot
    uptime_str = "N/A"
    try:
        lb = S(os_.get("LastBootUpTime"), "")
        if lb and lb != "N/A":
            # format: dd-MM-yyyy hh:mm tt
            boot_dt = datetime.strptime(lb, "%d-%m-%Y %I:%M %p")
            delta = datetime.now() - boot_dt
            if delta.total_seconds() >= 0:
                days = delta.days
                hours, rem = divmod(delta.seconds, 3600)
                mins = rem // 60
                parts = []
                if days: parts.append(f"{days}d")
                parts.append(f"{hours}h")
                parts.append(f"{mins}m")
                uptime_str = " ".join(parts)
    except Exception:
        uptime_str = "N/A"

    info["meta"] = {
        "Computer Name": socket.gethostname(),
        "User": getpass.getuser(),
        "Generated": datetime.now().strftime("%d-%m-%Y %I:%M:%S %p"),
        "Admin Access": "YES (Full)" if admin else "NO (Limited)",
        "Local IP(s)": ", ".join(local_ips) if local_ips else "N/A",
        "System Uptime (approx)": uptime_str,
        "Python": platform.python_version(),
        "Tool Version": APP_VERSION,
    }

    # ── OS ──
    info["os"] = {
        "OS Name": S(os_.get("Caption")),
        "Version": S(os_.get("Version")),
        "Build": S(os_.get("BuildNumber")),
        "Architecture": S(os_.get("OSArchitecture")),
        "Install Date": S(os_.get("InstallDate")),
        "Last Boot": S(os_.get("LastBootUpTime")),
        "System Drive": S(os_.get("SystemDrive")),
        "Windows Folder": S(os_.get("WindowsDirectory")),
        "Registered User": S(os_.get("RegisteredUser")),
        "Product ID": S(os_.get("SerialNumber")),
    }

    # ── System ──
    codes = [int(c) for c in str(enc.get("ChassisTypes") or "").replace(" ", "").split(",")
             if c.isdigit()]
    chassis = ", ".join(CHASSIS.get(c, f"Type {c}") for c in codes) or "N/A"
    info["system"] = {
        "Manufacturer": S(cs.get("Manufacturer")),
        "Model": S(cs.get("Model")),
        "Device Type": PC_TYPE.get(as_int(cs.get("PCSystemType"), -1), "N/A"),
        "Chassis": chassis,
        "System Type": S(cs.get("SystemType")),
        "Computer Name": S(cs.get("Name")),
        "Domain / Workgroup": S(cs.get("Domain")),
        "CPU Sockets": S(cs.get("NumberOfProcessors")),
        "Hypervisor Present": S(cs.get("HypervisorPresent")),
        "System Serial": S(enc.get("SerialNumber")),
    }

    # ── Motherboard + BIOS ──
    info["motherboard"] = {
        "Manufacturer": S(mb.get("Manufacturer")),
        "Product / Model": S(mb.get("Product")),
        "Version": S(mb.get("Version")),
        "Serial Number": S(mb.get("SerialNumber")),
    }
    info["bios"] = {
        "Manufacturer": S(bios.get("Manufacturer")),
        "BIOS Version": S(bios.get("SMBIOSBIOSVersion")),
        "BIOS Name": S(bios.get("Name")),
        "Release Date": S(bios.get("ReleaseDate")),
        "SMBIOS Version": f"{S(bios.get('SMBIOSMajorVersion'), '?')}."
                          f"{S(bios.get('SMBIOSMinorVersion'), '?')}",
        "BIOS Serial": S(bios.get("SerialNumber")),
    }

    # ── CPU ──
    info["cpu"] = []
    for c in L(raw.get("cpu")):
        info["cpu"].append({
            "Processor Name": S(c.get("Name")),
            "Manufacturer": S(c.get("Manufacturer")),
            "Socket": S(c.get("SocketDesignation")),
            "Architecture": ARCH.get(as_int(c.get("Architecture"), -1), "N/A"),
            "Cores": S(c.get("NumberOfCores")),
            "Threads": S(c.get("NumberOfLogicalProcessors")),
            "Max Clock": ghz(c.get("MaxClockSpeed")),
            "Current Clock": ghz(c.get("CurrentClockSpeed")),
            "L2 Cache": cache_str(c.get("L2CacheSize")),
            "L3 Cache": cache_str(c.get("L3CacheSize")),
            "Virtualization (BIOS)": S(c.get("VirtualizationFirmwareEnabled")),
            "Current Load": f"{S(c.get('LoadPercentage'), '0')}%",
            "Processor ID": S(c.get("ProcessorId")),
        })

    # ── RAM ──
    modules, total, types, speeds = [], 0, set(), set()
    for m in L(raw.get("ram")):
        cap = num(m.get("Capacity")) or 0
        total += cap
        t = (SMBIOS_MEM_TYPE.get(as_int(m.get("SMBIOSMemoryType")))
             or WMI_MEM_TYPE.get(as_int(m.get("MemoryType"))) or "Unknown")
        sp, csp = as_int(m.get("Speed")), as_int(m.get("ConfiguredClockSpeed"))
        types.add(t)
        if sp:
            speeds.add(sp)
        modules.append({
            "Slot": S(m.get("DeviceLocator")),
            "Bank": S(m.get("BankLabel")),
            "Capacity": ram_str(cap),
            "Type": t,
            "Speed": f"{sp} MHz" if sp else "N/A",
            "Running At": f"{csp} MHz" if csp else "N/A",
            "Manufacturer": S(m.get("Manufacturer")),
            "Part Number": S(m.get("PartNumber")),
            "Serial Number": S(m.get("SerialNumber")),
            "Form Factor": FORM_FACTOR.get(as_int(m.get("FormFactor")), "N/A"),
            "_cap_gb": round(cap / GB, 2),
        })
    arrays = L(raw.get("ramarray"))
    sys_arrays = [a for a in arrays if as_int(a.get("Use"), 3) == 3] or arrays
    slots_total = sum(as_int(a.get("MemoryDevices")) for a in sys_arrays)
    max_kb = sum(max(as_int(a.get("MaxCapacityEx")), as_int(a.get("MaxCapacity")))
                 for a in sys_arrays)
    total_kb, free_kb = num(os_.get("TotalVisibleMemorySize")), num(os_.get("FreePhysicalMemory"))
    used_pct = round((1 - free_kb / total_kb) * 100, 1) if total_kb and free_kb is not None else 0
    real_types = sorted(t for t in types if t != "Unknown") or sorted(types)
    info["ram"] = {
        "summary": {
            "Total Installed": ram_str(total),
            "Usable (Windows)": ram_str(total_kb * 1024) if total_kb else "N/A",
            "Memory Type": " / ".join(real_types) or "N/A",
            "Speed": " / ".join(f"{s} MHz" for s in sorted(speeds)) or "N/A",
            "Slots Used": f"{len(modules)} of {slots_total}" if slots_total else str(len(modules)),
            "Free Slots": str(max(slots_total - len(modules), 0)) if slots_total else "N/A",
            "Max Supported (reported)": ram_str(max_kb * 1024) if max_kb else "N/A",
            "In Use Right Now": f"{used_pct}%",
        },
        "modules": modules,
        "_slots_total": slots_total,
        "_slots_used": len(modules),
        "_used_pct": used_pct,
        "_total_gb": round(total / GB, 2),
    }

    # ── GPU ──
    reg = get_gpu_vram_registry()
    info["gpu"] = []
    for g in L(raw.get("gpu")):
        name = S(g.get("Name"))
        vb, src = reg.get(name), "Registry (accurate)"
        if not vb:
            for rn, rv in reg.items():
                if rn.lower() in name.lower() or name.lower() in rn.lower():
                    vb = rv
                    break
        if not vb:
            vb, src = num(g.get("AdapterRAM")), "WMI (max 4 GB dikhata hai)"
        h, v = as_int(g.get("CurrentHorizontalResolution")), as_int(g.get("CurrentVerticalResolution"))
        rr, bpp = as_int(g.get("CurrentRefreshRate")), as_int(g.get("CurrentBitsPerPixel"))
        info["gpu"].append({
            "GPU Name": name,
            "GPU Type": gpu_kind(name),
            "Vendor": S(g.get("AdapterCompatibility")),
            "Video Processor": S(g.get("VideoProcessor")),
            "VRAM": ram_str(vb) if vb else "Shared / N/A",
            "VRAM Source": src if vb else "N/A",
            "Driver Version": S(g.get("DriverVersion")),
            "Driver Date": S(g.get("DriverDate")),
            "Resolution": f"{h} x {v}" if h and v else "N/A (no display)",
            "Refresh Rate": f"{rr} Hz" if rr else "N/A",
            "Color Depth": f"{bpp} bit" if bpp else "N/A",
            "Status": S(g.get("Status")),
        })

    # ── STORAGE: Physical disks ──
    pdisks = {str(p.get("DeviceId")): p for p in L(raw.get("pdisk"))}
    info["disks"], disk_by_index = [], {}
    for w in L(raw.get("disk")):
        idx = str(as_int(w.get("Index"), -1))
        p = pdisks.get(idx, {})
        dtype, bus, label = classify_disk(w, p)
        size = num(w.get("Size")) or num(p.get("Size")) or 0
        health = str(p.get("Health") or "").strip()
        rec = {
            "Disk #": idx,
            "Model": S(w.get("Model") or p.get("FriendlyName")),
            "Drive Type": label,
            "Interface/Bus": bus,
            "Capacity": size_str(size),
            "Health": HEALTH.get(health, health) or "N/A",
            "Serial Number": S(w.get("SerialNumber") or p.get("SerialNumber")),
            "Firmware": S(w.get("FirmwareRevision")),
            "Partitions": S(w.get("Partitions")),
            "Status": S(w.get("Status")),
            "_type": dtype,
            "_size_gb": round(size / GB, 2),
        }
        info["disks"].append(rec)
        disk_by_index[idx] = rec

    # ── STORAGE: Volumes (C:, D: ...) + kis disk par hai ──
    letter_disk = {f"{str(pt.get('DriveLetter')).upper()}:": str(as_int(pt.get("DiskNumber"), -1))
                   for pt in L(raw.get("part"))}
    info["volumes"] = []
    for v in L(raw.get("logical")):
        size, free = num(v.get("Size")), num(v.get("FreeSpace"))
        if not size:
            continue
        free = free or 0
        pct = round((size - free) / size * 100, 1)
        dev = S(v.get("DeviceID"))
        disk = disk_by_index.get(letter_disk.get(dev, ""), {})
        info["volumes"].append({
            "Drive": dev,
            "Label": S(v.get("VolumeName")),
            "File System": S(v.get("FileSystem")),
            "Total": size_str(size),
            "Used": size_str(size - free),
            "Free": size_str(free),
            "Used %": f"{pct}%",
            "Drive Kind": DRIVE_KIND.get(as_int(v.get("DriveType")), "Other"),
            "Physical Disk": disk.get("Model", "N/A"),
            "Disk Type": disk.get("Drive Type", "Unknown"),
            "_pct": pct,
            "_type": disk.get("_type", "Unknown"),
        })

    # ── Battery ──
    info["battery"] = [{
        "Name": S(b.get("Name")),
        "Charge": f"{S(b.get('EstimatedChargeRemaining'), '?')}%",
        "Battery Status": BATTERY_STATUS.get(as_int(b.get("BatteryStatus")), "N/A"),
        "Design Voltage": f"{S(b.get('DesignVoltage'), '?')} mV",
        "Status": S(b.get("Status")),
    } for b in L(raw.get("battery"))]

    # ── Network ──
    nets = [n for n in L(raw.get("net")) if n.get("PhysicalAdapter") is True] or \
           [n for n in L(raw.get("net")) if n.get("NetEnabled") is True]
    info["network"] = [{
        "Adapter": S(n.get("Name")),
        "Manufacturer": S(n.get("Manufacturer")),
        "Connection Name": S(n.get("NetConnectionID")),
        "Connected": S(n.get("NetEnabled")),
        "Speed": net_speed(n.get("Speed")),
        "MAC Address": S(n.get("MACAddress")),
    } for n in nets]

    info["audio"] = [{"Device": S(a.get("Name")), "Manufacturer": S(a.get("Manufacturer")),
                      "Status": S(a.get("Status"))} for a in L(raw.get("audio"))]
    info["usb"] = [{"Controller": S(u.get("Name")), "Manufacturer": S(u.get("Manufacturer")),
                    "Status": S(u.get("Status"))} for u in L(raw.get("usb"))]
    info["slots"] = [{"Slot": S(s.get("SlotDesignation")),
                      "Usage": SLOT_USAGE.get(as_int(s.get("CurrentUsage")), "N/A"),
                      "Status": S(s.get("Status"))} for s in L(raw.get("slots"))]

    # ── Summary ──
    c0 = info["cpu"][0] if info["cpu"] else {}
    rs = info["ram"]["summary"]
    info["summary"] = {
        "Device": f'{info["system"]["Manufacturer"]} {info["system"]["Model"]}',
        "Device Type": f'{info["system"]["Device Type"]} ({info["system"]["Chassis"]})',
        "Operating System": f'{info["os"]["OS Name"]} ({info["os"]["Architecture"]})',
        "Motherboard": f'{info["motherboard"]["Manufacturer"]} {info["motherboard"]["Product / Model"]}',
        "CPU": c0.get("Processor Name", "N/A"),
        "CPU Socket": c0.get("Socket", "N/A"),
        "Cores / Threads": f'{c0.get("Cores", "?")} / {c0.get("Threads", "?")}',
        "RAM": f'{rs["Total Installed"]} {rs["Memory Type"]} @ {rs["Speed"]}',
        "RAM Slots": rs["Slots Used"],
        "GPU": " + ".join(f'{g["GPU Name"]} ({g["VRAM"]})' for g in info["gpu"]) or "N/A",
        "Storage": " | ".join(f'{d["Model"]} - {d["Capacity"]} [{d["Drive Type"]}]'
                              for d in info["disks"]) or "N/A",
        "Local IP(s)": info["meta"].get("Local IP(s)", "N/A"),
        "System Uptime": info["meta"].get("System Uptime (approx)", "N/A"),
        "PSU": "Manual check required (PSU label)",
    }
    info["tips"] = build_tips(info)
    info["checklist"] = CHECKLIST
    return info


def build_tips(info):
    tips = []

    def add(level, text):
        tips.append({"level": level, "text": text})

    r = info["ram"]
    tot, mt = r["_total_gb"], r["summary"]["Memory Type"]
    if tot and tot < 8:
        add("warn", f"RAM sirf {tot:g} GB hai, jo bahut kam hai. Kam se kam 16 GB ({mt}) recommended hai.")
    elif tot and tot < 16:
        add("info", f"RAM {tot:g} GB hai. Smooth multitasking/gaming ke liye 16 GB ya zyada ({mt}) karein.")
    elif tot:
        add("good", f"RAM {tot:g} GB hai, jo normal use ke liye kaafi hai.")

    st, us = r["_slots_total"], r["_slots_used"]
    if st:
        if st - us > 0:
            add("info", f"{st - us} RAM slot khali hai. Same type ({mt}) aur same speed ki stick add kar "
                        f"sakte ho (dual-channel ke liye matching pair best rehta hai).")
        else:
            add("info", "Saare RAM slots bhare hain. Upgrade ke liye purani sticks hata kar badi capacity "
                        "ki sticks lagani hongi.")
    mx = r["summary"]["Max Supported (reported)"]
    if mx != "N/A":
        add("info", f"BIOS ke hisaab se board max {mx} RAM support karta hai. Motherboard manual se "
                    f"confirm zaroor karein.")

    disks = info["disks"]
    types = [d["_type"] for d in disks]
    if disks and "SSD" not in types:
        add("warn", "Koi SSD nahi mila. SSD lagana sabse bada speed upgrade hoga (Windows SSD par install karein).")
    if any("NVMe" in d["Drive Type"] for d in disks):
        add("good", "NVMe SSD maujood hai, isliye storage fast hai.")
    elif "SSD" in types:
        add("info", "SATA SSD hai. Agar motherboard mein M.2 NVMe slot hai to NVMe SSD aur bhi fast hoga.")

    sysdrive = info["os"]["System Drive"]
    for v in info["volumes"]:
        if v["Drive"] == sysdrive and v["_type"] == "HDD":
            add("warn", f"Windows ({sysdrive}) HDD par install hai. OS ko SSD par shift karne se PC kaafi fast hoga.")
        if v["_pct"] >= 90:
            add("warn", f"Drive {v['Drive']} {v['_pct']:.0f}% bhar chuka hai. Space khali karein ya bada storage lagayein.")
        elif v["_pct"] >= 80:
            add("info", f"Drive {v['Drive']} {v['_pct']:.0f}% used hai.")
    for d in disks:
        if d["Health"] not in ("Healthy", "N/A", "Unknown", ""):
            add("warn", f"Disk '{d['Model']}' ki health {d['Health']} hai. Data backup lein aur replace karne ka sochein.")

    kinds = [g["GPU Type"] for g in info["gpu"]]
    if kinds and not any("Dedicated" in k for k in kinds):
        add("info", "Sirf integrated graphics hai. Gaming/editing ke liye dedicated GPU lagayein "
                    "(PSU wattage aur PCIe power connector zaroor check karein).")
    elif kinds:
        add("good", "Dedicated GPU maujood hai.")

    if info["cpu"]:
        add("info", f"CPU socket (WMI ke hisaab se): '{info['cpu'][0]['Socket']}'. CPU upgrade sirf same "
                    f"socket aur chipset-compatible CPU se hoga. Motherboard ki CPU Support List check karein.")
    add("info", "PSU (Power Supply) ki details software se nahi milti. Cabinet khol kar PSU label par "
                "Brand, Wattage aur 80+ rating dekhein.")
    return tips


# ═══════════════════════════════════════════════════════════════
#  TXT REPORT WRITER
# ═══════════════════════════════════════════════════════════════
def write_txt(info, path):
    W, lines = 30, []

    def hr(ch="="):
        lines.append(ch * 72)

    def section(title):
        lines.append("")
        hr()
        lines.append(f"  {title}")
        hr()

    def kvs(d, ind=2):
        for k, v in d.items():
            if not k.startswith("_"):
                lines.append(f"{' ' * ind}{k:<{W}} : {v}")

    def rows(items, label):
        if not items:
            lines.append("  (No data available)")
        for i, it in enumerate(items, 1):
            lines.append(f"\n  --- {label} #{i} ---")
            kvs(it, 4)

    hr()
    lines.append("   PC HARDWARE DETAILS REPORT")
    hr()
    kvs(info["meta"])
    section("QUICK SUMMARY (Upgrade ke liye)")
    kvs(info["summary"])
    section("1. OPERATING SYSTEM")
    kvs(info["os"])
    section("2. SYSTEM / COMPUTER")
    kvs(info["system"])
    section("3. MOTHERBOARD")
    kvs(info["motherboard"])
    lines.append("\n  --- BIOS ---")
    kvs(info["bios"], 4)
    section("4. PROCESSOR (CPU)")
    rows(info["cpu"], "CPU")
    section("5. MEMORY (RAM)")
    kvs(info["ram"]["summary"])
    rows(info["ram"]["modules"], "RAM Module")
    section("6. GRAPHICS (GPU)")
    rows(info["gpu"], "GPU")
    section("7. STORAGE - PHYSICAL DISKS (SSD / HDD)")
    rows(info["disks"], "Disk")
    section("8. STORAGE - DRIVES / PARTITIONS")
    rows(info["volumes"], "Drive")
    section("9. BATTERY / POWER")
    rows(info["battery"], "Battery") if info["battery"] else lines.append("  No battery (Desktop PC)")
    lines.append("  NOTE: PSU details software se nahi milti, PSU label physically check karein.")
    section("10. NETWORK ADAPTERS")
    rows(info["network"], "Adapter")
    section("11. AUDIO DEVICES")
    rows(info["audio"], "Audio")
    section("12. USB CONTROLLERS")
    rows(info["usb"], "USB")
    section("13. MOTHERBOARD SLOTS")
    for s in info["slots"]:
        lines.append(f"  {s['Slot']:<28} | {s['Usage']:<18} | {s['Status']}")
    section("UPGRADE SUGGESTIONS")
    icon = {"good": "[OK] ", "warn": "[!!] ", "info": "[i]  "}
    for t in info["tips"]:
        lines.append(f"  {icon.get(t['level'], '')}{t['text']}")
    section("PRE-UPGRADE CHECKLIST")
    for c in info["checklist"]:
        lines.append(f"  [ ] {c}")
    lines.append("")
    hr()
    lines.append("  END OF REPORT")
    hr()
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ═══════════════════════════════════════════════════════════════
#  HTML DASHBOARD TEMPLATE (HTML + CSS + JS = ONE FILE)
# ═══════════════════════════════════════════════════════════════
HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PC Hardware Report</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
:root{--bg:#0b1020;--bg2:#11182f;--card:rgba(255,255,255,.045);--border:rgba(255,255,255,.09);
--text:#e7eaf6;--muted:#8d95b8;--accent:#6c8cff;--accent2:#22d3ee;--green:#22c55e;
--orange:#f59e0b;--red:#ef4444;--purple:#a855f7;--shadow:0 10px 30px rgba(0,0,0,.35)}
body.light{--bg:#f2f5fb;--bg2:#ffffff;--card:#ffffff;--border:#e2e7f2;--text:#1c2340;
--muted:#6b7392;--shadow:0 6px 20px rgba(30,40,90,.08)}
body{font-family:'Segoe UI',system-ui,-apple-system,Roboto,sans-serif;background:var(--bg);
color:var(--text);min-height:100vh;transition:background .3s,color .3s}
body:not(.light){background:radial-gradient(1100px 600px at 10% -10%,rgba(108,140,255,.18),transparent 60%),
radial-gradient(900px 500px at 110% 5%,rgba(34,211,238,.12),transparent 60%),var(--bg);background-attachment:fixed}
.sidebar{position:fixed;inset:0 auto 0 0;width:250px;background:var(--bg2);border-right:1px solid var(--border);
padding:22px 14px;display:flex;flex-direction:column;gap:20px;z-index:10;overflow-y:auto}
.logo{display:flex;align-items:center;gap:12px;padding:0 6px}
.logo .lg{width:44px;height:44px;border-radius:12px;background:linear-gradient(135deg,var(--accent),var(--accent2));
display:grid;place-items:center;font-size:22px;box-shadow:0 6px 18px rgba(108,140,255,.4)}
.logo b{font-size:16px}.logo small{display:block;color:var(--muted);font-size:11px}
.nav{display:flex;flex-direction:column;gap:4px}
.nav button{all:unset;cursor:pointer;display:flex;align-items:center;gap:12px;padding:11px 14px;border-radius:10px;
color:var(--muted);font-size:14px;font-weight:500;transition:.2s}
.nav button span{font-size:17px;width:22px;text-align:center}
.nav button:hover{background:var(--card);color:var(--text)}
.nav button.active{background:linear-gradient(135deg,rgba(108,140,255,.25),rgba(34,211,238,.10));color:var(--text);
box-shadow:inset 3px 0 0 var(--accent)}
.side-foot{margin-top:auto;font-size:11px;color:var(--muted);padding:0 8px;line-height:1.7}
main{margin-left:250px;padding:22px 28px 40px}
.topbar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:22px}
.topbar h2{font-size:22px;flex:1;min-width:180px}
.search{background:var(--card);border:1px solid var(--border);color:var(--text);padding:10px 14px;border-radius:10px;
width:250px;outline:none;font-size:13px}
.search:focus{border-color:var(--accent)}
.btn{cursor:pointer;background:var(--card);border:1px solid var(--border);color:var(--text);padding:10px 14px;
border-radius:10px;font-size:13px;font-weight:600;transition:.2s}
.btn:hover{border-color:var(--accent);transform:translateY(-1px)}
.page{display:none;animation:fade .35s ease}.page.active{display:block}
@keyframes fade{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.grid{display:grid;gap:18px;margin-bottom:18px}
.g2{grid-template-columns:repeat(auto-fit,minmax(390px,1fr))}
.g3{grid-template-columns:repeat(auto-fit,minmax(270px,1fr))}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:18px 20px;box-shadow:var(--shadow);
backdrop-filter:blur(8px);margin-bottom:18px;min-width:0}
.grid>.card{margin-bottom:0}
.card-h{display:flex;align-items:center;gap:10px;margin-bottom:14px}
.card-h .ic{width:34px;height:34px;border-radius:10px;display:grid;place-items:center;background:rgba(108,140,255,.15);font-size:17px}
.card-h h3{font-size:15px;font-weight:600}
.hero{display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap;padding:26px 28px;border-radius:20px;
background:linear-gradient(135deg,rgba(108,140,255,.30),rgba(168,85,247,.18) 50%,rgba(34,211,238,.18));
border:1px solid var(--border);margin-bottom:18px;box-shadow:var(--shadow)}
.hero h1{font-size:26px;margin-bottom:6px}.hero p{color:var(--muted);margin-bottom:14px}
.chips{display:flex;gap:8px;flex-wrap:wrap}
.chip{font-size:12px;padding:6px 11px;border-radius:999px;background:var(--card);border:1px solid var(--border)}
.chip.ok{border-color:rgba(34,197,94,.5);color:var(--green)}.chip.warn{border-color:rgba(245,158,11,.5);color:var(--orange)}
.hero-d{display:flex;gap:18px;flex-wrap:wrap}
.stat{position:relative;overflow:hidden;cursor:pointer;transition:.25s}
.stat:hover{transform:translateY(-4px);border-color:var(--accent)}
.stat::before{content:'';position:absolute;inset:0 0 auto 0;height:4px;background:var(--g)}
.stat .top{display:flex;align-items:center;gap:12px;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.6px;font-weight:600}
.stat .top i{font-style:normal;font-size:21px;width:44px;height:44px;border-radius:12px;display:grid;place-items:center;background:var(--g)}
.stat .val{font-size:17px;font-weight:700;margin:14px 0 6px;line-height:1.35;word-break:break-word}
.stat .sub{font-size:12.5px;color:var(--muted);line-height:1.5}
.c1{--g:linear-gradient(135deg,#6c8cff,#a855f7)}.c2{--g:linear-gradient(135deg,#22c55e,#14b8a6)}
.c3{--g:linear-gradient(135deg,#f43f5e,#f59e0b)}.c4{--g:linear-gradient(135deg,#06b6d4,#3b82f6)}
.c5{--g:linear-gradient(135deg,#a855f7,#ec4899)}.c6{--g:linear-gradient(135deg,#0ea5e9,#6366f1)}
.table-wrap{overflow-x:auto;border-radius:12px;border:1px solid var(--border)}
table{width:100%;border-collapse:collapse;font-size:13.5px}
.list th{background:rgba(108,140,255,.12);text-align:left;padding:11px 12px;font-size:11.5px;text-transform:uppercase;
letter-spacing:.5px;color:var(--muted);white-space:nowrap}
.list td{padding:10px 12px;border-top:1px solid var(--border);white-space:nowrap}
.list tbody tr:nth-child(even){background:rgba(127,127,127,.04)}
.list tbody tr:hover{background:rgba(108,140,255,.09)}
.kv th{width:42%;text-align:left;font-weight:500;color:var(--muted);padding:9px 10px;border-bottom:1px dashed var(--border);vertical-align:top}
.kv td{padding:9px 10px;border-bottom:1px dashed var(--border);font-weight:600;word-break:break-word}
.kv tr:last-child th,.kv tr:last-child td{border-bottom:0}
.badge{display:inline-block;padding:3px 10px;border-radius:999px;font-size:11.5px;font-weight:700;
background:rgba(141,149,184,.18);white-space:nowrap}
.badge.ssd{background:rgba(34,197,94,.16);color:#22c55e}.badge.nvme{background:rgba(34,211,238,.16);color:#06b6d4}
.badge.hdd{background:rgba(245,158,11,.16);color:#f59e0b}.badge.ok{background:rgba(34,197,94,.16);color:#22c55e}
.badge.bad{background:rgba(239,68,68,.16);color:#ef4444}.badge.igpu{background:rgba(168,85,247,.16);color:#a855f7}
.badge.dgpu{background:rgba(108,140,255,.18);color:#6c8cff}
.donut{width:118px;height:118px;border-radius:50%;display:grid;place-items:center;
background:conic-gradient(var(--c) calc(var(--p)*1%),rgba(141,149,184,.2) 0)}
.donut>div{width:86px;height:86px;border-radius:50%;background:var(--bg2);display:grid;place-content:center;text-align:center}
.donut b{font-size:20px}.donut small{font-size:10.5px;color:var(--muted)}
.bar{height:9px;border-radius:99px;background:rgba(141,149,184,.2);overflow:hidden;margin:8px 0 6px}
.bar span{display:block;height:100%;border-radius:99px}
.disks{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(250px,1fr))}
.disk{display:flex;gap:14px;align-items:center;padding:14px;border-radius:14px;border:1px solid var(--border);background:rgba(127,127,127,.04)}
.disk .di{font-size:26px;width:54px;height:54px;border-radius:14px;display:grid;place-items:center;flex-shrink:0}
.disk.ssd .di{background:rgba(34,197,94,.15)}.disk.hdd .di{background:rgba(245,158,11,.15)}.disk.unknown .di{background:rgba(141,149,184,.15)}
.disk b{display:block;font-size:14px;margin-bottom:6px;word-break:break-word}
.disk small{color:var(--muted);font-size:12px;display:block;margin-top:6px}
.vol{padding:12px 0;border-bottom:1px dashed var(--border)}.vol:last-child{border:0}
.vol-top{display:flex;justify-content:space-between;font-size:13.5px;gap:8px;flex-wrap:wrap}
.vol small{color:var(--muted);font-size:12px}
.slots{display:grid;grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:12px}
.slot{border:1px solid var(--border);border-radius:12px;padding:12px;text-align:center}
.slot .stick{height:22px;border-radius:4px;margin-bottom:10px;
background:repeating-linear-gradient(90deg,#16a34a 0 10px,#15803d 10px 14px);box-shadow:0 3px 0 #ca8a04}
.slot.empty{border-style:dashed;opacity:.75}
.slot.empty .stick{background:repeating-linear-gradient(90deg,transparent 0 10px,rgba(141,149,184,.25) 10px 14px);box-shadow:0 3px 0 rgba(141,149,184,.3)}
.slot b{display:block}.slot small{display:block;color:var(--muted);font-size:11.5px;margin-top:3px}
.tip{display:flex;gap:12px;padding:12px 14px;border-radius:12px;margin-bottom:10px;border-left:4px solid var(--accent);
background:rgba(108,140,255,.08);font-size:13.5px;line-height:1.55}
.tip.warn{border-color:var(--orange);background:rgba(245,158,11,.08)}.tip.good{border-color:var(--green);background:rgba(34,197,94,.08)}
.chk{display:flex;gap:10px;align-items:center;padding:10px 4px;border-bottom:1px dashed var(--border);cursor:pointer;font-size:13.5px}
.chk input{width:17px;height:17px;accent-color:var(--accent);flex-shrink:0}
.chk:has(input:checked){color:var(--muted);text-decoration:line-through}
.empty{color:var(--muted);padding:10px;font-style:italic}
.print-title{display:none}
footer{margin-top:24px;text-align:center;font-size:12px;color:var(--muted)}
@media(max-width:900px){.sidebar{position:static;width:auto;flex-direction:row;overflow-x:auto;padding:10px;border-right:0;
border-bottom:1px solid var(--border)}.logo,.side-foot{display:none}.nav{flex-direction:row}.nav button{white-space:nowrap}
main{margin-left:0;padding:16px}.g2{grid-template-columns:1fr}.search{width:100%}}
@media print{.sidebar,.topbar,footer{display:none!important}main{margin:0;padding:0}.page{display:block!important;break-after:page}
.print-title{display:block;margin:12px 0}body{background:#fff!important;color:#000}.card{box-shadow:none;break-inside:avoid}}
</style>
</head>
<body>
<aside class="sidebar">
  <div class="logo"><div class="lg">🔧</div><div><b>PC Hardware</b><small>System Report Dashboard</small></div></div>
  <nav class="nav" id="nav"></nav>
  <div class="side-foot" id="sideFoot"></div>
</aside>
<main>
  <div class="topbar">
    <h2 id="pageTitle">Dashboard</h2>
    <input id="search" class="search" type="search" placeholder="🔍 Tables mein search karein...">
    <button class="btn" id="btnTheme">🌓 Theme</button>
    <button class="btn" id="btnJson">⬇ JSON</button>
    <button class="btn" id="btnPrint">🖨 Print / PDF</button>
  </div>
  <div id="pages"></div>
  <footer id="foot"></footer>
</main>
<script>
const D = __DATA__;
const $ = s => document.querySelector(s);
const esc = v => String(v===null||v===undefined||v===''?'N/A':v).replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const vis = o => Object.entries(o||{}).filter(([k]) => !k.startsWith('_'));
const pctColor = p => p>=90 ? '#ef4444' : p>=75 ? '#f59e0b' : '#22c55e';
const sizeFmt = g => g>=1024 ? (g/1024).toFixed(2)+' TB' : g.toFixed(1)+' GB';

function badge(text){
  const t = String(text).toUpperCase(); let c = '';
  if (t.includes('NVME')) c='nvme'; else if (t.includes('SSD')) c='ssd'; else if (t.includes('HDD')) c='hdd';
  else if (t.includes('INTEGRATED')) c='igpu'; else if (t.includes('DEDICATED')) c='dgpu';
  return `<span class="badge ${c}">${esc(text)}</span>`;
}
function fmtVal(k, v){
  if (/^(Drive Type|Disk Type|GPU Type)$/.test(k)) return badge(v);
  if (/^(Health|Status)$/.test(k)){
    const s = String(v);
    const c = /^(ok|healthy)$/i.test(s) ? 'ok' : /(warn|unhealthy|degrad|error|fail|pred)/i.test(s) ? 'bad' : '';
    return `<span class="badge ${c}">${esc(v)}</span>`;
  }
  return esc(v);
}
function kvTable(o){
  const r = vis(o); if (!r.length) return '<p class="empty">No data available</p>';
  return `<table class="kv"><tbody>${r.map(([k,v]) => `<tr><th>${esc(k)}</th><td>${fmtVal(k,v)}</td></tr>`).join('')}</tbody></table>`;
}
function listTable(rows){
  if (!rows || !rows.length) return '<p class="empty">No data available</p>';
  const cols = [...new Set(rows.flatMap(r => vis(r).map(([k]) => k)))];
  return `<div class="table-wrap"><table class="list"><thead><tr>${cols.map(c=>`<th>${esc(c)}</th>`).join('')}</tr></thead>
  <tbody>${rows.map(r => `<tr>${cols.map(c => `<td>${fmtVal(c, r[c])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
const card = (t, b, i='📄', cls='') => `<div class="card ${cls}"><div class="card-h"><span class="ic">${i}</span><h3>${esc(t)}</h3></div>${b}</div>`;
const grid = (h, c='g2') => `<div class="grid ${c}">${h}</div>`;
const bar = p => `<div class="bar"><span style="width:${Math.min(p,100)}%;background:${pctColor(p)}"></span></div>`;
const donut = (p, l) => `<div class="donut" style="--p:${p};--c:${pctColor(p)}"><div><b>${Math.round(p)}%</b><small>${esc(l)}</small></div></div>`;
const tipsHtml = list => list.length ? list.map(t => `<div class="tip ${t.level}"><span>${t.level==='good'?'✅':t.level==='warn'?'⚠️':'💡'}</span><p>${esc(t.text)}</p></div>`).join('') : '<p class="empty">No suggestions</p>';

function diskCards(){
  if (!D.disks.length) return '<p class="empty">No disks found</p>';
  return D.disks.map(d => {
    const t = (d._type || 'Unknown').toLowerCase();
    return `<div class="disk ${t}"><div class="di">${t==='hdd'?'💿':t==='ssd'?'⚡':'❔'}</div><div>
      <b>${esc(d.Model)}</b>${badge(d['Drive Type'])}
      <small>📦 ${esc(d.Capacity)} • 🔌 ${esc(d['Interface/Bus'])} • ❤️ ${esc(d.Health)}</small></div></div>`;
  }).join('');
}
function volList(){
  if (!D.volumes.length) return '<p class="empty">No drives found</p>';
  return D.volumes.map(v => `<div class="vol"><div class="vol-top"><b>💽 ${esc(v.Drive)} ${v.Label!=='N/A'?esc(v.Label):''}</b>
    <span>${esc(v.Used)} / ${esc(v.Total)} (${esc(v['Used %'])})</span></div>${bar(v._pct)}
    <small>${esc(v.Free)} free • ${esc(v['File System'])} • ${badge(v['Disk Type'])}</small></div>`).join('');
}
function slotsHtml(){
  const mods = D.ram.modules || []; let n = Math.max(D.ram._slots_total || 0, mods.length); let h = '';
  for (let i = 0; i < n; i++){
    const m = mods[i];
    h += m ? `<div class="slot"><div class="stick"></div><b>${esc(m.Capacity)}</b><small>${esc(m.Type)} • ${esc(m.Speed)}</small><small>${esc(m.Slot)}</small></div>`
           : `<div class="slot empty"><div class="stick"></div><b>Empty</b><small>Free Slot ✨</small></div>`;
  }
  return h ? `<div class="slots">${h}</div>` : '<p class="empty">Slot info not available</p>';
}

function renderDashboard(){
  const m = D.meta, os = D.os, sy = D.system, mb = D.motherboard, r = D.ram.summary;
  const cpu = D.cpu[0] || {}, gpus = D.gpu;
  const totalGB = D.disks.reduce((a, d) => a + (d._size_gb || 0), 0);
  const ssd = D.disks.filter(d => d._type==='SSD').length, hdd = D.disks.filter(d => d._type==='HDD').length;
  const sysVol = D.volumes.find(v => v.Drive === os['System Drive']);
  const admin = String(m['Admin Access']).startsWith('YES');
  const hero = `<div class="hero"><div><h1>💻 ${esc(m['Computer Name'])}</h1>
    <p>${esc(sy.Manufacturer)} ${esc(sy.Model)} • ${esc(sy['Device Type'])} (${esc(sy.Chassis)})</p>
    <div class="chips"><span class="chip">🕒 ${esc(m.Generated)}</span>
    <span class="chip ${admin?'ok':'warn'}">🔐 Admin: ${esc(m['Admin Access'])}</span>
    <span class="chip">👤 ${esc(m.User)}</span><span class="chip">🪟 ${esc(os['OS Name'])}</span></div></div>
    <div class="hero-d">${donut(D.ram._used_pct || 0, 'RAM In Use')}${sysVol ? donut(sysVol._pct, sysVol.Drive + ' Used') : ''}</div></div>`;
  const stats = [
    ['🧠','Processor (CPU)', cpu['Processor Name'], `${cpu.Cores||'?'} Cores / ${cpu.Threads||'?'} Threads • ${cpu['Max Clock']||''}`, 'c1', 'cpu'],
    ['🧮','Memory (RAM)', r['Total Installed'], `${r['Memory Type']} • ${r.Speed} • Slots: ${r['Slots Used']}`, 'c2', 'ram'],
    ['🎮','Graphics (GPU)', gpus.map(g => g['GPU Name']).join(' + ') || 'N/A', gpus.map(g => `${g.VRAM} • ${g['GPU Type']}`).join(' | '), 'c3', 'gpu'],
    ['💾','Storage', sizeFmt(totalGB), `${D.disks.length} Disk(s) • ${ssd} SSD • ${hdd} HDD`, 'c4', 'storage'],
    ['🧩','Motherboard', mb['Product / Model'], `${mb.Manufacturer} • BIOS ${D.bios['BIOS Version']}`, 'c5', 'system'],
    ['🪟','Operating System', os['OS Name'], `Build ${os.Build} • ${os.Architecture}`, 'c6', 'system'],
  ].map(([i,t,v,s,c,go]) => `<div class="card stat ${c}" data-go="${go}"><div class="top"><i>${i}</i>${esc(t)}</div>
     <div class="val">${esc(v)}</div><div class="sub">${esc(s)}</div></div>`).join('');
  return hero + grid(stats, 'g3')
    + grid(card('Storage Overview (SSD / HDD)', `<div class="disks">${diskCards()}</div><div style="margin-top:12px">${volList()}</div>`, '💾')
         + card('RAM Slots', slotsHtml() + `<div style="margin-top:14px">${kvTable({'Total Installed': r['Total Installed'], 'Type': r['Memory Type'], 'Speed': r.Speed, 'Free Slots': r['Free Slots'], 'Max Supported': r['Max Supported (reported)']})}</div>`, '🧮'))
    + grid(card('Quick Specs Summary', kvTable(D.summary), '📋')
         + card('Upgrade Suggestions', tipsHtml(D.tips.slice(0, 5)) + `<button class="btn" data-go="upgrade">Saare suggestions dekhein →</button>`, '🚀'));
}
function renderRam(){
  return grid(card('Memory Summary', kvTable(D.ram.summary), '🧮')
    + card('RAM Slots (Visual)', slotsHtml() + `<div style="display:flex;justify-content:center;margin-top:18px">${donut(D.ram._used_pct || 0, 'In Use')}</div>`, '🧷'))
    + card('Installed RAM Modules', listTable(D.ram.modules), '📋');
}
function renderStorage(){
  return card('Physical Disks', `<div class="disks">${diskCards()}</div>`, '💾')
    + card('Disk Details (SSD / HDD / NVMe)', listTable(D.disks), '📋')
    + grid(card('Drive Usage', volList(), '📊') + card('Partitions / Volumes', listTable(D.volumes), '🗂️'));
}
function renderPower(){
  const b = D.battery.length ? listTable(D.battery) : '<p class="empty">Battery nahi mila, ye Desktop PC lagta hai.</p>';
  const psu = `<div class="tip warn"><span>⚠️</span><p>PSU ki details Windows/software se <b>nahi</b> milti.
    Cabinet khol kar PSU ke side label par ye cheezein check karein:</p></div>` + kvTable({
    'Brand':'Corsair / Cooler Master / Antec / Ant Esports / etc.','Wattage':'450W / 550W / 650W / 750W ...',
    '80 Plus Rating':'White / Bronze / Gold / Platinum','Model Number':'Label par likha hota hai',
    'GPU Connectors':'6-pin / 8-pin / 12VHPWR (PCIe)','CPU Connector':'4+4 pin EPS (8-pin)'});
  return grid(card('Battery', b, '🔋') + card('Power Supply (PSU)', psu, '🔌'));
}
function renderUpgrade(){
  const chk = D.checklist.map(c => `<label class="chk"><input type="checkbox"> ${esc(c)}</label>`).join('');
  return grid(card('Smart Upgrade Suggestions', tipsHtml(D.tips), '🚀') + card('Pre-Upgrade Checklist', chk, '📝'))
    + card('Current Configuration', kvTable(D.summary), '📋');
}

const PAGES = [
  {id:'dashboard', icon:'🏠', name:'Dashboard', render:renderDashboard},
  {id:'system', icon:'🖥️', name:'System & Motherboard', render:() => grid(card('Operating System', kvTable(D.os), '🪟')
     + card('Computer / System', kvTable(D.system), '💻') + card('Motherboard', kvTable(D.motherboard), '🧩') + card('BIOS / Firmware', kvTable(D.bios), '⚙️'))},
  {id:'cpu', icon:'🧠', name:'Processor (CPU)', render:() => D.cpu.length
     ? grid(D.cpu.map((c, i) => card(D.cpu.length > 1 ? `CPU #${i+1}` : 'Processor Details', kvTable(c), '🧠')).join(''))
     : card('Processor', '<p class="empty">No data</p>', '🧠')},
  {id:'ram', icon:'🧮', name:'Memory (RAM)', render:renderRam},
  {id:'gpu', icon:'🎮', name:'Graphics (GPU)', render:() => D.gpu.length
     ? grid(D.gpu.map(g => card(g['GPU Name'], kvTable(g), '🎮')).join(''))
     : card('GPU', '<p class="empty">No data</p>', '🎮')},
  {id:'storage', icon:'💾', name:'Storage (SSD/HDD)', render:renderStorage},
  {id:'network', icon:'🌐', name:'Network & Devices', render:() => card('Network Adapters', listTable(D.network), '🌐')
     + grid(card('Audio Devices', listTable(D.audio), '🔊') + card('USB Controllers', listTable(D.usb), '🔌'))
     + card('Motherboard Expansion Slots', listTable(D.slots), '🧷')},
  {id:'power', icon:'🔋', name:'Power / PSU', render:renderPower},
  {id:'upgrade', icon:'🚀', name:'Upgrade Guide', render:renderUpgrade},
];

const nav = $('#nav'), pages = $('#pages');
PAGES.forEach(p => {
  nav.insertAdjacentHTML('beforeend', `<button data-id="${p.id}"><span>${p.icon}</span>${p.name}</button>`);
  let body; try { body = p.render(); } catch (e) { body = `<p class="empty">Render error: ${esc(e.message)}</p>`; }
  pages.insertAdjacentHTML('beforeend', `<section class="page" id="${p.id}"><h2 class="print-title">${p.icon} ${p.name}</h2>${body}</section>`);
});
function applySearch(){
  const q = $('#search').value.toLowerCase().trim();
  document.querySelectorAll('.page.active tbody tr').forEach(tr => {
    tr.style.display = !q || tr.textContent.toLowerCase().includes(q) ? '' : 'none';
  });
}
function show(id){
  const pg = PAGES.find(p => p.id === id) || PAGES[0];
  document.querySelectorAll('.page').forEach(p => p.classList.toggle('active', p.id === pg.id));
  document.querySelectorAll('.nav button').forEach(b => b.classList.toggle('active', b.dataset.id === pg.id));
  $('#pageTitle').textContent = pg.icon + ' ' + pg.name;
  applySearch(); window.scrollTo({top:0, behavior:'smooth'});
  try { history.replaceState(null, '', '#' + pg.id); } catch (e) {}
}
nav.addEventListener('click', e => { const b = e.target.closest('button'); if (b) show(b.dataset.id); });
document.addEventListener('click', e => { const g = e.target.closest('[data-go]'); if (g) show(g.dataset.go); });
$('#search').addEventListener('input', applySearch);
$('#btnPrint').onclick = () => window.print();
$('#btnJson').onclick = () => {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(D, null, 2)], {type:'application/json'}));
  a.download = `PC_Hardware_${D.meta['Computer Name']}.json`; a.click();
};
$('#btnTheme').onclick = () => {
  document.body.classList.toggle('light');
  try { localStorage.setItem('hwTheme', document.body.classList.contains('light') ? 'light' : 'dark'); } catch (e) {}
};
try { if (localStorage.getItem('hwTheme') === 'light') document.body.classList.add('light'); } catch (e) {}
document.title = `PC Hardware Report - ${D.meta['Computer Name']}`;
$('#sideFoot').innerHTML = `🖥️ ${esc(D.meta['Computer Name'])}<br>🕒 ${esc(D.meta.Generated)}<br>⚙️ Tool v${esc(D.meta['Tool Version'])}`;
$('#foot').innerHTML = `Generated by PC Hardware Extractor v${esc(D.meta['Tool Version'])} • ${esc(D.meta.Generated)} • Python ${esc(D.meta.Python)}`;
show(location.hash.slice(1) || 'dashboard');
</script>
</body>
</html>
"""


def write_html(info, path):
    data = json.dumps(info, ensure_ascii=False).replace("</", "<\\/")
    with open(path, "w", encoding="utf-8") as f:
        f.write(HTML_TEMPLATE.replace("__DATA__", data))


# ═══════════════════════════════════════════════════════════════



# ═══════════════════════════════════════════════════════════════
#  EXTRA UTILITIES (v5: history, compare, export, system extras)
# ═══════════════════════════════════════════════════════════════
def app_base_dir():
    """Folder for config/history (writable)."""
    # When frozen (exe), use folder next to exe; else next to script.
    try:
        if getattr(sys, "frozen", False):
            base = os.path.dirname(sys.executable)
        else:
            base = os.path.dirname(os.path.abspath(__file__))
        # test writable
        test = os.path.join(base, ".hw_write_test")
        with open(test, "w", encoding="utf-8") as f:
            f.write("x")
        os.remove(test)
        return base
    except Exception:
        pass
    # fallback: user Documents / home
    for p in [os.path.join(os.path.expanduser("~"), "Documents", "PC_Hardware_Dashboard"),
              os.path.join(os.path.expanduser("~"), "PC_Hardware_Dashboard")]:
        try:
            os.makedirs(p, exist_ok=True)
            return p
        except Exception:
            continue
    return os.path.expanduser("~")


def history_dir():
    p = os.path.join(app_base_dir(), "scan_history")
    try:
        os.makedirs(p, exist_ok=True)
    except Exception:
        pass
    return p


def save_scan_history(info):
    """Save scan JSON to history folder. Return path or None."""
    try:
        hd = history_dir()
        ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        name = f"scan_{ts}_{socket.gethostname()}.json".replace(" ", "_")
        path = os.path.join(hd, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
        return path
    except Exception:
        return None


def list_scan_history(limit=50):
    """Return list of history entries (newest first)."""
    items = []
    try:
        hd = history_dir()
        for fn in os.listdir(hd):
            if not fn.lower().endswith(".json"):
                continue
            full = os.path.join(hd, fn)
            try:
                st = os.stat(full)
                items.append({"name": fn, "path": full, "mtime": st.st_mtime, "size": st.st_size})
            except OSError:
                pass
        items.sort(key=lambda x: x["mtime"], reverse=True)
    except Exception:
        pass
    return items[:limit]


def load_scan_history(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def get_local_ips():
    ips = []
    # socket method
    try:
        host = socket.gethostname()
        for res in socket.getaddrinfo(host, None):
            ip = res[4][0]
            if ip and not ip.startswith("127.") and ":" not in ip and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    # UDP trick (no actual connection)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and ip not in ips:
            ips.insert(0, ip)
    except Exception:
        pass
    return ips


def get_uptime_str():
    """Best-effort uptime from OS last boot (Windows)."""
    try:
        # Use WMI via PowerShell is expensive; try sysctl? no. Best effort: none.
        # On Windows we already have Last Boot in OS info; uptime computed in build_info.
        pass
    except Exception:
        pass
    return None


def flatten_for_compare(info, prefix=""):
    """Flatten info dict into key->value strings for comparison."""
    out = {}
    if not isinstance(info, dict):
        return {prefix or "value": str(info)}

    def add(k, v):
        out[k] = v

    # key sections
    for section in ["meta", "os", "system", "motherboard", "bios", "summary"]:
        d = info.get(section, {})
        if isinstance(d, dict):
            for k, v in d.items():
                if str(k).startswith("_"):
                    continue
                add(f"{section}.{k}", "" if v is None else str(v))

    # CPU list
    for i, cpu in enumerate(info.get("cpu") or [], 1):
        if isinstance(cpu, dict):
            for k, v in cpu.items():
                if str(k).startswith("_"):
                    continue
                add(f"cpu[{i}].{k}", "" if v is None else str(v))

    # RAM summary
    ram = info.get("ram") or {}
    rs = ram.get("summary") or {}
    if isinstance(rs, dict):
        for k, v in rs.items():
            if str(k).startswith("_"):
                continue
            add(f"ram.{k}", "" if v is None else str(v))
    for i, m in enumerate(ram.get("modules") or [], 1):
        if isinstance(m, dict):
            for k, v in m.items():
                if str(k).startswith("_"):
                    continue
                add(f"ram.module[{i}].{k}", "" if v is None else str(v))

    # GPUs
    for i, g in enumerate(info.get("gpu") or [], 1):
        if isinstance(g, dict):
            for k, v in g.items():
                if str(k).startswith("_"):
                    continue
                add(f"gpu[{i}].{k}", "" if v is None else str(v))

    # Disks
    for i, d in enumerate(info.get("disks") or [], 1):
        if isinstance(d, dict):
            for k, v in d.items():
                if str(k).startswith("_"):
                    continue
                add(f"disk[{i}].{k}", "" if v is None else str(v))

    # Volumes
    for i, v in enumerate(info.get("volumes") or [], 1):
        if isinstance(v, dict):
            for k, val in v.items():
                if str(k).startswith("_"):
                    continue
                add(f"volume[{i}].{k}", "" if val is None else str(val))

    # Network
    for i, n in enumerate(info.get("network") or [], 1):
        if isinstance(n, dict):
            for k, v in n.items():
                if str(k).startswith("_"):
                    continue
                add(f"net[{i}].{k}", "" if v is None else str(v))

    return out


def diff_info(old_info, new_info):
    """Compare two scan infos. Returns list of dicts with key, old, new, status."""
    oldf = flatten_for_compare(old_info or {})
    newf = flatten_for_compare(new_info or {})
    keys = []
    seen = set()
    for k in list(newf.keys()) + list(oldf.keys()):
        if k not in seen:
            seen.add(k)
            keys.append(k)
    rows = []
    for k in keys:
        ov = oldf.get(k, "")
        nv = newf.get(k, "")
        if ov == nv:
            status = "same"
        elif ov == "" and nv != "":
            status = "added"
        elif ov != "" and nv == "":
            status = "removed"
        else:
            status = "changed"
        rows.append({"key": k, "old": ov, "new": nv, "status": status})
    return rows


def health_summary(info):
    """Return (good, warn, info_count, items)."""
    good = warn = info_count = 0
    items = []
    for t in info.get("tips") or []:
        lvl = t.get("level", "info")
        if lvl == "good":
            good += 1
        elif lvl == "warn":
            warn += 1
        else:
            info_count += 1
        items.append(t)
    return good, warn, info_count, items


# ═══════════════════════════════════════════════════════════════
#  GUI (TKINTER) - Stylish Dashboard
# ═══════════════════════════════════════════════════════════════
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# Theme
DARK_THEME = {
    "bg": "#0b1020",
    "bg2": "#11182f",
    "sidebar": "#0f1630",
    "card": "#151d36",
    "card2": "#1a2340",
    "border": "#26304f",
    "text": "#e7eaf6",
    "muted": "#8d95b8",
    "accent": "#6c8cff",
    "accent2": "#22d3ee",
    "green": "#22c55e",
    "orange": "#f59e0b",
    "red": "#ef4444",
    "purple": "#a855f7",
    "hover": "#1d2a4d",
    "active": "#24345f",
    "input": "#0d1428",
    "hero": "#1a2348",
    "hero_border": "#3a4f8f",
    "chip_bg": "#1e2948",
    "warn_bg": "#2a2110",
    "warn_fg": "#ffd38a",
    "good_bg": "#13261a",
    "info_bg": "#151d36",
    "table_hdr": "#1f2a4a",
}
LIGHT_THEME = {
    "bg": "#f3f6fb",
    "bg2": "#ffffff",
    "sidebar": "#eef2f9",
    "card": "#ffffff",
    "card2": "#f7f9fc",
    "border": "#d9e1ee",
    "text": "#1f2a44",
    "muted": "#66738d",
    "accent": "#4f6df5",
    "accent2": "#0891b2",
    "green": "#16a34a",
    "orange": "#d97706",
    "red": "#dc2626",
    "purple": "#9333ea",
    "hover": "#e6ebf5",
    "active": "#dbe5ff",
    "input": "#ffffff",
    "hero": "#eaf0ff",
    "hero_border": "#b9c9ff",
    "chip_bg": "#e8eefb",
    "warn_bg": "#fff8e8",
    "warn_fg": "#9a6700",
    "good_bg": "#ecf9f0",
    "info_bg": "#eef3ff",
    "table_hdr": "#e9effa",
}
THEME = dict(DARK_THEME)
FONT = "Segoe UI"


def _font(size=10, weight="normal"):
    return (FONT, size, weight)


class ScrollableFrame(tk.Frame):
    """Vertical scrollable frame using Canvas."""
    def __init__(self, parent, bg=THEME["bg"], *args, **kwargs):
        super().__init__(parent, bg=bg, *args, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._wheel_accum = 0

        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        # Mouse wheel + touchpad binding (Windows/Mac/Linux)
        self._bind_mousewheel(self.canvas)
        self._bind_mousewheel(self.inner)
        # Also bind when mouse enters/leaves this area (helps touchpad focus)
        self.canvas.bind("<Enter>", lambda e: self.canvas.focus_set())
        self.inner.bind("<Enter>", lambda e: self.canvas.focus_set())

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self._win, width=event.width)

    def _bind_mousewheel(self, widget):
        # Windows / macOS / precision touchpad
        widget.bind_all("<MouseWheel>", self._on_mousewheel, add="+")
        # Some systems also send these
        widget.bind_all("<Shift-MouseWheel>", self._on_mousewheel, add="+")
        # Linux / X11
        widget.bind_all("<Button-4>", self._on_mousewheel_linux, add="+")
        widget.bind_all("<Button-5>", self._on_mousewheel_linux, add="+")

    def _is_over_self(self, event):
        """Check if event is over this scroll area (best effort)."""
        try:
            x, y = self.winfo_pointerxy()
            w = self.winfo_containing(x, y)
            if w is None:
                return True
            # walk up parents
            cur = w
            while cur is not None:
                if cur == self or cur == self.canvas or cur == self.inner:
                    return True
                try:
                    cur = cur.master
                except Exception:
                    break
            # If it's inside this toplevel but another scroll area, still allow
            return True
        except Exception:
            return True

    def _on_mousewheel(self, event):
        try:
            if not self._is_over_self(event):
                return
            delta = event.delta
            if delta == 0:
                return
            # Windows mouse wheel usually gives +-120 per notch.
            # Precision touchpads often send smaller deltas (e.g. +-1..+-60).
            # Accumulate so touchpad small deltas still scroll smoothly.
            self._wheel_accum += delta
            unit = 60  # smaller = more sensitive (good for touchpad)
            steps = 0
            while self._wheel_accum >= unit:
                steps -= 1
                self._wheel_accum -= unit
            while self._wheel_accum <= -unit:
                steps += 1
                self._wheel_accum += unit
            if steps != 0:
                self.canvas.yview_scroll(steps, "units")
        except tk.TclError:
            pass

    def _on_mousewheel_linux(self, event):
        try:
            if event.num == 4:
                self.canvas.yview_scroll(-3, "units")
            elif event.num == 5:
                self.canvas.yview_scroll(3, "units")
        except tk.TclError:
            pass

    def scroll_to_top(self):
        self._wheel_accum = 0
        self.canvas.yview_moveto(0)


def _fmt_kv_text(data):
    lines = []
    for k, v in (data or {}).items():
        if str(k).startswith("_"):
            continue
        lines.append(f"{k}: {v}")
    return "\n".join(lines)


def _fmt_rows_text(rows):
    if not rows:
        return ""
    cols = []
    seen = set()
    for r in rows:
        for k in r.keys():
            if str(k).startswith("_"):
                continue
            if k not in seen:
                seen.add(k); cols.append(k)
    lines = []
    for i, r in enumerate(rows, 1):
        lines.append(f"--- #{i} ---")
        for c in cols:
            lines.append(f"{c}: {r.get(c, '')}")
    return "\n".join(lines)


def make_card(parent, title=None, icon="📄", pady=0, on_copy=None, copy_text="Copy"):
    """Create a styled card frame. Returns (card_frame, body_frame)."""
    card = tk.Frame(parent, bg=THEME["card"], highlightbackground=THEME["border"],
                    highlightthickness=1, bd=0)
    if title:
        header = tk.Frame(card, bg=THEME["card"])
        header.pack(fill="x", padx=16, pady=(14, 6))
        icon_box = tk.Frame(header, bg="#24345f", width=32, height=32)
        icon_box.pack(side="left")
        icon_box.pack_propagate(False)
        tk.Label(icon_box, text=icon, bg="#24345f", fg=THEME["text"], font=_font(12)).pack(expand=True)
        tk.Label(header, text=title, bg=THEME["card"], fg=THEME["text"],
                 font=_font(12, "bold")).pack(side="left", padx=(10, 0))
        if on_copy:
            tk.Button(header, text=f"📋 {copy_text}", command=on_copy,
                      bg=THEME["card2"], fg=THEME["text"], activebackground=THEME["hover"],
                      activeforeground=THEME["text"], bd=0, relief="flat",
                      font=_font(8, "bold"), padx=10, pady=5, cursor="hand2").pack(side="right")
    body = tk.Frame(card, bg=THEME["card"])
    body.pack(fill="both", expand=True, padx=18, pady=(0, 16))
    return card, body


CURRENT_FILTER = ""

def kv_table(parent, data, max_rows=None, filter_text=None):
    """Render key-value pairs as a two-column grid."""
    rows = [(k, v) for k, v in (data or {}).items() if not str(k).startswith("_")]
    ft = (CURRENT_FILTER if filter_text is None else filter_text).lower().strip()
    if ft:
        rows = [(k, v) for k, v in rows if ft in str(k).lower() or ft in str(v).lower()]
    if max_rows:
        rows = rows[:max_rows]
    if not rows:
        tk.Label(parent, text="No data available", bg=THEME["card"], fg=THEME["muted"],
                 font=_font(10, "italic")).pack(anchor="w", pady=6)
        return
    tbl = tk.Frame(parent, bg=THEME["card"])
    tbl.pack(fill="x")
    tbl.grid_columnconfigure(0, weight=0, minsize=220)
    tbl.grid_columnconfigure(1, weight=1)
    for i, (k, v) in enumerate(rows):
        bg = THEME["card"] if i % 2 == 0 else THEME["card2"]
        row = tk.Frame(tbl, bg=bg)
        row.grid(row=i, column=0, columnspan=2, sticky="ew")
        row.grid_columnconfigure(0, weight=0, minsize=220)
        row.grid_columnconfigure(1, weight=1)
        tk.Label(row, text=str(k), bg=bg, fg=THEME["muted"], font=_font(9),
                 anchor="w", padx=8, pady=6).grid(row=0, column=0, sticky="w")
        val_color = THEME["text"]
        sv = str(v)
        # colorize some values
        if k in ("Health", "Status") and sv.lower() in ("healthy", "ok", "yes"):
            val_color = THEME["green"]
        elif k in ("Health", "Status") and sv.lower() not in ("healthy", "ok", "n/a", "unknown", "no"):
            if any(x in sv.lower() for x in ("warn", "unhealthy", "degrad", "error", "fail", "bad")):
                val_color = THEME["red"]
        tk.Label(row, text=sv, bg=bg, fg=val_color, font=_font(9, "bold"),
                 anchor="w", padx=8, pady=6, wraplength=520, justify="left").grid(row=0, column=1, sticky="w")


def data_table(parent, rows, filter_text=None):
    """Render list-of-dicts as a styled table."""
    if not rows:
        tk.Label(parent, text="No data available", bg=THEME["card"], fg=THEME["muted"],
                 font=_font(10, "italic")).pack(anchor="w", pady=6)
        return
    ft = (CURRENT_FILTER if filter_text is None else filter_text).lower().strip()
    if ft:
        rows = [r for r in rows if any(ft in str(k).lower() or ft in str(v).lower() for k, v in r.items() if not str(k).startswith("_"))]
    if not rows:
        msg = f"No matching rows for '{ft}'" if ft else "No data available"
        tk.Label(parent, text=msg, bg=THEME["card"], fg=THEME["muted"],
                 font=_font(10, "italic")).pack(anchor="w", pady=6)
        return
    cols = []
    seen = set()
    for r in rows:
        for k, v in r.items():
            if str(k).startswith("_"):
                continue
            if k not in seen:
                seen.add(k)
                cols.append(k)
    if not cols:
        tk.Label(parent, text="No data available", bg=THEME["card"], fg=THEME["muted"],
                 font=_font(10, "italic")).pack(anchor="w", pady=6)
        return

    # Use a frame with canvas for horizontal scroll if many columns
    outer = tk.Frame(parent, bg=THEME["card"])
    outer.pack(fill="x")

    # Header
    hdr = tk.Frame(outer, bg=THEME["table_hdr"])
    hdr.pack(fill="x")
    for c, col in enumerate(cols):
        hdr.grid_columnconfigure(c, weight=1, minsize=90)
        tk.Label(hdr, text=col.upper(), bg=THEME["table_hdr"], fg=THEME["muted"],
                 font=_font(8, "bold"), anchor="w", padx=8, pady=8).grid(row=0, column=c, sticky="ew")

    # Rows
    for i, row in enumerate(rows):
        bg = THEME["card"] if i % 2 == 0 else THEME["card2"]
        rf = tk.Frame(outer, bg=bg)
        rf.pack(fill="x")
        for c, col in enumerate(cols):
            rf.grid_columnconfigure(c, weight=1, minsize=90)
            val = row.get(col, "N/A")
            sv = str(val)
            fg = THEME["text"]
            if col in ("Health", "Status"):
                if sv.lower() in ("healthy", "ok"):
                    fg = THEME["green"]
                elif any(x in sv.lower() for x in ("warn", "unhealthy", "degrad", "error", "fail")):
                    fg = THEME["red"]
            if col in ("Drive Type", "Disk Type", "GPU Type"):
                if "NVME" in sv.upper():
                    fg = THEME["accent2"]
                elif "SSD" in sv.upper():
                    fg = THEME["green"]
                elif "HDD" in sv.upper():
                    fg = THEME["orange"]
                elif "DEDICATED" in sv.upper():
                    fg = THEME["accent"]
                elif "INTEGRATED" in sv.upper():
                    fg = THEME["purple"]
            tk.Label(rf, text=sv, bg=bg, fg=fg, font=_font(9),
                     anchor="w", padx=8, pady=7, wraplength=260, justify="left").grid(row=0, column=c, sticky="ew")


def make_donut(parent, percent, label, size=120, bg=THEME["card"], animate=True):
    """Draw an animated donut chart on a Canvas."""
    c = tk.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
    pad = 8
    x0, y0, x1, y1 = pad, pad, size - pad, size - pad
    target = max(0, min(100, float(percent or 0)))

    def draw(pct):
        try:
            c.delete("all")
            # 3D shadow ring
            c.create_oval(x0+2, y0+3, x1+2, y1+3, outline="#060a16", width=14)
            # base ring
            c.create_oval(x0, y0, x1, y1, outline="#2a3457", width=14)
            # value arc
            extent = - (pct / 100.0) * 360.0
            color = THEME["red"] if pct >= 90 else THEME["orange"] if pct >= 75 else THEME["green"]
            if pct > 0:
                c.create_arc(x0, y0, x1, y1, start=90, extent=extent, style="arc",
                             outline=color, width=14)
            # inner circle for depth
            inset = 24
            c.create_oval(x0+inset, y0+inset, x1-inset, y1-inset, fill=THEME["card2"], outline=THEME["border"])
            c.create_text(size // 2, size // 2 - 6, text=f"{pct:.0f}%", fill=THEME["text"],
                          font=_font(16, "bold"))
            c.create_text(size // 2, size // 2 + 14, text=label, fill=THEME["muted"],
                          font=_font(8))
        except Exception:
            pass

    if not animate or target <= 0:
        draw(target)
    else:
        state = {"p": 0.0}
        def step():
            try:
                if not c.winfo_exists():
                    return
                state["p"] += max(1.5, (target - state["p"]) * 0.18)
                if state["p"] >= target:
                    draw(target)
                    return
                draw(state["p"])
                c.after(20, step)
            except Exception:
                pass
        draw(0)
        c.after(60, step)
    return c


def make_bar(parent, percent, width=400, height=10, bg=THEME["card"]):
    pct = max(0, min(100, float(percent or 0)))
    color = THEME["red"] if pct >= 90 else THEME["orange"] if pct >= 75 else THEME["green"]
    c = tk.Canvas(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
    c.create_rectangle(0, 0, width, height, fill="#2a3457", outline="")
    fill_w = int(width * pct / 100.0)
    if fill_w > 0:
        c.create_rectangle(0, 0, fill_w, height, fill=color, outline="")
    return c


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("1400x860")
        self.root.minsize(1150, 700)
        self.root.configure(bg=THEME["bg"])

        self.info = None
        self.raw = None
        self.admin = is_admin()
        self.scan_error = None
        self.scanning = False
        self.current_page = "dashboard"
        self.nav_buttons = {}
        self.out_dir = get_arg("--outdir") or os.getcwd()
        self._default_save_dir = self._pick_default_dir()
        self.theme_name = "dark"
        self.search_var = tk.StringVar()
        self.scan_duration_s = None
        self.history_items = list_scan_history(limit=50)
        self.selected_history_path = None
        self.compare_diff = None
        self.compare_old_meta = None
        self._suppress_search_trace = False
        self._search_trace_id = None

        self._build_ui()
        # Auto-scan on startup
        self.root.after(200, self.start_scan)

    def apply_theme(self, name):
        self.theme_name = name
        palette = DARK_THEME if name == "dark" else LIGHT_THEME
        THEME.clear()
        THEME.update(palette)

    def toggle_theme(self):
        self.apply_theme("light" if self.theme_name == "dark" else "dark")
        # rebuild UI preserving state
        current = self.current_page
        info = self.info
        err = self.scan_error
        scanning = self.scanning
        # destroy all children
        try:
            self.root.unbind_all("<MouseWheel>")
            self.root.unbind_all("<Button-4>")
            self.root.unbind_all("<Button-5>")
        except Exception:
            pass
        for w in self.root.winfo_children():
            w.destroy()
        self.nav_buttons = {}
        self.root.configure(bg=THEME["bg"])
        self._build_ui()
        # restore
        self.current_page = current
        if scanning:
            self.scanning = False  # will show loading state properly
            self.scanning = True
            self._show_loading()
            self.btn_rescan.configure(state="disabled", text="⏳  Scanning...")
            self.set_status("Hardware scan ho raha hai...")
        elif info is not None:
            self.info = info
            self.scan_error = err
            self._refresh_sidebar_footer()
            self.show_page(current)
        else:
            self.show_page(current)

    def _refresh_sidebar_footer(self):
        if not self.info:
            return
        meta = self.info.get("meta", {})
        extra = f"\n⏱️ Scan: {self.scan_duration_s:.1f}s" if self.scan_duration_s else ""
        self.sidebar_footer.configure(
            text=f"🖥️ {meta.get('Computer Name', '')}\n"
                 f"👤 {meta.get('User', '')}\n"
                 f"🕒 {meta.get('Generated', '')}\n"
                 f"⚙️ v{APP_VERSION}{extra}"
        )

    def _pick_default_dir(self):
        # prefer original out_dir, then Desktop, then home
        for d in [self.out_dir, os.path.join(os.path.expanduser("~"), "Desktop"), os.path.expanduser("~")]:
            try:
                if os.path.isdir(d):
                    return d
            except Exception:
                pass
        return os.getcwd()

    # ── UI BUILD ──────────────────────────────────────────────
    def _build_ui(self):
        # Root layout: sidebar + main
        self.sidebar = tk.Frame(self.root, bg=THEME["sidebar"], width=240)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        self.main = tk.Frame(self.root, bg=THEME["bg"])
        self.main.pack(side="right", fill="both", expand=True)

        self._build_sidebar()
        self._build_topbar()
        self._build_content()

    def _build_sidebar(self):
        # Logo
        logo = tk.Frame(self.sidebar, bg=THEME["sidebar"])
        logo.pack(fill="x", padx=16, pady=(20, 10))
        logo_row = tk.Frame(logo, bg=THEME["sidebar"])
        logo_row.pack(anchor="w")
        icon_box = tk.Frame(logo_row, bg=THEME["accent"], width=42, height=42)
        icon_box.pack(side="left")
        icon_box.pack_propagate(False)
        tk.Label(icon_box, text="🔧", bg=THEME["accent"], fg="white",
                 font=_font(18)).pack(expand=True)
        title_box = tk.Frame(logo_row, bg=THEME["sidebar"])
        title_box.pack(side="left", padx=(10, 0))
        tk.Label(title_box, text="PC Hardware", bg=THEME["sidebar"], fg=THEME["text"],
                 font=_font(13, "bold")).pack(anchor="w")
        tk.Label(title_box, text="System Dashboard", bg=THEME["sidebar"], fg=THEME["muted"],
                 font=_font(9)).pack(anchor="w")

        # Divider
        tk.Frame(self.sidebar, bg=THEME["border"], height=1).pack(fill="x", padx=16, pady=(14, 10))

        # Nav items
        self.nav_items = [
            ("dashboard", "🏠", "Dashboard"),
            ("system",    "🖥️", "System & Motherboard"),
            ("cpu",       "🧠", "Processor (CPU)"),
            ("ram",       "🧮", "Memory (RAM)"),
            ("gpu",       "🎮", "Graphics (GPU)"),
            ("storage",   "💾", "Storage (SSD/HDD)"),
            ("network",   "🌐", "Network & Devices"),
            ("power",     "🔋", "Power / PSU"),
            ("upgrade",   "🚀", "Upgrade Guide"),
            ("history",   "🕘", "Scan History / Compare"),
        ]

        nav_frame = tk.Frame(self.sidebar, bg=THEME["sidebar"])
        nav_frame.pack(fill="x", padx=10, pady=4)

        for key, icon, label in self.nav_items:
            btn = tk.Button(
                nav_frame, text=f"  {icon}   {label}", anchor="w",
                bg=THEME["sidebar"], fg=THEME["muted"],
                activebackground=THEME["hover"], activeforeground=THEME["text"],
                bd=0, relief="flat", font=_font(10), padx=10, pady=10,
                cursor="hand2", command=lambda k=key: self.show_page(k)
            )
            btn.pack(fill="x", pady=2)
            btn.bind("<Enter>", lambda e, k=key: self._on_nav_enter(k))
            btn.bind("<Leave>", lambda e, k=key: self._on_nav_leave(k))
            self.nav_buttons[key] = btn

        # Bottom info
        tk.Frame(self.sidebar, bg=THEME["border"], height=1).pack(fill="x", padx=16, pady=(14, 10), side="bottom")
        self.sidebar_footer = tk.Label(
            self.sidebar, text=f"v{APP_VERSION}", bg=THEME["sidebar"], fg=THEME["muted"],
            font=_font(8), justify="left", anchor="w"
        )
        self.sidebar_footer.pack(fill="x", padx=16, pady=(0, 16), side="bottom")

        self._refresh_nav_styles()

    def _on_nav_enter(self, key):
        if key != self.current_page:
            self.nav_buttons[key].configure(bg=THEME["hover"], fg=THEME["text"])

    def _on_nav_leave(self, key):
        if key != self.current_page:
            self.nav_buttons[key].configure(bg=THEME["sidebar"], fg=THEME["muted"])

    def _refresh_nav_styles(self):
        for key, btn in self.nav_buttons.items():
            if key == self.current_page:
                btn.configure(bg=THEME["active"], fg=THEME["text"], font=_font(10, "bold"))
            else:
                btn.configure(bg=THEME["sidebar"], fg=THEME["muted"], font=_font(10))

    def _build_topbar(self):
        bar = tk.Frame(self.main, bg=THEME["bg2"], height=96)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        # Left: page title
        left = tk.Frame(bar, bg=THEME["bg2"])
        left.pack(side="left", fill="y", padx=20)
        self.page_title_lbl = tk.Label(left, text="🏠  Dashboard", bg=THEME["bg2"], fg=THEME["text"],
                                       font=_font(16, "bold"))
        self.page_title_lbl.pack(anchor="w", pady=(14, 0))
        self.page_sub_lbl = tk.Label(left, text="Apne PC ki complete hardware details",
                                     bg=THEME["bg2"], fg=THEME["muted"], font=_font(9))
        self.page_sub_lbl.pack(anchor="w")

        # Right: actions (two rows)
        right = tk.Frame(bar, bg=THEME["bg2"])
        right.pack(side="right", fill="both", padx=12, pady=8)

        row1 = tk.Frame(right, bg=THEME["bg2"])
        row1.pack(anchor="e", pady=(0, 4))
        row2 = tk.Frame(right, bg=THEME["bg2"])
        row2.pack(anchor="e")

        # Search
        search_wrap = tk.Frame(row1, bg=THEME["input"], highlightbackground=THEME["border"], highlightthickness=1)
        search_wrap.pack(side="left", padx=4)
        tk.Label(search_wrap, text="🔍", bg=THEME["input"], fg=THEME["muted"], font=_font(9)).pack(side="left", padx=(8, 2))
        self.search_entry = tk.Entry(search_wrap, textvariable=self.search_var, width=26,
                                     bg=THEME["input"], fg=THEME["text"], insertbackground=THEME["text"],
                                     bd=0, relief="flat", font=_font(9))
        self.search_entry.pack(side="left", padx=(0, 8), pady=6)
        # avoid duplicate traces on rebuild
        try:
            if self._search_trace_id:
                self.search_var.trace_remove("write", self._search_trace_id)
        except Exception:
            pass
        self._search_trace_id = self.search_var.trace_add("write", lambda *_: self.apply_search_filter())

        self.btn_theme = self._make_top_btn(row1, "🌓  Theme", self.toggle_theme, primary=False)
        self.btn_theme.pack(side="left", padx=4)
        self.btn_copy = self._make_top_btn(row1, "📋  Copy Summary", self.copy_summary, primary=False)
        self.btn_copy.pack(side="left", padx=4)
        self.btn_rescan = self._make_top_btn(row1, "🔄  Rescan", self.start_scan, primary=False)
        self.btn_rescan.pack(side="left", padx=4)

        self.btn_save_txt = self._make_top_btn(row2, "💾  Save TXT", self.save_txt_as, primary=False)
        self.btn_save_txt.pack(side="left", padx=4)
        self.btn_save_html = self._make_top_btn(row2, "🌐  Save HTML", self.save_html_as, primary=True)
        self.btn_save_html.pack(side="left", padx=4)
        self.btn_save_json = self._make_top_btn(row2, "🧾  Save JSON", self.save_json_as, primary=False)
        self.btn_save_json.pack(side="left", padx=4)
        self.btn_save_both = self._make_top_btn(row2, "📦  Save All", self.save_both_quick, primary=False)
        self.btn_save_both.pack(side="left", padx=4)
        self.btn_open_html = self._make_top_btn(row2, "↗  Open in Browser", self.open_html_in_browser, primary=False)
        self.btn_open_html.pack(side="left", padx=4)

        # Separator line under topbar
        tk.Frame(self.main, bg=THEME["border"], height=1).pack(fill="x")

    def _make_top_btn(self, parent, text, command, primary=False):
        bg = THEME["accent"] if primary else "#1f2a44"
        fg = "white" if primary else THEME["text"]
        abg = "#5a7af0" if primary else THEME["hover"]
        b = tk.Button(parent, text=text, command=command,
                      bg=bg, fg=fg, activebackground=abg, activeforeground="white",
                      bd=0, relief="flat", font=_font(9, "bold"), padx=14, pady=8,
                      cursor="hand2")
        return b

    def _build_content(self):
        # Status bar at bottom
        self.status_bar = tk.Frame(self.main, bg=THEME["bg2"], height=30)
        self.status_bar.pack(side="bottom", fill="x")
        self.status_bar.pack_propagate(False)
        tk.Frame(self.main, bg=THEME["border"], height=1).pack(side="bottom", fill="x")

        self.status_lbl = tk.Label(self.status_bar, text="Ready.", bg=THEME["bg2"],
                                   fg=THEME["muted"], font=_font(9), anchor="w", padx=12)
        self.status_lbl.pack(side="left", fill="y")

        self.admin_lbl = tk.Label(self.status_bar,
                                  text=("🔐 Admin: FULL ACCESS" if self.admin else "🔐 Admin: LIMITED (some details may be missing)"),
                                  bg=THEME["bg2"],
                                  fg=THEME["green"] if self.admin else THEME["orange"],
                                  font=_font(9, "bold"), anchor="e", padx=12)
        self.admin_lbl.pack(side="right", fill="y")

        # Scrollable content area
        self.scroll = ScrollableFrame(self.main, bg=THEME["bg"])
        self.scroll.pack(fill="both", expand=True)

        self.content = self.scroll.inner
        # page container
        self.page_frame = tk.Frame(self.content, bg=THEME["bg"])
        self.page_frame.pack(fill="both", expand=True, padx=22, pady=18)

    # ── STATUS / SCAN ─────────────────────────────────────────
    def set_status(self, msg):
        self.status_lbl.configure(text=msg)
        self.root.update_idletasks()

    def start_scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.scan_error = None
        self.btn_rescan.configure(state="disabled", text="⏳  Scanning...")
        self.set_status("Hardware scan ho raha hai... (10-40 sec)")
        self._show_loading()
        t = threading.Thread(target=self._scan_worker, daemon=True)
        t.start()

    def _scan_worker(self):
        try:
            t0 = time.time()
            if os.name != "nt":
                # Demo/fallback on non-Windows: return empty structure
                raw, err = {}, "Ye tool sirf Windows par full data deta hai. (Non-Windows environment detected)"
            else:
                raw, err = collect_raw()
            info = build_info(raw, self.admin)
            dur = time.time() - t0
            info["_scan_duration_s"] = round(dur, 2)
            # attach scan note
            if err:
                info["_scan_error"] = err
            else:
                info["_scan_error"] = None
            self.root.after(0, lambda: self._scan_done(info, err, dur))
        except Exception as e:
            tb = traceback.format_exc()
            self.root.after(0, lambda: self._scan_failed(str(e), tb))

    def _scan_done(self, info, err, duration_s=None):
        self.info = info
        self.scan_error = err
        self.scanning = False
        self.scan_duration_s = duration_s
        self.btn_rescan.configure(state="normal", text="🔄  Rescan")
        ts = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
        dur_txt = f" ({duration_s:.1f}s)" if duration_s else ""
        if err:
            self.set_status(f"Scan complete{dur_txt} (with warning). {ts}  —  Save TXT/HTML/JSON se report export karein.")
        else:
            self.set_status(f"Scan complete{dur_txt}. {ts}  —  Save TXT/HTML/JSON se report export karein.")
        # Save history automatically
        try:
            save_scan_history(info)
        except Exception:
            pass
        self.history_items = list_scan_history(limit=50)
        # Update sidebar footer
        self._refresh_sidebar_footer()
        self.show_page(self.current_page)

    def _scan_failed(self, msg, tb):
        self.scanning = False
        self.btn_rescan.configure(state="normal", text="🔄  Rescan")
        self.set_status(f"Scan failed: {msg}")
        self._clear_page()
        card, body = make_card(self.page_frame, "Scan Error", "❌")
        card.pack(fill="x", pady=8)
        tk.Label(body, text="Hardware scan mein error aaya:", bg=THEME["card"], fg=THEME["red"],
                 font=_font(11, "bold")).pack(anchor="w", pady=(4, 6))
        tk.Label(body, text=msg, bg=THEME["card"], fg=THEME["text"],
                 font=_font(10), wraplength=900, justify="left").pack(anchor="w", pady=4)
        tk.Label(body, text=tb[-1500:], bg=THEME["card"], fg=THEME["muted"],
                 font=("Consolas", 9), wraplength=900, justify="left").pack(anchor="w", pady=8)

    def _show_loading(self):
        self._clear_page()
        wrap = tk.Frame(self.page_frame, bg=THEME["bg"])
        wrap.pack(fill="both", expand=True, pady=40)

        # outer 3D-like card
        shadow = tk.Frame(wrap, bg="#050814")
        shadow.pack(pady=10)
        card = tk.Frame(shadow, bg=THEME["card"], highlightbackground=THEME["accent"], highlightthickness=2)
        card.pack(padx=3, pady=3)

        inner = tk.Frame(card, bg=THEME["card"])
        inner.pack(padx=46, pady=34)

        # Animated ring canvas
        ring_frame = tk.Frame(inner, bg=THEME["card"])
        ring_frame.pack(pady=(0, 8))
        self._ring_canvas = tk.Canvas(ring_frame, width=160, height=160, bg=THEME["card"], highlightthickness=0, bd=0)
        self._ring_canvas.pack()
        self._ring_angle = 0
        self._ring_phase = 0

        tk.Label(inner, text="Scanning Your PC Hardware", bg=THEME["card"], fg=THEME["text"],
                 font=_font(20, "bold")).pack(pady=(6, 4))
        tk.Label(inner, text="PowerShell + WMI/CIM se full hardware details collect ho rahi hain...",
                 bg=THEME["card"], fg=THEME["muted"], font=_font(10), justify="center").pack(pady=(0, 14))

        # Percentage + stage
        self._loading_pct = tk.Label(inner, text="0%", bg=THEME["card"], fg=THEME["accent2"],
                                     font=_font(28, "bold"))
        self._loading_pct.pack()

        self._loading_stage = tk.Label(inner, text="Initializing scan...", bg=THEME["card"], fg=THEME["text"],
                                       font=_font(11, "bold"))
        self._loading_stage.pack(pady=(6, 10))

        # Progress bar (custom canvas for nicer look)
        bar_outer = tk.Frame(inner, bg=THEME["border"])
        bar_outer.pack(pady=8)
        self._prog_canvas = tk.Canvas(bar_outer, width=520, height=18, bg="#0a1228",
                                      highlightthickness=0, bd=0)
        self._prog_canvas.pack(padx=2, pady=2)
        self._prog_value = 0.0
        self._prog_target = 8.0

        # Stage checklist
        self._stage_frame = tk.Frame(inner, bg=THEME["card"])
        self._stage_frame.pack(pady=(12, 0), fill="x")
        self._stages = [
            ("Initializing", 5),
            ("Collecting system info", 20),
            ("Scanning CPU / RAM / GPU", 45),
            ("Scanning storage / network", 68),
            ("Building dashboard", 85),
            ("Finalizing", 95),
        ]
        self._stage_labels = []
        for name, _thr in self._stages:
            row = tk.Frame(self._stage_frame, bg=THEME["card"])
            row.pack(fill="x", pady=2)
            dot = tk.Label(row, text="○", bg=THEME["card"], fg=THEME["muted"], font=_font(10))
            dot.pack(side="left")
            lbl = tk.Label(row, text=name, bg=THEME["card"], fg=THEME["muted"], font=_font(9))
            lbl.pack(side="left", padx=(8, 0))
            self._stage_labels.append((dot, lbl, name))

        self._loading_tip = tk.Label(inner, text="Tip: Admin mode me zyada complete hardware details milti hain.",
                                     bg=THEME["card"], fg=THEME["muted"], font=_font(9, "italic"))
        self._loading_tip.pack(pady=(16, 0))

        self._animate_loading()

    def _animate_loading(self):
        # Always reschedule first-safe guard: if widgets are gone, stop.
        if not getattr(self, "scanning", False):
            try:
                self._prog_value = 100
                self._draw_loading_progress(100)
                self._loading_pct.configure(text="100%")
                self._loading_stage.configure(text="Scan complete! Building dashboard...")
                self._draw_ring(100)
            except Exception:
                pass
            return
        try:
            # advance progress slowly toward 96% while background scan is running
            if self._prog_value < 18:
                self._prog_value += 1.2
            elif self._prog_value < 40:
                self._prog_value += 0.8
            elif self._prog_value < 65:
                self._prog_value += 0.45
            elif self._prog_value < 82:
                self._prog_value += 0.22
            elif self._prog_value < 92:
                self._prog_value += 0.08
            elif self._prog_value < 96:
                self._prog_value += 0.02

            pct = min(96, max(0, self._prog_value))
            self._draw_loading_progress(pct)
            self._draw_ring(pct)
            self._loading_pct.configure(text=f"{int(pct)}%")

            # stage text + checklist
            active = self._stages[0][0]
            for name, thr in self._stages:
                if pct >= thr:
                    active = name
            # add animated dots so user sees movement even when percent changes slowly
            tick = int(time.time() * 2) % 4
            dots = "." * tick
            self._loading_stage.configure(text=f"{active}{dots}")

            for i, (name, thr) in enumerate(self._stages):
                if i < len(self._stage_labels):
                    dot, lbl, _n = self._stage_labels[i]
                    next_thr = self._stages[i + 1][1] if i + 1 < len(self._stages) else 101
                    if pct >= next_thr:
                        dot.configure(text="●", fg=THEME["green"])
                        lbl.configure(fg=THEME["green"])
                    elif pct >= thr:
                        # active stage: pulse
                        pulse = ["◉", "◎", "◉", "◎"][tick]
                        dot.configure(text=pulse, fg=THEME["accent2"])
                        lbl.configure(fg=THEME["text"])
                    else:
                        dot.configure(text="○", fg=THEME["muted"])
                        lbl.configure(fg=THEME["muted"])
        except Exception:
            # Never let a drawing error freeze the animation loop
            pass
        finally:
            try:
                self.root.after(120, self._animate_loading)
            except Exception:
                pass

    def _draw_loading_progress(self, pct):
        try:
            c = self._prog_canvas
            w = int(c["width"])
            h = int(c["height"])
            c.delete("all")
            # background
            c.create_rectangle(0, 0, w, h, fill="#0a1228", outline="")
            # fill
            fill_w = int(w * max(0, min(100, pct)) / 100.0)
            if fill_w > 0:
                # gradient-like stripes
                c.create_rectangle(0, 0, fill_w, h, fill=THEME["accent"], outline="")
                c.create_rectangle(0, 0, fill_w, h//2, fill="#7f9bff", outline="")
                # moving shine
                shine = (int(time.time() * 120) % max(1, w))
                for sx in range(-40, fill_w, 80):
                    x = (sx + shine) % max(1, fill_w + 40) - 20
                    c.create_rectangle(x, 0, x+18, h, fill="#a8c0ff", outline="")
            # border gloss
            c.create_rectangle(0, 0, w-1, h-1, outline="#33406a")
            # percentage text
            c.create_text(w//2, h//2, text=f"{int(pct)}%", fill="white", font=_font(9, "bold"))
        except Exception:
            pass

    def _draw_ring(self, pct):
        try:
            c = self._ring_canvas
            size = 160
            c.delete("all")
            pad = 12
            x0, y0, x1, y1 = pad, pad, size-pad, size-pad
            # outer shadow ring (3D-ish)
            c.create_oval(x0+3, y0+5, x1+3, y1+5, outline="#050912", width=16)
            # base ring
            c.create_oval(x0, y0, x1, y1, outline="#1f2a4a", width=14)
            # progress arc
            extent = -(max(0, min(100, pct)) / 100.0) * 360.0
            c.create_arc(x0, y0, x1, y1, start=90, extent=extent, style="arc",
                         outline=THEME["accent2"], width=14)
            # spinning accent arcs (motion)
            self._ring_angle = (getattr(self, "_ring_angle", 0) - 18) % 360
            c.create_arc(x0, y0, x1, y1, start=self._ring_angle, extent=50, style="arc",
                         outline=THEME["accent"], width=6)
            c.create_arc(x0, y0, x1, y1, start=(self._ring_angle + 180) % 360, extent=20, style="arc",
                         outline="#8fd3ff", width=4)
            # inner circle
            inset = 26
            c.create_oval(x0+inset, y0+inset, x1-inset, y1-inset, fill=THEME["bg2"], outline=THEME["border"], width=2)
            # center text
            c.create_text(size//2, size//2 - 8, text=f"{int(pct)}%", fill=THEME["text"], font=_font(22, "bold"))
            tick = int(time.time() * 2) % 4
            c.create_text(size//2, size//2 + 18, text="SCANNING" + "." * tick, fill=THEME["muted"], font=_font(8, "bold"))
        except Exception:
            pass

    # ── SEARCH / FILTER ───────────────────────────────────────
    def apply_search_filter(self):
        global CURRENT_FILTER
        if getattr(self, "_suppress_search_trace", False):
            return
        CURRENT_FILTER = self.search_var.get().strip()
        if self.info is None or self.scanning:
            return
        # Re-render current page but keep search focus
        try:
            cursor = self.search_entry.index(tk.INSERT)
        except Exception:
            cursor = None
        self._suppress_search_trace = True
        try:
            self.show_page(self.current_page, preserve_search_focus=True, cursor_pos=cursor)
        finally:
            self._suppress_search_trace = False

    # ── NAV / PAGE RENDER ─────────────────────────────────────
    def _clear_page(self, scroll_top=True):
        for w in self.page_frame.winfo_children():
            w.destroy()
        if scroll_top:
            self.scroll.scroll_to_top()

    def show_page(self, key, preserve_search_focus=False, cursor_pos=None):
        global CURRENT_FILTER
        self.current_page = key
        CURRENT_FILTER = self.search_var.get().strip() if hasattr(self, "search_var") else ""
        self._refresh_nav_styles()
        # Update title
        name = next((label for k, _, label in self.nav_items if k == key), key)
        icon = next((ic for k, ic, _ in self.nav_items if k == key), "")
        self.page_title_lbl.configure(text=f"{icon}  {name}")
        subtitles = {
            "dashboard": "Apne PC ki complete hardware details - ek nazar mein",
            "system": "Operating system, computer, motherboard aur BIOS details",
            "cpu": "Processor ki full details",
            "ram": "Installed RAM, slots aur usage",
            "gpu": "Graphics card / GPU details",
            "storage": "SSD/HDD disks aur partitions",
            "network": "Network adapters, audio, USB aur slots",
            "power": "Battery aur PSU info",
            "upgrade": "Upgrade suggestions aur checklist",
            "history": "Pichhle scans dekhein aur current scan se compare karein",
        }
        self.page_sub_lbl.configure(text=subtitles.get(key, ""))

        if self.info is None and key != "history":
            if self.scanning:
                self._show_loading()
            else:
                self._clear_page()
                card, body = make_card(self.page_frame, "No Data", "ℹ️")
                card.pack(fill="x", pady=10)
                tk.Label(body, text="Abhi tak scan nahi hua. 'Rescan' button dabayein.",
                         bg=THEME["card"], fg=THEME["muted"], font=_font(11)).pack(anchor="w")
            return

        # For history page, allow rendering even without current info (but we still prefer it)
        if key == "history":
            self._clear_page(scroll_top=not preserve_search_focus)
            try:
                self.render_history()
            except Exception as e:
                card, body = make_card(self.page_frame, "Render Error", "❌")
                card.pack(fill="x")
                tk.Label(body, text=str(e), bg=THEME["card"], fg=THEME["red"],
                         font=_font(10), wraplength=900, justify="left").pack(anchor="w")
            if preserve_search_focus:
                try:
                    self.search_entry.focus_set()
                    if cursor_pos is not None:
                        self.search_entry.icursor(cursor_pos)
                except Exception:
                    pass
            return

        self._clear_page(scroll_top=not preserve_search_focus)
        try:
            renderer = getattr(self, f"render_{key}", None)
            if renderer:
                renderer()
            else:
                self.render_dashboard()
        except Exception as e:
            card, body = make_card(self.page_frame, "Render Error", "❌")
            card.pack(fill="x")
            tk.Label(body, text=str(e), bg=THEME["card"], fg=THEME["red"],
                     font=_font(10), wraplength=900, justify="left").pack(anchor="w")
            tk.Label(body, text=traceback.format_exc()[-1200:], bg=THEME["card"], fg=THEME["muted"],
                     font=("Consolas", 8), wraplength=900, justify="left").pack(anchor="w", pady=(8, 0))

        if preserve_search_focus:
            try:
                self.search_entry.focus_set()
                if cursor_pos is not None:
                    self.search_entry.icursor(cursor_pos)
            except Exception:
                pass

    # ── PAGE: DASHBOARD ───────────────────────────────────────
    def render_dashboard(self):
        info = self.info
        meta = info.get("meta", {})
        os_ = info.get("os", {})
        sys_ = info.get("system", {})
        mb = info.get("motherboard", {})
        cpu = (info.get("cpu") or [{}])[0]
        gpus = info.get("gpu") or []
        ram = info.get("ram") or {}
        rs = ram.get("summary", {})
        disks = info.get("disks") or []
        vols = info.get("volumes") or []

        # Scan warning banner if any
        if info.get("_scan_error"):
            warn = tk.Frame(self.page_frame, bg=THEME["warn_bg"], highlightbackground=THEME["orange"], highlightthickness=1)
            warn.pack(fill="x", pady=(0, 12))
            tk.Label(warn, text=f"⚠️  {info['_scan_error']}", bg=THEME["warn_bg"], fg=THEME["warn_fg"],
                     font=_font(9), wraplength=1000, justify="left", padx=12, pady=10).pack(anchor="w")

        # Hero
        hero = tk.Frame(self.page_frame, bg=THEME["hero"], highlightbackground=THEME["hero_border"], highlightthickness=1)
        hero.pack(fill="x", pady=(0, 14))
        hero_inner = tk.Frame(hero, bg=THEME["hero"])
        hero_inner.pack(fill="x", padx=22, pady=18)

        left = tk.Frame(hero_inner, bg=THEME["hero"])
        left.pack(side="left", fill="both", expand=True)

        tk.Label(left, text=f"💻  {meta.get('Computer Name', 'PC')}",
                 bg=THEME["hero"], fg=THEME["text"], font=_font(22, "bold")).pack(anchor="w")
        tk.Label(left, text=f"{sys_.get('Manufacturer','')}  {sys_.get('Model','')}  •  {sys_.get('Device Type','')} ({sys_.get('Chassis','')})",
                 bg=THEME["hero"], fg=THEME["muted"], font=_font(10)).pack(anchor="w", pady=(4, 10))

        chips = tk.Frame(left, bg=THEME["hero"])
        chips.pack(anchor="w")
        admin_ok = str(meta.get("Admin Access", "")).startswith("YES")
        self._chip(chips, f"🕒  {meta.get('Generated','')}")
        self._chip(chips, f"🔐  Admin: {meta.get('Admin Access','')}", ok=admin_ok, warn=not admin_ok)
        self._chip(chips, f"👤  {meta.get('User','')}")
        self._chip(chips, f"🪟  {os_.get('OS Name','')}")
        if meta.get("Local IP(s)") and meta.get("Local IP(s)") != "N/A":
            self._chip(chips, f"🌐  {meta.get('Local IP(s)')}")
        if self.scan_duration_s:
            self._chip(chips, f"⚡  Scan: {self.scan_duration_s:.1f}s", ok=True)

        # Donuts on right
        right = tk.Frame(hero_inner, bg=THEME["hero"])
        right.pack(side="right", padx=(10, 0))
        make_donut(right, ram.get("_used_pct", 0), "RAM Used", size=130, bg=THEME["hero"]).pack(side="left", padx=10)
        sys_drive = os_.get("System Drive")
        sys_vol = next((v for v in vols if v.get("Drive") == sys_drive), None)
        if sys_vol:
            make_donut(right, sys_vol.get("_pct", 0), f"{sys_vol.get('Drive','C:')} Used", size=130, bg=THEME["hero"]).pack(side="left", padx=10)

        # Health snapshot
        good_c, warn_c, info_c, _ = health_summary(info)
        health_row = tk.Frame(self.page_frame, bg=THEME["bg"])
        health_row.pack(fill="x", pady=(0, 10))
        hcard = tk.Frame(health_row, bg=THEME["card"], highlightbackground=THEME["border"], highlightthickness=1)
        hcard.pack(fill="x")
        hinner = tk.Frame(hcard, bg=THEME["card"])
        hinner.pack(fill="x", padx=16, pady=10)
        tk.Label(hinner, text="Health Snapshot:", bg=THEME["card"], fg=THEME["text"],
                 font=_font(10, "bold")).pack(side="left")
        def _hchip(txt, fg):
            tk.Label(hinner, text=f" {txt} ", bg=THEME["chip_bg"], fg=fg,
                     font=_font(9, "bold"), padx=8, pady=4).pack(side="left", padx=6)
        _hchip(f"✅ {good_c} Good", THEME["green"])
        _hchip(f"⚠️ {warn_c} Warnings", THEME["orange"])
        _hchip(f"💡 {info_c} Tips", THEME["accent2"])
        # quick actions
        act = tk.Frame(hinner, bg=THEME["card"])
        act.pack(side="right")
        tk.Button(act, text="📋 Copy Summary", command=self.copy_summary,
                  bg="#24345f", fg=THEME["text"], activebackground=THEME["hover"], activeforeground="white",
                  bd=0, relief="flat", font=_font(9, "bold"), padx=10, pady=6, cursor="hand2").pack(side="left", padx=4)
        tk.Button(act, text="🧾 Save JSON", command=self.save_json_as,
                  bg="#24345f", fg=THEME["text"], activebackground=THEME["hover"], activeforeground="white",
                  bd=0, relief="flat", font=_font(9, "bold"), padx=10, pady=6, cursor="hand2").pack(side="left", padx=4)
        tk.Button(act, text="🕘 History / Compare", command=lambda: self.show_page("history"),
                  bg="#24345f", fg=THEME["text"], activebackground=THEME["hover"], activeforeground="white",
                  bd=0, relief="flat", font=_font(9, "bold"), padx=10, pady=6, cursor="hand2").pack(side="left", padx=4)

        # Stat cards
        total_gb = sum(d.get("_size_gb", 0) for d in disks)
        ssd_count = sum(1 for d in disks if d.get("_type") == "SSD")
        hdd_count = sum(1 for d in disks if d.get("_type") == "HDD")
        gpu_names = " + ".join(g.get("GPU Name", "N/A") for g in gpus) or "N/A"
        gpu_sub = " | ".join(f"{g.get('VRAM','')} • {g.get('GPU Type','')}" for g in gpus) or "N/A"

        stats = [
            ("🧠", "Processor (CPU)", cpu.get("Processor Name", "N/A"),
             f"{cpu.get('Cores','?')} Cores / {cpu.get('Threads','?')} Threads  •  {cpu.get('Max Clock','')}", "#6c8cff", "cpu"),
            ("🧮", "Memory (RAM)", rs.get("Total Installed", "N/A"),
             f"{rs.get('Memory Type','')}  •  {rs.get('Speed','')}  •  Slots: {rs.get('Slots Used','')}", "#22c55e", "ram"),
            ("🎮", "Graphics (GPU)", gpu_names, gpu_sub, "#f43f5e", "gpu"),
            ("💾", "Storage", self._size_fmt(total_gb),
             f"{len(disks)} Disk(s)  •  {ssd_count} SSD  •  {hdd_count} HDD", "#06b6d4", "storage"),
            ("🧩", "Motherboard", mb.get("Product / Model", "N/A"),
             f"{mb.get('Manufacturer','')}  •  BIOS {info.get('bios',{}).get('BIOS Version','')}", "#a855f7", "system"),
            ("🪟", "Operating System", os_.get("OS Name", "N/A"),
             f"Build {os_.get('Build','')}  •  {os_.get('Architecture','')}", "#3b82f6", "system"),
        ]

        grid = tk.Frame(self.page_frame, bg=THEME["bg"])
        grid.pack(fill="x", pady=(0, 6))
        for c in range(3):
            grid.grid_columnconfigure(c, weight=1, uniform="stats")

        for i, (icon, title, value, sub, color, target) in enumerate(stats):
            r, c = divmod(i, 3)
            cell = tk.Frame(grid, bg=THEME["bg"])
            cell.grid(row=r, column=c, sticky="nsew", padx=6, pady=6)
            self._stat_card(cell, icon, title, value, sub, color, target).pack(fill="both", expand=True)

        # Bottom row: Storage overview + RAM slots
        bottom = tk.Frame(self.page_frame, bg=THEME["bg"])
        bottom.pack(fill="x", pady=6)
        bottom.grid_columnconfigure(0, weight=3, uniform="bottom")
        bottom.grid_columnconfigure(1, weight=2, uniform="bottom")

        left_col = tk.Frame(bottom, bg=THEME["bg"])
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right_col = tk.Frame(bottom, bg=THEME["bg"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        # Storage overview card
        scard, sbody = make_card(left_col, "Storage Overview (SSD / HDD)", "💾",
            on_copy=lambda: self._copy_text(_fmt_rows_text(disks) + "\n\n" + _fmt_rows_text(vols), "Storage details copied."))
        scard.pack(fill="both", expand=True)
        self._render_disk_cards(sbody, disks)
        if vols:
            tk.Frame(sbody, bg=THEME["border"], height=1).pack(fill="x", pady=10)
            self._render_volume_bars(sbody, vols)

        # RAM slots card
        rcard, rbody = make_card(right_col, "RAM Slots", "🧮",
            on_copy=lambda: self._copy_text(_fmt_kv_text(ram.get("summary", {})) + "\n\n" + _fmt_rows_text(ram.get("modules") or []), "RAM details copied."))
        rcard.pack(fill="both", expand=True)
        self._render_ram_slots(rbody, ram)
        tk.Frame(rbody, bg=THEME["border"], height=1).pack(fill="x", pady=10)
        kv_table(rbody, {
            "Total Installed": rs.get("Total Installed", "N/A"),
            "Type": rs.get("Memory Type", "N/A"),
            "Speed": rs.get("Speed", "N/A"),
            "Free Slots": rs.get("Free Slots", "N/A"),
            "Max Supported": rs.get("Max Supported (reported)", "N/A"),
        })

        # Quick summary + suggestions
        bottom2 = tk.Frame(self.page_frame, bg=THEME["bg"])
        bottom2.pack(fill="x", pady=6)
        bottom2.grid_columnconfigure(0, weight=1, uniform="b2")
        bottom2.grid_columnconfigure(1, weight=1, uniform="b2")

        sum_col = tk.Frame(bottom2, bg=THEME["bg"])
        sum_col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        tip_col = tk.Frame(bottom2, bg=THEME["bg"])
        tip_col.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        sum_card, sum_body = make_card(sum_col, "Quick Specs Summary", "📋",
            on_copy=lambda: self._copy_text(_fmt_kv_text(info.get("summary", {})), "Summary copied."))
        sum_card.pack(fill="both", expand=True)
        kv_table(sum_body, info.get("summary", {}))

        tip_card, tip_body = make_card(tip_col, "Upgrade Suggestions (Top 5)", "🚀",
            on_copy=lambda: self._copy_text("\n".join([f"[{t.get('level','').upper()}] {t.get('text','')}" for t in (info.get('tips') or [])]), "Suggestions copied."))
        tip_card.pack(fill="both", expand=True)
        self._render_tips(tip_body, (info.get("tips") or [])[:5])
        btn = tk.Button(tip_body, text="Saare suggestions dekhein →", bg="#24345f", fg=THEME["text"],
                        activebackground=THEME["hover"], activeforeground="white",
                        bd=0, relief="flat", font=_font(9, "bold"), padx=12, pady=8, cursor="hand2",
                        command=lambda: self.show_page("upgrade"))
        btn.pack(anchor="w", pady=(10, 0))

    def _chip(self, parent, text, ok=False, warn=False):
        bg = "#1a3a2a" if ok else "#3a2a10" if warn else "#1e2948"
        fg = THEME["green"] if ok else THEME["orange"] if warn else THEME["muted"]
        lbl = tk.Label(parent, text=f" {text} ", bg=bg, fg=fg, font=_font(8, "bold"), padx=8, pady=4)
        lbl.pack(side="left", padx=(0, 8), pady=2)

    def _size_fmt(self, gb):
        if gb >= 1024:
            return f"{gb / 1024:.2f} TB"
        return f"{gb:.1f} GB"

    def _stat_card(self, parent, icon, title, value, sub, color, target_page):
        card = tk.Frame(parent, bg=THEME["card"], highlightbackground=THEME["border"], highlightthickness=1,
                        cursor="hand2")
        # color accent bar
        bar = tk.Frame(card, bg=color, height=4)
        bar.pack(fill="x")

        inner = tk.Frame(card, bg=THEME["card"])
        inner.pack(fill="both", expand=True, padx=18, pady=16)

        top = tk.Frame(inner, bg=THEME["card"])
        top.pack(fill="x")
        icon_box = tk.Frame(top, bg=color, width=42, height=42)
        icon_box.pack(side="left")
        icon_box.pack_propagate(False)
        tk.Label(icon_box, text=icon, bg=color, fg="white", font=_font(14)).pack(expand=True)
        tk.Label(top, text=title.upper(), bg=THEME["card"], fg=THEME["muted"],
                 font=_font(8, "bold")).pack(side="left", padx=(10, 0))

        val_lbl = tk.Label(inner, text=str(value), bg=THEME["card"], fg=THEME["text"],
                 font=_font(14, "bold"), wraplength=340, justify="left", anchor="w")
        val_lbl.pack(fill="x", pady=(12, 4))
        sub_lbl = tk.Label(inner, text=str(sub), bg=THEME["card"], fg=THEME["muted"],
                 font=_font(9), wraplength=320, justify="left", anchor="w")
        sub_lbl.pack(fill="x")

        hint = tk.Label(inner, text="Click: open  •  Right-click: copy", bg=THEME["card"], fg="#6f7aa0",
                        font=_font(7))
        hint.pack(anchor="w", pady=(8, 0))

        copy_txt = f"{title}: {value}\n{sub}"
        def _copy_card(_e=None, t=copy_txt):
            self._copy_text(t, f"{title} copied.")

        # Click to navigate
        for w in [card, inner, top, bar]:
            w.bind("<Button-1>", lambda e, p=target_page: self.show_page(p))
            w.bind("<Button-3>", _copy_card)
        # also bind children labels
        def bind_children(widget, page):
            for child in widget.winfo_children():
                child.bind("<Button-1>", lambda e, p=page: self.show_page(p))
                child.bind("<Button-3>", _copy_card)
                bind_children(child, page)
        bind_children(card, target_page)

        # hover
        def on_enter(e):
            card.configure(highlightbackground=color)
        def on_leave(e):
            card.configure(highlightbackground=THEME["border"])
        card.bind("<Enter>", on_enter)
        card.bind("<Leave>", on_leave)
        return card

    def _render_disk_cards(self, parent, disks):
        if not disks:
            tk.Label(parent, text="No disks found", bg=THEME["card"], fg=THEME["muted"],
                     font=_font(10, "italic")).pack(anchor="w")
            return
        for d in disks:
            dtype = d.get("_type", "Unknown")
            is_ssd = dtype == "SSD"
            is_hdd = dtype == "HDD"
            color = THEME["green"] if is_ssd else THEME["orange"] if is_hdd else THEME["muted"]
            bg_tint = "#10261a" if (is_ssd and self.theme_name == "dark") else "#2a2110" if (is_hdd and self.theme_name == "dark") else THEME["card2"]
            border_color = color

            row = tk.Frame(parent, bg=bg_tint, highlightbackground=border_color, highlightthickness=2)
            row.pack(fill="x", pady=8)

            inner = tk.Frame(row, bg=bg_tint)
            inner.pack(fill="x", padx=14, pady=12)

            # Left big type badge
            badge = tk.Frame(inner, bg=color, width=92, height=72)
            badge.pack(side="left")
            badge.pack_propagate(False)
            icon = "⚡" if is_ssd else "💿" if is_hdd else "❔"
            tk.Label(badge, text=icon, bg=color, fg="white", font=_font(18, "bold")).pack(pady=(8, 0))
            tk.Label(badge, text="SSD" if is_ssd else "HDD" if is_hdd else "DISK", bg=color, fg="white",
                     font=_font(12, "bold")).pack()

            # Middle info
            infof = tk.Frame(inner, bg=bg_tint)
            infof.pack(side="left", fill="x", expand=True, padx=(14, 10))
            tk.Label(infof, text=d.get("Model", "N/A"), bg=bg_tint, fg=THEME["text"],
                     font=_font(12, "bold"), anchor="w").pack(anchor="w")

            # big type line
            type_line = tk.Frame(infof, bg=bg_tint)
            type_line.pack(anchor="w", pady=(6, 4))
            tk.Label(type_line, text=f" {d.get('Drive Type','')} ", bg=color, fg="white",
                     font=_font(10, "bold"), padx=10, pady=4).pack(side="left")
            tk.Label(type_line, text=f"  {d.get('Capacity','N/A')}", bg=bg_tint, fg=THEME["text"],
                     font=_font(11, "bold")).pack(side="left", padx=(8, 0))
            tk.Label(type_line, text=f"   •   {d.get('Interface/Bus','N/A')}", bg=bg_tint, fg=THEME["muted"],
                     font=_font(10)).pack(side="left")

            meta_line = f"Health: {d.get('Health','N/A')}   •   Partitions: {d.get('Partitions','N/A')}   •   Serial: {d.get('Serial Number','N/A')}"
            tk.Label(infof, text=meta_line, bg=bg_tint, fg=THEME["muted"],
                     font=_font(9), anchor="w", wraplength=760, justify="left").pack(anchor="w", pady=(2, 0))

            # Right copy button
            btns = tk.Frame(inner, bg=bg_tint)
            btns.pack(side="right", padx=4)
            def _copy_disk(disk=d):
                txt = "\n".join([f"{k}: {v}" for k, v in disk.items() if not str(k).startswith("_")])
                self._copy_text(txt, "Disk details copied.")
            tk.Button(btns, text="📋 Copy", command=_copy_disk,
                      bg=THEME["card"], fg=THEME["text"], activebackground=THEME["hover"],
                      bd=0, relief="flat", font=_font(9, "bold"), padx=10, pady=6, cursor="hand2").pack()

    def _render_volume_bars(self, parent, vols):
        for v in vols:
            row = tk.Frame(parent, bg=THEME["card"])
            row.pack(fill="x", pady=6)
            top = tk.Frame(row, bg=THEME["card"])
            top.pack(fill="x")
            name = f"{v.get('Drive','')}  {v.get('Label','') if v.get('Label') != 'N/A' else ''}".strip()
            tk.Label(top, text=f"💽  {name}", bg=THEME["card"], fg=THEME["text"],
                     font=_font(9, "bold")).pack(side="left")
            tk.Label(top, text=f"{v.get('Used','')} / {v.get('Total','')}  ({v.get('Used %','')})",
                     bg=THEME["card"], fg=THEME["muted"], font=_font(9)).pack(side="right")

            # bar (animated)
            pct = float(v.get("_pct", 0) or 0)
            bar_frame = tk.Frame(row, bg=THEME["card"])
            bar_frame.pack(fill="x", pady=(5, 2))
            bar_canvas = tk.Canvas(bar_frame, height=14, bg="#2a3457", highlightthickness=0, bd=0)
            bar_canvas.pack(fill="x")
            color = THEME["red"] if pct >= 90 else THEME["orange"] if pct >= 75 else THEME["green"]
            state = {"cur": 0.0, "w": 1}

            def _paint(c=bar_canvas, col=color, st=state, target=pct):
                try:
                    if not c.winfo_exists():
                        return
                    w = max(1, int(c.winfo_width()))
                    c.delete("all")
                    # base
                    c.create_rectangle(0, 0, w, 14, fill="#2a3457", outline="")
                    fw = int(w * max(0, min(100, st["cur"])) / 100.0)
                    if fw > 0:
                        c.create_rectangle(0, 0, fw, 14, fill=col, outline="")
                        # subtle top highlight
                        c.create_rectangle(0, 0, fw, 5, fill=col, outline="")
                    c.create_rectangle(0, 0, w-1, 13, outline="#3a4668")
                except Exception:
                    pass

            def _anim(c=bar_canvas, st=state, target=pct):
                try:
                    if not c.winfo_exists():
                        return
                    st["cur"] += max(1.0, (target - st["cur"]) * 0.2)
                    if st["cur"] >= target:
                        st["cur"] = target
                        _paint()
                        return
                    _paint()
                    c.after(20, _anim)
                except Exception:
                    pass

            def _on_cfg(ev, c=bar_canvas, st=state, target=pct):
                st["w"] = ev.width
                _paint()
            bar_canvas.bind("<Configure>", _on_cfg)
            bar_canvas.after(60, _anim)

            tk.Label(row, text=f"{v.get('Free','')} free  •  {v.get('File System','')}  •  {v.get('Disk Type','')}",
                     bg=THEME["card"], fg=THEME["muted"], font=_font(8)).pack(anchor="w")

    def _render_ram_slots(self, parent, ram):
        modules = ram.get("modules") or []
        total_slots = max(int(ram.get("_slots_total") or 0), len(modules))
        if total_slots == 0:
            tk.Label(parent, text="Slot info not available", bg=THEME["card"], fg=THEME["muted"],
                     font=_font(10, "italic")).pack(anchor="w")
            return
        grid = tk.Frame(parent, bg=THEME["card"])
        grid.pack(fill="x")
        cols = min(4, max(1, total_slots))
        for c in range(cols):
            grid.grid_columnconfigure(c, weight=1, uniform="slots")
        for i in range(total_slots):
            r, c = divmod(i, cols)
            slotf = tk.Frame(grid, bg=THEME["card2"], highlightbackground=THEME["border"], highlightthickness=1)
            slotf.grid(row=r, column=c, sticky="nsew", padx=5, pady=5)
            inner = tk.Frame(slotf, bg=THEME["card2"])
            inner.pack(fill="both", expand=True, padx=10, pady=10)
            mod = modules[i] if i < len(modules) else None
            # stick visual
            stick = tk.Canvas(inner, height=18, bg=THEME["card2"], highlightthickness=0, bd=0)
            stick.pack(fill="x", pady=(0, 8))
            def _draw_stick(ev, cv=stick, filled=mod is not None):
                w = ev.width
                cv.delete("all")
                if filled:
                    # green stick
                    for x in range(0, w, 14):
                        cv.create_rectangle(x, 2, min(x+10, w-2), 16, fill="#16a34a", outline="")
                    cv.create_rectangle(0, 16, w, 18, fill="#ca8a04", outline="")
                else:
                    for x in range(0, w, 14):
                        cv.create_rectangle(x, 2, min(x+10, w-2), 16, fill="", outline="#3a4568")
                    cv.create_rectangle(0, 16, w, 18, fill="#3a4568", outline="")
            stick.bind("<Configure>", _draw_stick)

            if mod:
                tk.Label(inner, text=mod.get("Capacity", "?"), bg=THEME["card2"], fg=THEME["text"],
                         font=_font(11, "bold")).pack()
                tk.Label(inner, text=f"{mod.get('Type','')} • {mod.get('Speed','')}", bg=THEME["card2"],
                         fg=THEME["muted"], font=_font(8)).pack()
                tk.Label(inner, text=mod.get("Slot", ""), bg=THEME["card2"], fg=THEME["muted"],
                         font=_font(8)).pack()
            else:
                tk.Label(inner, text="Empty", bg=THEME["card2"], fg=THEME["muted"],
                         font=_font(11, "bold")).pack()
                tk.Label(inner, text="Free Slot ✨", bg=THEME["card2"], fg="#6f7aa0",
                         font=_font(8)).pack()

    def _render_tips(self, parent, tips):
        if not tips:
            tk.Label(parent, text="No suggestions.", bg=THEME["card"], fg=THEME["muted"],
                     font=_font(10, "italic")).pack(anchor="w")
            return
        for t in tips:
            level = t.get("level", "info")
            color = THEME["green"] if level == "good" else THEME["orange"] if level == "warn" else THEME["accent"]
            bg = THEME["good_bg"] if level == "good" else THEME["warn_bg"] if level == "warn" else THEME["info_bg"]
            icon = "✅" if level == "good" else "⚠️" if level == "warn" else "💡"
            row = tk.Frame(parent, bg=bg, highlightbackground=color, highlightthickness=1)
            row.pack(fill="x", pady=4)
            inner = tk.Frame(row, bg=bg)
            inner.pack(fill="x", padx=10, pady=9)
            tk.Label(inner, text=icon, bg=bg, fg=color, font=_font(11)).pack(side="left", anchor="n")
            tk.Label(inner, text=t.get("text", ""), bg=bg, fg=THEME["text"],
                     font=_font(9), wraplength=760, justify="left", anchor="w").pack(side="left", padx=(10, 0), fill="x", expand=True)

    # ── PAGE: SYSTEM ──────────────────────────────────────────
    def render_system(self):
        info = self.info
        # OS + System
        row = tk.Frame(self.page_frame, bg=THEME["bg"])
        row.pack(fill="x", pady=6)
        row.grid_columnconfigure(0, weight=1, uniform="sys")
        row.grid_columnconfigure(1, weight=1, uniform="sys")

        c1 = tk.Frame(row, bg=THEME["bg"])
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        c2 = tk.Frame(row, bg=THEME["bg"])
        c2.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        card, body = make_card(c1, "Operating System", "🪟",
            on_copy=lambda: self._copy_text(_fmt_kv_text(info.get("os", {})), "OS details copied."))
        card.pack(fill="both", expand=True)
        kv_table(body, info.get("os", {}))

        card, body = make_card(c2, "Computer / System", "💻",
            on_copy=lambda: self._copy_text(_fmt_kv_text(info.get("system", {})), "System details copied."))
        card.pack(fill="both", expand=True)
        kv_table(body, info.get("system", {}))

        row2 = tk.Frame(self.page_frame, bg=THEME["bg"])
        row2.pack(fill="x", pady=6)
        row2.grid_columnconfigure(0, weight=1, uniform="sys2")
        row2.grid_columnconfigure(1, weight=1, uniform="sys2")

        c3 = tk.Frame(row2, bg=THEME["bg"])
        c3.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        c4 = tk.Frame(row2, bg=THEME["bg"])
        c4.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        card, body = make_card(c3, "Motherboard", "🧩",
            on_copy=lambda: self._copy_text(_fmt_kv_text(info.get("motherboard", {})), "Motherboard details copied."))
        card.pack(fill="both", expand=True)
        kv_table(body, info.get("motherboard", {}))

        card, body = make_card(c4, "BIOS / Firmware", "⚙️",
            on_copy=lambda: self._copy_text(_fmt_kv_text(info.get("bios", {})), "BIOS details copied."))
        card.pack(fill="both", expand=True)
        kv_table(body, info.get("bios", {}))

    # ── PAGE: CPU ─────────────────────────────────────────────
    def render_cpu(self):
        cpus = self.info.get("cpu") or []
        if not cpus:
            card, body = make_card(self.page_frame, "Processor", "🧠")
            card.pack(fill="x")
            tk.Label(body, text="No CPU data found.", bg=THEME["card"], fg=THEME["muted"],
                     font=_font(10, "italic")).pack(anchor="w")
            return
        for i, cpu in enumerate(cpus, 1):
            title = f"CPU #{i}" if len(cpus) > 1 else "Processor Details"
            card, body = make_card(self.page_frame, title, "🧠",
                on_copy=lambda c=cpu: self._copy_text(_fmt_kv_text(c), "CPU details copied."))
            card.pack(fill="x", pady=8)
            # Highlight top row
            name = cpu.get("Processor Name", "N/A")
            top = tk.Frame(body, bg="#1a2648", highlightbackground=THEME["accent"], highlightthickness=1)
            top.pack(fill="x", pady=(0, 10))
            tk.Label(top, text=name, bg="#1a2648", fg=THEME["text"],
                     font=_font(14, "bold"), padx=14, pady=12).pack(anchor="w")
            spec = f"{cpu.get('Cores','?')} Cores  •  {cpu.get('Threads','?')} Threads  •  Max {cpu.get('Max Clock','')}  •  Socket {cpu.get('Socket','')}"
            tk.Label(top, text=spec, bg="#1a2648", fg=THEME["muted"],
                     font=_font(10), padx=14, pady=(0, 12)).pack(anchor="w")
            kv_table(body, cpu)

    # ── PAGE: RAM ─────────────────────────────────────────────
    def render_ram(self):
        ram = self.info.get("ram") or {}
        rs = ram.get("summary", {})

        row = tk.Frame(self.page_frame, bg=THEME["bg"])
        row.pack(fill="x", pady=6)
        row.grid_columnconfigure(0, weight=1, uniform="ram")
        row.grid_columnconfigure(1, weight=1, uniform="ram")

        c1 = tk.Frame(row, bg=THEME["bg"])
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        c2 = tk.Frame(row, bg=THEME["bg"])
        c2.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        card, body = make_card(c1, "Memory Summary", "🧮",
            on_copy=lambda: self._copy_text(_fmt_kv_text(rs), "RAM summary copied."))
        card.pack(fill="both", expand=True)
        kv_table(body, rs)

        card, body = make_card(c2, "RAM Usage / Slots (Visual)", "🧷",
            on_copy=lambda: self._copy_text(_fmt_rows_text(ram.get("modules") or []), "RAM slots copied."))
        card.pack(fill="both", expand=True)
        self._render_ram_slots(body, ram)
        tk.Frame(body, bg=THEME["border"], height=1).pack(fill="x", pady=12)
        center = tk.Frame(body, bg=THEME["card"])
        center.pack()
        make_donut(center, ram.get("_used_pct", 0), "In Use", size=140, bg=THEME["card"]).pack()

        card, body = make_card(self.page_frame, "Installed RAM Modules", "📋",
            on_copy=lambda: self._copy_text(_fmt_rows_text(ram.get("modules") or []), "RAM modules copied."))
        card.pack(fill="x", pady=8)
        data_table(body, ram.get("modules") or [])

    # ── PAGE: GPU ─────────────────────────────────────────────
    def render_gpu(self):
        gpus = self.info.get("gpu") or []
        if not gpus:
            card, body = make_card(self.page_frame, "Graphics (GPU)", "🎮")
            card.pack(fill="x")
            tk.Label(body, text="No GPU data found.", bg=THEME["card"], fg=THEME["muted"],
                     font=_font(10, "italic")).pack(anchor="w")
            return
        # Cards in grid (2 per row)
        grid = tk.Frame(self.page_frame, bg=THEME["bg"])
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1, uniform="gpu")
        grid.grid_columnconfigure(1, weight=1, uniform="gpu")
        for i, g in enumerate(gpus):
            r, c = divmod(i, 2)
            cell = tk.Frame(grid, bg=THEME["bg"])
            cell.grid(row=r, column=c, sticky="nsew", padx=6, pady=6)
            card, body = make_card(cell, g.get("GPU Name", f"GPU #{i+1}"), "🎮",
                on_copy=lambda gg=g: self._copy_text(_fmt_kv_text(gg), "GPU details copied."))
            card.pack(fill="both", expand=True)
            # badge line
            badge_row = tk.Frame(body, bg=THEME["card"])
            badge_row.pack(fill="x", pady=(0, 8))
            gtype = g.get("GPU Type", "Unknown")
            color = THEME["accent"] if "Dedicated" in gtype else THEME["purple"]
            tk.Label(badge_row, text=f" {gtype} ", bg=THEME["table_hdr"], fg=color,
                     font=_font(9, "bold"), padx=8, pady=4).pack(side="left")
            tk.Label(badge_row, text=f"  VRAM: {g.get('VRAM','N/A')}", bg=THEME["card"],
                     fg=THEME["muted"], font=_font(9)).pack(side="left", padx=8)
            kv_table(body, g)

    # ── PAGE: STORAGE ─────────────────────────────────────────
    def render_storage(self):
        disks = self.info.get("disks") or []
        vols = self.info.get("volumes") or []

        card, body = make_card(self.page_frame, "Physical Disks (SSD / HDD / NVMe)", "💾",
            on_copy=lambda: self._copy_text(_fmt_rows_text(disks), "Disk details copied."))
        card.pack(fill="x", pady=8)
        self._render_disk_cards(body, disks)

        card, body = make_card(self.page_frame, "Disk Details Table", "📋",
            on_copy=lambda: self._copy_text(_fmt_rows_text(disks), "Disk table copied."))
        card.pack(fill="x", pady=8)
        data_table(body, disks)

        row = tk.Frame(self.page_frame, bg=THEME["bg"])
        row.pack(fill="x", pady=6)
        row.grid_columnconfigure(0, weight=1, uniform="stor")
        row.grid_columnconfigure(1, weight=1, uniform="stor")
        c1 = tk.Frame(row, bg=THEME["bg"])
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        c2 = tk.Frame(row, bg=THEME["bg"])
        c2.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        card, body = make_card(c1, "Drive Usage", "📊",
            on_copy=lambda: self._copy_text(_fmt_rows_text(vols), "Volume details copied."))
        card.pack(fill="both", expand=True)
        self._render_volume_bars(body, vols)

        card, body = make_card(c2, "Partitions / Volumes Table", "🗂️",
            on_copy=lambda: self._copy_text(_fmt_rows_text(vols), "Volumes table copied."))
        card.pack(fill="both", expand=True)
        data_table(body, vols)

    # ── PAGE: NETWORK ─────────────────────────────────────────
    def render_network(self):
        info = self.info
        card, body = make_card(self.page_frame, "Network Adapters", "🌐",
            on_copy=lambda: self._copy_text(_fmt_rows_text(info.get("network") or []), "Network details copied."))
        card.pack(fill="x", pady=8)
        data_table(body, info.get("network") or [])

        row = tk.Frame(self.page_frame, bg=THEME["bg"])
        row.pack(fill="x", pady=6)
        row.grid_columnconfigure(0, weight=1, uniform="net")
        row.grid_columnconfigure(1, weight=1, uniform="net")
        c1 = tk.Frame(row, bg=THEME["bg"])
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        c2 = tk.Frame(row, bg=THEME["bg"])
        c2.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        card, body = make_card(c1, "Audio Devices", "🔊",
            on_copy=lambda: self._copy_text(_fmt_rows_text(info.get("audio") or []), "Audio details copied."))
        card.pack(fill="both", expand=True)
        data_table(body, info.get("audio") or [])

        card, body = make_card(c2, "USB Controllers", "🔌",
            on_copy=lambda: self._copy_text(_fmt_rows_text(info.get("usb") or []), "USB details copied."))
        card.pack(fill="both", expand=True)
        data_table(body, info.get("usb") or [])

        card, body = make_card(self.page_frame, "Motherboard Expansion Slots", "🧷",
            on_copy=lambda: self._copy_text(_fmt_rows_text(info.get("slots") or []), "Slots copied."))
        card.pack(fill="x", pady=8)
        data_table(body, info.get("slots") or [])

    # ── PAGE: POWER ───────────────────────────────────────────
    def render_power(self):
        info = self.info
        row = tk.Frame(self.page_frame, bg=THEME["bg"])
        row.pack(fill="x", pady=6)
        row.grid_columnconfigure(0, weight=1, uniform="pwr")
        row.grid_columnconfigure(1, weight=1, uniform="pwr")
        c1 = tk.Frame(row, bg=THEME["bg"])
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        c2 = tk.Frame(row, bg=THEME["bg"])
        c2.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        card, body = make_card(c1, "Battery", "🔋",
            on_copy=lambda: self._copy_text(_fmt_rows_text(info.get("battery") or []), "Battery details copied."))
        card.pack(fill="both", expand=True)
        bat = info.get("battery") or []
        if bat:
            data_table(body, bat)
        else:
            tk.Label(body, text="Battery nahi mila — ye Desktop PC lagta hai.",
                     bg=THEME["card"], fg=THEME["muted"], font=_font(10, "italic")).pack(anchor="w", pady=6)

        card, body = make_card(c2, "Power Supply (PSU) - Manual Check", "🔌",
            on_copy=lambda: self._copy_text(_fmt_kv_text({"Brand":"Corsair / Cooler Master / Antec / Ant Esports / etc.","Wattage":"450W / 550W / 650W / 750W ...","80 Plus Rating":"White / Bronze / Gold / Platinum","Model Number":"Label par likha hota hai","GPU Connectors":"6-pin / 8-pin / 12VHPWR (PCIe)","CPU Connector":"4+4 pin EPS (8-pin)"}), "PSU checklist copied."))
        card.pack(fill="both", expand=True)
        warn = tk.Frame(body, bg=THEME["warn_bg"], highlightbackground=THEME["orange"], highlightthickness=1)
        warn.pack(fill="x", pady=(0, 10))
        tk.Label(warn, text="⚠️  PSU ki details Windows/software se nahi milti.\nCabinet khol kar PSU ke side label par ye cheezein check karein:",
                 bg=THEME["warn_bg"], fg=THEME["warn_fg"], font=_font(9), justify="left", padx=10, pady=10).pack(anchor="w")
        kv_table(body, {
            "Brand": "Corsair / Cooler Master / Antec / Ant Esports / etc.",
            "Wattage": "450W / 550W / 650W / 750W ...",
            "80 Plus Rating": "White / Bronze / Gold / Platinum",
            "Model Number": "Label par likha hota hai",
            "GPU Connectors": "6-pin / 8-pin / 12VHPWR (PCIe)",
            "CPU Connector": "4+4 pin EPS (8-pin)",
        })

    # ── PAGE: UPGRADE ─────────────────────────────────────────
    def render_upgrade(self):
        info = self.info
        row = tk.Frame(self.page_frame, bg=THEME["bg"])
        row.pack(fill="x", pady=6)
        row.grid_columnconfigure(0, weight=3, uniform="up")
        row.grid_columnconfigure(1, weight=2, uniform="up")
        c1 = tk.Frame(row, bg=THEME["bg"])
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        c2 = tk.Frame(row, bg=THEME["bg"])
        c2.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        card, body = make_card(c1, "Smart Upgrade Suggestions", "🚀",
            on_copy=lambda: self._copy_text("\n".join([f"[{t.get('level','').upper()}] {t.get('text','')}" for t in (info.get('tips') or [])]), "All suggestions copied."))
        card.pack(fill="both", expand=True)
        self._render_tips(body, info.get("tips") or [])

        card, body = make_card(c2, "Pre-Upgrade Checklist", "📝",
            on_copy=lambda: self._copy_text("\n".join([f"[ ] {x}" for x in (info.get("checklist") or [])]), "Checklist copied."))
        card.pack(fill="both", expand=True)
        self._render_checklist(body, info.get("checklist") or [])

        card, body = make_card(self.page_frame, "Current Configuration (Summary)", "📋",
            on_copy=lambda: self._copy_text(_fmt_kv_text(info.get("summary", {})), "Configuration copied."))
        card.pack(fill="x", pady=8)
        kv_table(body, info.get("summary", {}))

    def _render_checklist(self, parent, items):
        for item in items:
            var = tk.BooleanVar(value=False)
            row = tk.Frame(parent, bg=THEME["card"])
            row.pack(fill="x", pady=2)
            cb = tk.Checkbutton(row, variable=var, bg=THEME["card"], fg=THEME["text"],
                                activebackground=THEME["card"], activeforeground=THEME["text"],
                                selectcolor=THEME["bg2"], bd=0, highlightthickness=0)
            cb.pack(side="left", anchor="n")
            lbl = tk.Label(row, text=item, bg=THEME["card"], fg=THEME["text"],
                           font=_font(9), wraplength=420, justify="left", anchor="w")
            lbl.pack(side="left", fill="x", expand=True, padx=(4, 0), pady=2)
            def _toggle(v=var, l=lbl):
                l.configure(fg=THEME["muted"] if v.get() else THEME["text"])
            cb.configure(command=_toggle)

    # ── PAGE: HISTORY / COMPARE ───────────────────────────────
    def render_history(self):
        # Top info card
        card, body = make_card(self.page_frame, "Scan History (Auto-saved JSON snapshots)", "🕘",
            on_copy=lambda: self._copy_text("\n".join([f"{i+1}. {it['name']} ({datetime.fromtimestamp(it['mtime']).strftime('%d-%m-%Y %H:%M:%S')})" for i,it in enumerate(self.history_items)]), "History list copied."))
        card.pack(fill="x", pady=8)

        info_row = tk.Frame(body, bg=THEME["card"])
        info_row.pack(fill="x", pady=(0, 8))
        tk.Label(info_row, text=f"History folder: {history_dir()}",
                 bg=THEME["card"], fg=THEME["muted"], font=_font(9), wraplength=900, justify="left").pack(side="left", anchor="w")

        btns = tk.Frame(body, bg=THEME["card"])
        btns.pack(fill="x", pady=(0, 10))

        def _btn(txt, cmd, primary=False):
            return tk.Button(btns, text=txt, command=cmd,
                             bg=THEME["accent"] if primary else "#24345f",
                             fg="white" if primary else THEME["text"],
                             activebackground=THEME["hover"], activeforeground="white",
                             bd=0, relief="flat", font=_font(9, "bold"), padx=10, pady=7, cursor="hand2")

        _btn("🔄 Refresh List", self._history_refresh).pack(side="left", padx=4)
        _btn("📂 Open History Folder", self._history_open_folder).pack(side="left", padx=4)
        _btn("🔍 Compare Selected with Current", self._history_compare_selected, primary=True).pack(side="left", padx=4)
        _btn("🧾 Load Selected (View Only)", self._history_load_selected).pack(side="left", padx=4)
        _btn("🗑️ Delete Selected", self._history_delete_selected).pack(side="left", padx=4)

        # History list
        self.history_items = list_scan_history(limit=50)
        if not self.history_items:
            tk.Label(body, text="Abhi tak koi scan history nahi hai. Scan complete hone par auto-save ho jayegi.",
                     bg=THEME["card"], fg=THEME["muted"], font=_font(10, "italic")).pack(anchor="w", pady=8)
        else:
            list_frame = tk.Frame(body, bg=THEME["card"])
            list_frame.pack(fill="x")
            # header
            hdr = tk.Frame(list_frame, bg=THEME["table_hdr"])
            hdr.pack(fill="x")
            hdr.grid_columnconfigure(0, weight=0, minsize=40)
            hdr.grid_columnconfigure(1, weight=1, minsize=300)
            hdr.grid_columnconfigure(2, weight=0, minsize=180)
            hdr.grid_columnconfigure(3, weight=0, minsize=100)
            for c, t in enumerate(["#", "FILE NAME", "DATE/TIME", "SIZE"]):
                tk.Label(hdr, text=t, bg=THEME["table_hdr"], fg=THEME["muted"], font=_font(8, "bold"),
                         anchor="w", padx=8, pady=8).grid(row=0, column=c, sticky="ew")

            self._history_row_vars = []
            for i, item in enumerate(self.history_items[:30], 1):
                bg = THEME["card"] if i % 2 else THEME["card2"]
                row = tk.Frame(list_frame, bg=bg)
                row.pack(fill="x")
                row.grid_columnconfigure(0, weight=0, minsize=40)
                row.grid_columnconfigure(1, weight=1, minsize=300)
                row.grid_columnconfigure(2, weight=0, minsize=180)
                row.grid_columnconfigure(3, weight=0, minsize=100)

                def _select(path=item["path"]):
                    self.selected_history_path = path
                    self.set_status(f"Selected history: {os.path.basename(path)}")

                rb = tk.Radiobutton(row, text=str(i), variable=tk.StringVar(value=""), value="",
                                    bg=bg, fg=THEME["text"], selectcolor=THEME["bg2"],
                                    activebackground=bg, activeforeground=THEME["text"],
                                    indicatoron=1, bd=0, highlightthickness=0,
                                    command=_select)
                # Use a simple button instead of radiobutton (easier state)
                rb.destroy()
                sel_btn = tk.Button(row, text=str(i), command=_select,
                                    bg=bg, fg=THEME["accent"], bd=0, relief="flat",
                                    font=_font(9, "bold"), cursor="hand2", padx=8, pady=6)
                sel_btn.grid(row=0, column=0, sticky="w")

                name_lbl = tk.Label(row, text=item["name"], bg=bg, fg=THEME["text"], font=_font(9),
                                    anchor="w", padx=8, pady=6)
                name_lbl.grid(row=0, column=1, sticky="ew")
                dt = datetime.fromtimestamp(item["mtime"]).strftime("%d-%m-%Y %I:%M:%S %p")
                tk.Label(row, text=dt, bg=bg, fg=THEME["muted"], font=_font(9),
                         anchor="w", padx=8, pady=6).grid(row=0, column=2, sticky="ew")
                size_kb = item["size"] / 1024
                tk.Label(row, text=f"{size_kb:.1f} KB", bg=bg, fg=THEME["muted"], font=_font(9),
                         anchor="w", padx=8, pady=6).grid(row=0, column=3, sticky="ew")

                # click row to select
                for w in (row, name_lbl):
                    w.bind("<Button-1>", lambda e, p=item["path"]: self._history_select(p))

        # Compare result
        if self.compare_diff is not None:
            self._render_compare_result()

    def _history_select(self, path):
        self.selected_history_path = path
        self.set_status(f"Selected history: {os.path.basename(path)}")

    def _history_refresh(self):
        self.history_items = list_scan_history(limit=50)
        self.show_page("history")

    def _history_open_folder(self):
        p = history_dir()
        try:
            if os.name == "nt":
                os.startfile(p)
            else:
                import webbrowser
                webbrowser.open("file://" + os.path.abspath(p))
        except Exception as e:
            messagebox.showerror("Error", f"Folder open nahi ho saka:\n{e}")

    def _history_get_selected(self):
        path = self.selected_history_path
        if not path:
            # default to latest
            items = list_scan_history(limit=1)
            if items:
                path = items[0]["path"]
        if not path or not os.path.exists(path):
            messagebox.showwarning("Select Scan", "Koi history scan select karein (list me number par click karein).")
            return None
        return path

    def _history_load_selected(self):
        path = self._history_get_selected()
        if not path:
            return
        data = load_scan_history(path)
        if not data:
            messagebox.showerror("Error", "Selected history file load nahi ho saki.")
            return
        # Load as current view (but keep a note it's from history)
        data["_scan_error"] = f"Loaded from history: {os.path.basename(path)}"
        self.info = data
        self.scan_error = data.get("_scan_error")
        self._refresh_sidebar_footer()
        self.set_status(f"History scan loaded: {os.path.basename(path)}")
        self.show_page("dashboard")

    def _history_delete_selected(self):
        path = self._history_get_selected()
        if not path:
            return
        if not messagebox.askyesno("Delete", f"Is history file ko delete karein?\n\n{os.path.basename(path)}"):
            return
        try:
            os.remove(path)
            if self.selected_history_path == path:
                self.selected_history_path = None
            self._history_refresh()
        except Exception as e:
            messagebox.showerror("Error", f"Delete nahi ho saka:\n{e}")

    def _history_compare_selected(self):
        if not self._ensure_info():
            return
        path = self._history_get_selected()
        if not path:
            return
        old = load_scan_history(path)
        if not old:
            messagebox.showerror("Error", "Selected history file load nahi ho saki.")
            return
        self.compare_diff = diff_info(old, self.info)
        self.compare_old_meta = {
            "name": os.path.basename(path),
            "generated": (old.get("meta") or {}).get("Generated", "N/A"),
            "computer": (old.get("meta") or {}).get("Computer Name", "N/A"),
        }
        self.show_page("history")

    def _render_compare_result(self):
        diff = self.compare_diff or []
        old_meta = self.compare_old_meta or {}
        changed = [r for r in diff if r["status"] != "same"]
        same_count = len(diff) - len(changed)

        card, body = make_card(self.page_frame, "Compare Result (Selected History vs Current Scan)", "🔍",
            on_copy=lambda: self._copy_text("\n".join([f"{r['status'].upper()}\t{r['key']}\tOLD={r['old']}\tNEW={r['new']}" for r in (self.compare_diff or []) if r['status']!='same']), "Compare diff copied."))
        card.pack(fill="x", pady=8)

        # Summary
        summary = tk.Frame(body, bg=THEME["card"])
        summary.pack(fill="x", pady=(0, 10))
        tk.Label(summary,
                 text=f"Old scan: {old_meta.get('name','')}  |  {old_meta.get('generated','')}  |  {old_meta.get('computer','')}",
                 bg=THEME["card"], fg=THEME["muted"], font=_font(9), wraplength=950, justify="left").pack(anchor="w")
        tk.Label(summary,
                 text=f"Current scan: {self.info.get('meta',{}).get('Generated','N/A')}  |  {self.info.get('meta',{}).get('Computer Name','N/A')}",
                 bg=THEME["card"], fg=THEME["muted"], font=_font(9), wraplength=950, justify="left").pack(anchor="w", pady=(2,0))

        stats = tk.Frame(body, bg=THEME["card"])
        stats.pack(fill="x", pady=(0, 10))
        def pill(text, fg):
            tk.Label(stats, text=f" {text} ", bg=THEME["chip_bg"], fg=fg, font=_font(9, "bold"), padx=8, pady=4).pack(side="left", padx=4)
        pill(f"Changed: {len([r for r in changed if r['status']=='changed'])}", THEME["orange"])
        pill(f"Added: {len([r for r in changed if r['status']=='added'])}", THEME["green"])
        pill(f"Removed: {len([r for r in changed if r['status']=='removed'])}", THEME["red"])
        pill(f"Same: {same_count}", THEME["muted"])

        # Filter: show changed only toggle
        show_same = tk.BooleanVar(value=False)
        table_holder = tk.Frame(body, bg=THEME["card"])
        table_holder.pack(fill="x")

        def render_table():
            for w in table_holder.winfo_children():
                w.destroy()
            rows = diff if show_same.get() else changed
            if not rows:
                tk.Label(table_holder, text="Koi difference nahi mila (ya sab same hai).",
                         bg=THEME["card"], fg=THEME["green"], font=_font(10, "bold")).pack(anchor="w", pady=8)
                return
            # Render as table
            # header
            hdr = tk.Frame(table_holder, bg=THEME["table_hdr"])
            hdr.pack(fill="x")
            hdr.grid_columnconfigure(0, weight=2)
            hdr.grid_columnconfigure(1, weight=2)
            hdr.grid_columnconfigure(2, weight=2)
            hdr.grid_columnconfigure(3, weight=0, minsize=100)
            for c, t in enumerate(["FIELD", "OLD (Selected)", "NEW (Current)", "STATUS"]):
                tk.Label(hdr, text=t, bg=THEME["table_hdr"], fg=THEME["muted"], font=_font(8, "bold"),
                         anchor="w", padx=8, pady=8).grid(row=0, column=c, sticky="ew")
            for i, r in enumerate(rows[:400], 1):
                bg = THEME["card"] if i % 2 else THEME["card2"]
                rowf = tk.Frame(table_holder, bg=bg)
                rowf.pack(fill="x")
                rowf.grid_columnconfigure(0, weight=2)
                rowf.grid_columnconfigure(1, weight=2)
                rowf.grid_columnconfigure(2, weight=2)
                rowf.grid_columnconfigure(3, weight=0, minsize=100)
                status = r["status"]
                color = THEME["orange"] if status == "changed" else THEME["green"] if status == "added" else THEME["red"] if status == "removed" else THEME["muted"]
                tk.Label(rowf, text=r["key"], bg=bg, fg=THEME["text"], font=_font(8), anchor="w", padx=8, pady=5, wraplength=320, justify="left").grid(row=0, column=0, sticky="ew")
                tk.Label(rowf, text=r["old"], bg=bg, fg=THEME["muted"], font=_font(8), anchor="w", padx=8, pady=5, wraplength=320, justify="left").grid(row=0, column=1, sticky="ew")
                tk.Label(rowf, text=r["new"], bg=bg, fg=THEME["text"], font=_font(8), anchor="w", padx=8, pady=5, wraplength=320, justify="left").grid(row=0, column=2, sticky="ew")
                tk.Label(rowf, text=status.upper(), bg=bg, fg=color, font=_font(8, "bold"), anchor="w", padx=8, pady=5).grid(row=0, column=3, sticky="ew")
            if len(rows) > 400:
                tk.Label(table_holder, text=f"... {len(rows)-400} more rows not shown ...", bg=THEME["card"], fg=THEME["muted"],
                         font=_font(9, "italic")).pack(anchor="w", pady=6)

        cb = tk.Checkbutton(body, text="Show unchanged (same) rows too", variable=show_same,
                            bg=THEME["card"], fg=THEME["text"], activebackground=THEME["card"],
                            activeforeground=THEME["text"], selectcolor=THEME["bg2"],
                            bd=0, highlightthickness=0, command=render_table, font=_font(9))
        cb.pack(anchor="w", pady=(0, 8))
        render_table()

    # ── COPY / EXPORT EXTRAS ──────────────────────────────────
    def _copy_text(self, text, msg="Copied to clipboard."):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
            self.set_status(msg)
        except Exception as e:
            messagebox.showerror("Copy Error", f"Copy nahi ho saka:\n{e}")

    def copy_summary(self):
        if not self._ensure_info():
            return
        info = self.info
        lines = []
        lines.append(f"PC HARDWARE SUMMARY - {info['meta'].get('Computer Name','')}")
        lines.append(f"Generated: {info['meta'].get('Generated','')}")
        lines.append("=" * 50)
        for k, v in (info.get("summary") or {}).items():
            lines.append(f"{k}: {v}")
        lines.append("=" * 50)
        good, warn, info_count, _ = health_summary(info)
        lines.append(f"Health: {good} OK | {warn} Warnings | {info_count} Info")
        text = "\n".join(lines)
        self._copy_text(text, "Summary clipboard par copy ho gaya.")
        messagebox.showinfo("Copied", "Summary clipboard par copy ho gaya.")

    def save_json_as(self):
        if not self._ensure_info():
            return
        default_name = self._default_base_name() + ".json"
        path = filedialog.asksaveasfilename(
            title="Save JSON Report As",
            defaultextension=".json",
            initialdir=self._default_save_dir,
            initialfile=default_name,
            filetypes=[("JSON file", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.info, f, ensure_ascii=False, indent=2)
            self._default_save_dir = os.path.dirname(path) or self._default_save_dir
            self.set_status(f"JSON saved: {path}")
            messagebox.showinfo("Saved", f"JSON report save ho gaya:\n{path}")
        except Exception as e:
            messagebox.showerror("Save Error", f"JSON save nahi ho saka:\n{e}")

    # ── SAVE / EXPORT ─────────────────────────────────────────
    def _ensure_info(self):
        if self.info is None:
            messagebox.showwarning("Scan nahi hua", "Pehle hardware scan complete hone dein, phir save karein.")
            return False
        return True

    def _default_base_name(self):
        ts = datetime.now().strftime("%d-%m-%Y_%H-%M-%S")
        return f"PC_Hardware_Report_{ts}"

    def save_txt_as(self):
        if not self._ensure_info():
            return
        default_name = self._default_base_name() + ".txt"
        path = filedialog.asksaveasfilename(
            title="Save TXT Report As",
            defaultextension=".txt",
            initialdir=self._default_save_dir,
            initialfile=default_name,
            filetypes=[("Text file", "*.txt"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            write_txt(self.info, path)
            self._default_save_dir = os.path.dirname(path) or self._default_save_dir
            self.set_status(f"TXT saved: {path}")
            messagebox.showinfo("Saved", f"TXT report save ho gaya:\n{path}")
        except Exception as e:
            messagebox.showerror("Save Error", f"TXT save nahi ho saka:\n{e}")

    def save_html_as(self):
        if not self._ensure_info():
            return
        default_name = self._default_base_name() + ".html"
        path = filedialog.asksaveasfilename(
            title="Save HTML Dashboard As",
            defaultextension=".html",
            initialdir=self._default_save_dir,
            initialfile=default_name,
            filetypes=[("HTML file", "*.html"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            write_html(self.info, path)
            self._default_save_dir = os.path.dirname(path) or self._default_save_dir
            self.set_status(f"HTML saved: {path}")
            messagebox.showinfo("Saved", f"HTML dashboard save ho gaya:\n{path}")
        except Exception as e:
            messagebox.showerror("Save Error", f"HTML save nahi ho saka:\n{e}")

    def open_html_in_browser(self):
        if not self._ensure_info():
            return
        # Write to a temp file so we don't clutter
        try:
            tmp_dir = os.path.join(tempfile.gettempdir(), "pc_hardware_dashboard")
            os.makedirs(tmp_dir, exist_ok=True)
            path = os.path.join(tmp_dir, f"PC_Hardware_Report_{datetime.now().strftime('%H%M%S')}.html")
            write_html(self.info, path)
            # Open in default browser
            try:
                os.startfile(path)  # Windows
            except AttributeError:
                import webbrowser
                webbrowser.open("file://" + os.path.abspath(path))
            self.set_status(f"HTML dashboard browser mein khola: {path}")
        except Exception as e:
            messagebox.showerror("Open Error", f"HTML open nahi ho saka:\n{e}")

    def save_both_quick(self):
        """Convenience: save TXT+HTML+JSON to a chosen folder."""
        if not self._ensure_info():
            return
        folder = filedialog.askdirectory(
            title="TXT/HTML/JSON save karne ke liye folder choose karein",
            initialdir=self._default_save_dir
        )
        if not folder:
            return
        base = self._default_base_name()
        txt_path = os.path.join(folder, base + ".txt")
        html_path = os.path.join(folder, base + ".html")
        json_path = os.path.join(folder, base + ".json")
        try:
            write_txt(self.info, txt_path)
            write_html(self.info, html_path)
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(self.info, f, ensure_ascii=False, indent=2)
            self._default_save_dir = folder
            self.set_status(f"Saved: {txt_path} + {html_path} + {json_path}")
            messagebox.showinfo("Saved", f"Sab files save ho gayi:\n\nTXT:\n{txt_path}\n\nHTML:\n{html_path}\n\nJSON:\n{json_path}")
        except Exception as e:
            messagebox.showerror("Save Error", f"Save nahi ho saka:\n{e}")


# ═══════════════════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════════════════
def hide_console_window():
    """Hide console window on Windows (GUI app should not show CMD)."""
    if os.name != "nt":
        return
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
            # Also disable close button side-effects by detaching
            # (optional; hiding is enough)
    except Exception:
        pass


def main():
    # Avoid console encoding issues when run as .py (console mode)
    try:
        if sys.stdout:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    # Hide CMD window if launched as .py (user wants GUI only)
    hide_console_window()

    out_dir = get_arg("--outdir") or os.getcwd()
    admin = is_admin()

    # Admin elevation (direct UAC request, no extra popup)
    if os.name == "nt" and (not admin) and ("--elevated" not in sys.argv):
        launched = request_admin(out_dir)
        if launched:
            # Elevated instance will open; close this one silently.
            sys.exit(0)
        # If UAC denied/failed, continue in limited mode without popup.

    # Launch main GUI
    root = tk.Tk()
    # Set app icon (use default tkinter icon; on Windows .ico can be added later)
    try:
        # Slightly nicer default scaling on Windows
        if os.name == "nt":
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                try:
                    ctypes.windll.user32.SetProcessDPIAware()
                except Exception:
                    pass
    except Exception:
        pass

    app = App(root)

    # Graceful close
    def on_close():
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        # Show error in GUI if possible
        err = traceback.format_exc()
        try:
            _r = tk.Tk()
            _r.withdraw()
            messagebox.showerror("Unexpected Error", f"App crash ho gaya:\n\n{err[-2000:]}")
            _r.destroy()
        except Exception:
            pass
        # Also print for console/debug
        try:
            print(err)
        except Exception:
            pass
        sys.exit(1)
