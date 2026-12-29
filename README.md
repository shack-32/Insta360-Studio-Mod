# Insta360 Studio Mod Suite (6.1.2)

Reverse-engineered export controls, look and stabilization unlocks, and a task-aware **Export Debug Window** for **Insta360 Studio 6.1.2** on Windows.

## Features

### Noise Reduction that actually follows the export checkbox
- Adds a **Noise Reduction** checkbox below Bitrate in single-video, project, and batch export dialogs.
- **OFF** bypasses the multi-frame block denoiser for faster exports with natural grain.
- **ON** instantiates the stock block denoiser and bakes the denoised result into the render.
- The checkbox controls `C:\Users\Public\denoise.flag`; the setting now persists across server/app restarts instead of being cleared at startup.
- **6.1.2 gate fix:** Studio previously checked a separate cached `QSettings` key (`filter/denoise`) and a separate export-eligibility helper in the main app before building the export request, then checked the setting again in the worker. If those values were stale/off, the project export never requested block denoise and exports stayed grainy even when the checkbox was ON. The main-app getter and eligibility helper are now forced to forward the denoise request, and the worker's `Dynamic Denoise Settings Gate` decides from the same flag used by the checkbox at render time.

### Task-aware Export Debug Window
- Open `http://127.0.0.1:8999/debug` (launcher option **6**) or let it open automatically when an export starts.
- Each export is a separate task, keyed by Studio's own `Export2` task GUID and switched automatically when the next export begins.
- Per task, the window reports:
  - **Noise Reduction** — requested ON/OFF at export start, plus renderer evidence (`enable block denoiser`, `algo_block_denoise`, `init block denoise`, and `block_denoise_filter` frame/time stats). A requested-ON task with no denoiser evidence is flagged red as a mismatch.
  - **Restore LUT** — loaded look, post-filter list (`ExternLutFilter` / `LutFilter` / `ColorAdjustFilter`), and whether `LutFilter` executed a pass.
  - **FlowState Stabilization** — whether a stabilizer was attached, FlowState compute path, observed engine stab type (for example `INS_ABSOLUTE_HORIZON_LINE_REFINE`), footage filter (`Auto Fov`), and project type.
  - Resolution, progress, status, clip list, bitrate, measured filters, and the selected task's raw worker log.
- The window polls the local service, keeps one live page in sync, and suppresses duplicate browser tabs while a page is already open. If no debug page is running, a new export opens one automatically.
- The header's **Build** badge compares the installed EXE/DLL hashes with the rebuilt patched binaries. A task started from a mixed/stock build gets a red alert, which distinguishes a renderer problem from testing the wrong executable.

### Universal Restore LUT and live look picker
- Unlocks the Restore LUT pipeline for all footage (360, Single Lens, Flat/Non-Log), not only i-Log.
- Deploys a normalized 3D `.cube` to all Studio look slots and embeds the selector in the native Restore LUT drawer via `L.qml`.
- The live preview service renders look cards over the latest Studio thumbnail when Pillow and NumPy are installed.

### LUT-independent color adjustments and Motion ND
- Exposure, Contrast, Saturation, Highlights, Shadows, Brilliance, Color Plus, and Effect Filter remain editable with LUT off.
- Toggling LUT off no longer resets color adjustments.
- Motion ND starts off on new clips and no longer auto-enables on slow-motion; export follows the in-app/project switch.
- High/Boost stabilization levels and extra controls (Lock Direction, Tilt Recovery, FPV, Jitter Restoration) are exposed, along with the hidden imaging and stitching panels.

### Thumbnails / waveforms switch and debug button
- The Image Process panel includes controls to disable background thumbnails/waveforms and open the Export Debug Window.

## Requirements

- Windows 10/11 x64
- Insta360 Studio **6.1.2** at `%LOCALAPPDATA%\Insta360\Apps\Insta360 Studio\current` (fallback: `C:\Program Files\Insta360 Studio`)
- Python 3.8+ for `lut_service.py` and the patch tools
- Optional: `pip install pillow numpy` for live LUT thumbnail previews

