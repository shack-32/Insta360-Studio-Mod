import json
import os
import re
import tempfile
import unittest
from html.parser import HTMLParser

from export_debug import DebugRuntime, ExportDebugStore, render_debug_html


TASK_ONE = "11111111-1111-4111-8111-111111111111"
TASK_TWO = "22222222-2222-4222-8222-222222222222"


def line(clock, msg, pid=1000, tid=2000):
    return f"[12-28 {clock}]  {pid} {tid} I source.cc:0001:  {msg}"


def export_start(task_id, clock="22:00:00.000", pid=1000):
    return line(
        clock,
        f"[FUNC:service::ProjectExporter2::Start]:  Export2: exporting started, task_id: {{{task_id}}}",
        pid=pid,
    )


def perf_line(with_denoise=True, clock="22:00:02.000", pid=1000):
    items = [
        {
            "name": "MediaRenderNode",
            "sumTimeMs": 1000,
            "frameCount": 120,
            "maxTimeMs": 20,
            "minTimeMs": 2,
            "meanTimeMs": 8.3,
        }
    ]
    if with_denoise:
        items.insert(
            0,
            {
                "name": "block_denoise_filter",
                "sumTimeMs": 4200,
                "frameCount": 120,
                "maxTimeMs": 60,
                "minTimeMs": 20,
                "meanTimeMs": 35.0,
            },
        )
    return line(
        clock,
        "[FUNC:service::ProjectExporter2::InitExporterNotifier]:  "
        f"[RenderExporter2] Clip perfromanceDataList: {json.dumps(items)}",
        pid=pid,
    )


def base_on_lines(task_id=TASK_ONE, pid=1000):
    return [
        export_start(task_id, pid=pid),
        line("22:00:00.150", "Export2:   vEncOpt: codecId=173 width=3840 height=2160 fps=29.97 bitrate=50000000 isSpherical=0 fileType=mp4 sw_encode=0", pid=pid),
        line("22:00:00.300", "[FUNC:service::ProjectExporter2::InitExporterNotifier]:  [RenderExporter2] Clip Resource: F:/DCIM/clip.mp4", pid=pid),
        line("22:00:00.400", "[FUNC:service::ProjectExporter2::GetBlockDenoiseData]:  Export2: enable block denoiser, clip: 0, project exporter use denoise map: x5_sp", pid=pid),
        line("22:00:00.500", "algo_block_denoise.cc:0126:  [AlgoBlockDenoise] version is: 1-3.3", pid=pid),
        line("22:00:01.000", "algo_block_denoise.cc:0250:  init block denoise w 3840 h 2160 type 7", pid=pid),
        line("22:00:01.100", "RenderModelImpl.cc:0465:  render model: 0001 set post filters: ExternLutFilter, ColorAdjustFilter", pid=pid),
        line("22:00:01.200", "LutFilter.cc:0131:  filter in pass: 0", pid=pid),
        line("22:00:01.250", "GyroFilter.h:0170:  set stab type: kStill", pid=pid),
        line("22:00:01.300", "GyroFilter.h:0170:  set stab type: INS_ABSOLUTE_HORIZON_LINE_REFINE", pid=pid),
        line("22:00:01.350", "GyroFilter.cc:0889:  ReloadFilterLocked relativeHorizonThreshold: 0.663225", pid=pid),
        line("22:00:01.400", "GyroFilter.h:0147:  set footage filter: Auto Fov", pid=pid),
        line("22:00:01.500", "GyroFilter.h:0384:  set project type: 2", pid=pid),
        line("22:00:01.600", "FlowstateChooser.cc:0081:  flowstate ON, compute type: VULKAN, dst size: 4608, 4608", pid=pid),
        line("22:00:01.700", "FlowstateChooser.cc:0100:  flowstate init with single stabilizer", pid=pid),
        line("22:00:01.800", "SphereRenderModelImpl.cc:0609:  model: 123, set stabilizer: 00000205BE1A1D60", pid=pid),
        perf_line(True, clock="22:00:02.000", pid=pid),
        line("22:00:02.100", "render_exporter2_render.cc:0221:   RenderExporter2Render::End", pid=pid),
        line("22:00:02.200", "render_exporter2_render.cc:0221:   RenderExporter2Render::End", pid=pid),
    ]


class ExportDebugStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log_path = os.path.join(self.tmp.name, "export_debug.log")
        self.state_path = os.path.join(self.tmp.name, "state.json")
        self.snapshot = {
            "denoise_flag": True,
            "nothumb_flag": False,
            "look_name": "Cinema G2 Look",
            "look_file": "LUT-G2.cube",
            "captured_at": "2026-12-28T22:00:00",
        }
        self.store = ExportDebugStore(
            log_path=self.log_path,
            state_file=self.state_path,
            snapshot_provider=lambda: dict(self.snapshot),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def append(self, lines):
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write("\n" + "\n".join(lines) + "\n")

    def test_enabled_denoise_and_all_renderers_verified(self):
        self.append(base_on_lines())
        created = self.store.update(live=True)
        self.assertEqual(created, [TASK_ONE])
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertEqual(detail["status"], "completed")
        self.assertEqual(detail["resolution"], [3840, 2160])
        self.assertEqual(detail["denoise"]["state"], "pass")
        self.assertEqual(detail["denoise"]["verdict"], "Verified ON")
        self.assertEqual(detail["denoise"]["perf"]["frames"], 120)
        self.assertEqual(detail["lut"]["state"], "pass")
        self.assertEqual(detail["lut"]["verdict"], "Verified ON")
        self.assertTrue(detail["lut"]["executed"])
        self.assertEqual(detail["stabilization"]["state"], "pass")
        self.assertEqual(detail["stabilization"]["engine_type"], "INS_ABSOLUTE_HORIZON_LINE_REFINE")
        self.assertEqual(detail["stabilization"]["footage_filter"], "Auto Fov")
        self.assertIn("FlowState gyro", detail["stabilization"]["mode"])

    def test_disabled_denoise_verified_skipped(self):
        self.snapshot["denoise_flag"] = False
        lines = base_on_lines()
        lines = [
            item
            for item in lines
            if "GetBlockDenoiseData" not in item
            and "algo_block_denoise" not in item
            and "block_denoise_filter" not in item
        ]
        lines.insert(3, line("22:00:00.350", "default_frame_mapper.h:0051:  blockDenoiseMapper set frame mapper colortype 1"))
        lines.insert(-2, perf_line(False))
        self.append(lines)
        self.store.update(live=True)
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertEqual(detail["denoise"]["state"], "pass")
        self.assertEqual(detail["denoise"]["verdict"], "Verified OFF")
        self.assertEqual(detail["denoise"]["observed"], False)
        self.assertTrue(detail["denoise"]["mapper_only"])
        self.assertTrue(any("not proof" in alert["text"] for alert in detail["alerts"]))

    def test_requested_on_but_stock_gate_skipped_is_flagged(self):
        lines = [item for item in base_on_lines() if "GetBlockDenoiseData" not in item]
        lines = [
            item
            for item in lines
            if "algo_block_denoise" not in item and "block_denoise_filter" not in item
        ]
        lines.insert(3, line("22:00:00.350", "default_frame_mapper.h:0051:  blockDenoiseMapper set frame mapper colortype 1"))
        perf_without = perf_line(False, clock="22:00:02.000", pid=1000)
        lines = [item for item in lines if "Clip perfromanceDataList" not in item]
        lines.insert(-2, perf_without)
        self.append(lines)
        self.store.update(live=True)
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertEqual(detail["denoise"]["state"], "fail")
        self.assertEqual(detail["denoise"]["verdict"], "Mismatch")
        self.assertTrue(any("completed without instantiating" in alert["text"] for alert in detail["alerts"]))

    def test_started_without_filter_timing_is_unconfirmed_not_green(self):
        lines = [item for item in base_on_lines() if "Clip perfromanceDataList" not in item]
        lines.insert(-2, perf_line(False))
        self.append(lines)
        self.store.update(live=True)
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertEqual(detail["status"], "completed")
        self.assertTrue(detail["denoise"]["started"])
        self.assertFalse(detail["denoise"]["executed"])
        self.assertEqual(detail["denoise"]["state"], "warn")
        self.assertEqual(detail["denoise"]["verdict"], "Unconfirmed")
        self.assertTrue(any("no block_denoise_filter timing" in alert["text"] for alert in detail["alerts"]))

    def test_requested_off_but_denoise_ran_is_flagged(self):
        self.snapshot["denoise_flag"] = False
        self.append(base_on_lines())
        self.store.update(live=True)
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertEqual(detail["denoise"]["state"], "fail")
        self.assertTrue(any("still executed" in alert["text"] for alert in detail["alerts"]))

    def test_disabled_lut_and_stabilizer_show_observed_off(self):
        lines = base_on_lines()
        lines = [
            item.replace("ExternLutFilter, ColorAdjustFilter", "ColorAdjustFilter")
            for item in lines
            if "LutFilter.cc" not in item
            and "FlowstateChooser.cc:0081" not in item
            and "FlowstateChooser.cc:0100" not in item
            and "set stabilizer: 00000205BE1A1D60" not in item
        ]
        lines.insert(4, line("22:00:00.900", "FlowstateChooser.cc:0081:  flowstate OFF"))
        lines.insert(5, line("22:00:01.000", "SphereRenderModelImpl.cc:0609:  model: 123, set stabilizer: null"))
        self.append(lines)
        self.store.update(live=True)
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertEqual(detail["lut"]["state"], "off")
        self.assertEqual(detail["lut"]["verdict"], "Observed OFF")
        self.assertEqual(detail["stabilization"]["state"], "off")
        self.assertEqual(detail["stabilization"]["verdict"], "Observed OFF")

    def test_pretask_export_params_attach_to_new_task(self):
        first = [
            export_start(TASK_ONE, clock="22:00:00.000"),
            line("22:00:00.100", "Export2:   vEncOpt: codecId=173 width=1280 height=720 fps=30 bitrate=3000000"),
            line("22:00:00.200", "[RenderExporter2] Export Video Resolution:1280 * 720"),
            perf_line(False, clock="22:00:01.000"),
            line("22:00:01.100", "RenderExporter2Render::End"),
            line("22:00:01.200", "RenderExporter2Render::End"),
        ]
        second = [
            line("22:01:00.810", "[FUNC:service::LogExportParams]:  Export2:   vEncOpt: codecId=27 width=352 height=198 fps=29.97 bitrate=20000000"),
            line("22:01:00.811", "[FUNC:service::LogExportParams]:  Export2:   clip_count=1"),
            line("22:01:00.812", "[FUNC:service::LogExportParams]:  Export2:   clip[0] urls=[F:/DCIM/second.mp4;] start=0 end=33.3"),
            export_start(TASK_TWO, clock="22:01:00.813"),
            line("22:01:01.000", "[RenderExporter2] Export Video Resolution:352 * 198"),
            perf_line(False, clock="22:01:02.000"),
            line("22:01:02.100", "RenderExporter2Render::End"),
            line("22:01:02.200", "RenderExporter2Render::End"),
        ]
        self.snapshot["denoise_flag"] = False
        self.append(first)
        self.store.update(live=True)
        self.append(second)
        self.store.update(live=True)
        one = self.store.snapshot(TASK_ONE)["selected_task"]
        two = self.store.snapshot(TASK_TWO)["selected_task"]
        self.assertEqual(one["resolution"], [1280, 720])
        self.assertEqual(two["resolution"], [352, 198])
        self.assertEqual(two["clips"], ["F:/DCIM/second.mp4"])
        self.assertEqual(two["status"], "completed")

    def test_historical_task_without_snapshot_is_not_marked_mismatch(self):
        self.append(base_on_lines())
        self.store.update(live=False)
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertIsNone(detail["denoise"]["requested"])
        self.assertEqual(detail["denoise"]["state"], "info")
        self.assertEqual(detail["denoise"]["verdict"], "Observed ON")
        self.assertFalse(detail["alerts"])

    def test_mixed_build_is_flagged_on_the_task(self):
        self.snapshot["binary_state"] = {
            "exe_patched": False,
            "worker_patched": True,
            "state": "mixed",
        }
        self.append(base_on_lines())
        self.store.update(live=True)
        detail = self.store.snapshot(TASK_ONE)["selected_task"]
        self.assertTrue(any("mixed build" in alert["text"].lower() for alert in detail["alerts"]))
        self.assertEqual(detail["request"]["binary_state"]["state"], "mixed")

    def test_task_list_and_html_expose_required_contract(self):
        self.append(base_on_lines())
        self.store.update(live=True)
        payload = self.store.snapshot()
        self.assertEqual(payload["latest_task_id"], TASK_ONE)
        self.assertEqual(payload["task_count"], 1)
        html = render_debug_html()
        for required in (
            'id="taskList"',
            'id="verificationGrid"',
            'id="consoleSearch"',
            'id="captureBadge"',
            "Noise Reduction",
            "Restore LUT",
            "FlowState",
            "/debug/data?client=",
        ):
            self.assertIn(required, html)


class DebugRuntimeTests(unittest.TestCase):
    def test_debug_html_ids_are_unique_and_all_referenced_ids_exist(self):
        class IdCollector(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = []

            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if "id" in values:
                    self.ids.append(values["id"])

        html = render_debug_html()
        parser = IdCollector()
        parser.feed(html)
        self.assertEqual(len(parser.ids), len(set(parser.ids)), "duplicate element ids")
        references = set(re.findall(r'\$\("([^"]+)"\)', html)) | set(
            re.findall(r'getElementById\("([^"]+)"\)', html)
        )
        self.assertEqual(sorted(references - set(parser.ids)), [])

    def test_new_task_auto_opens_once_and_active_client_suppresses_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "export.log")
            flag_path = os.path.join(tmp, "debug.flag")
            state_path = os.path.join(tmp, "state.json")
            open(log_path, "w").close()
            snap = {
                "denoise_flag": True,
                "nothumb_flag": False,
                "look_name": "Stock Rec.709",
                "look_file": "00_Stock_Rec709.cube",
            }
            opened = []
            store = ExportDebugStore(log_path, lambda: dict(snap), state_path)
            runtime = DebugRuntime(
                store,
                lambda: dict(snap),
                port=8999,
                open_browser=opened.append,
                flag_path=flag_path,
                log_path=log_path,
            )
            runtime.start(background=False)
            self.assertTrue(os.path.exists(flag_path))

            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write("\n" + "\n".join(base_on_lines()) + "\n")
            self.assertEqual(runtime.scan_once(), TASK_ONE)
            self.assertEqual(opened, [f"http://127.0.0.1:8999/debug?task={TASK_ONE}"])

            # Fresh export with no page polling -> opens a second tab.
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write("\n" + "\n".join(base_on_lines(TASK_TWO)) + "\n")
            self.assertEqual(runtime.scan_once(), TASK_TWO)
            self.assertEqual(len(opened), 2)

            # A live debug page heartbeats, so the open page switches itself.
            runtime.note_client("client-test")
            task_three = "33333333-3333-4333-8333-333333333333"
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write("\n" + "\n".join(base_on_lines(task_three)) + "\n")
            self.assertIsNone(runtime.scan_once())
            self.assertEqual(len(opened), 2)
            payload = runtime.payload(task_three, "client-test")
            self.assertEqual(payload["latest_task_id"], task_three)
            self.assertEqual(payload["selected_task"]["id"], task_three)


if __name__ == "__main__":
    unittest.main()
