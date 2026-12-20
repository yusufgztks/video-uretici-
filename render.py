import os
import re
import sys
import json
import math
import wave
import base64
import asyncio
import pathlib
import subprocess


def _hazirla():
    try:
        import numpy  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "numpy"], check=True)
    if not os.path.exists(EMOJI_FONT):
        subprocess.run(["sudo", "apt-get", "install", "-y", "fonts-noto-color-emoji"], check=False)


EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
_hazirla()

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, SR = 1080, 1920, 24, 44100
VOICE = os.environ.get("VOICE", "tr-TR-EmelNeural")
RATE = os.environ.get("RATE", "+6%")
PITCH = os.environ.get("PITCH", "+8Hz")
OUT = pathlib.Path("videos")
TMP = pathlib.Path("tmp")

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
PALETTES = [
    ((30, 27, 75), (79, 70, 229), (250, 204, 21), (99, 102, 241)),
    ((6, 78, 59), (16, 185, 129), (253, 224, 71), (52, 211, 153)),
    ((127, 29, 29), (239, 68, 68), (254, 240, 138), (252, 165, 165)),
    ((12, 74, 110), (14, 165, 233), (253, 224, 71), (125, 211, 252)),
    ((88, 28, 135), (217, 70, 239), (254, 249, 195), (240, 171, 252)),
]
DEFAULT_EMOJI = ["🤖", "🔒", "💡", "⚠️", "✅", "🚀"]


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


# ---------------------------------------------------------------- SES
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


