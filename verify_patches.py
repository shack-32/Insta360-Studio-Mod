"""Static integrity checks for the built and deployed Insta360 Studio 6.1.2 mods."""

from __future__ import annotations

import hashlib
import contextlib
import io
import json
import os
import struct
import sys
import zlib

import capstone
import pefile

import build_patches as bp
import apply_all_patches as deploy


MOD_DIR = os.path.dirname(os.path.abspath(__file__))


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decompress_qml(data, offset):
    capacity = struct.unpack_from(">I", data, offset - 8)[0] - 4
    raw = zlib.decompress(bytes(data[offset:offset + capacity]))
    return raw.decode("utf-8")


def resolve_rip_target(ins):
    if "[rip +" not in ins.op_str:
        raise AssertionError(f"not a RIP-relative instruction: {ins.mnemonic} {ins.op_str}")
    disp = int(ins.op_str.split("[rip +", 1)[1].split("]", 1)[0].strip(), 16)
    return ins.address + ins.size + disp


def check_worker_semantics(mod_path):
    pe = pefile.PE(mod_path, fast_load=True)
    pe.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]]
    )
    data = open(mod_path, "rb").read()
    base = pe.OPTIONAL_HEADER.ImageBase
    iat = {
        imp.address - base: imp.name.decode("utf-8", "replace")
        for entry in pe.DIRECTORY_ENTRY_IMPORT
        for imp in entry.imports
        if imp.name
    }
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True

    def decode_va(va, count):
        off = pe.get_offset_from_rva(va - base)
        return list(md.disasm(data[off:off + count], va))

    gate_va = 0x184B1E5D0
    insns = decode_va(gate_va, 0x1C)
    expected = [
        ("sub", "rsp, 0x28"),
        ("lea", "rcx, [rip +"),
        ("call", "qword ptr [rip +"),
        ("add", "rsp, 0x28"),
        ("cmp", "eax, -1"),
        ("setne", "al"),
        ("ret", ""),
    ]
    if len(insns) != len(expected):
        raise AssertionError(f"gate instruction count {len(insns)} != {len(expected)}")
    for ins, (mnemonic, op) in zip(insns, expected):
        if ins.mnemonic != mnemonic or (op and not ins.op_str.startswith(op)):
            raise AssertionError(f"gate mismatch: {ins.mnemonic} {ins.op_str}, expected {mnemonic} {op}")
    flag_va = resolve_rip_target(insns[1])
    flag_off = pe.get_offset_from_rva(flag_va - base)
    if data[flag_off:flag_off + 29] != b"C:\\Users\\Public\\denoise.flag\x00":
        raise AssertionError("gate does not point at C:\\Users\\Public\\denoise.flag")
    getattr_va = resolve_rip_target(insns[2])
    if iat.get(getattr_va - base) != "GetFileAttributesA":
        raise AssertionError(f"gate IAT target is not GetFileAttributesA: {hex(getattr_va)}")

    helper_va = 0x188149290
    call_site_va = 0x18457325A
    call_off = pe.get_offset_from_rva(call_site_va - base)
    if data[call_off] != 0xE8:
        raise AssertionError("denoise call site is not a direct call")
    rel = struct.unpack_from("<i", data, call_off + 1)[0]
    target = call_site_va + 5 + rel
    if target != helper_va:
        raise AssertionError(f"denoise call target {hex(target)} != {hex(helper_va)}")

    helper = decode_va(helper_va, 0x2B6 - 0x290)
    if not helper or helper[-1].mnemonic != "ret":
        raise AssertionError("denoise helper does not end in ret")
    jumps = [i for i in helper if i.mnemonic in ("jmp", "je")]
    jmp_to_stock = []
    for ins in jumps:
        if ins.mnemonic != "jmp":
            continue
        try:
            operand = ins.op_str.strip()
            if operand.startswith("0x"):
                jmp_to_stock.append(int(operand, 16))
        except ValueError:
            pass
    if 0x184572E10 not in jmp_to_stock:
        raise AssertionError(f"denoise helper does not tail-jump to stock denoiser: {jmp_to_stock}")

    debug_call_off = pe.get_offset_from_rva(0x184619C3E - base)
    debug_rel = struct.unpack_from("<i", data, debug_call_off + 1)[0]
    debug_target = 0x184619C3E + 5 + debug_rel
    if debug_target != 0x1881492E0:
        raise AssertionError(f"debug log hook target {hex(debug_target)} != 0x1881492e0")
    if b"C:\\Users\\Public\\export_debug.log\x00" not in data[0x81488E0:0x8148A00]:
        raise AssertionError("debug log cave is missing the output log path")


