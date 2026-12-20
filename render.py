import os
import re
import json
import base64
import asyncio
import subprocess
import pathlib
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
VOICE = "tr-TR-AhmetNeural"
OUT = pathlib.Path("videos")
TMP = pathlib.Path("tmp")

FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(size):
    for p in FONTS:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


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


def draw_block(draw, text, fnt, y, color, line_gap=18):
    lines = wrap(draw, text, fnt, W - 160)
    for line in lines:
        w = draw.textlength(line, font=fnt)
        draw.text(((W - w) / 2, y), line, font=fnt, fill=color)
        y += fnt.size + line_gap
    return y


def make_frame(scene, title, idx, path):
    img = Image.new("RGB", (W, H), (15, 23, 42))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(15 + 25 * t), int(23 + 40 * t), int(42 + 70 * t)))
    draw_block(d, title, font(44), 140, (148, 163, 184))
    big = scene.get("ekran_yazisi") or ""
    y = draw_block(d, big, font(86), 560, (255, 255, 255), 26)
    sub = scene.get("seslendirme") or ""
    draw_block(d, sub, font(40), 1280, (226, 232, 240), 14)
    img.save(path)


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def tts(text, base):
    mp3 = pathlib.Path(str(base) + ".mp3")
    try:
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, VOICE).save(str(mp3)))
        if mp3.exists() and mp3.stat().st_size > 1000:
            return mp3
    except Exception as e:
        print("edge-tts basarisiz:", e)
    try:
        from gtts import gTTS
        gTTS(text, lang="tr").save(str(mp3))
        if mp3.exists() and mp3.stat().st_size > 1000:
            return mp3
    except Exception as e:
        print("gTTS basarisiz:", e)
    wav = pathlib.Path(str(base) + ".wav")
    subprocess.run(["espeak-ng", "-v", "tr", "-w", str(wav), text], check=True)
    return wav


def build(script, video_id):
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    title = script.get("baslik", "")
    clips = []
    for i, scene in enumerate(script["sahneler"]):
        frame = TMP / f"f{i}.png"
        make_frame(scene, title, i, frame)
        audio = tts(scene.get("seslendirme", ""), TMP / f"a{i}")
        clip = TMP / f"c{i}.mp4"
        run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(frame), "-i", str(audio),
            "-af", "apad=pad_dur=0.4", "-shortest",
            "-c:v", "libx264", "-tune", "stillimage", "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-b:a", "160k", str(clip),
        ])
        clips.append(clip)
    lst = TMP / "list.txt"
    lst.write_text("".join(f"file '{c.name}'\n" for c in clips))
    final = OUT / f"{video_id}.mp4"
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
        "-c", "copy", "-movflags", "+faststart", str(final),
    ])
    return final


def main():
    script = json.loads(base64.b64decode(os.environ["SCRIPT_B64"]).decode("utf-8"))
    video_id = re.sub(r"[^a-zA-Z0-9_-]", "", os.environ.get("VIDEO_ID", "video")) or "video"
    final = build(script, video_id)
    print("Hazir:", final)


if __name__ == "__main__":
    main()
