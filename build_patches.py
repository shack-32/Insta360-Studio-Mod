import os
import struct
import zlib
import re
import capstone

MOD_DIR = os.path.dirname(os.path.abspath(__file__))
_LOCAL_INSTALL = os.path.expandvars(r"%LOCALAPPDATA%\Insta360\Apps\Insta360 Studio\current")
_PF_INSTALL = r"C:\Program Files\Insta360 Studio"
INSTALL_DIR = _LOCAL_INSTALL if os.path.exists(os.path.join(_LOCAL_INSTALL, "Insta360 Studio.exe")) else _PF_INSTALL

EXE_TARGET = os.path.join(INSTALL_DIR, "Insta360 Studio.exe")
EXE_MOD = os.path.join(MOD_DIR, "Insta360 Studio_lutmod.exe")
EXE_STOCK = os.path.join(MOD_DIR, "Insta360 Studio_stock.exe")

DLL_TARGET = os.path.join(INSTALL_DIR, "studio_worker.dll")
DLL_MOD = os.path.join(MOD_DIR, "studio_worker_nodenoise.dll")
DLL_STOCK = os.path.join(MOD_DIR, "studio_worker_stock.dll")

# ---------------------------------------------------------
# 6.1.2 QML Resource Offsets (zlib stream offsets)
# ---------------------------------------------------------
QML_STAB_SETTING_ZLIB = 0x97CB2E9
QML_SELECTION_GROUP_ZLIB = 0x97EF127
QML_MOTION_BLUR_ZLIB = 0x97CEEF1
QML_UNDERWATER_ZLIB = 0x97D1825
QML_SINGLE_PROJECT_EXPORT_ZLIB = 0x97B77C4
QML_BATCH_EXPORT_ZLIB = 0x97C16D8
QML_LUT_VIEW_LEN_OFF = 0x97D06FC  # uncompressed (536 bytes)
QML_IMAGE_PROCESS_ZLIB = 0x97D0B74
QML_COLOR_ADJUST_ZLIB = 0x97D1F56

UNCOMPRESSED_VISIBILITY_QMLS = [
    ("PureShotView.qml", 0x97CF47E, b"visible: viewModel.supportPureShot", b"visible: true"),
    ("LocalToneMappingView.qml", 0x97CF682, b"visible: viewModel.supportLocalToneMapping", b"visible: true"),
    ("BeautyModeView.qml", 0x97D0918, b"visible: viewModel.supportBeautyMode", b"visible: true"),
    ("ColorPlusView.qml", 0x97D0E29, b"visible: viewModel.supportColorPlus", b"visible: true"),
    ("ColorAdjustView.qml", 0x97D169D, b"visible: MediaProcessViewModel.supportColorAdjust", b"visible: true"),
    ("HorizontalCorrectView.qml", 0x97D2258, b"visible: viewModel.supportHorizontalCorrect", b"visible: true"),
    ("PropellerGuardView.qml", 0x97D2B05, b"visible: root.viewModel.supportPropellerGuard", b"visible: true"),
    ("OptimizedOffsetView.qml", 0x97D3128, b"visible: viewModel.supportOptimizedOffset", b"visible: true"),
]

LUT_VIEW_PATCHED = (
    'import QtQuick\n'
    'import QtQuick.Layouts\n'
    'import InsTS 1.0\n'
    'import Common.ViewModel 1.0\n'
    'import "../../../../ins_control/common/container"\n'
    'InsDrawer{id:r;required property MediaProcessViewModel viewModel;title:TS.insTr("restore.lut");visible:true;checked:viewModel.enableLut\n'
    'Connections{target:r;function onSwitchClicked(c){viewModel.modifyLutEnable(c);viewModel.reportLutEnable(c)}}\n'
    'ColumnLayout{Layout.fillWidth:true\n'
    'Loader{Layout.fillWidth:true;source:"file:///C:/Users/Public/L.qml";onLoaded:{if(item)item.viewModel=r.viewModel}}}}'
).encode("utf-8")


