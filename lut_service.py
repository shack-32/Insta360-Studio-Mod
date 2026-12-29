import os
import sys
import json
import shutil
import re
import glob
import time
import io
import threading
import webbrowser
import hashlib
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
ACTIVE_LUT_MARKER = os.path.join(SCRIPT_DIR, "active_lut.txt")
ACTIVE_INTENSITY_MARKER = os.path.join(SCRIPT_DIR, "active_lut_intensity.txt")
ACTIVE_COLUMNS_MARKER = os.path.join(SCRIPT_DIR, "active_lut_columns.txt")
CUSTOM_THUMBNAIL_FILE = os.path.join(SCRIPT_DIR, "custom_lut_thumbnail.jpg")
PORT = int(os.environ.get("LUT_SERVICE_PORT", "8999"))

from export_debug import (
    DEBUG_FLAG,
    DEBUG_LOG,
    DENOISE_FLAG,
    NOTHUMB_FLAG,
    DebugRuntime,
    ExportDebugStore,
    render_debug_html,
)

# Studio caches per-clip thumbnails here; the most recently written one is the
# best proxy for the clip the user currently has open.
FOOTAGE_PROJECT_DIR = os.path.join(os.path.expanduser("~"), "Documents", "Insta360", "Studio", "FootageProject")
PREVIEW_SIZE = (160, 90)
_preview_cache = {}
_lut_cache = {}
_preview_lock = threading.Lock()
_debug_store = None
_debug_runtime = None
_debug_lock = threading.Lock()
_hash_cache = {}
_hash_cache_lock = threading.Lock()

TARGET_LUTS = [
    "X5_I-Log_To_Rec.709_V1.0.cube",
    "AcePro2_I-Log_To_Rec.709_V1.0.cube",
    "X6_I-Log_To_Rec.709_V1.4.cube",
    "Luna_I-Log_to_Rec709.cube"
]


def _write_active_marker(filename):
    try:
        tmp = ACTIVE_LUT_MARKER + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(filename)
        os.replace(tmp, ACTIVE_LUT_MARKER)
    except Exception:
        pass


