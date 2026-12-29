import os
import json
import subprocess
import time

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
    # Windows releases image mappings asynchronously after termination.
    time.sleep(1.0)


def deploy_file(source, destination, label):
    """Copy a rebuilt binary with retries for transient Windows share locks."""
    last_error = None
    for attempt in range(6):
        try:
            with open(source, "rb") as fh:
                payload = fh.read()
            try:
                with open(destination, "rb") as fh:
                    if fh.read() == payload:
                        print(f"  [=] {label} already current")
                        return
            except OSError:
                pass
            with open(destination, "wb") as fh:
                fh.write(payload)
            print(f"  [+] deployed {label}")
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"Could not deploy {label} to {destination}: {last_error}")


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

    print("[*] Building 6.1.2 modded EXE from stock...")
    with open(EXE_STOCK, "rb") as f:
        exe_data = bytearray(f.read())
    apply_byte_patches(exe_data, exe_patches, "EXE")
    apply_qml_patches_to_exe(exe_data)
    with open(EXE_MOD, "wb") as f:
        f.write(exe_data)
    print(f"  [OK] Saved {EXE_MOD}")

    print("\n[*] Building 6.1.2 modded DLL from stock...")
    with open(DLL_STOCK, "rb") as f:
        dll_data = bytearray(f.read())
    apply_byte_patches(dll_data, dll_patches, "DLL")
    with open(DLL_MOD, "wb") as f:
        f.write(dll_data)
    print(f"  [OK] Saved {DLL_MOD}")

    print(f"\n[*] Deploying to {INSTALL_DIR} and C:\\Users\\Public\\...")
    deploy_file(EXE_MOD, EXE_TARGET, "Insta360 Studio.exe")
    deploy_file(DLL_MOD, DLL_TARGET, "studio_worker.dll")
    deploy_file(os.path.join(MOD_DIR, "L.qml"), r"C:\Users\Public\L.qml", "L.qml")
    deploy_file(os.path.join(MOD_DIR, "T.qml"), r"C:\Users\Public\T.qml", "T.qml")
    print("[OK] All 6.1.2 patches built and deployed!")


if __name__ == "__main__":
    main()