def _patch_zlib_qml(data, zlib_off, transform_fn, label, strip_comments=True):
    cap = struct.unpack_from(">I", data, zlib_off - 8)[0] - 4
    orig_bytes = zlib.decompress(bytes(data[zlib_off:zlib_off + cap]))
    orig_text = orig_bytes.decode("utf-8")
    mod_text = transform_fn(orig_text)
    if mod_text == orig_text:
        print(f"  [=] QML {label}: already patched or no change")
        return False
    if strip_comments:
        mod_text = re.sub(r'// [^\n]*\n', '\n', mod_text)
    clean_bytes = mod_text.encode("utf-8")
    comp = zlib.compress(clean_bytes, 9)
    if len(comp) > cap:
        raise ValueError(f"QML {label} compressed size {len(comp)} exceeds capacity {cap}!")
    data[zlib_off:zlib_off + cap] = comp + b"\x00" * (cap - len(comp))
    struct.pack_into(">I", data, zlib_off - 4, len(clean_bytes))
    print(f"  [+] QML {label}: unc {len(orig_bytes)}->{len(clean_bytes)}, comp {len(comp)}/{cap}")
    return True


def _patch_single_and_project_export(text):
    t = text.replace("\r\n", "\n")
    old_enc = (
        "                    // Row 7（项目模式为 Row 4）: 编码格式（支持预设，在深色矩形内）\n"
        "                    InsLabel {\n"
        "                        Layout.row: 7"
    )
    if old_enc not in t:
        raise ValueError("old_enc not found in SingleVideoExportSettingPage.qml")
    new_sec = (
        "                    // Row 7: Denoise Toggle\n"
        "                    InsLabel {\n"
        "                        Layout.row: 7\n"
        "                        Layout.column: 0\n"
        "                        Layout.preferredWidth: 80\n"
        "                        Layout.maximumWidth: 80\n"
        "                        Layout.alignment: Qt.AlignLeft | Qt.AlignVCenter\n"
        "                        Layout.preferredHeight: itemHeight\n"
        "                        horizontalAlignment: Text.AlignLeft\n"
        "                        color: InsUI.colorStandardSubtext\n"
        "                        text: \"Denoise:\"\n"
        "                    }\n\n"
        "                    Item {\n"
        "                        Layout.row: 7\n"
        "                        Layout.column: 1\n"
        "                        Layout.fillWidth: true\n"
        "                        Layout.preferredHeight: 30\n\n"
        "                        RowLayout {\n"
        "                            anchors.fill: parent\n"
        "                            spacing: 8\n\n"
        "                            InsMultiCheckBox {\n"
        "                                id: denoiseCheckBox\n"
        "                                checked: false\n"
        "                                text: \"Enable (slower, removes grain)\"\n"
        "                                onToggled: {\n"
        "                                    root.setDenoiseState(checked)\n"
        "                                }\n"
        "                            }\n"
        "                        }\n"
        "                    }\n\n"
        "                    // Row 8: 编码格式\n"
        "                    InsLabel {\n"
        "                        Layout.row: 8"
    )
    t = t.replace(old_enc, new_sec, 1)

    old_combo = "                    InsComboBox {\n                        id: encodeFormatCombox\n                        Layout.row: 7"
    new_combo = "                    InsComboBox {\n                        id: encodeFormatCombox\n                        Layout.row: 8"
    if old_combo not in t:
        raise ValueError("old_combo not found in SingleVideoExportSettingPage.qml")
    t = t.replace(old_combo, new_combo, 1)

    old_cs_lbl = "                    // Row 8: 色彩空间"
    pos_cs = t.find(old_cs_lbl)
    pos_row13 = t.find("// Row 13:", pos_cs)
    if pos_cs == -1 or pos_row13 == -1:
        raise ValueError("Color space block not found in SingleVideoExportSettingPage.qml")
    cs_block = t[pos_cs:pos_row13].replace("Layout.row: 8", "Layout.row: 9")
    t = t[:pos_cs] + cs_block + t[pos_row13:]

    root_anchor = "    function onDialogClosing() {"
    methods = (
        "    function checkDenoiseState() {\n"
        "        var xhr = new XMLHttpRequest();\n"
        "        xhr.open('GET', 'http://127.0.0.1:8999/denoise', true);\n"
        "        xhr.onreadystatechange = function() {\n"
        "            if (xhr.readyState === XMLHttpRequest.DONE && xhr.status === 200) {\n"
        "                try {\n"
        "                    var resp = JSON.parse(xhr.responseText);\n"
        "                    if (typeof resp.enabled !== 'undefined') {\n"
        "                        denoiseCheckBox.checked = !!resp.enabled;\n"
        "                    }\n"
        "                } catch(e) {}\n"
        "            }\n"
        "        };\n"
        "        xhr.send();\n"
        "    }\n\n"
        "    function setDenoiseState(enabled) {\n"
        "        var xhr = new XMLHttpRequest();\n"
        "        xhr.open('GET', 'http://127.0.0.1:8999/denoise?enabled=' + (enabled ? '1' : '0'), false);\n"
        "        try {\n"
        "            xhr.send();\n"
        "            if (xhr.status === 200) {\n"
        "                var resp = JSON.parse(xhr.responseText);\n"
        "                if (typeof resp.enabled !== 'undefined') {\n"
        "                    denoiseCheckBox.checked = !!resp.enabled;\n"
        "                }\n"
        "            } else {\n"
        "                denoiseCheckBox.checked = !enabled;\n"
        "            }\n"
        "        } catch(e) {\n"
        "            denoiseCheckBox.checked = !enabled;\n"
        "        }\n"
        "    }\n\n"
        "    function onDialogClosing() {"
    )
    if root_anchor not in t:
        raise ValueError("root_anchor not found in SingleVideoExportSettingPage.qml")
    t = t.replace(root_anchor, methods, 1)

    on_comp = "Qt.callLater(syncAllComboBoxes)"
    if on_comp not in t:
        raise ValueError("on_comp not found in SingleVideoExportSettingPage.qml")
    t = t.replace(on_comp, "Qt.callLater(syncAllComboBoxes)\n        Qt.callLater(root.checkDenoiseState)", 1)
    return t


