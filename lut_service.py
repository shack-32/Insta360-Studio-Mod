import os
import sys
import json
import shutil
import re
import glob
import time
import io
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

try:
    import numpy as np
    from PIL import Image, ImageOps
except Exception:  # pragma: no cover - optional preview support
    np = None
    Image = None
    ImageOps = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CUSTOM_LUTS_DIR = os.path.join(SCRIPT_DIR, "Custom_LUTs")
_LOCAL_ILOG = os.path.expandvars(r"%LOCALAPPDATA%\Insta360\Apps\Insta360 Studio\current\data\i_log")
_PF_ILOG = r"C:\Program Files\Insta360 Studio\data\i_log"
STUDIO_ILOG_DIR = _LOCAL_ILOG if os.path.isdir(_LOCAL_ILOG) else _PF_ILOG
LOG_FILE = os.path.join(SCRIPT_DIR, "lut_service.log")
PORT = 8999

# Studio caches per-clip thumbnails here; the most recently written one is the
# best proxy for the clip the user currently has open.
FOOTAGE_PROJECT_DIR = os.path.join(os.path.expanduser("~"), "Documents", "Insta360", "Studio", "FootageProject")
PREVIEW_SIZE = (160, 90)
_preview_cache = {}
_lut_cache = {}
_preview_lock = threading.Lock()

TARGET_LUTS = [
    "X5_I-Log_To_Rec.709_V1.0.cube",
    "AcePro2_I-Log_To_Rec.709_V1.0.cube",
    "X6_I-Log_To_Rec.709_V1.4.cube",
    "Luna_I-Log_to_Rec709.cube"
]