# ---------------------------------------------------------------- CIZIM
def gradient(c1, c2):
    t = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    arr = np.array(c1, dtype=np.float32) * (1 - t) + np.array(c2, dtype=np.float32) * t
    arr = np.repeat(arr, W, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGB").convert("RGBA")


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


def text_layer(text, size, max_w, color=(255, 255, 255, 255)):
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    fnt = font(size)
    lines = wrap(tmp, text, fnt, max_w) or [""]
    lh = int(size * 1.25)
    layer = Image.new("RGBA", (max_w + 40, lh * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i, line in enumerate(lines):
        w = d.textlength(line, font=fnt)
        x, y = (layer.width - w) / 2, 20 + i * lh
        d.text((x + 4, y + 6), line, font=fnt, fill=(0, 0, 0, 110))
        d.text((x, y), line, font=fnt, fill=color, stroke_width=4, stroke_fill=(15, 23, 42, 255))
    return layer


def emoji_img(ch, size=300):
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


def robot(t, mouth, accent, body):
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

    arm(190, 410, math.pi / 2 + 0.45 + 0.12 * math.sin(t * 2.5), 150, (226, 232, 240, 255))
    arm(430, 410, -0.9 + 0.55 * math.sin(t * 6), 160, accent)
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
    ph = (t % 3.4)
    blink = 0.08 if ph > 3.25 else 1.0
    for ex in (245, 375):
        eh = 30 * blink
        d.ellipse(R(ex - 27, 222 - eh, ex + 27, 222 + eh), fill=(125, 211, 252, 255))
    for cx in (200, 420):
        d.ellipse(R(cx - 20, 268, cx + 20, 288), fill=(251, 113, 133, 120))
    mh = 6 + 44 * mouth
    mw = 70 + 26 * mouth
    d.rounded_rectangle(R(310 - mw / 2, 292 - mh / 2 + 6, 310 + mw / 2, 292 + mh / 2 + 6), radius=int(min(mh, mw) / 2) * S,
                        fill=accent)
    img = img.resize((cw, ch), Image.LANCZOS)
    return img.rotate(math.sin(t * 1.7) * 2.0, resample=Image.BICUBIC)


def bubbles(seed):
    rng = np.random.RandomState(seed)
    return [(rng.rand(), rng.rand(), 40 + rng.rand() * 110, 0.02 + rng.rand() * 0.05, rng.rand() * 6.28) for _ in range(9)]


def draw_bubbles(base, bubs, t):
    ov = Image.new("RGBA", (W // 2, H // 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for bx, by, rad, spd, ph in bubs:
        x = bx * W / 2 + math.sin(t * spd * 6 + ph) * 40
        y = (by * H / 2 - t * spd * 300) % (H / 2 + 100) - 50
        r = rad / 2
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 30))
    ov = ov.resize((W, H), Image.BILINEAR)
    return Image.alpha_composite(base, ov)


def paste_center(base, layer, cx, cy):
    base.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)


def scale_alpha(layer, s, alpha):
    if s != 1:
        layer = layer.resize((max(1, int(layer.width * s)), max(1, int(layer.height * s))), Image.BILINEAR)
    if alpha < 1:
        layer = layer.copy()
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    return layer


# ---------------------------------------------------------------- ANA AKIS
def build(script, video_id):
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    sahneler = script["sahneler"]
    title = script.get("baslik", "")

    lead, pad = int(0.15 * SR), int(0.45 * SR)
    chunks, scenes = [], []
    pos = 0
    for i, sc in enumerate(sahneler):
        wav = synth(sc.get("seslendirme", ""), TMP / f"a{i}")
        samples = read_wav(wav)
        total = lead + len(samples) + pad
        chunks += [np.zeros(lead, np.float32), samples, np.zeros(pad, np.float32)]
        scenes.append({"start": pos, "end": pos + total, "lead": lead, "speech": len(samples)})
        pos += total
    tail = int(0.6 * SR)
    chunks.append(np.zeros(tail, np.float32))
    audio = np.concatenate(chunks)
    total_sec = len(audio) / SR
    audio_path = TMP / "audio.wav"
    with wave.open(str(audio_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())

    nframes = int(math.ceil(total_sec * FPS))
    spf = SR / FPS
    rms = np.array([np.sqrt(np.mean(audio[int(f * spf):int((f + 1) * spf)] ** 2) + 1e-12) if int(f * spf) < len(audio) else 0
                    for f in range(nframes)])
    ref = np.percentile(rms[rms > 0.01], 90) if np.any(rms > 0.01) else 1.0

    tmpd = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    sub_font = font(54)
    prepared = []
    for i, sc in enumerate(sahneler):
        pal = PALETTES[i % len(PALETTES)]
        words = (sc.get("seslendirme") or "").split()
        lines = wrap(tmpd, " ".join(words), sub_font, 900)
        layout, k = [], 0
        for li, line in enumerate(lines):
            lw = tmpd.textlength(line, font=sub_font)
            x = (W - lw) / 2
            for wd in line.split():
                layout.append((wd, x, 1545 + li * 70, k))
                x += tmpd.textlength(wd + " ", font=sub_font)
                k += 1
        weights = np.cumsum([0] + [len(w[0]) + 1 for w in layout]).astype(np.float32)
        weights = weights / max(weights[-1], 1)
        emo = emoji_img(sc.get("emoji") or DEFAULT_EMOJI[i % len(DEFAULT_EMOJI)])
        prepared.append({
            "bg": gradient(pal[0], pal[1]), "pal": pal, "bubs": bubbles(i + 3),
            "text": text_layer(sc.get("ekran_yazisi") or "", 100, 900),
            "emoji": emo, "layout": layout, "weights": weights,
        })
    title_layer = text_layer(title, 40, 900, (226, 232, 240, 255))

    final = OUT / f"{video_id}.mp4"
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(audio_path), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(final)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    mouth = 0.0
    for f in range(nframes):
        t = f / FPS
        smp = f * spf
        si = 0
        for j, s in enumerate(scenes):
            if smp >= s["start"]:
                si = j
        sc, pr = scenes[si], prepared[si]
        ts = (smp - sc["start"]) / SR
        pal = pr["pal"]
        base = pr["bg"].copy()
        if si > 0 and ts < 0.3:
            base = Image.blend(prepared[si - 1]["bg"], base, ts / 0.3)
        base = draw_bubbles(base, pr["bubs"], t)
        d = ImageDraw.Draw(base)
        d.rounded_rectangle([120, 64, 960, 76], radius=6, fill=(255, 255, 255, 60))
        d.rounded_rectangle([120, 64, 120 + 840 * (f / max(nframes - 1, 1)), 76], radius=6, fill=pal[2])
        base.alpha_composite(title_layer, (int((W - title_layer.width) / 2), 100))

        pop = ease_out_back(ts / 0.45)
        tl = scale_alpha(pr["text"], max(0.05, pop), clamp(ts / 0.2))
        paste_center(base, tl, W / 2, 380)

        if pr["emoji"] is not None:
            e = pr["emoji"]
            es = max(0.05, ease_out_back((ts - 0.15) / 0.5)) * (1 + 0.05 * math.sin(t * 6))
            e2 = scale_alpha(e, es, clamp((ts - 0.1) / 0.2))
            e2 = e2.rotate(math.sin(t * 3) * 6, resample=Image.BICUBIC, expand=True)
            paste_center(base, e2, W / 2, 720 + math.sin(t * 4) * 18)

        cur = clamp(rms[f] / (ref * 1.1))
        mouth = 0.45 * mouth + 0.55 * (cur ** 0.8)
        rb = robot(t, mouth, pal[2], pal[3] + (255,))
        base.alpha_composite(rb, (int((W - rb.width) / 2), 880))

        speech_t = clamp((smp - sc["start"] - sc["lead"]) / max(sc["speech"], 1))
        active = int(np.searchsorted(pr["weights"], speech_t, side="right")) - 1
        d = ImageDraw.Draw(base)
        for wd, x, y, k in pr["layout"]:
            col = pal[2] if k == active else (255, 255, 255, 255)
            d.text((x, y), wd, font=sub_font, fill=col, stroke_width=4, stroke_fill=(15, 23, 42, 255))

        proc.stdin.write(base.convert("RGB").tobytes())
    proc.stdin.close()
    proc.wait()
    return final


def main():
    script = json.loads(base64.b64decode(os.environ["SCRIPT_B64"]).decode("utf-8"))
    video_id = re.sub(r"[^a-zA-Z0-9_-]", "", os.environ.get("VIDEO_ID", "video")) or "video"
    print("Hazir:", build(script, video_id))


if __name__ == "__main__":
    main()