def _read_active_marker():
    try:
        with open(ACTIVE_LUT_MARKER, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except Exception:
        return ""

def get_active_intensity():
    try:
        with open(ACTIVE_INTENSITY_MARKER, "r", encoding="utf-8") as fh:
            val = int(round(float(fh.read().strip())))
            return max(0, min(100, val))
    except Exception:
        return 100

def _write_active_intensity(intensity):
    try:
        clamped = max(0, min(100, int(round(float(intensity)))))
        with open(ACTIVE_INTENSITY_MARKER, "w", encoding="utf-8") as fh:
            fh.write(str(clamped))
        return clamped
    except Exception:
        return 100

def get_active_columns():
    try:
        with open(ACTIVE_COLUMNS_MARKER, "r", encoding="utf-8") as fh:
            val = int(fh.read().strip())
            return val if val in (1, 2, 3, 4) else 4
    except Exception:
        return 4

def _write_active_columns(cols):
    try:
        val = int(cols)
        if val not in (1, 2, 3, 4):
            val = 4
        with open(ACTIVE_COLUMNS_MARKER, "w", encoding="utf-8") as fh:
            fh.write(str(val))
        return val
    except Exception:
        return 4

def log(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass

def normalize_cube_content(content_str, fallback_title="Custom Look", intensity=100):
    raw_lines = content_str.splitlines()
    title = fallback_title
    size = None
    triplets = []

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
                    triplets.append((r, g, b))
                except ValueError:
                    pass

    if not size or len(triplets) != size**3:
        return None

    t = max(0.0, min(1.0, float(intensity) / 100.0))
    data_lines = []
    if t >= 0.9999 or size < 2:
        # CRITICAL: NO trailing space. Qt's QString::split(" ") creates an empty 4th token
        # if a trailing space is present, causing numPixel * 3 == rgb16.size() to fail and crash!
        for r, g, b in triplets:
            data_lines.append(f"{r:.6f} {g:.6f} {b:.6f}\r\n")
    else:
        inv_s = 1.0 / (size - 1)
        s2 = size * size
        for idx, (r, g, b) in enumerate(triplets):
            ir = (idx % size) * inv_s
            ig = ((idx // size) % size) * inv_s
            ib = (idx // s2) * inv_s
            br = max(0.0, min(1.0, ir + (r - ir) * t))
            bg = max(0.0, min(1.0, ig + (g - ig) * t))
            bb = max(0.0, min(1.0, ib + (b - ib) * t))
            data_lines.append(f"{br:.6f} {bg:.6f} {bb:.6f}\r\n")

    out = [f'TITLE "{title}"\r\n', f'LUT_3D_SIZE {size}\r\n\r\n']
    out.extend(data_lines)
    return "".join(out).encode("latin1")

def deploy_lut_to_studio(src_path, intensity=None):
    try:
        eff_intensity = get_active_intensity() if intensity is None else _write_active_intensity(intensity)
        with open(src_path, "r", encoding="latin1") as f:
            content = f.read()
        fallback = os.path.splitext(os.path.basename(src_path))[0]
        normalized = normalize_cube_content(content, fallback, intensity=eff_intensity)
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
        if success:
            try:
                rel_marker = os.path.relpath(src_path, CUSTOM_LUTS_DIR).replace("\\", "/")
            except ValueError:
                rel_marker = os.path.basename(src_path)
            _write_active_marker(rel_marker)
        return success
    except Exception as e:
        log(f"Error deploying LUT: {e}")
        return 0

def get_lut_files():
    if not os.path.exists(CUSTOM_LUTS_DIR):
        return []
    # Dynamic live recursive rescan of the Custom_LUTs directory
    files = []
    for dp, dns, fns in os.walk(CUSTOM_LUTS_DIR):
        dns.sort(key=lambda s: s.lower())
        for fn in fns:
            if fn.lower().endswith(".cube"):
                rel = os.path.relpath(os.path.join(dp, fn), CUSTOM_LUTS_DIR).replace("\\", "/")
                files.append(rel)
    # Ensure stock/00_ files are first, then top-level LUTs, then subfolder LUTs
    stock_files = [f for f in files if "/" not in f and ("stock" in f.lower() or f.startswith("00_"))]
    top_other = [f for f in files if "/" not in f and f not in stock_files]
    sub_files = [f for f in files if "/" in f]
    stock_files.sort()
    top_other.sort(key=lambda s: s.lower())
    sub_files.sort(key=lambda s: s.lower())
    return stock_files + top_other + sub_files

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
    base = os.path.basename(filename)
    if base in KNOWN_LABELS:
        return KNOWN_LABELS[base]
    prefix = ""
    if "/" in filename:
        folder = filename.split("/", 1)[0]
        if folder.lower() == "studio_filters":
            prefix = "[F] "
    name = os.path.splitext(base)[0]
    if name.startswith("00_") or name.startswith("---_"):
        name = name.lstrip("-0_")
    name = re.sub(r'\(by Adobe\)', '', name, flags=re.IGNORECASE)
    name = re.sub(r'[\._\-]+', ' ', name)
    name = re.sub(r'\s+', ' ', name).strip()
    words = [w.capitalize() if not w.isupper() else w for w in name.split(' ')]
    name = prefix + " ".join(words)
    if len(name) > 26:
        name = name[:24] + ".."
    return name

def reset_to_stock():
    stock_path = os.path.join(CUSTOM_LUTS_DIR, "00_Stock_Rec709.cube")
    if not os.path.exists(stock_path):
        return False
    return deploy_lut_to_studio(stock_path) == len(TARGET_LUTS)

def get_active_index(files):
    marked = _read_active_marker()
    if marked:
        marked_norm = marked.replace("\\", "/")
        if marked_norm in files:
            return files.index(marked_norm)
        marked_base = os.path.basename(marked_norm)
        for idx, f_name in enumerate(files):
            if os.path.basename(f_name) == marked_base:
                return idx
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


def get_active_look():
    files = get_lut_files()
    if not files:
        return {"file": "", "name": "No LUTs found"}
    idx = get_active_index(files)
    filename = files[idx]
    return {"file": filename, "name": format_lut_label(filename)}


def _cached_sha256(path):
    try:
        stat = os.stat(path)
    except OSError:
        return ""
    key = (stat.st_mtime_ns, stat.st_size)
    with _hash_cache_lock:
        cached = _hash_cache.get(path)
        if cached and cached[0] == key:
            return cached[1]
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(2 * 1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    value = digest.hexdigest()
    with _hash_cache_lock:
        _hash_cache[path] = (key, value)
    return value


def get_binary_patch_state():
    studio_dir = os.path.dirname(os.path.dirname(STUDIO_ILOG_DIR))
    installed_exe = os.path.join(studio_dir, "Insta360 Studio.exe")
    installed_worker = os.path.join(studio_dir, "studio_worker.dll")
    expected_exe = os.path.join(SCRIPT_DIR, "Insta360 Studio_lutmod.exe")
    expected_worker = os.path.join(SCRIPT_DIR, "studio_worker_nodenoise.dll")
    exe_ok = bool(_cached_sha256(installed_exe)) and _cached_sha256(installed_exe) == _cached_sha256(expected_exe)
    worker_ok = bool(_cached_sha256(installed_worker)) and _cached_sha256(installed_worker) == _cached_sha256(expected_worker)
    state = "patched" if exe_ok and worker_ok else ("stock" if not exe_ok and not worker_ok else "mixed")
    return {
        "exe_patched": exe_ok,
        "worker_patched": worker_ok,
        "state": state,
        "installed_exe": installed_exe,
        "installed_worker": installed_worker,
    }


def debug_snapshot():
    look = get_active_look()
    return {
        "denoise_flag": os.path.exists(DENOISE_FLAG),
        "nothumb_flag": os.path.exists(NOTHUMB_FLAG),
        "look_name": look["name"],
        "look_file": look["file"],
        "binary_state": get_binary_patch_state(),
    }


def open_debug_window(url):
    try:
        webbrowser.open_new_tab(url)
    except Exception as exc:
        log(f"Could not open Export Debug Window: {exc}")


def get_debug_runtime():
    global _debug_store, _debug_runtime
    with _debug_lock:
        if _debug_runtime is None:
            _debug_store = ExportDebugStore(snapshot_provider=debug_snapshot)
            _debug_runtime = DebugRuntime(
                _debug_store,
                debug_snapshot,
                port=PORT,
                open_browser=open_debug_window,
                logger=log,
            )
        return _debug_runtime


# ---------------------------------------------------------------------------
# Thumbnail preview support
#   Renders each LUT over the most recent Studio clip thumbnail so the look
#   cards show a real image instead of an abstract colour swatch.
# ---------------------------------------------------------------------------
def _find_studio_window_rect():
    """Return physical (left, top, right, bottom) of the largest visible Insta360 Studio window."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    try:
        # Ensure GetWindowRect matches ImageGrab's physical pixel coordinates under DPI scaling.
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
    best_rect = None
    best_area = 0

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        nonlocal best_rect, best_area
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if "Insta360 Studio" not in title:
            return True
        rect = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            area = w * h
            if w > 400 and h > 300 and area > best_area:
                best_area = area
                best_rect = (rect.left, rect.top, rect.right, rect.bottom)
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return best_rect


def _trim_dark_bars(img):
    """Trim only uniform near-black UI/letterbox margins around the full video frame."""
    if np is None:
        return img
    arr = np.asarray(img)
    if arr.ndim != 3:
        return img
    luma = arr[:, :, :3].mean(axis=2)
    h, w = luma.shape
    col_mean = luma.mean(axis=0)
    # Only drop truly dark outer margins (media-bin background / letterbox bars), never darker parts of the frame.
    col_active = col_mean > 18.0
    if col_active.any():
        c0 = int(np.argmax(col_active))
        c1 = int(w - np.argmax(col_active[::-1]))
    else:
        c0, c1 = 0, w

    row_mean = luma[:, c0:c1].mean(axis=1)
    row_active = row_mean > 18.0
    if row_active.any():
        r0 = int(np.argmax(row_active))
        r1 = int(h - np.argmax(row_active[::-1]))
    else:
        r0, r1 = 0, h

    if (c1 - c0) < w * 0.30 or (r1 - r0) < h * 0.30:
        return img
    return img.crop((c0, r0, c1, r1))


def capture_studio_preview_frame():
    """Capture the full center preview viewport of Insta360 Studio and downscale cleanly."""
    try:
        from PIL import ImageGrab
    except Exception as exc:
        return False, f"ImageGrab unavailable: {exc}"
    rect = _find_studio_window_rect()
    if rect is None:
        return False, "Insta360 Studio window not found"
    left, top, right, bottom = rect
    w = right - left
    h = bottom - top
    # Wide crop covering the full player pane (clears left media bin, top bar, right inspector, bottom timeline).
    crop_box = (
        left + int(w * 0.23),
        top + int(h * 0.08),
        right - int(w * 0.23),
        bottom - int(h * 0.26),
    )
    if crop_box[2] - crop_box[0] < 120 or crop_box[3] - crop_box[1] < 80:
        crop_box = rect
    try:
        img = ImageGrab.grab(bbox=crop_box, all_screens=True).convert("RGB")
        img = _trim_dark_bars(img)
        # Preserve full aspect ratio while downscaling to low-res for fast LUT preview rendering.
        img.thumbnail((320, 240), Image.LANCZOS)
        img.save(CUSTOM_THUMBNAIL_FILE, format="JPEG", quality=88)
        with _preview_lock:
            _preview_cache.clear()
        log(f"Captured custom LUT thumbnail ({img.width}x{img.height}) -> {CUSTOM_THUMBNAIL_FILE}")
        return True, CUSTOM_THUMBNAIL_FILE
    except Exception as exc:
        log(f"Failed to capture preview frame: {exc}")
        return False, str(exc)


def find_current_thumbnail():
    """Return (path, mtime) of the user-captured frame, or the newest Studio thumbnail."""
    if os.path.exists(CUSTOM_THUMBNAIL_FILE):
        try:
            return CUSTOM_THUMBNAIL_FILE, os.path.getmtime(CUSTOM_THUMBNAIL_FILE)
        except OSError:
            pass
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

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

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
                "intensity": get_active_intensity(),
                "columns": get_active_columns(),
                "count": len(files),
                "thumb_mtime": round(thumb_mtime, 3),
                "has_thumbnail": thumb_path is not None,
                "has_custom_thumbnail": os.path.exists(CUSTOM_THUMBNAIL_FILE),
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
            req_intensity = None
            if "intensity" in query:
                try:
                    req_intensity = max(0, min(100, int(round(float(query["intensity"][0])))))
                except ValueError:
                    req_intensity = None
            if 0 <= idx < len(files):
                selected = files[idx]
                src = os.path.join(CUSTOM_LUTS_DIR, selected)
                # Automatically normalizes formatting and blends intensity toward identity
                success_count = deploy_lut_to_studio(src, intensity=req_intensity)
                resp = json.dumps({
                    "status": "ok",
                    "active": selected,
                    "index": idx,
                    "intensity": get_active_intensity(),
                    "copied": success_count
                }).encode("utf-8")
            else:
                resp = json.dumps({"status": "error", "message": "invalid index"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        elif path == "/intensity":
            if "value" in query:
                try:
                    val = max(0, min(100, int(round(float(query["value"][0])))))
                except ValueError:
                    val = get_active_intensity()
                _write_active_intensity(val)
                active_idx = get_active_index(files)
                copied = 0
                active_file = ""
                if 0 <= active_idx < len(files):
                    active_file = files[active_idx]
                    src = os.path.join(CUSTOM_LUTS_DIR, active_file)
                    copied = deploy_lut_to_studio(src, intensity=val)
                self._send_json({
                    "status": "ok",
                    "intensity": get_active_intensity(),
                    "active": active_file,
                    "index": active_idx,
                    "copied": copied,
                })
            else:
                self._send_json({
                    "status": "ok",
                    "intensity": get_active_intensity(),
                })

        elif path == "/columns":
            if "value" in query:
                val = _write_active_columns(query["value"][0])
            else:
                val = get_active_columns()
            self._send_json({"status": "ok", "columns": val})

        elif path == "/capture_thumbnail":
            if query.get("reset", [""])[0] in ("1", "true", "yes"):
                try:
                    if os.path.exists(CUSTOM_THUMBNAIL_FILE):
                        os.remove(CUSTOM_THUMBNAIL_FILE)
                    with _preview_lock:
                        _preview_cache.clear()
                except OSError as exc:
                    self._send_json({"status": "error", "message": str(exc)}, status=500)
                    return
                _, thumb_mtime = find_current_thumbnail()
                self._send_json({
                    "status": "ok",
                    "has_custom_thumbnail": False,
                    "thumb_mtime": round(thumb_mtime, 3),
                })
            else:
                ok, info = capture_studio_preview_frame()
                if ok:
                    _, thumb_mtime = find_current_thumbnail()
                    self._send_json({
                        "status": "ok",
                        "has_custom_thumbnail": True,
                        "thumb_mtime": round(thumb_mtime, 3),
                    })
                else:
                    self._send_json({"status": "error", "message": info}, status=500)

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

        elif path == "/debug":
            runtime = get_debug_runtime()
            runtime.set_capture(True, announce=False)
            body = render_debug_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif path == "/debug/data":
            runtime = get_debug_runtime()
            client_id = query.get("client", [""])[0]
            task_id = query.get("task", [None])[0]
            self._send_json(runtime.payload(task_id=task_id, client_id=client_id))

        elif path == "/debug/toggle":
            runtime = get_debug_runtime()
            if "enabled" in query:
                want_on = query["enabled"][0].strip().lower() in ("1", "true", "yes", "on")
                runtime.set_capture(want_on)
            self._send_json({"status": "ok", "capturing": runtime.capturing})

        elif path == "/debug/clear":
            runtime = get_debug_runtime()
            runtime.clear()
            self._send_json({"status": "ok"})

        elif path == "/debug/status":
            runtime = get_debug_runtime()
            self._send_json(runtime.payload())

        else:
            self.send_response(404)
            self.end_headers()

def run_server():
    files = get_lut_files()
    # Preserve the user's LUT and denoise choices across service restarts.
    # Only recover to the stock look when deployed LUT files are missing/corrupt.
    lut_ok = all(
        os.path.exists(os.path.join(STUDIO_ILOG_DIR, name))
        and os.path.getsize(os.path.join(STUDIO_ILOG_DIR, name)) >= 1024
        for name in TARGET_LUTS
    )
    if not lut_ok:
        reset_to_stock()
    elif files and not _read_active_marker():
        _write_active_marker(files[get_active_index(files)])

    runtime = get_debug_runtime()
    runtime.start()
    look = get_active_look()
    log(
        f"Server started on port {PORT}. LUTs: {len(files)}. "
        f"Active look: {look['name']}. Denoise flag: "
        f"{'ON' if os.path.exists(DENOISE_FLAG) else 'OFF'}."
    )
    server = ThreadingHTTPServer(("127.0.0.1", PORT), LutRequestHandler)
    server.daemon_threads = True
    server.serve_forever()

if __name__ == "__main__":
    run_server()
