# Insta360 Studio Mod Suite 🚀🎨

Advanced reverse-engineered performance optimizations, export enhancements, Motion ND bypass, and custom 3D LUT color grading pipeline for **Insta360 Studio** (Windows).

---

## ✨ Features

- **⚡ In-App Export Dialog Noise Reduction Toggle (2.4× Export Speedup / Grain Preservation)**:
  - Added an interactive **Noise Reduction** toggle directly inside the in-app video export dialog, positioned conveniently **below the Bitrate setting**.
  - **Default OFF**: Automatically bypasses Insta360 Studio's heavy internal multi-frame spatio-temporal denoise algorithm in `studio_worker.dll`. Cuts export times by **over 50%** (2.4× speedup) while preserving crisp, natural sensor texture and fine organic grain.
  - **Toggle ON**: Instantly re-enables stock multi-frame spatio-temporal noise reduction for that export when smooth digital de-noised footage is needed.
  - Dynamically controlled in real time—no restarting the app or re-patching binaries required!
- **🎛️ Toggle-Controlled Motion ND (RealSmartMotionBlur)**:
  - **UI Default OFF**: The new-clip loader in `Insta360 Studio.exe` always starts Motion ND **OFF** on clip load.
  - **Respects the Toggle**: Export now follows the real `enableMotionBlur` setting carried in the project/export protobuf — toggle it **ON** to bake motion blur, toggle it **OFF** to export without it. The previous hard export bypass has been removed.
  - **No Hidden Auto-Enable**: The stock slow-motion helper that silently switched Motion ND on above 2× speed has been neutralised, so the in-app switch is the single source of truth.
- **🎨 In-App Native Look / LUT Selector**:
  - Integrated directly inside the native **Restore LUT** drawer (`InsDrawer`) in the right sidebar.
  - Matches Insta360 Studio's native dark-theme styling seamlessly.
  - Switch looks on the fly—preview canvas updates instantly in real time without restarting the app!
- **🎬 Universal Custom LUT Pipeline**:
  - Unlocks the **Restore LUT** engine for **all** footage (Single Lens, 360°, Flat, Non-Log, Standard profiles).
  - Bakes your custom 3D LUTs directly into final exported videos (`.mp4`, ProRes, etc.), not just preview.
- **🛡️ Crash-Resistant & Safe Fallback**:
  - Prevents startup freezes: Mod launcher ensures safe fallback to stock Rec.709 on launch, preventing the app from getting stuck in corrupt or non-standard LUT files.
  - Dynamic .cube normalizer cleans up whitespace, formatting, and boundary values to keep Qt/QML rock solid.
- **🎛️ Fully Independent Video Adjustments**:
  - Decoupled from the LUT switch: tweak Exposure, Contrast, Saturation, Brilliance, Highlights, Shadows, and Color Plus whether the LUT is **ON** or **OFF**.
  - Both the C++ `filtersModifiable` gate **and** the Qt/QML Image Process panel gate are unlocked, so the sliders are never greyed out.
  - Turning the LUT off will **never** wipe or grey out your custom color adjustments.
- **🖥️ Unified Mod Launcher & Control Panel (`Insta360 Mod Launcher.bat`)**:
  - Real-time status dashboard displaying LUT server port, loaded LUT count, Fast Export mod status, Motion ND export status, and EXE patch status.
  - Segmented control for 1-click launching, toggling individual features, or performing a clean factory reset.
- **📁 Dynamic LUT Library**:
  - Automatically rescans `Custom_LUTs/` on every launch—drop any `.cube` file into the folder and it appears immediately in the app.

---

## 🚀 Quick Start (Launcher & Control Panel)

### Primary Recommended Method: Mod Launcher
Double-click **`Insta360 Mod Launcher.bat`** in the mod directory. It self-elevates to Administrator when needed.

```
==========================================================
             INSTA360 STUDIO MOD LAUNCHER
==========================================================

    [1] Launch App
    [2] Start Server
    [3] Apply Tweaks
    [4] Restore to Stock

    [0] Exit
```

- **[1] Launch App** — opens Insta360 Studio.
- **[2] Start Server** — starts the local LUT service on port 8999 (skipped if already running).
- **[3] Apply Tweaks** — deploys the modded EXE/DLL and `Public/L.qml`.
- **[4] Restore to Stock** — stops the service, restores the original EXE/DLL and stock LUTs, and removes `Public/L.qml`.

---

## 🎬 How to Use the In-App LUT Selector

1. Open **Insta360 Studio** via the Mod Launcher.
2. Open any video clip (Single Lens, 360°, Flat, or Standard).
3. In the right sidebar panel, click **Restore LUT** to expand the drawer.
4. Toggle the switch to **ON**.
5. Select your desired look from the dropdown (e.g. Kodak 2383, CineStill 800T, Analog Film, Teal & Orange, etc.).
6. The preview updates instantly in real time!
7. Click **Export**—your video exports at **2.4× speed** with your custom LUT baked in, and without any unwanted Motion ND blur.

