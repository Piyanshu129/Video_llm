"""Step 3 - render the animated 9:16 video (1080x1920) from the script + voice timings.

Pure Python (Pillow + numpy) piped into ffmpeg. No paid tools, no GPU.
Every scene's elements fade/slide in, timed to when the voice mentions them,
with word-by-word highlighted captions at the bottom.
"""
import glob
import os
import re
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
K = 2  # supersampling factor for smooth shapes and text

# Colours come from the active theme (see themes.py). These defaults = the "midnight" preset.
BG_TOP, BG_BOTTOM = (10, 14, 30), (22, 18, 48)
WHITE, MUTED = (244, 246, 251), (160, 170, 200)   # WHITE = main text colour of the theme
PALETTE = [(79, 140, 255), (46, 211, 160), (166, 107, 255), (255, 194, 75), (255, 107, 154)]
AMBER = (255, 194, 75)                             # AMBER = theme accent colour
CARD = (255, 255, 255, 18)
DOT = (255, 255, 255, 22)
CAPTION_TEXT = (255, 255, 255)                     # captions stay white + black outline on any theme
CAPTION_HL = (255, 194, 75)                        # highlighted caption word (must be bright)


def apply_theme(theme):
    """Switch every colour used by the renderer to the given theme dict (hex colours)."""
    from themes import hex2rgb, normalize
    global BG_TOP, BG_BOTTOM, WHITE, MUTED, PALETTE, AMBER, CARD, DOT, CAPTION_HL
    t = normalize(theme)
    BG_TOP, BG_BOTTOM = hex2rgb(t["bg_top"]), hex2rgb(t["bg_bottom"])
    WHITE, MUTED, AMBER = hex2rgb(t["text"]), hex2rgb(t["muted"]), hex2rgb(t["accent"])
    PALETTE = [hex2rgb(p) for p in t["palette"]]
    light_card = t["card"] == "light"
    CARD = (255, 255, 255, 18) if light_card else (0, 0, 0, 14)
    DOT = (255, 255, 255, 22) if light_card else (0, 0, 0, 18)
    bright = [c for c in [AMBER] + PALETTE if 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 150]
    CAPTION_HL = bright[0] if bright else (255, 214, 0)


def on(col):
    """Readable text colour (near-black or white) to draw on top of a filled shape of colour col."""
    lum = 0.299 * col[0] + 0.587 * col[1] + 0.114 * col[2]
    return (15, 18, 35) if lum > 150 else (255, 255, 255)

CONTENT_TOP, CONTENT_BOTTOM = 330, 1330
CAPTION_Y = 1440

# ---------------------------------------------------------------- fonts
_FONT_CANDIDATES = {  # Inter first (Linux/GitHub or fonts/ folder), then macOS / Windows built-ins
    "black": ["Inter-Black", "Inter-ExtraBold", "Inter-Bold", "Inter_*-Black", "Inter_*-ExtraBold",
              "DejaVuSans-Bold", "Arial Black", "Arial Bold", "arialbd"],
    "bold": ["Inter-Bold", "Inter_*-Bold", "DejaVuSans-Bold", "Arial Bold", "arialbd"],
    "semi": ["Inter-SemiBold", "Inter_*-SemiBold", "Inter-Medium", "DejaVuSans-Bold", "Arial Bold", "arialbd"],
    "regular": ["Inter-Medium", "Inter_*-Medium", "Inter-Regular", "DejaVuSans", "Arial", "arial"],
    "mono": ["DejaVuSansMono-Bold", "DejaVuSansMono", "Menlo", "Courier New Bold", "courbd", "DejaVuSans-Bold"],
}
_font_paths, _font_cache = {}, {}


