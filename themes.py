"""Themes: built-in presets, saved custom themes, and "copy the look" from a reference image/video.

A theme is a small JSON dict of colours (hex strings):
  bg_top, bg_bottom   background gradient
  text, muted         main / secondary text
  accent              highlight (Day pill, active caption word, progress bar)
  palette             5 colours for boxes, circles, steps
  card                "light" or "dark" (cards drawn as translucent white or black)
"""
import base64
import colorsys
import io
import json
import os
import subprocess
import tempfile

import requests
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
THEME_DIR = os.path.join(HERE, "themes")

PRESETS = {
    "midnight": {"bg_top": "#0A0E1E", "bg_bottom": "#161230", "text": "#F4F6FB", "muted": "#A0AAC8",
                 "accent": "#FFC24B", "card": "light",
                 "palette": ["#4F8CFF", "#2ED3A0", "#A66BFF", "#FFC24B", "#FF6B9A"]},
    "neon": {"bg_top": "#050806", "bg_bottom": "#0A190F", "text": "#EBFFF0", "muted": "#78AA87",
             "accent": "#39FF88", "card": "light",
             "palette": ["#39FF88", "#00C8FF", "#B4FF3C", "#FFE600", "#FF5A78"]},
    "sunset": {"bg_top": "#190A14", "bg_bottom": "#3C141E", "text": "#FFF5F0", "muted": "#DCAAA0",
               "accent": "#FFBE46", "card": "light",
               "palette": ["#FF783C", "#FFBE46", "#FF5078", "#78C8FF", "#B478FF"]},
    "ocean": {"bg_top": "#03141E", "bg_bottom": "#06283C", "text": "#EEF9FF", "muted": "#8FB4C8",
              "accent": "#00E5FF", "card": "light",
              "palette": ["#00E5FF", "#3D8BFF", "#2EE6A8", "#FFD166", "#FF7A90"]},
    "light": {"bg_top": "#FAFAFC", "bg_bottom": "#E8ECF5", "text": "#141828", "muted": "#5A647D",
              "accent": "#EA8C00", "card": "dark",
              "palette": ["#2563EB", "#10A06E", "#7C3AED", "#EA8C00", "#DC3264"]},
}


# ---------------------------------------------------------------- colour helpers
def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb2hex(c):
    return "#{:02X}{:02X}{:02X}".format(*[max(0, min(255, int(v))) for v in c])


def luminance(c):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = c
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _hsv(c):
    return colorsys.rgb_to_hsv(*[v / 255 for v in c])


def _from_hsv(h, s, v):
    return tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h % 1.0, s, v))


# ---------------------------------------------------------------- load / save
def load_theme(name_or_path=None):
    name = name_or_path or os.environ.get("THEME", "midnight")
    if name in PRESETS:
        return dict(PRESETS[name])
    for path in (name, os.path.join(THEME_DIR, f"{name}.json")):
        if os.path.isfile(path):
            with open(path) as f:
                return normalize(json.load(f))
    raise SystemExit(f"Unknown theme '{name}'. Presets: {', '.join(PRESETS)}; "
                     f"or create one: python theme_tool.py <image-or-video> --name {name}")


def save_theme(theme, name):
    os.makedirs(THEME_DIR, exist_ok=True)
    path = os.path.join(THEME_DIR, f"{name}.json")
    with open(path, "w") as f:
        json.dump(theme, f, indent=2)
    return path


def normalize(t):
    """Fill gaps and fix unreadable combinations so any theme renders cleanly."""
    base = PRESETS["midnight"]
    out = {k: t.get(k, base[k]) for k in base}
    bg = mix(hex2rgb(out["bg_top"]), hex2rgb(out["bg_bottom"]), 0.5)
    dark = luminance(bg) < 0.35
    if contrast(hex2rgb(out["text"]), bg) < 7:
        out["text"] = "#F4F6FB" if dark else "#141828"
    if contrast(hex2rgb(out["muted"]), bg) < 3.5:
        out["muted"] = rgb2hex(mix(hex2rgb(out["text"]), bg, 0.35))
    pal = [p for p in out["palette"] if contrast(hex2rgb(p), bg) >= 1.6][:5]
    while len(pal) < 5:  # invent harmonious extra colours by rotating the hue
        h, s, v = _hsv(hex2rgb(pal[-1] if pal else out["accent"]))
        pal.append(rgb2hex(_from_hsv(h + 0.2, max(s, 0.55), 0.95 if dark else 0.7)))
    out["palette"] = pal
    if contrast(hex2rgb(out["accent"]), bg) < 2.5:
        out["accent"] = max(pal, key=lambda p: contrast(hex2rgb(p), bg))
    out["card"] = "light" if dark else "dark"
    return out


