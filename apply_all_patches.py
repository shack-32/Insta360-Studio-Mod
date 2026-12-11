import os
import json
import shutil
import subprocess

MOD_DIR = os.path.dirname(os.path.abspath(__file__))
_LOCAL_INSTALL = os.path.expandvars(r"%LOCALAPPDATA%\Insta360\Apps\Insta360 Studio\current")
_PF_INSTALL = r"C:\Program Files\Insta360 Studio"
INSTALL_DIR = _LOCAL_INSTALL if os.path.exists(os.path.join(_LOCAL_INSTALL, "Insta360 Studio.exe")) else _PF_INSTALL
PATCHES_FILE = os.path.join(MOD_DIR, "patches.json")

EXE_TARGET = os.path.join(INSTALL_DIR, "Insta360 Studio.exe")
EXE_MOD = os.path.join(MOD_DIR, "Insta360 Studio_lutmod.exe")
EXE_STOCK = os.path.join(MOD_DIR, "Insta360 Studio_stock.exe")

DLL_TARGET = os.path.join(INSTALL_DIR, "studio_worker.dll")
DLL_MOD = os.path.join(MOD_DIR, "studio_worker_nodenoise.dll")
DLL_STOCK = os.path.join(MOD_DIR, "studio_worker_stock.dll")

from build_patches import apply_qml_patches_to_exe


def stop_studio_processes():
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Process -Name 'Insta360 Studio*', 'studio-exporter*', 'studio-thumbnail*', 'studio_worker*' -ErrorAction SilentlyContinue | Stop-Process -Force"],
            check=False,
        )
    except Exception:
        pass


def apply_byte_patches(data, file_patches, label):
    for p in file_patches:
        if p.get("type") != "bytes":
            continue
        offset = int(p["file_offset"], 16)
        orig_bytes = bytes.fromhex(p["original_hex"])
        patch_bytes = bytes.fromhex(p["patched_hex"])
        curr = bytes(data[offset:offset + len(patch_bytes)])
        if curr == patch_bytes:
            print(f"  [=] {label}: {p['name']} already patched")
        elif curr == orig_bytes:
            data[offset:offset + len(patch_bytes)] = patch_bytes
            print(f"  [+] {label}: {p['name']} @ {p['file_offset']}")
        else:
            raise RuntimeError(
                f"{label} byte mismatch at {p['file_offset']} ({p['name']}): "
                f"expected {orig_bytes.hex()[:16]}..., got {curr.hex()[:16]}..."
            )


def main():
    stop_studio_processes()
    with open(PATCHES_FILE, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    exe_patches = [p for p in manifest["patches"] if p["target"] == "Insta360 Studio.exe"]
    dll_patches = [p for p in manifest["patches"] if p["target"] == "studio_worker.dll"]

    print("[*] Building 6.0.8 modded EXE from stock...")
    with open(EXE_STOCK, "rb") as f:
        exe_data = bytearray(f.read())
    apply_byte_patches(exe_data, exe_patches, "EXE")
    apply_qml_patches_to_exe(exe_data)
    with open(EXE_MOD, "wb") as f:
        f.write(exe_data)
    print(f"  [OK] Saved {EXE_MOD}")

    print("\n[*] Building 6.0.8 modded DLL from stock...")
    with open(DLL_STOCK, "rb") as f:
        dll_data = bytearray(f.read())
    apply_byte_patches(dll_data, dll_patches, "DLL")
    with open(DLL_MOD, "wb") as f:
        f.write(dll_data)
    print(f"  [OK] Saved {DLL_MOD}")

    print("\n[*] Deploying to C:\\Program Files\\Insta360 Studio\\ and C:\\Users\\Public\\L.qml...")
    shutil.copyfile(EXE_MOD, EXE_TARGET)
    shutil.copyfile(DLL_MOD, DLL_TARGET)
    shutil.copyfile(os.path.join(MOD_DIR, "L.qml"), r"C:\Users\Public\L.qml")
    shutil.copyfile(os.path.join(MOD_DIR, "T.qml"), r"C:\Users\Public\T.qml")
    print("[OK] All 6.0.8 patches built and deployed!")


if __name__ == "__main__":
    main()
