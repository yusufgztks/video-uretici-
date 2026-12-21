import os
import re
import sys
import json
import math
import wave
import base64
import asyncio
import pathlib
import functools
import subprocess

EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"


def _hazirla():
    try:
        import numpy  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "numpy"], check=True)
    if not os.path.exists(EMOJI_FONT):
        subprocess.run(["sudo", "apt-get", "install", "-y", "fonts-noto-color-emoji"], check=False)


_hazirla()

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS, SR = 1080, 1920, 24, 44100
VOICE = os.environ.get("VOICE", "tr-TR-EmelNeural")
RATE = os.environ.get("RATE", "+6%")
PITCH = os.environ.get("PITCH", "+8Hz")
HANDLE = os.environ.get("HANDLE", "@ai.rehberiniz")
MUSIC = os.environ.get("MUSIC", "1") == "1"
OUT = pathlib.Path("videos")
TMP = pathlib.Path("tmp")

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
PALETTES = [
    ((30, 27, 75), (79, 70, 229), (250, 204, 21), (251, 146, 160)),
    ((6, 78, 59), (16, 185, 129), (253, 224, 71), (196, 181, 253)),
    ((127, 29, 29), (239, 68, 68), (254, 240, 138), (147, 197, 253)),
    ((12, 74, 110), (14, 165, 233), (253, 224, 71), (253, 164, 175)),
    ((88, 28, 135), (217, 70, 239), (254, 249, 195), (134, 239, 172)),
]
NAVY = (15, 23, 42)
DEFAULT_EMOJI = ["🤖", "🔒", "💡", "⚠️", "✅", "🚀"]
STATUS = {"yap": ("✅", (22, 163, 74), "YAP"), "yapma": ("❌", (220, 38, 38), "YAPMA"), "bilgi": ("💡", (202, 138, 4), "BİLGİ")}