def _find_font(weight):
    if weight in _font_paths:
        return _font_paths[weight]
    dirs = [os.path.join(os.path.dirname(__file__), "fonts"), "/usr/share/fonts", "/usr/local/share/fonts",
            os.path.expanduser("~/.fonts"), os.path.expanduser("~/Library/Fonts"), "/Library/Fonts",
            "/System/Library/Fonts", "C:/Windows/Fonts"]
    for name in _FONT_CANDIDATES[weight]:
        for d in dirs:
            hits = sorted(p for ext in ("otf", "ttf", "ttc")
                          for p in glob.glob(f"{d}/**/{name}.{ext}", recursive=True))
            if hits:
                _font_paths[weight] = hits[0]
                return hits[0]
    raise SystemExit("No font found. Put Inter-Bold.ttf etc. into autoshorts/fonts/ (free from Google Fonts).")


def font(size, weight="bold"):
    key = (size, weight)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(_find_font(weight), int(size * K))
    return _font_cache[key]


# ---------------------------------------------------------------- drawing helpers (1x coordinates)
class Item:
    def __init__(self, img, x, y, appear):
        self.img, self.x, self.y, self.appear = img, x, y, appear


def new_canvas():
    img = Image.new("RGBA", (W * K, H * K), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def finish(img, appear):
    box = img.getbbox()
    if not box:
        return None
    pad = 4
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(W * K, box[2] + pad), min(H * K, box[3] + pad))
    crop = img.crop(box)
    small = crop.resize((max(1, crop.width // K), max(1, crop.height // K)), Image.LANCZOS)
    return Item(small, box[0] // K, box[1] // K, appear)


def wrap(text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if fnt.getlength(trial) <= max_w * K or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def text_block(d, text, size, weight, cx, y, color, max_w=920, align="center", line_gap=1.18):
    """Draw wrapped text; returns bottom y (1x)."""
    fnt = font(size, weight)
    for line in wrap(text, fnt, max_w):
        lw = fnt.getlength(line) / K
        x = cx - lw / 2 if align == "center" else cx
        d.text((x * K, y * K), line, font=fnt, fill=color)
        y += size * line_gap
    return y


def text_height(text, size, weight, max_w=920, line_gap=1.18):
    return len(wrap(text, font(size, weight), max_w)) * size * line_gap


def rrect(d, x0, y0, x1, y1, r, fill=None, outline=None, width=0):
    d.rounded_rectangle([x0 * K, y0 * K, x1 * K, y1 * K], radius=r * K, fill=fill,
                        outline=outline, width=width * K)


def heading_item(text, appear=0.0, y=CONTENT_TOP):
    img, d = new_canvas()
    text_block(d, text, 62, "black", W / 2, y, WHITE)
    return finish(img, appear)


# ---------------------------------------------------------------- timing: show things when they are said
STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "are", "you", "your", "its", "can",
             "use", "not", "but", "all", "any", "one", "has", "have", "into", "out", "who", "how", "what"}


def _norm(w):
    return re.sub(r"[^a-z0-9]", "", w.lower())


def cue_times(labels, words, scene_start, scene_dur, first=0.35):
    """For each label, find when the voice first says one of its key words; else spread evenly."""
    n = len(labels)
    even = [first + i * (scene_dur * 0.7 - first) / max(n, 1) for i in range(n)]
    spoken = [(w["start"] - scene_start, _norm(w["word"])) for w in words
              if scene_start <= w["start"] < scene_start + scene_dur]
    times, last = [], 0.0
    for i, label in enumerate(labels):
        keys = {_norm(k) for k in label.split()
                if (len(_norm(k)) >= 3 and _norm(k) not in STOPWORDS) or (k.isupper() and len(k) >= 2)}
        hit = next((t for t, w in spoken if t >= last and w in keys), None)
        # appear when it's said, but never later than the even schedule (no long empty screens)
        t = max(last, min(hit - 0.15, even[i]) if hit is not None else even[i])
        t = min(t, scene_dur - 0.6)
        times.append(max(0.0, t))
        last = times[-1] + 0.25
    return times


# ---------------------------------------------------------------- scene builders
def build_hook(v, cues):
    img, d = new_canvas()
    h = text_height(v["text"], 96, "black", 900)
    y0 = (CONTENT_TOP + CONTENT_BOTTOM) / 2 - h / 2 - 40
    end = text_block(d, v["text"], 96, "black", W / 2, y0, WHITE, 900)
    bar, bd = new_canvas()
    rrect(bd, W / 2 - 110, end + 30, W / 2 + 110, end + 44, 7, fill=AMBER)
    return [finish(img, 0.0), finish(bar, 0.35)]


def build_title(v, cues):
    img, d = new_canvas()
    y = text_block(d, v.get("title", ""), 104, "black", W / 2, 700, PALETTE[0], 940)
    sub, sd = new_canvas()
    text_block(sd, v.get("subtitle", ""), 50, "semi", W / 2, y + 30, MUTED, 900)
    return [finish(img, 0.0), finish(sub, 0.4)]


def build_bullets(v, cues):
    items = v.get("items", [])[:4]
    times = cues(items)
    out = [heading_item(v.get("heading", ""))]
    card_h = [max(130, text_height(t, 48, "semi", 700) + 60) for t in items]
    total = sum(card_h) + 34 * (len(items) - 1)
    y = max(CONTENT_TOP + 130, (CONTENT_TOP + 90 + CONTENT_BOTTOM) / 2 - total / 2)
    for i, (t, ch) in enumerate(zip(items, card_h)):
        img, d = new_canvas()
        col = PALETTE[i % len(PALETTE)]
        rrect(d, 80, y, W - 80, y + ch, 28, fill=CARD, outline=col + (160,), width=3)
        cx, cy = 160, y + ch / 2
        d.ellipse([(cx - 38) * K, (cy - 38) * K, (cx + 38) * K, (cy + 38) * K], fill=col)
        num = str(i + 1)
        f = font(44, "black")
        d.text(((cx - f.getlength(num) / K / 2) * K, (cy - 28) * K), num, font=f, fill=on(col))
        th = text_height(t, 48, "semi", 700)
        text_block(d, t, 48, "semi", 230, cy - th / 2 + 4, WHITE, 700, align="left")
        out.append(finish(img, times[i]))
        y += ch + 34
    return out


def build_nested(v, cues):
    layers = v.get("layers", [])[:4]
    n = len(layers)
    times = cues([l.get("label", "") + " " + l.get("note", "") for l in layers])
    out = [heading_item(v.get("heading", ""))]
    cx, cy, rmax, rmin = W / 2, 880, 440, 165
    radii = [rmax - i * (rmax - rmin) / max(n - 1, 1) for i in range(n)] if n > 1 else [rmax]
    for i, layer in enumerate(layers):
        img, d = new_canvas()
        col = PALETTE[i % len(PALETTE)]
        r = radii[i]
        d.ellipse([(cx - r) * K, (cy - r) * K, (cx + r) * K, (cy + r) * K],
                  fill=col + (55,), outline=col + (255,), width=5 * K)
        if i < n - 1:  # label in the top band of this ring
            band = r - radii[i + 1]
            ly = cy - r + band / 2 - 42
        else:
            ly = cy - 50
        y2 = text_block(d, layer.get("label", ""), 52, "black", cx, ly, WHITE, 2 * r * 0.8)
        if layer.get("note"):
            text_block(d, layer["note"], 30, "semi", cx, y2 - 6, col, 2 * r * 0.75)
        out.append(finish(img, times[i]))
    return out


def build_flow(v, cues):
    steps = v.get("steps", [])[:5]
    n = len(steps)
    times = cues(steps)
    out = [heading_item(v.get("heading", ""))]
    gap = 64
    avail = CONTENT_BOTTOM - (CONTENT_TOP + 130)
    bh = min(150, (avail - gap * (n - 1)) / max(n, 1))
    y = CONTENT_TOP + 130 + (avail - (bh * n + gap * (n - 1))) / 2
    for i, s in enumerate(steps):
        img, d = new_canvas()
        col = PALETTE[i % len(PALETTE)]
        rrect(d, 170, y, W - 170, y + bh, 30, fill=col + (60,), outline=col, width=4)
        size = 50 if len(s) < 24 else 42
        th = text_height(s, size, "bold", 640)
        text_block(d, s, size, "bold", W / 2, y + bh / 2 - th / 2 + 2, WHITE, 640)
        if i < n - 1:  # arrow to next step
            ax, ay = W / 2, y + bh + 8
            d.line([ax * K, ay * K, ax * K, (ay + gap - 26) * K], fill=MUTED, width=6 * K)
            d.polygon([((ax - 18) * K, (ay + gap - 30) * K), ((ax + 18) * K, (ay + gap - 30) * K),
                       (ax * K, (ay + gap - 12) * K)], fill=MUTED)
        out.append(finish(img, times[i]))
        y += bh + gap
    return out


def build_compare(v, cues):
    left, right = v.get("left", {}), v.get("right", {})
    times = cues([left.get("title", ""), right.get("title", "")])
    out = [heading_item(v.get("heading", ""))]
    def col_h(data):
        h = 40 + text_height(data.get("title", ""), 52, "black", 400) + 20
        h += sum(text_height(it, 38, "semi", 350) + 22 for it in data.get("items", [])[:4])
        return h + 30
    card_h = max(420, col_h(left), col_h(right))
    top = max(CONTENT_TOP + 130, (CONTENT_TOP + 90 + CONTENT_BOTTOM) / 2 - card_h / 2)
    bottom = top + card_h
    for side, data, x0, col, t in ((0, left, 60, PALETTE[0], times[0]), (1, right, 560, PALETTE[2], times[1])):
        img, d = new_canvas()
        rrect(d, x0, top, x0 + 460, bottom, 32, fill=col + (40,), outline=col, width=4)
        y = text_block(d, data.get("title", ""), 52, "black", x0 + 230, top + 40, col, 400)
        y += 20
        for it in data.get("items", [])[:4]:
            d.ellipse([(x0 + 40) * K, (y + 16) * K, (x0 + 56) * K, (y + 32) * K], fill=col)
            y = text_block(d, it, 38, "semi", x0 + 76, y, WHITE, 350, align="left") + 22
        out.append(finish(img, t))
    vs, vd = new_canvas()
    cy = (top + bottom) / 2
    vd.ellipse([(W / 2 - 52) * K, (cy - 52) * K, (W / 2 + 52) * K, (cy + 52) * K], fill=AMBER)
    f = font(42, "black")
    vd.text(((W / 2 - f.getlength("VS") / K / 2) * K, (cy - 26) * K), "VS", font=f, fill=on(AMBER))
    out.append(finish(vs, (times[0] + times[1]) / 2))
    return out


def build_formula(v, cues):
    out = [heading_item(v.get("heading", ""))]
    img, d = new_canvas()
    rrect(d, 80, 640, W - 80, 900, 36, fill=CARD, outline=PALETTE[1], width=4)
    formula = v.get("formula", "")
    size = 88 if len(formula) < 16 else 64
    th = text_height(formula, size, "mono", 860)
    text_block(d, formula, size, "mono", W / 2, 770 - th / 2, PALETTE[1], 860)
    out.append(finish(img, 0.3))
    ex, ed = new_canvas()
    text_block(ed, v.get("explain", ""), 46, "semi", W / 2, 960, MUTED, 880)
    out.append(finish(ex, 0.9))
    return out


def build_takeaway(v, cues):
    lab, ld = new_canvas()
    text_block(ld, "TAKEAWAY", 40, "black", W / 2, 560, AMBER)
    img, d = new_canvas()
    h = text_height(v.get("text", ""), 76, "black", 840)
    rrect(d, 70, 650, W - 70, 650 + h + 100, 36, fill=CARD)
    rrect(d, 70, 650, 86, 650 + h + 100, 8, fill=AMBER)
    text_block(d, v.get("text", ""), 76, "black", W / 2 + 8, 700, WHITE, 840)
    return [finish(lab, 0.0), finish(img, 0.2)]


def build_cta(v, cues):
    img, d = new_canvas()
    y = text_block(d, v.get("text", ""), 70, "black", W / 2, 560, WHITE, 900)
    sub, sd = new_canvas()
    y2 = text_block(sd, v.get("sub", "Follow, comment & share"), 46, "semi", W / 2, y + 30, MUTED, 900)
    out = [finish(img, 0.0), finish(sub, 0.3)]
    # three action pills that pop in one after another, timed to the words "follow", "comment", "share"
    labels = ["FOLLOW", "COMMENT", "SHARE"]
    times = cues(["follow", "comments comment", "share"])
    f = font(40, "black")
    widths = [f.getlength(l) / K + 70 for l in labels]
    gap = 24
    x = W / 2 - (sum(widths) + gap * 2) / 2
    for i, (label, bw) in enumerate(zip(labels, widths)):
        btn, bd = new_canvas()
        col = PALETTE[(4 + i) % len(PALETTE)]
        rrect(bd, x, y2 + 60, x + bw, y2 + 150, 45, fill=col)
        bd.text(((x + bw / 2 - f.getlength(label) / K / 2) * K, (y2 + 81) * K), label, font=f, fill=on(col))
        out.append(finish(btn, max(0.6 + 0.25 * i, times[i])))
        x += bw + gap
    return out


BUILDERS = {"hook": build_hook, "title": build_title, "bullets": build_bullets, "nested": build_nested,
            "flow": build_flow, "compare": build_compare, "formula": build_formula,
            "takeaway": build_takeaway, "cta": build_cta}


# ---------------------------------------------------------------- static layers
def make_background():
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-300, 200, 600, 1100], fill=PALETTE[0] + (60,))
    gd.ellipse([550, 1000, 1400, 1900], fill=PALETTE[2] + (55,))
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    bg = Image.alpha_composite(bg.convert("RGBA"), glow)
    dots = ImageDraw.Draw(bg)
    for x in range(30, W, 60):
        for y in range(30, H, 60):
            dots.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=DOT)
    return bg.convert("RGB")


def make_header(day, series, topic_title):
    img, d = new_canvas()
    f = font(38, "black")
    label = f"DAY {day}"
    pw = f.getlength(label) / K + 56
    rrect(d, W / 2 - pw / 2, 120, W / 2 + pw / 2, 186, 33, fill=AMBER)
    d.text(((W / 2 - f.getlength(label) / K / 2) * K, 131 * K), label, font=f, fill=on(AMBER))
    text_block(d, series.upper(), 28, "bold", W / 2, 204, MUTED)
    text_block(d, topic_title, 34, "semi", W / 2, 248, WHITE, 960)
    return finish(img, 0.0)


# ---------------------------------------------------------------- captions
def caption_chunks(words, max_words=3):
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or re.search(r"[.,!?;:]$", w["word"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


_cap_cache = {}


def caption_image(chunk_idx, chunk, active):
    key = (chunk_idx, active)
    if key in _cap_cache:
        return _cap_cache[key]
    f = font(70, "black")
    words = [w["word"].upper() for w in chunk]
    space = f.getlength(" ")
    widths = [f.getlength(w) for w in words]
    total = sum(widths) + space * (len(words) - 1)
    scale = min(1.0, (980 * K) / total)
    if scale < 1.0:
        f = ImageFont.truetype(f.path, int(f.size * scale))
        widths = [f.getlength(w) for w in words]
        space = f.getlength(" ")
        total = sum(widths) + space * (len(words) - 1)
    img = Image.new("RGBA", (int(total + 40 * K), int(f.size * 1.6)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = 20 * K
    for i, (w, ww) in enumerate(zip(words, widths)):
        d.text((x, 10 * K), w, font=f, fill=CAPTION_HL if i == active else CAPTION_TEXT,
               stroke_width=7 * K, stroke_fill=(0, 0, 0))
        x += ww + space
    img = img.resize((img.width // K, img.height // K), Image.LANCZOS)
    _cap_cache[key] = img
    return img


# ---------------------------------------------------------------- compositing
def _ease(p):
    return 1 - (1 - p) ** 3


def _paste(frame, item, alpha, dy=0):
    if alpha <= 0.01:
        return
    mask = item.img.getchannel("A")
    if alpha < 0.99:
        mask = mask.point(lambda a, f=alpha: int(a * f))
    frame.paste(item.img, (item.x, int(item.y + dy)), mask)


def render_video(script, day, durations, words, voice_wav, out_path,
                 series="Learning AI from Scratch", music=None, tail=0.8, theme=None):
    if theme:
        apply_theme(theme)
    _cap_cache.clear()
    bg = make_background()
    header = make_header(day, series, script.get("title", ""))

    # build every scene's animated items once
    scenes, start = [], 0.0
    for s, dur in zip(script["scenes"], durations):
        v = s["visual"]
        builder = BUILDERS.get(v.get("type"), build_takeaway)
        cues = lambda labels, st=start, du=dur: cue_times(labels, words, st, du)
        items = [it for it in builder(v, cues) if it is not None]
        scenes.append((start, dur, items))
        start += dur
    total = start + tail
    chunks = caption_chunks(words)
    chunk_starts = [c[0]["start"] for c in chunks]

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", voice_wav]
    if music and os.path.exists(music):
        cmd += ["-stream_loop", "-1", "-i", music, "-filter_complex",
                "[2:a]volume=0.10[m];[1:a]apad[v];[v][m]amix=inputs=2:duration=first[a]", "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-filter_complex", "[1:a]apad[a]", "-map", "0:v", "-map", "[a]"]
    cmd += ["-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    n_frames = int(total * FPS)
    ci = 0
    for fi in range(n_frames):
        t = fi / FPS
        frame = bg.copy()
        # progress bar
        ImageDraw.Draw(frame).rectangle([0, 0, int(W * t / total), 10], fill=AMBER)
        _paste(frame, header, 1.0)
        for s_start, s_dur, items in scenes:
            if not (s_start <= t < s_start + s_dur) and not (s_start == scenes[-1][0] and t >= s_start):
                continue
            lt = t - s_start
            fade_out = 1.0 if s_start == scenes[-1][0] else min(1.0, (s_dur - lt) / 0.2)
            for it in items:
                p = (lt - it.appear) / 0.45
                if p <= 0:
                    continue
                e = _ease(min(p, 1.0))
                _paste(frame, it, e * fade_out, dy=(1 - e) * 45)
        # captions
        while ci + 1 < len(chunks) and t >= chunk_starts[ci + 1]:
            ci += 1
        if chunks and chunk_starts[ci] <= t <= chunks[ci][-1]["end"] + 0.4:
            active = max([i for i, w in enumerate(chunks[ci]) if w["start"] <= t] or [0])
            cap = caption_image(ci, chunks[ci], active)
            frame.paste(cap, ((W - cap.width) // 2, CAPTION_Y), cap)
        proc.stdin.write(frame.tobytes())
        if fi % (FPS * 10) == 0:
            print(f"  rendering {t:5.1f}s / {total:.1f}s")
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return out_path


# ---------------------------------------------------------------- theme preview (no voice, takes ~2 seconds)
def render_preview(script, day, out_png, theme=None, series="Learning AI from Scratch"):
    """Save one still per scene type side by side, so you can judge a theme before making a video."""
    if theme:
        apply_theme(theme)
    _cap_cache.clear()
    bg = make_background()
    header = make_header(day, series, script.get("title", ""))
    picked, seen = [], set()
    for s in script["scenes"]:
        vt = s["visual"].get("type")
        if vt not in seen:
            seen.add(vt)
            picked.append(s)
    picked = picked[:6]
    stills = []
    for s in picked:
        frame = bg.copy()
        _paste(frame, header, 1.0)
        v = s["visual"]
        for it in BUILDERS.get(v.get("type"), build_takeaway)(v, lambda labels: [0.0] * len(labels)):
            if it:
                _paste(frame, it, 1.0)
        words = [{"start": 0, "end": 1, "word": w} for w in s["voice"].split()[:3]]
        cap = caption_image(0, words, 1)
        frame.paste(cap, ((W - cap.width) // 2, CAPTION_Y), cap)
        stills.append(frame.resize((W // 3, H // 3), Image.LANCZOS))
    sheet = Image.new("RGB", (len(stills) * (W // 3 + 12) - 12, H // 3), (255, 255, 255))
    for i, st in enumerate(stills):
        sheet.paste(st, (i * (W // 3 + 12), 0))
    sheet.save(out_png)
    return out_png