def _patch_batch_export(text):
    t = text.replace("\r\n", "\n")
    imp_anchor = 'import "../../../ins_control/common/text"'
    if imp_anchor not in t:
        raise ValueError("imp_anchor not found in ExportSettingCommon")
    t = t.replace(imp_anchor, imp_anchor + '\nimport "../../../ins_control/common/check_box"', 1)

    comp_anchor = "    Component.onCompleted: {\n        root.ready = true\n    }"
    if comp_anchor not in t:
        raise ValueError("comp_anchor not found in ExportSettingCommon")
    methods = (
        "    function checkDenoiseState() {\n"
        "        var xhr = new XMLHttpRequest();\n"
        "        xhr.open('GET', 'http://127.0.0.1:8999/denoise', true);\n"
        "        xhr.onreadystatechange = function() {\n"
        "            if (xhr.readyState === XMLHttpRequest.DONE && xhr.status === 200) {\n"
        "                try {\n"
        "                    var resp = JSON.parse(xhr.responseText);\n"
        "                    if (typeof resp.enabled !== 'undefined') {\n"
        "                        denoiseCheckBox.checked = !!resp.enabled;\n"
        "                    }\n"
        "                } catch(e) {}\n"
        "            }\n"
        "        };\n"
        "        xhr.send();\n"
        "    }\n\n"
        "    function setDenoiseState(enabled) {\n"
        "        var xhr = new XMLHttpRequest();\n"
        "        xhr.open('GET', 'http://127.0.0.1:8999/denoise?enabled=' + (enabled ? '1' : '0'), false);\n"
        "        try {\n"
        "            xhr.send();\n"
        "            if (xhr.status === 200) {\n"
        "                var resp = JSON.parse(xhr.responseText);\n"
        "                if (typeof resp.enabled !== 'undefined') {\n"
        "                    denoiseCheckBox.checked = !!resp.enabled;\n"
        "                }\n"
        "            } else {\n"
        "                denoiseCheckBox.checked = !enabled;\n"
        "            }\n"
        "        } catch(e) {\n"
        "            denoiseCheckBox.checked = !enabled;\n"
        "        }\n"
        "    }\n\n"
        "    Component.onCompleted: {\n        root.ready = true\n        Qt.callLater(root.checkDenoiseState)\n    }"
    )
    t = t.replace(comp_anchor, methods, 1)

    enc_anchor = "            BatchOptionComboBox {\n                id: encodeFormatBox"
    if enc_anchor not in t:
        raise ValueError("enc_anchor not found in ExportSettingCommon")
    denoise_row = (
        "            RowLayout {\n"
        "                visible: root.videoOptions\n"
        "                Layout.fillWidth: true\n"
        "                spacing: 8\n"
        "                InsLabel {\n"
        "                    Layout.alignment: Qt.AlignVCenter\n"
        "                    Layout.maximumWidth: 100\n"
        "                    color: InsUI.colorStandardSubtext\n"
        "                    text: \"Denoise:\"\n"
        "                }\n"
        "                InsMultiCheckBox {\n"
        "                    id: denoiseCheckBox\n"
        "                    checked: false\n"
        "                    text: \"Enable (slower, removes grain)\"\n"
        "                    onToggled: {\n"
        "                        root.setDenoiseState(checked)\n"
        "                    }\n"
        "                }\n"
        "            }\n\n"
    )
    t = t.replace(enc_anchor, denoise_row + enc_anchor, 1)
    return t


