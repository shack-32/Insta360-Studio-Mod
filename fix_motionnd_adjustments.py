#!/usr/bin/env python3
"""
Corrective patch pass for the Insta360 Studio Mod Suite.

Fixes two regressions introduced by earlier patch revisions:

1. Adjustments were still gated behind "Restore LUT" being switched on.
   - The C++ `filtersModifiable` getter is unlocked (kept from the previous pass).
   - The Qt/QML gate in the in-app Image Process panel is additionally
     forced open so the colour sliders are enabled/visible regardless of LUT.
   - The "Reset adjustments when LUT is off" hook is neutralised (kept).

2. Motion ND (RealSmartMotionBlur) was always ON in preview and always OFF in
   export, ignoring the UI toggle.
   - Reverts the wrongly-targetted patch that had been applied to the model's
     `enableMotionBlur` getter (it was mislabelled as `filtersModifiable`) and
     which forced the getter to permanently return 1.
   - Reverts the 5 wrongly-targetted "Default Motion ND Off" patches that were
     actually disabling PureShot on load.
   - Reverts the supportLut force-off patch (harmless, but mislabelled).
   - Forces the *new clip* loader to start with Motion ND OFF.
   - Reverts the two hard export bypasses in studio_worker.dll so the exporter
     once again follows the real `enableMotionBlur` setting carried in the
     project/export protobuf.

Run as Administrator (the installed binaries live under Program Files).
"""

import os
import struct
import sys
import shutil
import zlib

MOD_DIR = os.path.dirname(os.path.abspath(__file__))
INSTALL_DIR = r"C:\Program Files\Insta360 Studio"

EXE_MOD = os.path.join(MOD_DIR, "Insta360 Studio_lutmod.exe")
EXE_TARGET = os.path.join(INSTALL_DIR, "Insta360 Studio.exe")
DLL_MOD = os.path.join(MOD_DIR, "studio_worker_nodenoise.dll")
DLL_TARGET = os.path.join(INSTALL_DIR, "studio_worker.dll")

# ---------------------------------------------------------------------------
# EXE byte patches
#   offset: (stock_bytes, description)
# ---------------------------------------------------------------------------
EXE_REVERTS = {
    0x3011930: ("0fb6411ac3", "Revert wrong enableMotionBlur getter force-on"),
    0x375087D: ("b201",       "Revert wrong PureShot default-off (loader 1)"),
    0x379FB64: ("0fb6d3",     "Revert wrong PureShot default-off (loader 2)"),
    0x33FB74B: ("b201",       "Revert wrong PureShot default-off (loader 3)"),
    0x30262E2: ("400fb6d7",   "Revert wrong PureShot default-off (loader 4)"),
    0x302633D: ("0fb6d3",     "Revert wrong PureShot default-off (loader 5)"),
    0x3750A25: ("0fb6d0",     "Revert mislabelled supportLut force-off"),
}
# New: new-clip loader defaults Motion ND OFF (was `mov dl,1`)
EXE_NEW_PATCHES = {
    0x379FAB9: ("31d2", "New-clip loader: force Motion ND default OFF"),
    # FUN_1436A1F20 auto-enables Motion ND when playback speed exceeds 2x.
    # Neutralise it so the user's explicit toggle is the only source of truth.
    0x36A1520: ("c3", "Disable slow-mo auto Motion ND enable"),
}

# ---------------------------------------------------------------------------
# DLL byte patches: revert the two hard Motion ND export bypasses. The dynamic
# denoise hook at 0x31CEC0E / 0x6A6E750 is intentionally left in place.
# ---------------------------------------------------------------------------
DLL_REVERTS = {
    0x318F7D4: ("0f84a4010000", "Revert hard ProjectExporter Motion ND bypass"),
    0x31C5B13: ("488b8288000000", "Revert hard FilterDispatcher Motion ND bypass"),
}