# ------------------------------------------------------------------ YARDIMCI
@functools.lru_cache(maxsize=None)
def font(size):
    for p in FONT_PATHS:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out_back(t):
    t = clamp(t)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def ease_out_cubic(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    t = clamp(t)
    return 3 * t * t - 2 * t * t * t


@functools.lru_cache(maxsize=None)
def emoji_img(ch, size):
    if not os.path.exists(EMOJI_FONT):
        return None
    try:
        f = ImageFont.truetype(EMOJI_FONT, 109)
        im = Image.new("RGBA", (160, 140), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((8, 4), ch, font=f, embedded_color=True)
        box = im.getbbox()
        if not box:
            return None
        im = im.crop(box)
        k = size / max(im.size)
        return im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
    except Exception:
        return None


def scale_alpha(layer, s, alpha=1.0, rot=0.0):
    if abs(s - 1) > 1e-3:
        layer = layer.resize((max(1, int(layer.width * s)), max(1, int(layer.height * s))), Image.BILINEAR)
    if rot:
        layer = layer.rotate(rot, resample=Image.BICUBIC, expand=True)
    if alpha < 0.999:
        layer = layer.copy()
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    return layer


def paste_c(base, layer, cx, cy):
    base.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)


def gradient(c1, c2, w, h):
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    arr = np.array(c1, dtype=np.float32) * (1 - t) + np.array(c2, dtype=np.float32) * t
    arr = np.repeat(arr, w, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def wrap(draw, text, fnt, max_w):
    lines, cur = [], ""
    for word in text.split():
        test = (cur + " " + word).strip()
        if draw.textlength(test, font=fnt) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


_TMPD = ImageDraw.Draw(Image.new("RGBA", (10, 10)))


def word_layers(text, size, max_w, color, stroke=0, stroke_col=NAVY):
    """Kelime kelime katmanlar: [(layer, rx, ry)], merkeze göre konum. Ayrıca blok yüksekliği."""
    fnt = font(size)
    lines = wrap(_TMPD, text, fnt, max_w) or [""]
    lh = int(size * 1.22)
    total_h = lh * len(lines)
    out = []
    for li, line in enumerate(lines):
        lw = _TMPD.textlength(line, font=fnt)
        x = -lw / 2
        for wd in line.split():
            ww = _TMPD.textlength(wd, font=fnt)
            pad = 14 + stroke
            layer = Image.new("RGBA", (int(ww) + pad * 2, int(size * 1.4) + pad * 2), (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            if stroke:
                d.text((pad + 3, pad + 6), wd, font=fnt, fill=(0, 0, 0, 90))
            d.text((pad, pad), wd, font=fnt, fill=color, stroke_width=stroke, stroke_fill=stroke_col)
            out.append((layer, x + ww / 2, -total_h / 2 + li * lh + lh / 2))
            x += _TMPD.textlength(wd + " ", font=fnt)
    return out, total_h


def draw_words(frame, layers, cx, cy, ts, t0=0.0, step=0.09, shake=0.0):
    for k, (layer, rx, ry) in enumerate(layers):
        tt = ts - t0 - k * step
        if tt < 0:
            continue
        p = ease_out_back(tt / 0.4)
        sx = sy = 0
        if shake and tt < 0.5:
            dec = (1 - tt / 0.5)
            sx, sy = math.sin(tt * 90) * shake * dec, math.cos(tt * 70) * shake * dec
        l2 = scale_alpha(layer, max(0.05, p), clamp(tt / 0.12))
        paste_c(frame, l2, cx + rx + sx, cy + ry + sy)


# ------------------------------------------------------------------ SES
def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def synth(text, base):
    base = pathlib.Path(base)
    mp3 = base.with_suffix(".mp3")
    src = None
    try:
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, VOICE, rate=RATE, pitch=PITCH).save(str(mp3)))
        if mp3.exists() and mp3.stat().st_size > 1000:
            src = mp3
            print("Ses motoru: edge-tts")
    except Exception as e:
        print("edge-tts basarisiz:", e)
    if src is None:
        try:
            from gtts import gTTS
            gTTS(text, lang="tr").save(str(mp3))
            if mp3.exists() and mp3.stat().st_size > 1000:
                src = mp3
                print("Ses motoru: gTTS")
        except Exception as e:
            print("gTTS basarisiz:", e)
    if src is None:
        src = base.with_suffix(".espeak.wav")
        subprocess.run(["espeak-ng", "-v", "tr", "-w", str(src), text], check=True)
        print("Ses motoru: espeak-ng")
    wav = base.with_suffix(".wav")
    run(["ffmpeg", "-y", "-i", str(src), "-ar", str(SR), "-ac", "1", "-sample_fmt", "s16", str(wav)])
    return wav


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def sfx(kind):
    if kind == "whoosh":
        n = int(0.55 * SR)
        noise = np.random.RandomState(3).randn(n).astype(np.float32)
        out = np.zeros(n, np.float32)
        y = 0.0
        for i in range(n):
            a = 0.03 + 0.4 * math.sin(math.pi * i / n) ** 2
            y += a * (noise[i] - y)
            out[i] = y
        env = np.sin(np.linspace(0, math.pi, n)) ** 1.5
        return out * env * 1.8
    t = np.arange(int(0.6 * SR)) / SR
    if kind == "pop":
        f = 700 * np.exp(-t * 20) + 260
        s = np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 30) * 0.7
        return s[: int(0.2 * SR)].astype(np.float32)
    if kind == "ding":
        s = (np.sin(2 * math.pi * 1318 * t) + 0.6 * np.sin(2 * math.pi * 1760 * t)) * np.exp(-t * 7) * 0.35
        return s.astype(np.float32)
    if kind == "thud":
        s = np.sin(2 * math.pi * 85 * t) * np.exp(-t * 11) * 0.9
        s += np.random.RandomState(5).randn(len(t)) * np.exp(-t * 60) * 0.25
        return s[: int(0.4 * SR)].astype(np.float32)
    return np.zeros(10, np.float32)


def music(total_sec):
    n = int(total_sec * SR)
    out = np.zeros(n, np.float32)
    beat = 60 / 96
    chords = [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (261.63, 329.63, 392.0), (196.0, 246.94, 293.66)]
    step = beat / 2
    k = 0
    tt = 0.0
    while tt < total_sec:
        ch = chords[int(tt / (beat * 4)) % 4]
        f = ch[k % 3] * (2 if (k // 3) % 2 else 1)
        i0 = int(tt * SR)
        m = int(0.5 * SR)
        seg = np.arange(min(m, n - i0)) / SR
        if len(seg):
            note = (np.sin(2 * math.pi * f * seg) + 0.25 * np.sin(2 * math.pi * 2 * f * seg)) * np.exp(-seg * 6)
            out[i0:i0 + len(seg)] += note.astype(np.float32) * 0.5
        tt += step
        k += 1
    tp = np.arange(n) / SR
    idx = np.minimum((tp // (beat * 4)).astype(int) % 4, 3)
    pad = np.zeros(n, np.float32)
    for ci, ch in enumerate(chords):
        mask = idx == ci
        for fr in ch:
            pad[mask] += np.sin(2 * math.pi * fr * tp[mask] * 0.5).astype(np.float32) * 0.18
    out = out + pad
    fade = np.minimum(1, np.minimum(tp / 1.0, (total_sec - tp) / 1.2))
    return (out * fade).astype(np.float32) * 0.5


# ------------------------------------------------------------------ KARAKTER
def robot(t, mouth, accent, body, mood="happy", arms="wave", scale=1.0):
    S, cw, ch = 2, 620, 620
    img = Image.new("RGBA", (cw * S, ch * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    dy = math.sin(t * 3.2) * 7
    pulse = 0.5 + 0.5 * math.sin(t * 5)
    dark = (15, 23, 42, 255)

    def R(x0, y0, x1, y1):
        return [x0 * S, (y0 + dy) * S, x1 * S, (y1 + dy) * S]

    def P(x, y):
        return (x * S, (y + dy) * S)

    def arm(sx, sy, ang, length, hand_col):
        hx, hy = sx + length * math.cos(ang), sy + length * math.sin(ang)
        d.line([P(sx, sy), P(hx, hy)], fill=dark, width=44 * S)
        d.line([P(sx, sy), P(hx, hy)], fill=body, width=34 * S)
        for (cx, cy), rr in (((sx, sy), 17), ((hx, hy), 24)):
            d.ellipse([P(cx - rr, cy - rr)[0], P(cx - rr, cy - rr)[1], P(cx + rr, cy + rr)[0], P(cx + rr, cy + rr)[1]],
                      fill=hand_col if rr == 24 else body)

    rest_l = math.pi / 2 + 0.45 + 0.12 * math.sin(t * 2.5)
    rest_r = math.pi / 2 - 0.45 - 0.12 * math.sin(t * 2.5 + 1)
    if arms == "wave":
        la, ra = rest_l, -0.9 + 0.55 * math.sin(t * 6)
    elif arms == "point":
        la, ra = -2.2 + 0.08 * math.sin(t * 5), rest_r
    elif arms == "both":
        la, ra = -2.5 + 0.35 * math.sin(t * 7), -0.65 - 0.35 * math.sin(t * 7)
    else:
        la, ra = rest_l, rest_r
    arm(190, 410, la, 150, (226, 232, 240, 255))
    arm(430, 410, ra, 160, accent)
    d.rounded_rectangle(R(190, 360, 430, 590), radius=60 * S, fill=body, outline=dark, width=6 * S)
    r = 22 + 6 * pulse
    d.ellipse(R(310 - r, 470 - r, 310 + r, 470 + r), fill=accent, outline=dark, width=4 * S)
    d.rounded_rectangle(R(100, 210, 135, 290), radius=14 * S, fill=(148, 163, 184, 255), outline=dark, width=5 * S)
    d.rounded_rectangle(R(485, 210, 520, 290), radius=14 * S, fill=(148, 163, 184, 255), outline=dark, width=5 * S)
    d.line([P(310, 120), P(310, 62)], fill=dark, width=12 * S)
    ar = 18 + 5 * pulse
    d.ellipse(R(310 - ar, 50 - ar, 310 + ar, 50 + ar), fill=accent, outline=dark, width=4 * S)
    d.rounded_rectangle(R(130, 110, 490, 370), radius=84 * S, fill=(226, 232, 240, 255), outline=dark, width=6 * S)
    d.rounded_rectangle(R(165, 150, 455, 335), radius=52 * S, fill=dark)
    blink = 0.08 if (t % 3.4) > 3.25 else 1.0
    rx, ry = (27, 30)
    if mood == "surprised":
        rx, ry = 33, 38
    elif mood == "warn":
        rx, ry = 27, 24
    for ex in (245, 375):
        eh = ry * blink
        d.ellipse(R(ex - rx, 222 - eh, ex + rx, 222 + eh), fill=(125, 211, 252, 255))
        d.ellipse(R(ex - rx * 0.45, 222 - eh * 0.7, ex - rx * 0.05, 222 - eh * 0.25), fill=(255, 255, 255, 230))
    brow = (253, 224, 71, 255)
    if mood == "surprised":
        for ex in (245, 375):
            d.line([P(ex - 30, 176), P(ex, 166), P(ex + 30, 176)], fill=brow, width=8 * S)
    elif mood == "warn":
        d.line([P(212, 180), P(272, 192)], fill=(251, 113, 133, 255), width=9 * S)
        d.line([P(348, 192), P(408, 180)], fill=(251, 113, 133, 255), width=9 * S)
    for cx in (200, 420):
        d.ellipse(R(cx - 20, 268, cx + 20, 288), fill=(251, 113, 133, 120))
    mh, mw = 6 + 44 * mouth, 70 + 26 * mouth
    if mood == "surprised":
        mh, mw = max(mh, 34), 52
    d.rounded_rectangle(R(310 - mw / 2, 292 - mh / 2 + 6, 310 + mw / 2, 292 + mh / 2 + 6),
                        radius=int(min(mh, mw) / 2) * S, fill=accent)
    k = int(cw * scale)
    img = img.resize((k, k), Image.LANCZOS)
    return img.rotate(math.sin(t * 1.7) * 2.0, resample=Image.BICUBIC)


# ------------------------------------------------------------------ SAHNE ARAÇLARI
def make_sunburst(size=1300):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, n = size / 2, 18
    for i in range(0, n, 2):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        d.polygon([(c, c), (c + size * math.cos(a0), c + size * math.sin(a0)),
                   (c + size * math.cos(a1), c + size * math.sin(a1))], fill=(255, 255, 255, 34))
    return im


def make_vignette():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dist = np.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H / 2) / (H * 0.62)) ** 2)
    a = np.clip((dist - 0.55) * 0.9, 0, 0.55) * 255
    arr = np.zeros((H, W, 4), np.uint8)
    arr[..., 3] = a.astype(np.uint8)
    arr[..., :3] = (8, 10, 30)
    return Image.fromarray(arr, "RGBA")



RESULT_COL = {"dogru": (22, 163, 74), "yanlis": (220, 38, 38), "dikkat": (234, 179, 8)}
RESULT_EMO = {"dogru": "✅", "yanlis": "❌", "dikkat": "⚠️"}
PANEL_W, PANEL_H = 940, 610


def clip_text(txt, n):
    txt = " ".join(str(txt).split())
    return txt if len(txt) <= n else txt[: n - 1].rstrip() + "…"


def make_panel(accent):
    im = Image.new("RGBA", (PANEL_W, PANEL_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, PANEL_W - 1, PANEL_H - 1], radius=48, fill=(15, 23, 42, 228),
                        outline=(255, 255, 255, 70), width=3)
    d.line([(0, 88), (PANEL_W, 88)], fill=(255, 255, 255, 40), width=2)
    d.ellipse([34, 22, 78, 66], fill=accent + (255,))
    d.rounded_rectangle([44, 34, 68, 52], radius=6, fill=(15, 23, 42, 255))
    d.text((98, 26), "Yapay Zeka Sohbeti", font=font(34), fill=(203, 213, 225, 255))
    for k in range(3):
        d.ellipse([PANEL_W - 130 + k * 36, 36, PANEL_W - 112 + k * 36, 54], fill=(148, 163, 184, 255))
    return im


def make_ornek(orn, pal):
    soru = clip_text(orn.get("soru", ""), 70)
    cevap = clip_text(orn.get("cevap", ""), 120)
    sonuc = (orn.get("sonuc") or "dikkat").lower()
    if sonuc not in RESULT_COL:
        sonuc = "dikkat"
    f = font(40)
    lu = wrap(_TMPD, soru, f, 560)[:2]
    la = wrap(_TMPD, cevap, f, 690)[:4]
    bwu = int(max(_TMPD.textlength(l, font=f) for l in lu)) + 56
    bwa = int(max(_TMPD.textlength(l, font=f) for l in la)) + 56
    bhu, bha = len(lu) * 52 + 40, len(la) * 52 + 40
    ub = Image.new("RGBA", (bwu, bhu), (0, 0, 0, 0))
    ImageDraw.Draw(ub).rounded_rectangle([0, 0, bwu - 1, bhu - 1], radius=34, fill=pal[2] + (255,))
    ab = Image.new("RGBA", (bwa, bha), (0, 0, 0, 0))
    ImageDraw.Draw(ab).rounded_rectangle([0, 0, bwa - 1, bha - 1], radius=34, fill=(51, 65, 85, 255))
    return {
        "panel": make_panel(pal[2]), "lu": lu, "la": la, "ub": ub, "ab": ab, "sonuc": sonuc,
        "ux": PANEL_W - 36 - bwu, "uy": 122, "ax": 36, "ay": 122 + bhu + 38,
        "nu": sum(len(l) + 1 for l in lu), "na": sum(len(l) + 1 for l in la),
    }


def typed_bubble(bg, lines, n, col, border=None):
    b = bg.copy()
    d = ImageDraw.Draw(b)
    if border:
        d.rounded_rectangle([0, 0, b.width - 1, b.height - 1], radius=34, outline=border + (255,), width=7)
    left = n
    for li, line in enumerate(lines):
        if left <= 0:
            break
        d.text((28, 20 + li * 52), line[:left], font=font(40), fill=col)
        left -= len(line) + 1
    return b


def make_dots(w=W + 60, h=H + 60):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for y in range(0, h, 60):
        for x in range(0, w, 60):
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 255, 30))
    return im


def make_float_bubble(txt, w, accent):
    f = font(44)
    bw = int(_TMPD.textlength(txt, font=f)) + 60
    im = Image.new("RGBA", (bw, 96), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, bw - 1, 95], radius=44, fill=(255, 255, 255, 60), outline=(255, 255, 255, 110), width=3)
    d.text((30, 22), txt, font=f, fill=(255, 255, 255, 235))
    return im


def make_card(w, h, radius=64):
    pad = 60
    sh = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + 22, pad + w, pad + h + 22], radius=radius, fill=(0, 0, 0, 120))
    sh = sh.filter(ImageFilter.GaussianBlur(22))
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad, pad + w, pad + h], radius=radius, fill=(255, 255, 255, 250))
    return sh