---

## 🛠️ Complete Patch Map (11 Verified Patches)

All binary patches are codified in [`patches.json`](patches.json) with exact byte offsets and disassembled opcodes. QML resource patches are applied by the QML patcher (see `fix_motionnd_adjustments.py` / `apply_all_patches.py`).

| Target | File Offset | Virtual Address | Original Opcode | Patched Opcode | Functionality |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `studio_worker.dll` | `0x31CEC0E` | `0x1831CF60E` | `E8 1D FB FF FF` | `E8 3D FB 89 03` | **Dynamic Denoise Hook (Call Site)**: Routes the exporter denoiser through the flag-file helper. |
| `studio_worker.dll` | `0x6A6E750` | `0x186A6F150` | *(padding)* | *(helper)* | **Dynamic Denoise Helper (.text Cave)**: Checks `C:\Users\Public\denoise.flag`; skips denoise when absent (grain, 2.4× speed). |
| `Insta360 Studio.exe` | `0x30119C0` | `0x1430123C0` | `0F B6 41 1D C3` | `B0 01 C3 90 90` | **Universal LUT Engine**: `supportLut` getter returns `1` for all clips (Flat, 360°, Non-Log). |
| `Insta360 Studio.exe` | `0x35A3440` | `0x1435A3E40` | `40 53 48 83 EC 20` | `B0 01 C3 90 90 90` | **Video Adjustments Unlock**: `filtersModifiable` getter always returns `1`, decoupling sliders from LUT state. |
| `Insta360 Studio.exe` | `0x35A3480` | `0x1435A3E80` | `40 53 48 83 EC 20` | `C3 90 90 90 90 90` | **Adjustment Reset Hook Bypass**: Neutralises the callback that wiped colour adjustments when LUT was toggled off. |
| `Insta360 Studio.exe` | `0x379FAB9` | `0x1437A04B9` | `B2 01` | `31 D2` | **Default Motion ND Off (New Clip Loader)**: Motion ND always starts OFF when a clip is opened. |
| `Insta360 Studio.exe` | `0x36A1520` | `0x1436A1F20` | `48` | `C3` | **Disable Slow-Mo Auto Motion ND**: Removes the hidden >2× speed auto-enable so the toggle is authoritative. |
| `Insta360 Studio.exe` | `0x6B31BEF` | — | *(Stock LutView.qml)* | *(InsDrawer + Loader)* | **In-App Look Dropdown**: Embeds a native QtQuick Loader inside `InsDrawer` pointing to `Public/L.qml`. |
| `Insta360 Studio.exe` | `0x6B1AF65` | — | *(Stock SingleVideoExport.qml)* | *(Denoise row)* | **Export Dialog Noise Reduction Toggle**: Dynamic checkbox below Bitrate, default OFF. |
| `Insta360 Studio.exe` | `0x6B3205B` | — | `filtersModifiable: MediaProcessViewModel.filtersModifiable` | `filtersModifiable: true` | **QML Adjustments Gate Unlock**: Image Process panel controls stay enabled with LUT off. |
| `Insta360 Studio.exe` | `0x6B33440` | — | `visible: MediaProcessViewModel.supportColorAdjust` | `visible: true` | **Colour Adjust Drawer Always Visible**: Drawer is shown for every clip. |

---

## 📂 Repository Contents

- **`Insta360 Mod Launcher.bat`**: Simple 4-option launcher (Launch App / Start Server / Apply Tweaks / Restore to Stock).
- **`ToggleDenoise.ps1`**: PowerShell backend manager for status inspection and mod switching.
- **`patch_studio.py`**: Standalone cross-platform binary patching engine.
- **`fix_motionnd_adjustments.py`**: Corrective patch pass (Motion ND toggle + LUT-independent adjustments).
- **`patches.json`**: Complete machine-readable database of all 11 binary/QML patches (v1.3).
- **`L.qml`**: Native Qt Quick component implementing the in-app look selector dropdown.
- **`lut_service.py`**: Background local service (port 8999) providing dynamic LUT rescanning and normalization.
- **`Insta360_LUT_Picker.pyw`**: Optional standalone floating GUI for external LUT switching.
- **`Custom_LUTs/`**: Curated library of 42 cinematic 3D `.cube` LUTs.

---

## ⚖️ Disclaimer

This project is an independent reverse-engineering and modding suite created for educational and workflow-enhancement purposes. All trademarks, software copyrights, and assets belong to Insta360 / Arashi Vision Inc.