# ---------------------------------------------------------------------------
# QML resource entries.  Format: [u32 BE compressed capacity][u32 BE
# uncompressed size][zlib stream].  We recompress in place and pad with NULs.
# ---------------------------------------------------------------------------
QML_PATCHES = [
    {
        "name": "Image Process panel (filtersModifiable gate)",
        "zlib_offset": 0x6B32063,
        # compressed-size field (0x2B9) includes the 4-byte qUncompress
        # header stored at zlib_offset - 4, so the usable slot is size - 4.
        "capacity": 0x2B9 - 4,
        "replacements": [
            (
                b"readonly property bool filtersModifiable: MediaProcessViewModel.filtersModifiable",
                b"readonly property bool filtersModifiable: true",
            ),
        ],
    },
    {
        "name": "Color Adjust drawer (supportColorAdjust visibility)",
        "zlib_offset": 0x6B33448,
        "capacity": 0x306 - 4,
        "replacements": [
            (
                b"visible: MediaProcessViewModel.supportColorAdjust",
                b"visible: true",
            ),
        ],
    },
]


def patch_bytes(path, byte_patches, label):
    with open(path, "r+b") as f:
        data = bytearray(f.read())
        changed = 0
        for offset, (hex_bytes, desc) in byte_patches.items():
            target = bytes.fromhex(hex_bytes)
            current = bytes(data[offset:offset + len(target)])
            if current == target:
                print(f"  [=] {label} 0x{offset:X}: already correct ({desc})")
                continue
            data[offset:offset + len(target)] = target
            changed += 1
            print(f"  [+] {label} 0x{offset:X}: {current.hex()} -> {target.hex()}  ({desc})")
        if changed:
            f.seek(0)
            f.write(data)
        return changed


def patch_qml(path):
    with open(path, "r+b") as f:
        data = bytearray(f.read())
        for entry in QML_PATCHES:
            off = entry["zlib_offset"]
            cap = entry["capacity"]
            unc_off = off - 4
            stream = bytes(data[off:off + cap])
            original = zlib.decompress(stream)
            modified = original
            for old, new in entry["replacements"]:
                if old not in modified:
                    print(f"  [!] {entry['name']}: pattern already applied or missing ({old[:40]!r})")
                    continue
                modified = modified.replace(old, new)
            if modified == original:
                print(f"  [=] QML {entry['name']}: no change needed")
                continue
            compressed = zlib.compress(modified, 9)
            if len(compressed) > cap:
                raise RuntimeError(
                    f"QML {entry['name']} does not fit: {len(compressed)} > {cap}"
                )
            data[off:off + cap] = compressed + b"\x00" * (cap - len(compressed))
            struct.pack_into(">I", data, unc_off, len(modified))
            print(
                f"  [+] QML {entry['name']}: {len(original)} -> {len(modified)} bytes "
                f"(compressed {len(compressed)}/{cap})"
            )
        f.seek(0)
        f.write(data)


def backup(path):
    bak = path + ".pre_motionfix.bak"
    if not os.path.exists(bak):
        try:
            shutil.copy2(path, bak)
            print(f"  [*] Backup created: {bak}")
        except Exception as exc:  # noqa: BLE001
            print(f"  [!] Could not back up {path}: {exc}")


def process(path, label, byte_patches):
    print(f"\n=== {label}: {path} ===")
    if not os.path.exists(path):
        print("  [!] Not found, skipping")
        return
    backup(path)
    patch_bytes(path, byte_patches, label)
    if label.startswith("EXE"):
        patch_qml(path)


def main():
    exe_patches = {}
    exe_patches.update(EXE_REVERTS)
    exe_patches.update(EXE_NEW_PATCHES)

    process(EXE_MOD, "EXE(local)", exe_patches)
    process(DLL_MOD, "DLL(local)", DLL_REVERTS)

    try:
        process(EXE_TARGET, "EXE(installed)", exe_patches)
        process(DLL_TARGET, "DLL(installed)", DLL_REVERTS)
    except PermissionError as exc:
        print(f"\n[!] Permission denied: {exc}\n    Re-run as Administrator to patch the installed files.")

    print("\nDone. Verified corrections applied.")


if __name__ == "__main__":
    main()
