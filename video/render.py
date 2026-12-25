"""Draw the draft video from real terminal output.

    .venv/bin/python video/render.py video/script.json video/out/draft.mp4

Each scene types a command, then shows output captured from actually running it (video/out/captures/<name>.txt).
Nothing on screen is written by hand except the captions and the title lines, which are drawn differently.
Voice: macOS `say`, for timing only.
"""
import json
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 3840, 2160, 30
BACK, PANEL, TEXT, DIM, BAND = "#101418", "#171c22", "#e6e9ec", "#8b949e", "#000000"
BAND_TOP = 1840
CREDIT = "Data: Supported by Northern Powergrid Open Data. UK Power Networks live faults, CC BY 4.0."
MONO, SANS = "/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/HelveticaNeue.ttc"
ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT / "out"


def wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        if draw.textlength(f"{line} {word}".strip(), font=font) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line]


def frame(scene, typed, shown, caption):
    im = Image.new("RGB", (W, H), BACK)
    d = ImageDraw.Draw(im)
    if "title" in scene:
        big, small = ImageFont.truetype(SANS, 150), ImageFont.truetype(SANS, 76)
        y = 560
        for line in wrap(d, scene["title"], big, W - 640):
            d.text((320, y), line, font=big, fill=TEXT)
            y += 190
        y += 50
        for line in wrap(d, scene.get("under", ""), small, W - 640):
            d.text((320, y), line, font=small, fill=DIM)
            y += 104
    else:
        lines = scene["lines"]
        widest = max([len(x) for x in lines] + [len(scene["command"]) + 2])
        size = int(min(64, 3440 / (widest * 0.602), 1500 / ((len(lines) + 3) * 1.45)))
        font, step = ImageFont.truetype(MONO, size), int(size * 1.45)
        d.rounded_rectangle((120, 110, W - 120, BAND_TOP - 70), 28, fill=PANEL)
        d.text((200, 170), "$ " + scene["command"][:typed], font=font, fill=TEXT)
        for i, line in enumerate(lines[:shown]):
            d.text((200, 170 + step * (i + 2)), line, font=font, fill=TEXT)
    if scene.get("data"):  # both licences ask for a credit wherever the data is used
        d.text((200, BAND_TOP - 160), CREDIT, font=ImageFont.truetype(SANS, 52), fill=DIM)
    d.rectangle((0, BAND_TOP, W, H), fill=BAND)
    font = ImageFont.truetype(SANS, 72)
    parts = wrap(d, caption, font, W - 600)
    y = BAND_TOP + (H - BAND_TOP - 96 * len(parts)) // 2
    for line in parts:
        d.text(((W - d.textlength(line, font=font)) / 2, y), line, font=font, fill=TEXT)
        y += 96
    return im


def seconds(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]))


def make(job):
    n, scene = job
    if "capture" in scene:
        scene["lines"] = (OUT / "captures" / scene["capture"]).read_text().rstrip().splitlines()
    clips, spans, at = [], [], 0.4
    for i, line in enumerate(scene["say"]):
        clip = OUT / f"{n:02}-{i}.aiff"
        subprocess.run(["say", "-v", "Daniel", "-r", "178", "-o", clip, line.get("voice", line["text"])], check=True)
        spans.append((at, line["text"]))
        clips.append((at, clip))
        at += seconds(clip) + 0.3
    total = max(at + 0.3, scene.get("least", 0))
    video = OUT / f"{n:02}.mp4"
    mix = "".join(f"[{i + 1}:a]aresample=48000,adelay={int(t * 1000)}:all=1[a{i}];" for i, (t, _) in enumerate(clips))
    mix += "".join(f"[a{i}]" for i in range(len(clips))) + f"amix={len(clips)}:normalize=0,apad[a]"
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         *[x for _, c in clips for x in ("-i", str(c))], "-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-t", f"{total:.3f}",
         "-c:v", "h264_videotoolbox", "-b:v", "24M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ac", "2", str(video)],
        stdin=subprocess.PIPE)
    last, data = None, None
    for f in range(int(total * FPS)):
        t = f / FPS
        caption = [c for s, c in spans if s <= t + 0.2][-1:] or [spans[0][1]]
        typed = int(max(0, t - 0.3) * 34) if "command" in scene else 0
        after = t - 0.8 - len(scene.get("command", "")) / 34
        shown = max(0, int(after * scene.get("lines_per_second", 9)))
        state = (typed if typed <= len(scene.get("command", "")) else -1, min(shown, len(scene.get("lines", []))), caption[0])
        if state != last:
            data = frame(scene, typed, shown, caption[0]).tobytes()
            last = state
        enc.stdin.write(data)
    enc.stdin.close()
    if enc.wait():
        raise SystemExit(f"scene {n} failed")
    return video


def main():
    script, target = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    scenes = json.loads(script.read_text())
    with ThreadPoolExecutor(2) as pool:
        videos = list(pool.map(make, enumerate(scenes)))
    (OUT / "list.txt").write_text("".join(f"file '{v}'\n" for v in videos))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", OUT / "list.txt", "-c:v", "copy",
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", target], check=True)
    print(f"{target}: {seconds(target):.1f} seconds")


if __name__ == "__main__":
    main()
