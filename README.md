# 🔧 PC Hardware Dashboard

### A stylish Windows hardware scanner + dashboard GUI (Python + Tkinter)

**PC Hardware Dashboard** is a single-file Python desktop app that scans your Windows PC hardware and shows everything in a clean, modern dashboard UI.  
It also exports a detailed **TXT report** and a beautiful **HTML dashboard report** (with **Save As** support).

> No CMD window. No messy setup. Just run the app and get your full PC hardware details in one place.

---

## ✨ Highlights

- 🖥️ **Modern GUI Dashboard** (Dark themed, clean layout)
- ⚡ **One-click hardware scan** (auto-scan on launch + Rescan button)
- 📊 **Dashboard-style overview** with stat cards & usage visuals
- 💾 **Export reports** as:
  - `TXT` (detailed report)
  - `HTML` (interactive dashboard report)
- 📂 **Save As support** for both TXT and HTML files
- 🌐 **Open HTML dashboard in browser** directly from the app
- 🔐 **Admin (UAC) prompt support** for fuller hardware details
- 📦 **Easy EXE build** with PyInstaller (`--noconsole`)
- 🧩 **Single Python file** project (easy to share/edit)

---

## 📸 App Preview (What You Get)

### GUI Dashboard Includes
- **Sidebar navigation** for quick section switching
- **Hero summary** (PC name, user, admin status, OS, scan time)
- **Stat cards** for CPU / RAM / GPU / Storage / Motherboard / OS
- **RAM usage donut chart**
- **System drive usage donut chart**
- **Storage cards** (SSD/HDD/NVMe type, health, capacity, interface)
- **Partition/volume usage bars**
- **RAM slot visualization** (used/empty slots)
- **Upgrade suggestions** + checklist

### Report Export
- **TXT Report**: Full structured hardware report (easy to share)
- **HTML Report**: Stylish standalone dashboard report (opens in any browser)

---

## 🧠 What It Scans / Shows

| Category | Details |
|---|---|
| 🪟 **Operating System** | OS name, version, build, architecture, install date, boot time, etc. |
| 💻 **System / Device** | Manufacturer, model, device type, chassis, domain/workgroup, serials |
| 🧩 **Motherboard** | Manufacturer, product/model, version, serial |
| ⚙️ **BIOS / Firmware** | BIOS vendor, version, release date, SMBIOS version |
| 🧠 **CPU** | Processor name, cores/threads, clocks, cache, socket, virtualization |
| 🧮 **RAM** | Total RAM, type, speed, slots used/free, per-module details |
| 🎮 **GPU** | GPU name, vendor, VRAM, driver, resolution/refresh rate, type (iGPU/dGPU) |
| 💾 **Storage** | Physical disks (SSD/HDD/NVMe), capacity, bus, health, partitions/volumes |
| 🔋 **Battery** | Charge/status (for laptops) |
| 🌐 **Network** | Adapters, MAC, speed, connection status |
| 🔊 **Audio / USB / Slots** | Audio devices, USB controllers, motherboard expansion slots |
| 🚀 **Upgrade Suggestions** | Smart tips + pre-upgrade checklist |

---

## 🛠️ Built With

- **Python 3**
- **Tkinter** (GUI)
- **PowerShell / WMI (CIM)** for Windows hardware data collection
- **HTML + CSS + JS** (embedded template for exported dashboard report)

---

## ✅ Requirements

- **Windows 10 / 11** (recommended)
- **Python 3.8+** (if running from source)
- PowerShell available (default on Windows)

> ⚠️ This tool is designed for **Windows only** because it uses PowerShell/WMI/CIM classes to collect hardware information.

---

## 🚀 Run the App (From Source)

### 1) Clone the repository
```bash
git clone https://github.com/<your-username>/<your-repo-name>.git
cd <your-repo-name>
```

### 2) Run the app
```bash
python PC_Hardware_Dashboard.py
```

### Recommended (No console flash)
```bash
pythonw PC_Hardware_Dashboard.py
```

Or rename the file to:
```text
PC_Hardware_Dashboard.pyw
```

---

## 📦 Build EXE (Windows)

You can convert this app into a standalone `.exe` using **PyInstaller**.

### 1) Install PyInstaller
```bash
pip install pyinstaller
```

### 2) Build the EXE (No CMD window)
```bash
pyinstaller --onefile --noconsole --name "PC_Hardware_Dashboard" PC_Hardware_Dashboard.py
```

### 3) Find your EXE
```text
dist/PC_Hardware_Dashboard.exe
```

---

## 💾 Export / Save Options (Inside App)

The GUI includes export buttons so you can save reports easily:

- **Save TXT As** → Save detailed text report (`.txt`)
- **Save HTML As** → Save dashboard report (`.html`)
- **Save Both** → Save both files to a selected folder
- **Open in Browser** → Open the generated HTML dashboard instantly

This is useful when you want to:
- Share your PC specs with a technician
- Keep a hardware record before upgrading
- Compare before/after upgrade configs

---

## 🔐 Administrator Mode (Recommended)

For best results, run the app as **Administrator**.

The app can prompt for admin access (UAC).  
If you skip it, the app still runs in **Limited mode**, but some hardware details may be missing.

---

## 📁 Project Structure

```bash
.
├── PC_Hardware_Dashboard.py   # Main app (GUI + scanner + report generator)
└── README.md                  # Project documentation
```

---

## 📝 Notes / Limitations

- **PSU details** (brand/wattage/80+ rating) cannot be detected reliably via software.  
  The app includes a manual checklist for PSU verification.
- Some hardware fields may show **N/A** depending on system, permissions, or OEM BIOS data.
- VRAM is read more accurately using registry fallback (instead of relying only on WMI's limited value).

---

## 🧩 Upgrade Suggestions (Built-in)

The app generates practical upgrade suggestions based on your system, such as:
- Low RAM warnings
- Free RAM slot availability
- SSD/HDD upgrade recommendations
- System drive on HDD warning
- Disk health warnings
- GPU/CPU upgrade guidance (with compatibility reminder)

---

## 🤝 Contributing

Contributions are welcome!  
If you want to improve the UI, add features, or optimize the scanner:

1. Fork the repo
2. Create a new branch
3. Make your changes
4. Open a Pull Request

---

## 📌 Ideas for Future Improvements

- [ ] Add app icon / branding
- [ ] Add export to PDF
- [ ] Add light/dark theme toggle
- [ ] Add hardware benchmark snapshot
- [ ] Add JSON export button in GUI
- [ ] Add screenshot/demo images to README

---

## ⚠️ Disclaimer

This tool reads system hardware information for reporting and upgrade-planning purposes.  
Always double-check compatibility (CPU socket/chipset, RAM type, PSU connectors, GPU clearance, BIOS support) before purchasing upgrades.

---

## ⭐ Support

If you found this project useful, consider giving it a **star** on GitHub ⭐  
It helps a lot!