def apply_qml_patches_to_exe(data):
    _patch_zlib_qml(
        data,
        QML_STAB_SETTING_ZLIB,
        lambda s: s.replace(
            "visible: viewModel.supportDirectionalLock", "visible: true"
        ).replace(
            "visible: viewModel.supportPanoFpv", "visible: true"
        ).replace(
            "visible: viewModel.supportFpv", "visible: true"
        ).replace(
            "visible: viewModel.supportImmersionStab", "visible: true"
        ),
        "StabSettingView.qml",
        strip_comments=False,
    )
    _patch_zlib_qml(
        data,
        QML_SELECTION_GROUP_ZLIB,
        lambda s: s.replace(
            "visible: model.visible !== undefined ? model.visible : true", "visible: true"
        ).replace(
            "enabled: model.enabled !== undefined ? model.enabled : true", "enabled: true"
        ),
        "SelectionGroupView.qml",
        strip_comments=False,
    )
    _patch_zlib_qml(
        data,
        QML_MOTION_BLUR_ZLIB,
        lambda s: s.replace("visible: viewModel.supportMotionBlur", "visible: true"),
        "MotionBlurSettingView.qml",
        strip_comments=False,
    )
    _patch_zlib_qml(
        data,
        QML_UNDERWATER_ZLIB,
        lambda s: s.replace("visible: viewModel.supportUnderWaterCorrect", "visible: true"),
        "UnderwaterColorRendition.qml",
        strip_comments=False,
    )
    _patch_zlib_qml(data, QML_SINGLE_PROJECT_EXPORT_ZLIB, _patch_single_and_project_export, "SingleVideo & Project Export")
    _patch_zlib_qml(data, QML_BATCH_EXPORT_ZLIB, _patch_batch_export, "Batch Export (ExportSettingCommon)")
    _patch_zlib_qml(
        data,
        QML_IMAGE_PROCESS_ZLIB,
        lambda s: s.replace(
            "readonly property bool filtersModifiable: MediaProcessViewModel.filtersModifiable",
            "readonly property bool filtersModifiable: true"
        ).replace(
            "        // 调色\r\n        ColorAdjustView {\r\n            Layout.fillWidth: true\r\n            enabled: root.filtersModifiable\r\n        }",
            "        ColorAdjustView {\n            Layout.fillWidth: true\n            enabled: root.filtersModifiable\n        }\n\n        Loader {\n            Layout.fillWidth: true\n            source: \"file:///C:/Users/Public/T.qml\"\n        }"
        ),
        "ImageProcess filtersModifiable + T.qml",
        strip_comments=True,
    )
    _patch_zlib_qml(
        data,
        QML_COLOR_ADJUST_ZLIB,
        lambda s: s.replace("visible: MediaProcessViewModel.supportColorAdjust", "visible: true"),
        "ColorAdjust visible",
        strip_comments=False,
    )

    # Uncompressed LutView.qml
    slot_len = struct.unpack_from(">I", data, QML_LUT_VIEW_LEN_OFF)[0]
    if slot_len != 536:
        raise ValueError(f"Unexpected LutView.qml slot_len={slot_len} at 0x{QML_LUT_VIEW_LEN_OFF:X}")
    padded_lut = LUT_VIEW_PATCHED + b" " * (slot_len - len(LUT_VIEW_PATCHED))
    data[QML_LUT_VIEW_LEN_OFF + 4:QML_LUT_VIEW_LEN_OFF + 4 + slot_len] = padded_lut
    print(f"  [+] QML LutView.qml: {len(LUT_VIEW_PATCHED)}/{slot_len} bytes")

    # Uncompressed Imaging & Stitching visibility unlocks
    for qml_name, len_off, old_b, new_b in UNCOMPRESSED_VISIBILITY_QMLS:
        q_len = struct.unpack_from(">I", data, len_off)[0]
        raw = bytes(data[len_off + 4:len_off + 4 + q_len])
        if old_b not in raw:
            print(f"  [=] QML {qml_name}: already patched or pattern missing")
            continue
        mod = raw.replace(old_b, new_b)
        padded = mod + b" " * (q_len - len(mod))
        data[len_off + 4:len_off + 4 + q_len] = padded
        print(f"  [+] QML {qml_name}: unlocked ({q_len} bytes)")

if __name__ == "__main__":
    print("Insta360 Studio 6.1.2 QML patch helpers. Use apply_all_patches.py to build/deploy.")