def main():
    manifest_path = os.path.join(MOD_DIR, "patches.json")
    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)
    failures = []
    checks = 0
    if manifest.get("target_app_version") != "6.1.2":
        failures.append("patches.json target_app_version is not 6.1.2")
    checks += 1

    stock_paths = {
        "Insta360 Studio.exe": os.path.join(MOD_DIR, "Insta360 Studio_stock.exe"),
        "studio_worker.dll": os.path.join(MOD_DIR, "studio_worker_stock.dll"),
    }
    mod_paths = {
        "Insta360 Studio.exe": os.path.join(MOD_DIR, "Insta360 Studio_lutmod.exe"),
        "studio_worker.dll": os.path.join(MOD_DIR, "studio_worker_nodenoise.dll"),
    }
    stock = {name: bytearray(open(path, "rb").read()) for name, path in stock_paths.items()}
    mod = {name: bytearray(open(path, "rb").read()) for name, path in mod_paths.items()}
    ranges = {name: [] for name in stock}

    for patch in manifest["patches"]:
        if patch.get("type") != "bytes":
            continue
        target = patch["target"]
        offset = int(patch["file_offset"], 16)
        orig = bytes.fromhex(patch["original_hex"])
        patched = bytes.fromhex(patch["patched_hex"])
        if len(orig) != len(patched):
            failures.append(f"{patch['name']}: original/patched lengths differ")
            continue
        actual_stock = bytes(stock[target][offset:offset + len(orig)])
        if actual_stock != orig:
            failures.append(
                f"{patch['name']}: stock mismatch at {patch['file_offset']} "
                f"({actual_stock[:8].hex()} != {orig[:8].hex()})"
            )
        actual_mod = bytes(mod[target][offset:offset + len(patched)])
        if actual_mod != patched:
            failures.append(f"{patch['name']}: built binary does not contain patched bytes")
        ranges[target].append((offset, offset + len(patched), patch["name"]))
        checks += 3

    for target, spans in ranges.items():
        ordered = sorted(spans)
        for left, right in zip(ordered, ordered[1:]):
            if right[0] < left[1]:
                failures.append(f"overlapping patches in {target}: {left[2]} / {right[2]}")
        checks += 1

    # Build a full expected EXE and verify the emitted binary is byte-identical.
    expected_exe = bytearray(stock["Insta360 Studio.exe"])
    for patch in manifest["patches"]:
        if patch["target"] != "Insta360 Studio.exe" or patch.get("type") != "bytes":
            continue
        off = int(patch["file_offset"], 16)
        expected_exe[off:off + len(bytes.fromhex(patch["patched_hex"]))] = bytes.fromhex(
            patch["patched_hex"]
        )
    with contextlib.redirect_stdout(io.StringIO()):
        bp.apply_qml_patches_to_exe(expected_exe)
    if bytes(expected_exe) != bytes(mod["Insta360 Studio.exe"]):
        failures.append("Insta360 Studio_lutmod.exe differs from generated expected build")
    checks += 1

    expected_dll = bytearray(stock["studio_worker.dll"])
    for patch in manifest["patches"]:
        if patch["target"] != "studio_worker.dll" or patch.get("type") != "bytes":
            continue
        off = int(patch["file_offset"], 16)
        expected_dll[off:off + len(bytes.fromhex(patch["patched_hex"]))] = bytes.fromhex(
            patch["patched_hex"]
        )
    if bytes(expected_dll) != bytes(mod["studio_worker.dll"]):
        failures.append("studio_worker_nodenoise.dll differs from generated expected build")
    checks += 1

    # QML payload checks against the built EXE.
    exe_data = bytes(mod["Insta360 Studio.exe"])
    try:
        single = decompress_qml(exe_data, bp.QML_SINGLE_PROJECT_EXPORT_ZLIB)
        batch = decompress_qml(exe_data, bp.QML_BATCH_EXPORT_ZLIB)
        stab = decompress_qml(exe_data, bp.QML_STAB_SETTING_ZLIB)
        image_process = decompress_qml(exe_data, bp.QML_IMAGE_PROCESS_ZLIB)
        for label, text in [
            ("Single/Project export toggle", single),
            ("Batch export toggle", batch),
        ]:
            for needle in [
                "id: denoiseCheckBox",
                "Enable (slower, removes grain)",
                "?enabled=' + (enabled ? '1' : '0'), false);",
                "denoiseCheckBox.checked = !!resp.enabled;",
                "denoiseCheckBox.checked = !enabled;",
                "Qt.callLater(root.checkDenoiseState)",
            ]:
                if needle not in text:
                    failures.append(f"{label}: missing {needle!r}")
                checks += 1
        for needle in (
            "visible: viewModel.supportDirectionalLock",
            "visible: viewModel.supportPanoFpv",
            "visible: viewModel.supportFpv",
            "visible: viewModel.supportImmersionStab",
        ):
            if needle in stab:
                failures.append(f"StabSettingView.qml still gates {needle}")
            checks += 1
        if "readonly property bool filtersModifiable: true" not in image_process:
            failures.append("ImageProcess QML still gates filtersModifiable")
        if "C:/Users/Public/T.qml" not in image_process:
            failures.append("ImageProcess QML does not load the T.qml debug button")
        checks += 2
        view_len = struct.unpack_from(">I", exe_data, bp.QML_LUT_VIEW_LEN_OFF)[0]
        lut_view = exe_data[bp.QML_LUT_VIEW_LEN_OFF + 4:bp.QML_LUT_VIEW_LEN_OFF + 4 + view_len]
        if b"C:/Users/Public/L.qml" not in lut_view:
            failures.append("LutView.qml does not load the custom LUT selector")
        checks += 1
    except Exception as exc:
        failures.append(f"QML verification failed: {exc}")

    # Native semantics of the noise-reduction gate + debug hook.
    try:
        check_worker_semantics(mod_paths["studio_worker.dll"])
        checks += 10
    except Exception as exc:
        failures.append(f"worker semantics: {exc}")

    # Deployed binaries must match the freshly built artefacts.
    deployed = {}
    for name, mod_path in mod_paths.items():
        target = os.path.join(deploy.INSTALL_DIR, name)
        if not os.path.exists(target):
            failures.append(f"deployed target missing: {target}")
            continue
        deployed[name] = sha256(target)
        if deployed[name] != sha256(mod_path):
            failures.append(f"deployed {name} does not match rebuilt artefact")
        checks += 1
    for public_name, source_name in [
        ("L.qml", "L.qml"),
        ("T.qml", "T.qml"),
    ]:
        target = os.path.join(r"C:\Users\Public", public_name)
        source = os.path.join(MOD_DIR, source_name)
        if not os.path.exists(target):
            failures.append(f"deployed {target} is missing")
        elif sha256(target) != sha256(source):
            failures.append(f"deployed {target} is stale")
        checks += 1

    if failures:
        print(f"FAIL ({len(failures)} issue(s), {checks} checks)")
        for item in failures:
            print("  -", item)
        return 1
    print(f"PASS - {len(manifest['patches'])} manifest patches, {checks} integrity checks")
    for name in ("Insta360 Studio.exe", "studio_worker.dll"):
        print(f"  {name}: {deployed[name]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