# ---------------------------------------------------------------- reference -> theme
def _frames(path, n=6):
    """Images to analyse: the image itself, or n frames spread through a video."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
        return [Image.open(path).convert("RGB")]
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True)
    dur = float(out.stdout.strip() or 10)
    frames = []
    with tempfile.TemporaryDirectory() as td:
        for i in range(n):
            png = os.path.join(td, f"f{i}.png")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{dur * (i + 0.5) / n:.2f}",
                            "-i", path, "-frames:v", "1", "-vf", "scale=360:-1", png], check=False)
            if os.path.exists(png):
                frames.append(Image.open(png).convert("RGB"))
    if not frames:
        raise SystemExit(f"Could not read frames from {path}")
    return frames


def _contact_sheet(frames):
    thumbs = [f.copy() for f in frames]
    for t in thumbs:
        t.thumbnail((360, 640))
    w = sum(t.width for t in thumbs)
    h = max(t.height for t in thumbs)
    sheet = Image.new("RGB", (w, h))
    x = 0
    for t in thumbs:
        sheet.paste(t, (x, 0))
        x += t.width
    return sheet


def extract_colors(frames):
    """No-AI method: find dominant background + vivid accent colours with colour quantization."""
    sheet = _contact_sheet(frames)
    sheet.thumbnail((600, 600))
    q = sheet.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    colors = [(n, tuple(pal[i * 3:i * 3 + 3])) for n, i in counts]
    total = sum(n for n, _ in colors)

    bg = colors[0][1]
    dark = luminance(bg) < 0.35
    # second background colour: the next big cluster with similar brightness, else a shifted bg
    vivid = sorted(colors[1:], key=lambda nc: -(_hsv(nc[1])[1] * _hsv(nc[1])[2]) * (nc[0] ** 0.3))
    picks = []
    for _, c in vivid:  # keep distinct colours only (no three shades of the same teal)
        h, s, v = _hsv(c)
        if s < 0.3 or contrast(c, bg) < 1.6:
            continue
        if all(min(abs(h - _hsv(p)[0]), 1 - abs(h - _hsv(p)[0])) > 0.07 for p in picks):
            picks.append(c)
    palette = [rgb2hex(c) for c in picks]
    tint = picks[0] if picks else (128, 128, 128)
    bg2 = next((c for n, c in colors[1:] if n / total > 0.08 and abs(luminance(c) - luminance(bg)) < 0.12),
               mix(mix(bg, tint, 0.12), (0, 0, 0) if not dark else (255, 255, 255), 0.06))
    theme = {"bg_top": rgb2hex(bg), "bg_bottom": rgb2hex(bg2),
             "text": "#F4F6FB" if dark else "#141828",
             "palette": palette[:5], "accent": palette[0] if palette else "#FFC24B"}
    theme["muted"] = rgb2hex(mix(hex2rgb(theme["text"]), bg, 0.35))
    return normalize(theme)


LLM_PROMPT = """You are a motion-graphics designer. Look at this reference (frames from a short video
or an image) and design a colour theme for an educational vertical video in the SAME visual style.
Return ONLY JSON with hex colours:
{"mood": "3-6 words describing the style",
 "bg_top": "#RRGGBB", "bg_bottom": "#RRGGBB",
 "text": "#RRGGBB", "muted": "#RRGGBB", "accent": "#RRGGBB",
 "palette": ["#RRGGBB", "#RRGGBB", "#RRGGBB", "#RRGGBB", "#RRGGBB"]}
Text must be very readable on the background. Palette = 5 distinct colours for diagram boxes."""


def llm_theme(frames, fallback):
    """Optional: ask a LOCAL vision model (Ollama) to read the style. Falls back to colour extraction."""
    model = os.environ.get("OLLAMA_VISION_MODEL", "qwen2.5vl:7b")
    url = os.environ.get("OLLAMA_HOST", "http://localhost:11434") + "/api/chat"
    sheet = _contact_sheet(frames)
    sheet.thumbnail((1024, 1024))
    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=85)
    hint = f"\nColours measured from the image (use as a starting point): {json.dumps(fallback)}"
    body = {"model": model, "stream": False, "format": "json", "options": {"temperature": 0.3},
            "messages": [{"role": "user", "content": LLM_PROMPT + hint,
                          "images": [base64.b64encode(buf.getvalue()).decode()]}]}
    try:
        r = requests.post(url, json=body, timeout=600)
        r.raise_for_status()
        data = json.loads(r.json()["message"]["content"])
        print(f"  local model says the style is: {data.get('mood', '?')}")
        merged = dict(fallback)
        merged.update({k: v for k, v in data.items() if k in fallback and v})
        return normalize(merged)
    except Exception as e:  # Ollama not running, model missing, bad JSON...
        print(f"  local LLM unavailable ({e}); using measured colours instead")
        return fallback


def theme_from_reference(path, use_llm=False):
    frames = _frames(path)
    theme = extract_colors(frames)
    if use_llm:
        theme = llm_theme(frames, theme)
    return theme