## Launching

Use [`Insta360 Mod Launcher.bat`](Insta360%20Mod%20Launcher.bat):

| Option | Action |
| --- | --- |
| **1** | Start the local service if needed, then launch Studio |
| **2** | Start the local service (LUT, flags, task debug) |
| **3** | Stop the local service |
| **4** | Deploy the rebuilt `Insta360 Studio_lutmod.exe`, `studio_worker_nodenoise.dll`, `L.qml`, and `T.qml` |
| **5** | Restore stock EXE/DLL/LUT profiles and remove the injected QML |
| **6** | Start the service if needed and open the Export Debug Window |
| **0** | Exit |

Options **1** and **6** auto-start the service on port 8999, so a stopped server no longer makes the checkbox or debug window silently fail. Studio's own launcher can also be used after the service has been started once (or registered at login with [`Install-Insta360Mod.ps1`](Install-Insta360Mod.ps1)).

## Verifying an export

1. Open a clip or project and turn **Noise Reduction** on or off in the export dialog.
2. Click **Export**. The Export Debug Window opens/switches to this export task automatically.
3. Read the task's evidence cards:
   - Noise Reduction **Verified ON** means the requested flag was ON and `block_denoise_filter` ran (frame count and mean ms are shown).
   - **Verified OFF** means the flag was OFF and the renderer completed without instantiating the denoiser.
   - **Mismatch** (red) means the renderer did the opposite of the request.
   - LUT **ON · Rendered** means a LUT post-filter attached and executed; **OFF** means no LUT post-filter was attached.
   - FlowState **ON** lists the attached stabilizer, engine type, and footage filter observed in that task.
4. Use the task console to search `denoise`, `lut`, `stab`, or `filter`; tick **evidence only** for the relevant lines.

The task cards are driven by the worker's own renderer logs, not inferred from the checkbox or current UI state. `blockDenoiseMapper set frame mapper` alone appears even on skipped exports and is deliberately **not** treated as proof that denoising ran.

## Automated checks

```powershell
# Python task parser, runtime auto-open and HTML contract
python -m unittest discover -s tests -v
node tests/debug_ui_smoke.js

# 34 manifest patch entries, generated EXE/DLL integrity, QML content, hook targets, deployed hashes
python verify_patches.py

# Map the deployed binaries and execute both denoise gates (main-app getter + worker flag gate)
python verify_worker_runtime.py
```

The runtime gate check calls the actual patched bytes from `studio_worker_nodenoise.dll`; it temporarily moves `denoise.flag` if needed and restores it immediately.

## Developer build

```powershell
python apply_all_patches.py
```

This rebuilds both modded binaries from the stock copies in the repo, applies QML patches to the EXE, deploys to the detected Studio 6.1.2 install, and copies `L.qml` / `T.qml` to `C:\Users\Public`. Source of truth for binary patches is [`patches.json`](patches.json). `build_patches.py` holds the QML transforms, `export_debug.py` parses tasks and runs the log watcher, and `debug_window.html` is the self-contained debug UI.

See also:

- [`lut_service.py`](lut_service.py) — localhost API: `/list`, `/switch`, `/preview`, `/denoise`, `/nothumb`, `/debug`, `/debug/data`, `/debug/toggle`, `/debug/clear`, `/debug/status`
- [`export_debug.py`](export_debug.py) — task-aware log parser, evidence classifier, auto-open runtime
- [`debug_window.html`](debug_window.html) — Export Debug Window
- [`verify_patches.py`](verify_patches.py) / [`verify_worker_runtime.py`](verify_worker_runtime.py) — verification tools

## Key 6.1.2 worker patches

`patches.json` contains all 32 patch entries, including QML slots. The export-relevant worker changes are:

