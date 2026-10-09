# Insta360 Studio Mod Suite 🚀🎨

Advanced reverse-engineered performance optimizations, dynamic export noise reduction control, toggle-controlled Motion ND, and universal custom 3D LUT color grading pipeline for **Insta360 Studio** (Windows).

---

## 📋 Table of Contents
- [✨ Features Overview](#-features-overview)
- [💻 System Prerequisites](#-system-prerequisites)
- [📦 Installation & Setup](#-installation--setup)
  - [Method 1: Automated One-Click Installer (Recommended)](#method-1-automated-one-click-installer-recommended)
  - [Method 2: Interactive Mod Launcher](#method-2-interactive-mod-launcher)
  - [Method 3: Developer / Manual CLI Patching](#method-3-developer--manual-cli-patching)
- [🎬 Workflow & Usage Guide](#-workflow--usage-guide)
  - [1. Launching & Server Status](#1-launching--server-status)
  - [2. Applying Custom LUTs In-App](#2-applying-custom-luts-in-app)
  - [3. Independent Color Grading & Adjustments](#3-independent-color-grading--adjustments)
  - [4. High-Speed Export & Denoise Control](#4-high-speed-export--denoise-control)
  - [5. Adding Your Own Custom `.cube` LUTs](#5-adding-your-own-custom-cube-luts)
  - [6. Standalone Floating LUT Switcher](#6-standalone-floating-lut-switcher)
- [🔄 Uninstallation & Restoring Stock Defaults](#-uninstallation--restoring-stock-defaults)
- [🛠️ Technical Patch Architecture (11 Verified Patches)](#️-technical-patch-architecture-11-verified-patches)
- [📂 Repository Directory Structure](#-repository-directory-structure)
- [❓ Troubleshooting & FAQ](#-troubleshooting--faq)
- [⚖️ Disclaimer](#-disclaimer)

---

## ✨ Features Overview

### ⚡ 1. In-App Export Dialog Noise Reduction Toggle (2.4× Speedup & Grain Preservation)
- **Direct Dialog Integration**: Seamlessly embeds an interactive **Noise Reduction** checkbox directly inside the native video export dialog, positioned conveniently below the **Bitrate** setting.
- **Default OFF (2.4× Speedup)**: Automatically bypasses Insta360 Studio's heavy multi-frame spatio-temporal denoise algorithm in `studio_worker.dll`. Cuts export times by **over 50%** (2.4× speedup) while preserving natural sensor texture and authentic organic film grain.
- **Toggle ON for Digital Smoothing**: Need noise-free footage for low-light shots? Simply check the box before exporting to dynamically re-engage stock spatio-temporal multi-frame noise reduction.
- **Zero Restart / Zero Re-patch**: Dynamically controlled in real time via a lightweight localhost handshake (`http://127.0.0.1:8999/denoise` and `C:\Users\Public\denoise.flag`). No app restarts or binary rebuilding required.

### 🎛️ 2. Toggle-Controlled Motion ND (`RealSmartMotionBlur`)
- **Default OFF on Clip Load**: The new-clip loader in `Insta360 Studio.exe` is patched so Motion ND always starts **OFF** whenever a clip is loaded.
- **Export Follows In-App Switch**: Video exports faithfully obey the user's project toggle carried in the export protobuf. When turned **ON**, motion blur is baked into export; when turned **OFF**, video exports cleanly without ghosting.
- **Neutralized Hidden Slow-Mo Override**: The stock background helper that silently forced Motion ND on whenever playback speed was set above 2× has been neutralized. Your in-app switch is the single source of truth.

### 🎨 3. Native In-App Look / LUT Selector with Live Thumbnail Previews
- **Native Drawer Integration**: Embedded directly inside the right-hand sidebar's native **Restore LUT** drawer (`InsDrawer`).
- **Live Frame Thumbnails**: Look cards render a **live preview of the currently loaded clip with each LUT applied** using trilinear 3D interpolation (`/preview?index=N`), cached locally for fluid scrolling. Previews refresh automatically when switching clips.
- **Graceful Fallback**: If thumbnail rendering dependencies are not present, cards display elegant dual-color aesthetic gradients matching the LUT profile.
- **Universal LUT Engine**: Unlocks the Restore LUT pipeline for **all footage** (Single Lens, 360°, Flat, Non-Log, Standard profiles)—not just official i-Log clips.
- **Baked Final Exports**: Applies your selected 3D LUT to both the interactive viewport preview and final exported renders (`.mp4`, ProRes, etc.).

### 🎛️ 4. Decoupled, Independent Color Adjustments
- **Sliders Never Locked**: Exposure, Contrast, Saturation, Highlights, Shadows, Brilliance, and Color Plus sliders remain fully editable whether the LUT switch is **ON** or **OFF**.
- **Dual-Gate Unlock**: Both the C++ `filtersModifiable` internal method and the Qt/QML Image Process panel gate are forced open.
- **Reset Hook Bypassed**: Neutralizes the stock callback that erased user color adjustments whenever the LUT was toggled off.

### 📁 5. Dynamic LUT Library & Safe Normalizer
- **Hot-Reload Library**: Rescans `Custom_LUTs/` on the fly. Drop any `.cube` file into the folder and it appears immediately in the app without restarting.
- **Crash-Resistant Normalizer**: Sanitizes whitespace, line breaks, header titles, and bounds-clamps float values to strictly prevent Qt/QML parser crashes.
- **Safe Fallback**: Recovers cleanly to stock Rec.709 if an unreadable or corrupt LUT is encountered.

---

## 💻 System Prerequisites

| Requirement | Specification | Details |
| :--- | :--- | :--- |
| **Operating System** | Windows 10 / 11 (64-bit) | Tested on Windows 10 x64 and Windows 11 x64. |
| **Target Application** | **Insta360 Studio v6.0.5** (Strict Requirement) | Must be version **6.0.5** (`RC_build14`). Installed at `C:\Program Files\Insta360 Studio`. |
| **Download Link** | [Official Insta360 Studio 6.0.5 Installer](https://wassets.insta360.com/common/7ae49bf3cf1a4127a9b21dc4ee48e53b/Insta360_Studio_6.0.5_release_insta360(RC_build14)_20260914_172337_1789378071561.exe) | Direct official download link for the required build. |
| **Privileges** | Administrator Rights | Required for deploying patched binaries to `C:\Program Files` and `C:\Users\Public`. |
| **Python Runtime** | Python 3.8 or higher | Required for the local background LUT service (`pythonw.exe`). Must be accessible via PATH. |
| **Python Libraries** *(Optional)* | `Pillow` and `numpy` | Enables live video thumbnail rendering for LUT cards (`pip install pillow numpy`). If absent, cards safely fall back to color swatches. |
| **PowerShell** | PowerShell 5.1+ | Standard on Windows 10/11. |
| **Network Ports** | Localhost Port `8999` | Used by `lut_service.py` for local inter-process communication between QML and the mod engine. |

> [!IMPORTANT]
> **Strict Version Requirement: Insta360 Studio 6.0.5**
> All binary offsets, virtual addresses, instruction trampolines, and Qt/QML resources in this suite are specifically reverse-engineered and compiled for **Insta360 Studio version 6.0.5** (`release_insta360(RC_build14)_20260914_172337`). Older or newer releases have different binary memory layouts and will fail byte verification.
>
> 📥 **Direct Installer Download**:
> [Insta360_Studio_6.0.5_release_insta360(RC_build14)_20260914_172337_1789378071561.exe](https://wassets.insta360.com/common/7ae49bf3cf1a4127a9b21dc4ee48e53b/Insta360_Studio_6.0.5_release_insta360(RC_build14)_20260914_172337_1789378071561.exe)

---

## 📦 Installation & Setup

Choose one of three installation methods depending on your preference:

### Method 1: Automated One-Click Installer (Recommended)

This method automates the entire setup, file permissions, background service registration, and desktop shortcut creation.

1. Ensure **Insta360 Studio** is closed.
2. Open the mod directory.
3. Right-click **`Install-Insta360Mod.bat`** and choose **Run as administrator** (or open PowerShell as Admin and execute `.\Install-Insta360Mod.ps1`).
4. The installer will automatically:
   - Patch `Insta360 Studio.exe` and `studio_worker.dll`.
   - Deploy `L.qml` to `C:\Users\Public\L.qml`.
   - Grant full user write permissions to `C:\Program Files\Insta360 Studio\data\i_log`.
   - Register `lut_service.py` in Windows Startup (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`) so the server starts silently on login.
   - Start the LUT service immediately on port 8999.
   - Place convenient shortcuts on your Desktop:
     - **`Insta360 Mod Manager & Denoise Switcher.lnk`**
     - **`Insta360 Live LUT Selector.lnk`**
5. Launch **Insta360 Studio** directly or from the Desktop shortcut.

---

### Method 2: Interactive Mod Launcher

If you prefer a clean console menu to manage mods, launch the server, and run the app:

1. Double-click or right-click **`Insta360 Mod Launcher.bat`** and choose **Run as administrator**.
2. You will be presented with the menu:

```text
==========================================================
             INSTA360 STUDIO MOD LAUNCHER
==========================================================

    [1] Launch App
    [2] Start Server
    [3] Apply Tweaks
    [4] Restore to Stock

    [0] Exit
```

3. **Step 1 — Apply Tweaks**: Press `3` to deploy the modded `Insta360 Studio_lutmod.exe`, `studio_worker_nodenoise.dll`, and `L.qml`.
4. **Step 2 — Start Server**: Press `2` to start the background LUT service on port 8999 (skipped if already active).
5. **Step 3 — Launch App**: Press `1` to launch Insta360 Studio.

---

### Method 3: Developer / Manual CLI Patching

For developers or advanced users who want to apply patches programmatically or inspect hex offsets:

1. Open an elevated PowerShell / Command Prompt in the mod folder:
   ```powershell
   # 1. Apply binary patches defined in patches.json
   python patch_studio.py "C:\Program Files\Insta360 Studio"

   # 2. Inject QML export toggle into the EXE and verify Worker DLL hook
   python apply_all_patches.py

   # 3. Apply Motion ND and Adjustment decoupling logic
   python fix_motionnd_adjustments.py

   # 4. Copy the QML UI component
   copy L.qml C:\Users\Public\L.qml

   # 5. Start the background service
   start pythonw lut_service.py
   ```

---

## 🎬 Workflow & Usage Guide

### 1. Launching & Server Status
- The mod requires `lut_service.py` running in the background on port `8999`.
- Verify the server is running anytime in PowerShell:
  ```powershell
  curl http://127.0.0.1:8999/ping
  # Returns: {"status": "ok", "lut_count": 42}
  ```
- If using Method 1, the service starts automatically at Windows login. If using Method 2, use menu option `[2]`.

### 2. Applying Custom LUTs In-App
1. Open **Insta360 Studio**.
2. Load any clip (360° video, Single-Lens, Flat profile, Standard profile, or i-Log).
3. In the right inspector sidebar, locate the **Restore LUT** drawer (`InsDrawer`).
4. Click the switch to toggle it **ON**.
5. The drawer displays live thumbnail cards for each LUT alongside a quick-selection dropdown.
6. Click any look card (e.g., *Kodak 2383 Film*, *CineStill 800T*, *Fuji Eterna*, *Analog 400h*).
7. The main preview canvas updates immediately in real time!

### 3. Independent Color Grading & Adjustments
- Expand the **Color Adjust** or **Image Process** drawer.
- Adjust **Exposure**, **Contrast**, **Saturation**, **Highlights**, **Shadows**, or **Color Plus** sliders as needed.
- You can freely toggle the **Restore LUT** switch on or off at any time—your color adjustments will **never** be greyed out or reset.

### 4. High-Speed Export & Denoise Control
1. Click the **Export** button in the bottom right corner.
2. In the Export Settings modal, locate the **Denoise** row directly below **Bitrate**:
   - **Checkbox Unchecked (Default)**: Multi-frame spatio-temporal denoise is bypassed. You get crisp, authentic sensor grain with **2.4× faster export speeds** (>50% time saved).
   - **Checkbox Checked**: Studio runs the stock spatio-temporal denoiser for heavy low-light noise suppression.
3. Choose your export format (`.mp4`, ProRes, etc.) and start exporting. The output video will contain your custom LUT and exact denoise preference baked in.

### 5. Adding Your Own Custom `.cube` LUTs
1. Place any standard 3D `.cube` file into the [`Custom_LUTs/`](Custom_LUTs/) directory.
2. The background service automatically rescans the directory on the fly.
3. Open the **Restore LUT** drawer in Studio—your new LUT will appear in the cards and dropdown list immediately.

> [!TIP]
> The built-in normalizer automatically validates and strips trailing spaces, cleans headers, and bounds values between `0.0` and `1.0`. You do not need to manually edit `.cube` files before dropping them in.

### 6. Standalone Floating LUT Switcher
If you prefer an external floating control panel while editing in full screen:
- Launch **`Insta360 Live LUT Selector.lnk`** (or run `pythonw Insta360_LUT_Picker.pyw`).
- Keeps an always-on-top compact window next to Studio for instant one-click look switching.

---

## 🔄 Uninstallation & Restoring Stock Defaults

To completely remove all modifications and revert Insta360 Studio back to factory stock:

### Option A: Via Mod Launcher
1. Right-click **`Insta360 Mod Launcher.bat`** and run as Administrator.
2. Select option **`[4] Restore to Stock`**.
3. The launcher will terminate running processes, restore original stock `.exe` and `.dll` binaries, restore stock Rec.709 LUT profiles, and remove `C:\Users\Public\L.qml`.

### Option B: Via Automated Installer Script
1. Open PowerShell as Administrator in the mod directory.
2. Run:
   ```powershell
   .\Install-Insta360Mod.ps1 -Uninstall
   ```
3. This cleans up all patched files, removes the background service from the Windows Startup registry (`HKCU Run`), deletes desktop shortcuts, and removes `C:\Users\Public\L.qml`.

---

## 🛠️ Technical Patch Architecture (11 Verified Patches)

All binary patches are indexed in [`patches.json`](patches.json) with verified byte offsets and disassembled instructions.

| # | Target File | File Offset | Virtual Address | Stock Instruction | Patched Instruction | Purpose & Description |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | `studio_worker.dll` | `0x31CEC0E` | `0x1831CF60E` | `call 0x1831cf130` | `call 0x186a6f150` | **Dynamic Export Denoise Call Hook**: Reroutes exporter denoiser call to the cave helper. |
| **2** | `studio_worker.dll` | `0x6A6E750` | `0x186A6F150` | *(null padding)* | *(cave helper routine)* | **Dynamic Denoise Helper (.text Cave)**: Tests `C:\Users\Public\denoise.flag` via `GetFileAttributesA`. If absent, skips denoiser (grain preserved, 2.4× speed). |
| **3** | `Insta360 Studio.exe` | `0x30119C0` | `0x1430123C0` | `movzx eax, byte ptr [rcx+0x1d]` | `mov al, 1; ret; nop; nop` | **Universal LUT Engine Support**: Forces `supportLut` getter to return `1` for all clips (Flat, 360°, Non-Log). |
| **4** | `Insta360 Studio.exe` | `0x35A3440` | `0x1435A3E40` | `push rbx; sub rsp, 0x20` | `mov al, 1; ret; nop*3` | **Video Adjustments Unlock**: Decouples `filtersModifiable` getter so sliders are never disabled when LUT is OFF. |
| **5** | `Insta360 Studio.exe` | `0x35A3480` | `0x1435A3E80` | `push rbx; sub rsp, 0x20` | `ret; nop*5` | **Adjustment Reset Bypass**: Neutralizes callback that wiped user adjustments when toggling off LUT. |
| **6** | `Insta360 Studio.exe` | `0x379FAB9` | `0x1437A04B9` | `mov dl, 1` | `xor edx, edx` | **Default Motion ND Off**: Forces `enableMotionBlur` to 0 on new-clip load so Motion ND starts OFF. |
| **7** | `Insta360 Studio.exe` | `0x36A1520` | `0x1436A1F20` | `test rcx, rcx` | `ret` | **Disable Slow-Mo Auto Motion ND**: Neutralizes auto-enable above 2× speed, making UI toggle authoritative. |
| **8** | `Insta360 Studio.exe` | `0x6B31BEF` | — | *(Stock LutView.qml)* | *(InsDrawer + Loader)* | **In-App Look Selector**: Embeds QtQuick Loader pointing to `C:\Users\Public\L.qml` with preset look cards. |
| **9** | `Insta360 Studio.exe` | `0x6B1AF65` | — | *(Stock Export Dialog)* | *(Denoise Checkbox Row)* | **Export Dialog Noise Reduction Row**: Adds interactive toggle below bitrate in `SingleVideoExport.qml`. |
| **10** | `Insta360 Studio.exe` | `0x6B3205B` | — | `filtersModifiable: ...` | `filtersModifiable: true` | **QML Adjustments Gate Unlock**: Keeps Image Process controls enabled when LUT is turned OFF. |
| **11** | `Insta360 Studio.exe` | `0x6B33440` | — | `visible: supportColorAdjust` | `visible: true` | **Colour Adjust Drawer Visible**: Keeps the adjustment drawer visible for all media formats. |

---

## 📂 Repository Directory Structure

```text
Insta360_Mods/
├── Custom_LUTs/                         # Library of 42+ curated 3D .cube LUTs (Kodak, CineStill, Fuji, etc.)
│   ├── 00_Stock_Rec709.cube             # Default fallback stock Rec.709 LUT
│   ├── Kodak_2383_Base_Lut_Rec.709.cube # Authentic Kodak 2383 print film emulation
│   └── CineStill-800-T-V1.0--N125.cube  # CineStill 800T tungsten look
├── Insta360 Mod Launcher.bat            # Interactive 4-option manager (Launch, Server, Tweaks, Restore)
├── Install-Insta360Mod.bat              # Elevated launcher for the PowerShell installer
├── Install-Insta360Mod.ps1              # Full automated installer and uninstaller script
├── ToggleDenoise.ps1                    # Interactive PowerShell terminal status inspector & mod switcher
├── L.qml                                # Custom QtQuick UI component for in-app look cards & dropdown
├── SingleVideoExport.qml                # Patched export dialog layout with the Denoise toggle row
├── lut_service.py                       # Local REST daemon (port 8999) for LUT swapping & live thumbnail previews
├── Insta360_LUT_Picker.pyw              # Standalone floating Tkinter desktop GUI switcher
├── patch_studio.py                      # Standalone binary patching engine driven by patches.json
├── apply_all_patches.py                 # Direct QML and Worker DLL patch deployment script
├── build_patches.py                     # Bytecode compiler and trampoline generator for studio_worker.dll
├── fix_motionnd_adjustments.py          # Corrective patch pass for Motion ND & adjustments
├── patches.json                         # Complete machine-readable database of all 11 patches (v1.3)
├── normalize_luts.py                    # Standalone utility to format and sanitize 3D .cube files
└── README.md                            # Comprehensive documentation and technical manual
```

---

## ❓ Troubleshooting & FAQ

#### Q: I receive "Access Denied" or "Could not write to Program Files" during installation.
**A**: Insta360 Studio resides in `C:\Program Files\Insta360 Studio`, which is a protected Windows system path. Right-click `Insta360 Mod Launcher.bat` or `Install-Insta360Mod.bat` and select **Run as administrator**.

#### Q: The in-app look cards show gradient color swatches instead of live video frames.
**A**: Live frame thumbnail generation requires Python's `Pillow` and `numpy` modules. Open Command Prompt and run:
```shell
pip install pillow numpy
```
Then restart the LUT server (`[2] Start Server` in the launcher, or re-run `pythonw lut_service.py`). The cards will now render live frames from your current clip.

#### Q: I clicked a LUT card, but the preview canvas did not update.
**A**: Ensure the background service is running on port 8999. In PowerShell, test:
```powershell
curl http://127.0.0.1:8999/ping
```
If it does not return `status: ok`, launch the server via option `[2]` in `Insta360 Mod Launcher.bat`.

#### Q: Does turning Noise Reduction OFF hurt video quality?
**A**: Not at all! Insta360 Studio's internal multi-frame spatio-temporal denoiser is notoriously aggressive, often smoothing out fine textures, fabric, skin pores, and environmental detail. Turning it OFF preserves crisp, authentic sensor resolution and natural organic grain, while making exports **2.4× faster**. If you shoot in extreme low-light and want smooth digital de-noising, simply check the box before exporting.

#### Q: How do I verify my export speedup?
**A**: Export any 1-minute clip with the **Noise Reduction** checkbox unchecked, then export the same clip with the box checked. You will notice the unchecked export finishes in less than half the time (typically a 55–60% reduction in rendering time).

#### Q: Can I use this mod with a different version of Insta360 Studio (e.g. 5.x or another 6.x release)?
**A**: No. The binary patches, PE offsets, and QML resource blocks in `patches.json` are strictly mapped to **Insta360 Studio v6.0.5** (`release_insta360(RC_build14)_20260914_172337`). Applying these patches to a different version will result in byte mismatch errors or instability. Ensure you are running version 6.0.5 via the [Official 6.0.5 Installer Link](https://wassets.insta360.com/common/7ae49bf3cf1a4127a9b21dc4ee48e53b/Insta360_Studio_6.0.5_release_insta360(RC_build14)_20260914_172337_1789378071561.exe).

---

## ⚖️ Disclaimer

This project is an independent reverse-engineering and modding suite developed for educational, performance-enhancement, and workflow-optimization purposes. All trademarks, registered trademarks, logos, and software assets belong to their respective owners, including **Insta360 / Arashi Vision Inc.**