def confetti_params(n=70, seed=11):
    rng = np.random.RandomState(seed)
    cols = [(250, 204, 21), (244, 114, 182), (96, 165, 250), (74, 222, 128), (251, 146, 60), (255, 255, 255)]
    return [(rng.rand() * W, rng.rand() * (H + 200), 120 + rng.rand() * 220, 10 + rng.rand() * 16,
             rng.rand() * 6.28, (rng.rand() - 0.5) * 8, cols[rng.randint(len(cols))], rng.rand() * 6.28) for _ in range(n)]


def draw_confetti(frame, params, t):
    ov = Image.new("RGBA", (W // 2, H // 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for x0, y0, sp, sz, ph, rs, col, ph2 in params:
        x = (x0 + math.sin(t * 2 + ph) * 40) / 2
        y = ((y0 + t * sp) % (H + 200) - 100) / 2
        a = ph2 + t * rs
        w, h = sz / 2, sz / 4 * (0.4 + abs(math.cos(t * 3 + ph)))
        pts = [(x + (dx * math.cos(a) - dy * math.sin(a)), y + (dx * math.sin(a) + dy * math.cos(a)))
               for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
        d.polygon(pts, fill=col + (235,))
    ov = ov.resize((W, H), Image.BILINEAR)
    frame.paste(ov, (0, 0), ov)


def draw_rings(frame, cx, cy, p, color=(255, 255, 255)):
    if not (0 < p < 1):
        return
    ov = Image.new("RGBA", (W // 2, H // 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for k in range(3):
        q = p - k * 0.18
        if q <= 0:
            continue
        r = (60 + q * 520) / 2
        d.ellipse([cx / 2 - r, cy / 2 - r, cx / 2 + r, cy / 2 + r], outline=color + (int(180 * (1 - q)),), width=6)
    ov = ov.resize((W, H), Image.BILINEAR)
    frame.paste(ov, (0, 0), ov)


# ------------------------------------------------------------------ MOTOR
class Sahne:
    def __init__(self, i, sc, tur, no, total_scenes):
        self.i, self.sc, self.tur, self.no = i, sc, tur, no
        self.pal = PALETTES[i % len(PALETTES)]
        self.dur = 0.0
        pal = self.pal
        self.ornek = None
        if tur == "madde":
            orn = sc.get("ornek")
            if isinstance(orn, dict) and str(orn.get("soru") or "").strip() and str(orn.get("cevap") or "").strip():
                self.ornek = make_ornek(orn, pal)
        self.grid = make_dots()
        self.floats = [make_float_bubble(t_, 0, pal[2]) for t_ in ("?", "...", "Peki ya?", "!")] if tur == "hook" else []
        self.bg = gradient(pal[0], pal[1], int(W * 1.15), int(H * 1.15))
        rng = np.random.RandomState(i + 5)
        self.bokeh = [(rng.rand(), rng.rand(), 40 + rng.rand() * 110, 0.02 + rng.rand() * 0.05, rng.rand() * 6.28) for _ in range(9)]
        text = sc.get("ekran_yazisi") or ""
        self.emo = sc.get("emoji") or DEFAULT_EMOJI[i % len(DEFAULT_EMOJI)]
        durum = (sc.get("durum") or "bilgi").lower()
        self.durum = durum if durum in STATUS else "bilgi"
        if tur in ("hook", "kapanis"):
            self.words, self.th = word_layers(text, 124 if tur == "hook" else 112, 920, (255, 255, 255, 255), stroke=6)
        else:
            if self.ornek:
                self.words, self.th = word_layers(text, 80, 600, NAVY + (255,), stroke=0)
            else:
                self.words, self.th = word_layers(text, 92, 640, NAVY + (255,), stroke=0)
        sub_font = font(54)
        words = (sc.get("seslendirme") or "").split()
        lines = wrap(_TMPD, " ".join(words), sub_font, 900)
        layout, k = [], 0
        for li, line in enumerate(lines):
            lw = _TMPD.textlength(line, font=sub_font)
            x = (W - lw) / 2
            for wd in line.split():
                layout.append((wd, x, 1500 + li * 70, k))
                x += _TMPD.textlength(wd + " ", font=sub_font)
                k += 1
        self.layout = layout
        wts = np.cumsum([0] + [len(w[0]) + 1 for w in layout]).astype(np.float32)
        self.weights = wts / max(wts[-1], 1)
        if lines:
            pw = max(_TMPD.textlength(l, font=sub_font) for l in lines) + 70
            ph = len(lines) * 70 + 34
            pill = Image.new("RGBA", (int(pw), int(ph)), (0, 0, 0, 0))
            ImageDraw.Draw(pill).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=36, fill=(10, 14, 40, 150))
            self.pill = (pill, W / 2, 1500 + (len(lines) * 70) / 2 - 10)
        else:
            self.pill = None
        if tur == "madde":
            self.card = make_card(900, 330 if self.ornek else 560)
            self.badge_num = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
            bd = ImageDraw.Draw(self.badge_num)
            bd.ellipse([8, 8, 192, 192], fill=pal[2] + (255,), outline=NAVY + (255,), width=8)
            nf = font(104)
            ns = str(no)
            bd.text((100 - bd.textlength(ns, font=nf) / 2, 100 - 62), ns, font=nf, fill=NAVY + (255,))
            ste, scol, slabel = STATUS[self.durum]
            chip = Image.new("RGBA", (300, 92), (0, 0, 0, 0))
            cd = ImageDraw.Draw(chip)
            cd.rounded_rectangle([0, 0, 299, 91], radius=46, fill=scol + (255,))
            lf = font(48)
            cd.text((150 - cd.textlength(slabel, font=lf) / 2, 18), slabel, font=lf, fill=(255, 255, 255, 255))
            self.chip = chip
        if tur == "kapanis":
            btn = Image.new("RGBA", (780, 160), (0, 0, 0, 0))
            bd = ImageDraw.Draw(btn)
            bd.rounded_rectangle([0, 0, 779, 159], radius=80, fill=pal[2] + (255,), outline=NAVY + (255,), width=8)
            bf = font(58)
            label = "+ Takip Et"
            bd.text((390 - bd.textlength(label, font=bf) / 2, 38), label, font=bf, fill=NAVY + (255,))
            self.btn = btn
            hf = font(46)
            hl = Image.new("RGBA", (800, 80), (0, 0, 0, 0))
            hd = ImageDraw.Draw(hl)
            hd.text((400 - hd.textlength(HANDLE, font=hf) / 2, 8), HANDLE, font=hf, fill=(255, 255, 255, 255),
                    stroke_width=4, stroke_fill=NAVY + (255,))
            self.handle = hl
        self.conf = confetti_params(70, i + 2) if tur == "kapanis" else None


    def prep(self):
        """Sahne süresi bilindikten sonra daktilo zamanlarını hesapla."""
        if not self.ornek:
            self.tm = None
            return
        o = self.ornek
        du, da = o["nu"] / 30.0, o["na"] / 36.0
        gap_d, gap_t, tail = 0.3, 0.7, 0.25
        u0 = 1.0
        total = u0 + du + gap_d + gap_t + da + 0.2 + tail
        f = 1.0
        if total > self.dur:
            f = max(0.45, (self.dur - u0 - 0.15) / max(total - u0, 0.1))
        du, da, gap_d, gap_t = du * f, da * f, gap_d * f, gap_t * f
        dots = u0 + du + gap_d
        a0 = dots + gap_t
        self.tm = {"u0": u0, "du": max(du, 0.2), "dots": dots, "a0": a0, "da": max(da, 0.2), "mark": a0 + da + 0.15}


def background(sc, ts, t):
    p = clamp(ts / max(sc.dur, 1.0))
    ww = W * (1.15 - 0.08 * p)
    hh = H * (1.15 - 0.08 * p)
    bw, bh = sc.bg.size
    x0 = max(0.0, min(bw - ww, (bw - ww) / 2 + math.sin(t * 0.4) * 14))
    y0 = max(0.0, min(bh - hh, (bh - hh) / 2))
    fr = sc.bg.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + ww, y0 + hh))
    fr.paste(sc.grid, (-int((t * 14) % 60), -int((t * 9) % 60)), sc.grid)
    d = ImageDraw.Draw(fr, "RGBA")
    for bx, by, rad, spd, ph in sc.bokeh:
        x = bx * W + math.sin(t * spd * 6 + ph) * 60
        y = (by * (H + 200) - t * spd * 600) % (H + 200) - 100
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=(255, 255, 255, 30))
    return fr


def render_scene(sc, ts, t, mouth, sunburst, dots_n):
    frame = background(sc, ts, t)
    pal = sc.pal
    if sc.tur in ("hook", "kapanis"):
        sb = sunburst.rotate(t * 9, resample=Image.BILINEAR)
        frame.paste(sb, (int(W / 2 - sb.width / 2), int(560 - sb.height / 2)), sb)
    ent = ease_out_back(ts / 0.7)

    if sc.tur == "hook":
        for j, (fb, (fx, fy)) in enumerate(zip(sc.floats, ((190, 340), (880, 400), (170, 1380), (900, 1290)))):
            fa = clamp((ts - 0.2 - j * 0.15) / 0.4)
            if fa > 0:
                paste_c(frame, scale_alpha(fb, 0.8 + 0.2 * ease_out_back(fa), fa, math.sin(t * 0.9 + j) * 6),
                        fx + math.sin(t * 0.8 + j) * 26, fy + math.sin(t * 0.6 + j * 2) * 30)
        draw_rings(frame, 330, 1010, ts / 1.3 if ts < 1.3 else 2)
        draw_words(frame, sc.words, W / 2, 560, ts, 0.05, 0.1, shake=14)
        e = emoji_img(sc.emo, 360)
        if e is not None:
            es = max(0.05, ease_out_back((ts - 0.3) / 0.6)) * (1 + 0.05 * math.sin(t * 6))
            paste_c(frame, scale_alpha(e, es, clamp((ts - 0.25) / 0.2), math.sin(t * 3) * 7), 320, 1010 + math.sin(t * 4) * 16)
        rb = robot(t, mouth, pal[2], pal[3] + (255,), mood="surprised", arms="wave", scale=0.9)
        paste_c(frame, rb, 790, 1110 + (1 - ent) * 500)

    elif sc.tur == "madde" and sc.ornek is not None:
        o, tm = sc.ornek, sc.tm
        cx = W / 2 + (1 - ease_out_back((ts - 0.05) / 0.65)) * -1300
        paste_c(frame, sc.card, cx, 440)
        nb = scale_alpha(sc.badge_num, 0.85 * max(0.05, ease_out_back((ts - 0.35) / 0.5)), 1.0,
                         (1 - ease_out_cubic((ts - 0.35) / 0.6)) * 360)
        paste_c(frame, nb, cx - 345, 365)
        draw_words(frame, sc.words, cx + 30, 445, ts, 0.5, 0.1)
        cp = clamp((ts - 0.8) / 0.4)
        if cp > 0:
            paste_c(frame, scale_alpha(sc.chip, 0.85 * ease_out_back(cp), cp), cx, 578)
        e = emoji_img(sc.emo, 190)
        if e is not None:
            es = max(0.05, ease_out_back((ts - 0.3) / 0.6)) * (1 + 0.05 * math.sin(t * 6))
            paste_c(frame, scale_alpha(e, es, clamp((ts - 0.25) / 0.2), math.sin(t * 3) * 8), cx + 335, 345 + math.sin(t * 4) * 12)
        if ts > 0.55:
            panel = o["panel"].copy()
            nu = int(clamp((ts - tm["u0"]) / tm["du"]) * o["nu"]) if ts >= tm["u0"] else 0
            if nu > 0:
                panel.paste(typed_bubble(o["ub"], o["lu"], nu, NAVY), (o["ux"], o["uy"]), o["ub"])
            if tm["dots"] <= ts < tm["a0"]:
                dots = Image.new("RGBA", (170, 84), (0, 0, 0, 0))
                dd = ImageDraw.Draw(dots)
                dd.rounded_rectangle([0, 0, 169, 83], radius=34, fill=(51, 65, 85, 255))
                for k in range(3):
                    dd.ellipse([40 + k * 36 - 9, 42 - 9 - abs(math.sin(t * 7 + k * 0.9)) * 10,
                                40 + k * 36 + 9, 42 + 9 - abs(math.sin(t * 7 + k * 0.9)) * 10], fill=(203, 213, 225, 255))
                panel.paste(dots, (o["ax"], o["ay"]), dots)
            if ts >= tm["a0"]:
                na = int(clamp((ts - tm["a0"]) / tm["da"]) * o["na"])
                border = RESULT_COL[o["sonuc"]] if ts >= tm["mark"] else None
                panel.paste(typed_bubble(o["ab"], o["la"], na, (255, 255, 255), border), (o["ax"], o["ay"]), o["ab"])
            pp = ease_out_back((ts - 0.55) / 0.6)
            paste_c(frame, scale_alpha(panel, max(0.05, pp), clamp((ts - 0.55) / 0.25)), W / 2, 945)
            mk = ts - tm["mark"]
            if mk > 0:
                me = emoji_img(RESULT_EMO[o["sonuc"]], 150)
                if me is not None:
                    k = 3.0 - 2.0 * ease_out_cubic(mk / 0.25) if mk < 0.25 else 1.0 + 0.04 * math.sin(t * 7)
                    sx = math.sin(mk * 80) * 10 * max(0, 1 - mk / 0.3)
                    mx = 70 + o["ax"] + o["ab"].width - 14 + sx
                    my = 640 + o["ay"] + o["ab"].height - 6
                    paste_c(frame, scale_alpha(me, k, clamp(mk / 0.1), -12), mx, my)
                draw_rings(frame, 70 + o["ax"] + o["ab"].width - 14, 640 + o["ay"] + o["ab"].height - 6, mk / 0.9,
                           RESULT_COL[o["sonuc"]])
        rb = robot(t, mouth, pal[2], pal[3] + (255,), mood=("warn" if o["sonuc"] == "yanlis" else "happy"),
                   arms="point", scale=0.6)
        paste_c(frame, rb, 880, 1300 + (1 - ent) * 500)

    elif sc.tur == "madde":
        card = sc.card
        cx = W / 2 + (1 - ease_out_back((ts - 0.05) / 0.65)) * -1300
        paste_c(frame, card, cx, 590)
        if ts > 0.1:
            nb = scale_alpha(sc.badge_num, max(0.05, ease_out_back((ts - 0.35) / 0.5)), 1.0, (1 - ease_out_cubic((ts - 0.35) / 0.6)) * 360)
            paste_c(frame, nb, cx - 330, 405)
            draw_words(frame, sc.words, cx + 40, 600, ts, 0.5, 0.1)
            cp = clamp((ts - 0.8) / 0.4)
            if cp > 0:
                paste_c(frame, scale_alpha(sc.chip, ease_out_back(cp), cp), cx, 835)
        e = emoji_img(sc.emo, 250)
        if e is not None:
            es = max(0.05, ease_out_back((ts - 0.3) / 0.6)) * (1 + 0.05 * math.sin(t * 6))
            paste_c(frame, scale_alpha(e, es, clamp((ts - 0.25) / 0.2), math.sin(t * 3) * 8), cx + 330, 390 + math.sin(t * 4) * 14)
        sp = ts - 0.75
        if sp > 0:
            ste = STATUS[sc.durum][0]
            se = emoji_img(ste, 230)
            if se is not None:
                k = 3.0 - 2.0 * ease_out_cubic(sp / 0.25) if sp < 0.25 else 1.0 + 0.04 * math.sin(t * 7)
                sx = math.sin(sp * 80) * 10 * max(0, 1 - sp / 0.3)
                paste_c(frame, scale_alpha(se, k, clamp(sp / 0.1), -12), cx + 340 + sx, 835)
            draw_rings(frame, cx + 340, 835, sp / 0.9, (255, 255, 255))
        rb = robot(t, mouth, pal[2], pal[3] + (255,), mood=("warn" if sc.durum == "yapma" else "happy"),
                   arms="point", scale=0.9)
        paste_c(frame, rb, 430, 1225 + (1 - ent) * 500)

    else:  # kapanis
        draw_confetti(frame, sc.conf, t)
        draw_words(frame, sc.words, W / 2, 470, ts, 0.05, 0.1, shake=10)
        bp = ease_out_back((ts - 0.5) / 0.6)
        pulse = 1 + 0.05 * math.sin(t * 6)
        paste_c(frame, scale_alpha(sc.btn, max(0.05, bp) * pulse, clamp((ts - 0.5) / 0.2)), W / 2, 770)
        paste_c(frame, scale_alpha(sc.handle, max(0.05, ease_out_back((ts - 0.8) / 0.5)), clamp((ts - 0.8) / 0.2)), W / 2, 890)
        for j, em in enumerate(("❤️", "👍", "⭐")):
            e = emoji_img(em, 110)
            if e is not None:
                yy = 1300 - ((t * 140 + j * 220) % 700)
                paste_c(frame, scale_alpha(e, 1, clamp((yy - 780) / 200) * 0.9), 220 + j * 320 + math.sin(t * 3 + j) * 40, yy)
        rb = robot(t, mouth, pal[2], pal[3] + (255,), mood="happy", arms="both", scale=0.9)
        paste_c(frame, rb, W / 2, 1235 + (1 - ent) * 500)
    return frame


def add_subs(frame, sc, ts, t, smp_in_scene, scene_info):
    if sc.pill:
        pill, px, py = sc.pill
        a = clamp((ts - 0.2) / 0.25)
        frame.paste(scale_alpha(pill, 1, a), (int(px - pill.width / 2), int(py - pill.height / 2)), scale_alpha(pill, 1, a))
    speech_t = clamp((smp_in_scene - scene_info["lead"]) / max(scene_info["speech"], 1))
    active = int(np.searchsorted(sc.weights, speech_t, side="right")) - 1
    d = ImageDraw.Draw(frame)
    for wd, x, y, k in sc.layout:
        if ts < 0.2:
            continue
        col = sc.pal[2] if (k == active and 0 < speech_t < 1) else (255, 255, 255)
        d.text((x, y), wd, font=font(54), fill=col, stroke_width=3, stroke_fill=NAVY)


def add_dots(frame, idx, n, accent):
    d = ImageDraw.Draw(frame, "RGBA")
    gap, y = 46, 230
    x0 = W / 2 - gap * (n - 1) / 2
    for k in range(n):
        x = x0 + k * gap
        if k == idx:
            d.rounded_rectangle([x - 22, y - 8, x + 22, y + 8], radius=8, fill=accent + (255,))
        else:
            d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=(255, 255, 255, 110 if k > idx else 200))