| Patch | Target | Purpose |
| --- | --- | --- |
| Dynamic Export Denoise Hook (Call Site) | `studio_worker.dll` `0x457285A` | Redirects denoiser creation to the dynamic flag helper |
| Dynamic Export Denoise Helper | `studio_worker.dll` `0x8148890` | Checks flag with `GetFileAttributesA`; flag present → stock denoiser, absent → return 0 |
| Dynamic Denoise Settings Gate | `studio_worker.dll` `0x4B1DBD0` | Replaces cached `QSettings("filter/denoise")` gate with the same flag check so the request reaches the helper |
| Main App Denoise Request Unlock | `Insta360 Studio.exe` `0x3F15C50` | Forces main-app `filter/denoise` getter true so export setup always forwards the denoise request to the worker |
| Export Denoise Eligibility Unlock | `Insta360 Studio.exe` `0x852BC70` | Forces the main-app eligibility helper true so project/export setup actually writes the denoise flag into export params |
| DLL Export Debug Log Hook + Cave | `studio_worker.dll` `0x461923E` / `0x81488E0` | Mirrors plaintext worker logs to `C:\Users\Public\export_debug.log` while `export_debug.flag` exists |
| Export Dialog Noise Reduction Toggle | `Insta360 Studio.exe` QML | Adds the checkbox row to single/project/batch export and persists its state synchronously |
| Universal LUT Engine / LUT Selector | `Insta360 Studio.exe` | Forces support and loads `C:\Users\Public\L.qml` |
| Adjustment unlock / reset bypass / Motion ND defaults | `Insta360 Studio.exe` | LUT-independent color adjustments and toggle-controlled Motion ND |
| Stabilization option unlocks | `Insta360 Studio.exe` | Exposes high/boost levels and extra stabilization controls |
| Thumbnail & Waveform skip | `Insta360 Studio.exe` | Runtime `nothumb.flag` gate |
| Imaging/stretching panel unlocks | `Insta360 Studio.exe` | Color Plus, Tone Mapping, Underwater, PureShot, Color Adjust, SelectionGroup, etc. |

## Uninstall / restore stock

- Launcher option **5** restores the stock EXE, DLL, LUT profiles, and removes `C:\Users\Public\L.qml` and `T.qml`.
- Or run:
  ```powershell
  .\Install-Insta360Mod.ps1 -Uninstall
  ```
  This also stops the local service, removes the autostart entry and shortcuts, and resets the LUT profiles.

`ToggleDenoise.ps1`, `patch_studio.py`, and `fix_motionnd_adjustments.py` are legacy 6.0.8 helpers retained for reference; current deployment uses `apply_all_patches.py` / `patches.json`.

## Troubleshooting

- **Checkbox does not enable noise reduction / still grainy:** make sure the server is running (`curl http://127.0.0.1:8999/ping`), then export with the box checked and open `http://127.0.0.1:8999/debug`. If the Noise Reduction card is red/Mismatch, send the task ID and console lines; if it is green **Verified ON**, the stock denoiser did run — its strength is mild on some low-light clips, so the remaining texture is the stock result rather than a skipped filter.
- **Debug window did not open automatically:** the service must be running before the export is clicked. Launch Studio via launcher option **1** (auto-starts it) or run option **2** first.
- **Build badge says MIXED/STOCK or the window shows an older layout:** stop the server first (launcher option **3**), then use option **1**. Restarting the service is required after updating `lut_service.py`; simply relaunching Studio reuses the already-running Python process.
- **No live LUT thumbnails:** install optional dependencies: `pip install pillow numpy`, then restart the service.
- **Cannot write binaries:** close Studio and retry; for `C:\Program Files` installs run the launcher as administrator. The normal 6.1.2 install under `%LOCALAPPDATA%` does not require elevation.

## Scope

Offsets and QML offsets in `patches.json` are specific to **6.1.2**. Do not apply them to another Studio build. This is an independent reverse-engineering and workflow project; Insta360 and Studio are trademarks of their respective owner.
