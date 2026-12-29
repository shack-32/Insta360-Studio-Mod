"""Execute both patched denoise gates in a safe mapping harness.

LoadLibraryEx(DONT_RESOLVE_DLL_REFERENCES) maps the deployed binaries without
running Studio's entry points. The worker gate needs only one IAT slot
(GetFileAttributesA), so we resolve that slot and call the exact patched gate.
The main-app getter is a leaf function that must always return true.
"""

from __future__ import annotations

import ctypes
import os
import sys


MOD_DIR = os.path.dirname(os.path.abspath(__file__))
DLL_PATH = os.path.join(MOD_DIR, "studio_worker_nodenoise.dll")
FLAG_PATH = r"C:\Users\Public\denoise.flag"
EXE_PATH = os.path.expandvars(
    r"%LOCALAPPDATA%\Insta360\Apps\Insta360 Studio\current\Insta360 Studio.exe"
)

GATE_RVA = 0x4B1E5D0
GET_FILE_ATTRIBUTES_IAT_RVA = 0x82846B0
FLAG_PATH_RVA = 0x81492B8
MAIN_GETTER_RVA = 0x3F16650
EXPORT_ELIGIBILITY_RVA = 0x852C670

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
kernel32.LoadLibraryExW.restype = ctypes.c_void_p
kernel32.FreeLibrary.argtypes = [ctypes.c_void_p]
kernel32.FreeLibrary.restype = ctypes.c_int
kernel32.VirtualProtect.argtypes = [
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.c_uint32,
    ctypes.POINTER(ctypes.c_uint32),
]
kernel32.VirtualProtect.restype = ctypes.c_int
kernel32.GetFileAttributesA.argtypes = [ctypes.c_char_p]
kernel32.GetFileAttributesA.restype = ctypes.c_uint32


def verify_worker_gate() -> bool:
    module = kernel32.LoadLibraryExW(DLL_PATH, None, 1)  # DONT_RESOLVE_DLL_REFERENCES
    if not module:
        print(f"FAIL - could not map {DLL_PATH}: Windows error {ctypes.get_last_error()}")
        return False
    try:
        mapped_path = ctypes.string_at(module + FLAG_PATH_RVA, 29)
        if mapped_path != FLAG_PATH.encode("ascii") + b"\x00":
            print(f"FAIL - mapped gate path is wrong: {mapped_path!r}")
            return False

        old_protect = ctypes.c_uint32()
        iat_slot = ctypes.c_void_p(module + GET_FILE_ATTRIBUTES_IAT_RVA)
        if not kernel32.VirtualProtect(iat_slot, ctypes.sizeof(ctypes.c_void_p), 0x04, ctypes.byref(old_protect)):
            print(f"FAIL - could not unprotect gate IAT slot: Windows error {ctypes.get_last_error()}")
            return False
        get_attrs = ctypes.cast(kernel32.GetFileAttributesA, ctypes.c_void_p).value
        ctypes.c_void_p.from_address(iat_slot.value).value = get_attrs
        kernel32.VirtualProtect(iat_slot, ctypes.sizeof(ctypes.c_void_p), old_protect.value, ctypes.byref(old_protect))

        gate = ctypes.CFUNCTYPE(ctypes.c_ubyte)(module + GATE_RVA)
        backup = FLAG_PATH + ".runtime_verify_backup"
        had_flag = os.path.exists(FLAG_PATH)
        if had_flag and os.path.exists(backup):
            print(f"FAIL - stale backup exists: {backup}")
            return False

        on_result = None
        off_result = None
        try:
            if not had_flag:
                with open(FLAG_PATH, "wb") as fh:
                    fh.write(b"1")
            on_result = bool(gate())

            if os.path.exists(FLAG_PATH):
                os.replace(FLAG_PATH, backup)
            off_result = bool(gate())
        finally:
            if os.path.exists(backup):
                os.replace(backup, FLAG_PATH)
            elif not had_flag and os.path.exists(FLAG_PATH):
                os.remove(FLAG_PATH)

        print(f"Gate with denoise.flag present: {on_result}")
        print(f"Gate with denoise.flag absent:  {off_result}")
        if not on_result or off_result:
            print("FAIL - gate did not follow C:\\Users\\Public\\denoise.flag")
            return False
        print("PASS - patched worker gate follows the Noise Reduction flag directly")
        return True
    finally:
        kernel32.FreeLibrary(module)


def verify_main_getter() -> bool:
    module = kernel32.LoadLibraryExW(EXE_PATH, None, 1)
    if not module:
        print(f"FAIL - could not map {EXE_PATH}: Windows error {ctypes.get_last_error()}")
        return False
    try:
        info = ctypes.string_at(module + MAIN_GETTER_RVA, 6)
        if info != bytes.fromhex("b001c3909090"):
            print(f"FAIL - main-app denoise getter bytes are {info.hex()}, expected b001c3909090")
            return False
        eligibility_bytes = ctypes.string_at(module + EXPORT_ELIGIBILITY_RVA, 6)
        if eligibility_bytes != bytes.fromhex("b001c3909090"):
            print(
                f"FAIL - export denoise eligibility helper bytes are {eligibility_bytes.hex()}, "
                "expected b001c3909090"
            )
            return False
        getter = ctypes.CFUNCTYPE(ctypes.c_ubyte)(module + MAIN_GETTER_RVA)
        eligibility = ctypes.CFUNCTYPE(ctypes.c_ubyte)(module + EXPORT_ELIGIBILITY_RVA)
        getter_result = bool(getter())
        eligibility_result = bool(eligibility())
        print(f"Main-app filter/denoise getter: {getter_result}")
        print(f"Export denoise eligibility helper: {eligibility_result}")
        if not getter_result or not eligibility_result:
            print("FAIL - main app will not request the export denoise pipeline")
            return False
        print("PASS - main app always forwards the denoise request to the worker gate")
        return True
    finally:
        kernel32.FreeLibrary(module)


def main() -> int:
    return 0 if (verify_worker_gate() and verify_main_getter()) else 1


if __name__ == "__main__":
    sys.exit(main())