def transition(kind, old, new, p):
    p = clamp(p)
    e = ease_in_out(p)
    out = Image.new("RGB", (W, H))
    if kind == "slide":
        out.paste(old, (int(-W * 0.3 * e), 0))
        dark = Image.new("RGB", (W, H), (0, 0, 0))
        out = Image.blend(out, dark, 0.35 * e)
        out.paste(new, (int(W * (1 - e)), 0))
    elif kind == "slide_up":
        out.paste(old, (0, int(-H * 0.25 * e)))
        out.paste(new, (0, int(H * (1 - e))))
    elif kind == "circle":
        out.paste(old, (0, 0))
        mask = Image.new("L", (W, H), 0)
        r = e * math.hypot(W, H) / 2
        ImageDraw.Draw(mask).ellipse([W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r], fill=255)
        out.paste(new, (0, 0), mask)
    else:  # zoom
        k = 1 + 0.25 * e
        o2 = old.resize((int(W * k), int(H * k)), Image.BILINEAR)
        out.paste(o2, (int((W - o2.width) / 2), int((H - o2.height) / 2)))
        n2 = Image.blend(out, new, e)
        out = n2
    return out


TRANSITIONS = ["slide", "circle", "zoom", "slide_up"]


def build(script, video_id):
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    sahneler = script["sahneler"]
    n = len(sahneler)

    chunks, info, sfx_events = [], [], []
    pos = 0
    madde_no = 0
    scenes = []
    for i, sc in enumerate(sahneler):
        tur = sc.get("tur") or ("hook" if i == 0 else "kapanis" if i == n - 1 else "madde")
        if tur == "madde":
            madde_no += 1
        wav = synth(sc.get("seslendirme", ""), TMP / f"a{i}")
        samples = read_wav(wav)
        lead = int((0.7 if i == 0 else 0.55) * SR)
        pad = int(0.65 * SR)
        total = lead + len(samples) + pad
        chunks += [np.zeros(lead, np.float32), samples, np.zeros(pad, np.float32)]
        info.append({"start": pos, "end": pos + total, "lead": lead, "speech": len(samples), "tur": tur})
        s = pos / SR
        if i > 0:
            sfx_events.append((s - 0.02, "whoosh"))
        if tur == "hook":
            sfx_events += [(s + 0.05, "thud"), (s + 0.3, "pop")]
        elif tur == "madde":
            sfx_events += [(s + 0.4, "pop"), (s + 0.78, "thud" if sc.get("durum") == "yapma" else "ding")]
        else:
            sfx_events += [(s + 0.5, "pop"), (s + 0.9, "ding")]
        scenes.append(Sahne(i, sc, tur, madde_no, n))
        scenes[-1].dur = total / SR
        scenes[-1].prep()
        if scenes[-1].ornek:
            tmx = scenes[-1].tm
            sfx_events = [e for e in sfx_events if not (abs(e[0] - (s + 0.78)) < 1e-6)]
            sfx_events += [(s + tmx['dots'], 'pop'),
                           (s + tmx['mark'], 'ding' if scenes[-1].ornek['sonuc'] == 'dogru' else 'thud')]
        pos += total
    chunks.append(np.zeros(int(0.7 * SR), np.float32))
    voice = np.concatenate(chunks)
    total_sec = len(voice) / SR

    mix = voice.copy()
    sfx_track = np.zeros(len(voice), np.float32)
    cache = {k: sfx(k) for k in ("whoosh", "pop", "ding", "thud")}
    for tm, kind in sfx_events:
        i0 = int(max(0, tm) * SR)
        s = cache[kind]
        seg = s[: max(0, len(sfx_track) - i0)]
        sfx_track[i0:i0 + len(seg)] += seg
    mix += 0.7 * sfx_track
    if MUSIC:
        mus = music(total_sec)
        k = int(0.12 * SR)
        env = np.convolve(np.abs(voice), np.ones(k, np.float32) / k, mode="same")
        duck = 1 - 0.6 * np.clip(env / 0.08, 0, 1)
        mix += mus * duck * 0.9
    peak = np.max(np.abs(mix))
    if peak > 0.92:
        mix = mix * (0.92 / peak)
    audio_path = TMP / "audio.wav"
    with wave.open(str(audio_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())

    nframes = int(math.ceil(total_sec * FPS))
    spf = SR / FPS
    rms = np.array([np.sqrt(np.mean(voice[int(f * spf):int((f + 1) * spf)] ** 2) + 1e-12) if int(f * spf) < len(voice) else 0
                    for f in range(nframes)])
    ref = np.percentile(rms[rms > 0.01], 90) if np.any(rms > 0.01) else 1.0

    sunburst = make_sunburst()
    vign = make_vignette()
    final = OUT / f"{video_id}.mp4"
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(audio_path), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(final)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    mouth = 0.0
    TR = 0.5
    for f in range(nframes):
        t = f / FPS
        smp = f * spf
        si = 0
        for j, s in enumerate(info):
            if smp >= s["start"]:
                si = j
        sc, inf = scenes[si], info[si]
        ts = (smp - inf["start"]) / SR
        cur = clamp(rms[f] / (ref * 1.1))
        mouth = 0.45 * mouth + 0.55 * (cur ** 0.8)
        frame = render_scene(sc, ts, t, mouth, sunburst, n)
        add_subs(frame, sc, ts, t, smp - inf["start"], inf)
        if si > 0 and ts < TR:
            prev = scenes[si - 1]
            pts = (smp - info[si - 1]["start"]) / SR
            pframe = render_scene(prev, pts, t, 0.0, sunburst, n)
            add_subs(pframe, prev, pts, t, smp - info[si - 1]["start"], info[si - 1])
            frame = transition(TRANSITIONS[(si - 1) % len(TRANSITIONS)], pframe, frame, ts / TR)
        frame.paste(vign, (0, 0), vign)
        add_dots(frame, si, n, sc.pal[2])
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()
    return final


def main():
    script = json.loads(base64.b64decode(os.environ["SCRIPT_B64"]).decode("utf-8"))
    video_id = re.sub(r"[^a-zA-Z0-9_-]", "", os.environ.get("VIDEO_ID", "video")) or "video"
    print("Hazir:", build(script, video_id))


if __name__ == "__main__":
    main()