def log(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass

def normalize_cube_content(content_str, fallback_title="Custom Look"):
    raw_lines = content_str.splitlines()
    title = fallback_title
    size = None
    data_lines = []

    for line in raw_lines:
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        if s.startswith('TITLE'):
            t = s[5:].strip().strip('"\'')
            if t:
                title = t
        elif s.startswith('LUT_3D_SIZE'):
            parts = s.split()
            if len(parts) >= 2 and parts[1].isdigit():
                size = int(parts[1])
        elif s.startswith('DOMAIN_') or s.startswith('LUT_1D_'):
            continue
        else:
            parts = s.split()
            if len(parts) >= 3:
                try:
                    r = max(0.0, min(1.0, float(parts[0])))
                    g = max(0.0, min(1.0, float(parts[1])))
                    b = max(0.0, min(1.0, float(parts[2])))
                    # CRITICAL: NO trailing space. Qt's QString::split(" ") creates an empty 4th token
                    # if a trailing space is present, causing numPixel * 3 == rgb16.size() to fail and crash!
                    data_lines.append(f"{r:.6f} {g:.6f} {b:.6f}\r\n")
                except ValueError:
                    pass

    if not size or len(data_lines) != size**3:
        return None

    out = [f'TITLE "{title}"\r\n', f'LUT_3D_SIZE {size}\r\n\r\n']
    out.extend(data_lines)
    return "".join(out).encode("latin1")

def deploy_lut_to_studio(src_path):
    try:
        with open(src_path, "r", encoding="latin1") as f:
            content = f.read()
        fallback = os.path.splitext(os.path.basename(src_path))[0]
        normalized = normalize_cube_content(content, fallback)
        if not normalized:
            # Safe fallback if input file corrupted
            stock_path = os.path.join(CUSTOM_LUTS_DIR, "00_Stock_Rec709.cube")
            with open(stock_path, "rb") as f:
                normalized = f.read()

        success = 0
        for target in TARGET_LUTS:
            dest = os.path.join(STUDIO_ILOG_DIR, target)
            try:
                with open(dest, "wb") as f:
                    f.write(normalized)
                success += 1
            except Exception:
                pass
        return success
    except Exception as e:
        log(f"Error deploying LUT: {e}")
        return 0

def get_lut_files():
    if not os.path.exists(CUSTOM_LUTS_DIR):
        return []
    # Dynamic live rescan of the Custom_LUTs directory
    files = [f for f in os.listdir(CUSTOM_LUTS_DIR) if f.lower().endswith(".cube")]
    # Ensure stock is first
    stock_files = [f for f in files if "stock" in f.lower() or f.startswith("00_")]
    other_files = [f for f in files if f not in stock_files]
    stock_files.sort()
    other_files.sort(key=lambda s: s.lower())
    return stock_files + other_files

KNOWN_LABELS = {
    "00_Stock_Rec709.cube": "Stock Rec.709",
    "7Drk21.cube": "7Drk Dark Night",
    "Art_Luts.cube": "Art LUTs",
    "awalk_lut_7.A001_06170540_C038.cube": "A Walk In Park",
    "BLUE_HORROR_REC709_V1.cube": "Blue Horror Film",
    "Blue_Phantom.cube": "Blue Phantom",
    "cannon_cool_corr_look_224.9R8A3608.cube": "Canon Cool Look",
    "Choi_Hung_Estate_02.cube": "Choi Hung Estate",
    "CineStill-800-T-V1.0--N125.cube": "CineStill 800T",
    "Cool_Natural_Breeze.cube": "Cool Natural Breeze",
    "DAY_FOR_NIGHT.cube": "Day For Night",
    "Erdemfilms_NIGHTVISION_gx80__4.P1010446.cube": "Night Vision IR",
    "interview-cool_17.C0003.cube": "Interview Cool",
    "Johnny_Isaya_1.A030_12160145_C051.cube": "Johnny Isaya Tone",
    "Kodak_2383_Base_Lut_Rec.709_2.4_IG__ashikulislam3251.cube": "Kodak 2383 Film",
    "kuch_hatke_sahil.cube": "Warm Amber Glow",
    "luck.cube": "Lucky Punch",
    "LUT-G2.cube": "Cinema G2 Look",
    "MERRY_MEN_II.cube": "Merry Men Rich",
    "Ramazan-Kocaturk-Slog3_to_cinematic-dis-cekim-121.cube": "Cinematic Golden Hour",
    "SMDfilm_net.cube": "SMD Film Color",
    "TDH-LUT.cube": "TDH Rich Contrast",
    "TP-REC709_Gam_Corr.cube": "Gamma Correct Film",
    "Untitled_1.MVI_0401.cube": "Vivid Daylight",
    "X5_I-Log_To_Rec.709_V1.0.cube": "X5 Official I-Log",
    "Fuji ETERNA 250D Fuji 3510 (by Adobe).cube": "Fuji Eterna 250D 3510",
    "Fuji ETERNA 250D Kodak 2395 (by Adobe).cube": "Fuji Eterna 250D 2395",
    "Fuji F125 Kodak 2393 (by Adobe).cube": "Fuji F125 Kodak 2393",
    "Fuji F125 Kodak 2395 (by Adobe).cube": "Fuji F125 Kodak 2395",
    "Fuji REALA 500D Kodak 2393 (by Adobe).cube": "Fuji Reala 500D 2393",
    "Kodak 5205 Fuji 3510 (by Adobe).cube": "Kodak 5205 Fuji 3510",
    "Kodak 5218 Kodak 2383 (by Adobe).cube": "Kodak 5218 Kodak 2383",
    "Kodak 5218 Kodak 2395 (by Adobe).cube": "Kodak 5218 Kodak 2395",
    "Exterior.cube": "Exterior Daylight",
    "Interior.cube": "Interior Ambient",
    "HDR.cube": "HDR Punch",
    "Hyperlapse.cube": "Hyperlapse Vivid",
    "Night.cube": "Night City Lights",
    "rec709_natural_look_82.2G4A0029.cube": "Natural Rec709 Look",
    "---_M.Fahri_-_AnalogFilmPack_-_100c_Negative.cube": "Analog 100c Negative",
    "---_M.Fahri_-_AnalogFilmPack_-_400h.cube": "Analog Film 400h",
    "---_M.Fahri_-_AnalogFilmPack_-_Portrait_400_Nc.cube": "Portrait 400 NC"
}

def format_lut_label(filename):
    if filename in KNOWN_LABELS:
        return KNOWN_LABELS[filename]
    name = os.path.splitext(filename)[0]
    if name.startswith("00_") or name.startswith("---_"):
        name = name.lstrip("-0_")
    name = re.sub(r'\(by Adobe\)', '', name, flags=re.IGNORECASE)
    name = re.sub(r'[\._\-]+', ' ', name)
    name = re.sub(r'\s+', ' ', name).strip()
    words = [w.capitalize() if not w.isupper() else w for w in name.split(' ')]
    name = " ".join(words)
    if len(name) > 24:
        name = name[:22] + ".."
    return name

def reset_to_stock():
    stock_path = os.path.join(CUSTOM_LUTS_DIR, "00_Stock_Rec709.cube")
    if not os.path.exists(stock_path):
        return False
    return deploy_lut_to_studio(stock_path) == len(TARGET_LUTS)

def get_active_index(files):
    sample = os.path.join(STUDIO_ILOG_DIR, TARGET_LUTS[0])
    if not os.path.exists(sample) or not files:
        return 0
    try:
        sample_size = os.path.getsize(sample)
        with open(sample, "rb") as f:
            sample_bytes = f.read(2048)
        for idx, f_name in enumerate(files):
            p = os.path.join(CUSTOM_LUTS_DIR, f_name)
            if os.path.getsize(p) == sample_size:
                with open(p, "rb") as f2:
                    if f2.read(2048) == sample_bytes:
                        return idx
    except Exception:
        pass
    return 0


# ---------------------------------------------------------------------------
# Thumbnail preview support
#   Renders each LUT over the most recent Studio clip thumbnail so the look
#   cards show a real image instead of an abstract colour swatch.
# ---------------------------------------------------------------------------
def find_current_thumbnail():
    """Return (path, mtime) of the most recently written Studio thumbnail."""
    if not os.path.isdir(FOOTAGE_PROJECT_DIR):
        return None, 0.0
    patterns = [
        os.path.join(FOOTAGE_PROJECT_DIR, "*", "thumbnail", "preview_cover.jpg"),
        os.path.join(FOOTAGE_PROJECT_DIR, "*", "thumbnail", "seek_0.jpg"),
        os.path.join(FOOTAGE_PROJECT_DIR, "*", "thumbnail", "simple_cover.jpg"),
    ]
    for pattern in patterns:
        files = glob.glob(pattern)
        if files:
            latest = max(files, key=os.path.getmtime)
            return latest, os.path.getmtime(latest)
    return None, 0.0


def load_cube_array(path):
    """Parse a .cube file into a float32 (N, N, N, 3) numpy array."""
    if np is None:
        return None
    size = None
    data = []
    try:
        with open(path, "r", encoding="latin1") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                if s.startswith("LUT_3D_SIZE"):
                    parts = s.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        size = int(parts[1])
                    continue
                if s.startswith("TITLE") or s.startswith("DOMAIN_") or s.startswith("LUT_1D_"):
                    continue
                parts = s.split()
                if len(parts) >= 3:
                    try:
                        data.append((float(parts[0]), float(parts[1]), float(parts[2])))
                    except ValueError:
                        pass
    except Exception:
        return None
    if not size or len(data) != size ** 3:
        return None
    # .cube ordering: red changes fastest, then green, then blue.
    return np.asarray(data, dtype=np.float32).reshape((size, size, size, 3))


def get_lut_array(path):
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    key = (path, mtime)
    with _preview_lock:
        cached = _lut_cache.get(key)
    if cached is not None:
        return cached
    arr = load_cube_array(path)
    if arr is not None:
        with _preview_lock:
            if len(_lut_cache) > 128:
                _lut_cache.clear()
            _lut_cache[key] = arr
    return arr


def apply_lut_to_image(img, lut):
    """Apply a 3D LUT to a PIL RGB image using trilinear interpolation."""
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    n = lut.shape[0]
    r = arr[..., 0] * (n - 1)
    g = arr[..., 1] * (n - 1)
    b = arr[..., 2] * (n - 1)

    r0 = np.floor(r).astype(np.int32)
    g0 = np.floor(g).astype(np.int32)
    b0 = np.floor(b).astype(np.int32)
    r1 = np.minimum(r0 + 1, n - 1)
    g1 = np.minimum(g0 + 1, n - 1)
    b1 = np.minimum(b0 + 1, n - 1)

    dr = (r - r0)[..., None]
    dg = (g - g0)[..., None]
    db = (b - b0)[..., None]

    c00 = lut[b0, g0, r0] * (1 - dr) + lut[b0, g0, r1] * dr
    c01 = lut[b1, g0, r0] * (1 - dr) + lut[b1, g0, r1] * dr
    c10 = lut[b0, g1, r0] * (1 - dr) + lut[b0, g1, r1] * dr
    c11 = lut[b1, g1, r0] * (1 - dr) + lut[b1, g1, r1] * dr
    c0 = c00 * (1 - dg) + c10 * dg
    c1 = c01 * (1 - dg) + c11 * dg
    out = c0 * (1 - db) + c1 * db
    out = np.clip(out, 0.0, 1.0)
    return Image.fromarray((out * 255.0 + 0.5).astype(np.uint8), "RGB")


def render_lut_preview(index, files, force=False):
    """Return JPEG bytes for `files[index]` applied over the current thumbnail."""
    if Image is None or np is None:
        return None
    if not (0 <= index < len(files)):
        return None
    thumb_path, thumb_mtime = find_current_thumbnail()
    if thumb_path is None:
        return None
    lut_path = os.path.join(CUSTOM_LUTS_DIR, files[index])
    if not os.path.exists(lut_path):
        return None

    key = (files[index], thumb_path, round(thumb_mtime, 3))
    if not force:
        with _preview_lock:
            cached = _preview_cache.get(key)
        if cached is not None:
            return cached

    lut = get_lut_array(lut_path)
    if lut is None:
        return None
    try:
        with Image.open(thumb_path) as img:
            img = ImageOps.fit(img.convert("RGB"), PREVIEW_SIZE, Image.LANCZOS)
            result = apply_lut_to_image(img, lut)
    except Exception as exc:
        log(f"Preview error for {files[index]}: {exc}")
        return None

    buf = io.BytesIO()
    result.save(buf, format="JPEG", quality=88)
    data = buf.getvalue()
    with _preview_lock:
        if len(_preview_cache) > 256:
            _preview_cache.clear()
        _preview_cache[key] = data
    return data


class LutRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Connection", "close")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # Dynamic rescan on every request
        files = get_lut_files()

        if path == "/ping":
            resp = json.dumps({"status": "ok", "lut_count": len(files)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif path in ("/list", "/rescan"):
            labels = [format_lut_label(f) for f in files]
            active_idx = get_active_index(files)
            thumb_path, thumb_mtime = find_current_thumbnail()
            resp = json.dumps({
                "files": files,
                "labels": labels,
                "active_index": active_idx,
                "count": len(files),
                "thumb_mtime": round(thumb_mtime, 3),
                "has_thumbnail": thumb_path is not None
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif path == "/preview":
            try:
                idx = int(query.get("index", [0])[0])
            except ValueError:
                idx = 0
            data = render_lut_preview(idx, files)
            if data is None and Image is not None:
                # Fall back to the raw thumbnail so the cards still show a frame.
                thumb_path, _ = find_current_thumbnail()
                if thumb_path:
                    try:
                        with Image.open(thumb_path) as img:
                            img = ImageOps.fit(img.convert("RGB"), PREVIEW_SIZE, Image.LANCZOS)
                            buf = io.BytesIO()
                            img.save(buf, format="JPEG", quality=88)
                            data = buf.getvalue()
                    except Exception:
                        data = None
            if data is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        elif path == "/reset":
            ok = reset_to_stock()
            resp = json.dumps({
                "status": "ok" if ok else "error",
                "active": "00_Stock_Rec709.cube",
                "index": 0,
                "count": len(files)
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif path == "/switch":
            idx = int(query.get("index", [0])[0])
            if 0 <= idx < len(files):
                selected = files[idx]
                src = os.path.join(CUSTOM_LUTS_DIR, selected)
                # Automatically normalizes formatting to prevent any engine crashes
                success_count = deploy_lut_to_studio(src)
                resp = json.dumps({
                    "status": "ok",
                    "active": selected,
                    "index": idx,
                    "copied": success_count
                }).encode("utf-8")
            else:
                resp = json.dumps({"status": "error", "message": "invalid index"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif path == "/denoise":
            flag_file = r"C:\Users\Public\denoise.flag"
            if "enabled" in query:
                val = query["enabled"][0].strip().lower()
                if val in ("1", "true", "yes", "on"):
                    try:
                        with open(flag_file, "wb") as f:
                            f.write(b"1")
                        log("Export Noise Reduction ENABLED (C:\\Users\\Public\\denoise.flag created)")
                    except Exception as e:
                        log(f"Error creating denoise flag: {e}")
                else:
                    if os.path.exists(flag_file):
                        try:
                            os.remove(flag_file)
                            log("Export Noise Reduction DISABLED (C:\\Users\\Public\\denoise.flag removed)")
                        except Exception as e:
                            log(f"Error removing denoise flag: {e}")
            is_enabled = os.path.exists(flag_file)
            resp = json.dumps({"status": "ok", "enabled": is_enabled}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif path == "/nothumb":
            flag_file = r"C:\Users\Public\nothumb.flag"
            if "disabled" in query:
                val = query["disabled"][0].strip().lower()
                if val in ("1", "true", "yes", "on"):
                    try:
                        with open(flag_file, "wb") as f:
                            f.write(b"1")
                        log("Background Thumbnails & Waveforms DISABLED (C:\\Users\\Public\\nothumb.flag created)")
                    except Exception as e:
                        log(f"Error creating nothumb flag: {e}")
                else:
                    if os.path.exists(flag_file):
                        try:
                            os.remove(flag_file)
                            log("Background Thumbnails & Waveforms ENABLED (C:\\Users\\Public\\nothumb.flag removed)")
                        except Exception as e:
                            log(f"Error removing nothumb flag: {e}")
            is_disabled = os.path.exists(flag_file)
            resp = json.dumps({"status": "ok", "disabled": is_disabled}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif self.path == "/debug":
            debug_flag = r"C:\Users\Public\export_debug.flag"
            if not os.path.exists(debug_flag):
                try:
                    with open(debug_flag, "w") as f:
                        f.write("1")
                    log("Export Debug Capture ENABLED (opened /debug)")
                except Exception as e:
                    log(f"Error creating export_debug flag: {e}")

            html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Insta360 Studio - Export Debug Window</title>
<style>
  :root {
    --bg: #141518; --panel: #1e1f24; --border: #2c2e35;
    --text: #e6e8ec; --muted: #8e94a0; --accent: #facc15;
    --green: #4ade80; --red: #f87171; --blue: #60a5fa; --purple: #c084fc;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", system-ui, sans-serif; background: var(--bg); color: var(--text); display: flex; flex-direction: column; height: 100vh; }
  header { background: var(--panel); border-bottom: 1px solid var(--border); padding: 12px 16px; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }
  .title { font-weight: 600; font-size: 15px; display: flex; align-items: center; gap: 8px; }
  .badges { display: flex; gap: 8px; flex-wrap: wrap; }
  .badge { font-size: 12px; padding: 4px 10px; border-radius: 999px; background: #262830; border: 1px solid var(--border); }
  .badge.on { border-color: rgba(74,222,128,0.45); color: var(--green); background: rgba(74,222,128,0.1); }
  .badge.off { border-color: rgba(248,113,113,0.4); color: var(--red); background: rgba(248,113,113,0.08); }
  .toolbar { background: var(--panel); border-bottom: 1px solid var(--border); padding: 8px 16px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  button { background: #2a2d36; color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 6px 12px; font-size: 12px; cursor: pointer; }
  button:hover { background: #343844; }
  button.primary { background: var(--accent); color: #111; border-color: var(--accent); font-weight: 600; }
  button.active { background: rgba(96,165,250,0.2); border-color: var(--blue); color: var(--blue); }
  input[type="text"] { background: #141518; color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 6px 10px; font-size: 12px; min-width: 210px; }
  .spacer { flex: 1; }
  #log { flex: 1; overflow-y: auto; padding: 12px 16px; font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; line-height: 1.5; }
  .line { padding: 2px 6px; border-radius: 4px; white-space: pre-wrap; word-break: break-word; }
  .line:hover { background: rgba(255,255,255,0.04); }
  .line.denoise { color: #86efac; background: rgba(74,222,128,0.07); }
  .line.warn { color: #fca5a5; background: rgba(248,113,113,0.08); }
  .line.lut { color: #fde047; }
  .line.trans { color: #d8b4fe; }
  .line.export { color: #93c5fd; }
  .empty { color: var(--muted); padding: 24px 0; text-align: center; }
</style>
</head>
<body>
<header>
  <div class="title">Insta360 Export Debug Window</div>
  <div class="badges">
    <span id="b-cap" class="badge">Capture: ...</span>
    <span id="b-denoise" class="badge">Noise Reduction Flag: ...</span>
    <span id="b-nothumb" class="badge">No-Thumb Flag: ...</span>
  </div>
</header>
<div class="toolbar">
  <button id="btn-cap" class="primary" onclick="toggleCapture()">Pause Capture</button>
  <button onclick="clearLog()">Clear Log</button>
  <button id="f-pipe" class="active" onclick="setMode('pipeline')">Pipeline &amp; Export</button>
  <button id="f-all" onclick="setMode('all')">All Worker Logs</button>
  <input id="search" type="text" placeholder="Filter (e.g. Denoise, Lut, Filter, Export2)..." oninput="render()">
  <div class="spacer"></div>
  <label style="font-size:12px;color:var(--muted);display:flex;align-items:center;gap:5px;">
    <input id="autoscroll" type="checkbox" checked> Auto-scroll
  </label>
</div>
<div id="log"><div class="empty">Waiting for export pipeline events...</div></div>
<script>
let mode = 'pipeline';
let lastData = { lines: [], capturing: false };
const PIPE_RE = /(Export2|Exporter|Denoise|BlockDenoise|LutFilter|lut|Filter|MotionBlur|MotionND|Transition|PostFilter|RenderModel|Color|HDR)/i;

function setMode(m) {
  mode = m;
  document.getElementById('f-pipe').classList.toggle('active', m === 'pipeline');
  document.getElementById('f-all').classList.toggle('active', m === 'all');
  render();
}

function classify(line) {
  if (/BlockDenoiseData.*empty|skip|fail|error/i.test(line)) return 'warn';
  if (/Denoise|BlockDenoise/i.test(line)) return 'denoise';
  if (/Lut|Filter|Color|MotionBlur|MotionND/i.test(line)) return 'lut';
  if (/Transition/i.test(line)) return 'trans';
  if (/Export2|Exporter|RenderModel/i.test(line)) return 'export';
  return '';
}

function render() {
  const el = document.getElementById('log');
  const q = document.getElementById('search').value.trim().toLowerCase();
  const lines = (lastData.lines || []).filter(l => {
    if (mode === 'pipeline' && !PIPE_RE.test(l)) return false;
    if (q && !l.toLowerCase().includes(q)) return false;
    return true;
  });
  if (!lines.length) {
    el.innerHTML = '<div class="empty">No matching pipeline events yet. Start an export in Insta360 Studio.</div>';
    return;
  }
  const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
  el.innerHTML = lines.map(l => {
    const cls = classify(l);
    const esc = l.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
    return `<div class="line ${cls}">${esc}</div>`;
  }).join('');
  if (document.getElementById('autoscroll').checked && (atBottom || lines.length < 30)) {
    el.scrollTop = el.scrollHeight;
  }
}

async function poll() {
  try {
    const r = await fetch('/debug/data');
    lastData = await r.json();
    const cap = document.getElementById('b-cap');
    cap.textContent = 'Capture: ' + (lastData.capturing ? 'ON' : 'OFF');
    cap.className = 'badge ' + (lastData.capturing ? 'on' : 'off');
    document.getElementById('btn-cap').textContent = lastData.capturing ? 'Pause Capture' : 'Resume Capture';

    const dn = document.getElementById('b-denoise');
    dn.textContent = 'Noise Reduction Flag: ' + (lastData.denoise_flag ? 'ON' : 'OFF');
    dn.className = 'badge ' + (lastData.denoise_flag ? 'on' : 'off');

    const nt = document.getElementById('b-nothumb');
    nt.textContent = 'No-Thumb Flag: ' + (lastData.nothumb_flag ? 'ON' : 'OFF');
    nt.className = 'badge ' + (lastData.nothumb_flag ? 'on' : 'off');
    render();
  } catch (e) {}
}

async function toggleCapture() {
  await fetch('/debug/toggle?enabled=' + (lastData.capturing ? '0' : '1'));
  poll();
}

async function clearLog() {
  await fetch('/debug/clear');
  poll();
}

poll();
setInterval(poll, 1000);
</script>
</body>
</html>"""
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif self.path.startswith("/debug/data"):
            debug_flag = r"C:\Users\Public\export_debug.flag"
            debug_log = r"C:\Users\Public\export_debug.log"
            lines = []
            if os.path.exists(debug_log):
                try:
                    with open(debug_log, "r", encoding="utf-8", errors="replace") as f:
                        all_lines = [line.rstrip("\r\n") for line in f]
                        lines = all_lines[-600:]
                except Exception as e:
                    lines = [f"[debug_data_error] {e}"]
            resp = json.dumps({
                "capturing": os.path.exists(debug_flag),
                "denoise_flag": os.path.exists(r"C:\Users\Public\denoise.flag"),
                "nothumb_flag": os.path.exists(r"C:\Users\Public\nothumb.flag"),
                "log_exists": os.path.exists(debug_log),
                "lines": lines,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif self.path.startswith("/debug/toggle"):
            debug_flag = r"C:\Users\Public\export_debug.flag"
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if "enabled" in qs:
                want_on = qs["enabled"][0] in ("1", "true", "True")
                if want_on:
                    try:
                        with open(debug_flag, "w") as f:
                            f.write("1")
                        log("Export Debug Capture ENABLED")
                    except Exception as e:
                        log(f"Error creating export_debug flag: {e}")
                else:
                    if os.path.exists(debug_flag):
                        try:
                            os.remove(debug_flag)
                            log("Export Debug Capture DISABLED")
                        except Exception as e:
                            log(f"Error removing export_debug flag: {e}")
            resp = json.dumps({"status": "ok", "capturing": os.path.exists(debug_flag)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif self.path == "/debug/clear":
            debug_log = r"C:\Users\Public\export_debug.log"
            if os.path.exists(debug_log):
                try:
                    with open(debug_log, "w", encoding="utf-8") as f:
                        f.write("")
                except Exception as e:
                    log(f"Error clearing export_debug.log: {e}")
            resp = json.dumps({"status": "ok"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        else:
            self.send_response(404)
            self.end_headers()

def run_server():
    reset_to_stock()
    flag_file = r"C:\Users\Public\denoise.flag"
    if os.path.exists(flag_file):
        try:
            os.remove(flag_file)
        except Exception:
            pass
    files = get_lut_files()
    log(f"Server started on port {PORT}. Rescanned Custom_LUTs: found {len(files)} .cube files.")
    server = ThreadingHTTPServer(("127.0.0.1", PORT), LutRequestHandler)
    server.daemon_threads = True
    server.serve_forever()

if __name__ == "__main__":
    run_server()
