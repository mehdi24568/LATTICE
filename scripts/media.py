"""Turns a raw recording into the files used by the documentation: smaller PNGs, the video and a short GIF."""
import json
import struct
import sys
from pathlib import Path

from PIL import Image

GIF_WIDTH, STEP = 960, 2  # small frames are 100 ms apart; the GIF keeps every second one
ACCENTS = ["#d3ab5c", "#b07a1e", "#4f58b0", "#b9503a", "#0090a0", "#f3ead3"]
PARTS = [("01  Design", 0.4, 3.6), ("02  Simulate", 1.6, 4.2), ("04  Validate", 2.6, 4.8), ("05  Optimize", 2.6, 7.4), ("Every finalist", 0.9, 2.6)]


def boxes(d, a, b):
    """(type, start, end) of the MP4 boxes between two offsets."""
    while a < b:
        size = struct.unpack(">I", d[a:a + 4])[0]
        if size < 8 or a + size > b:
            raise ValueError("unexpected MP4 layout")
        yield d[a + 4:a + 8], a, a + size
        a += size


def add_duration(d, seconds):
    """MediaRecorder writes fragmented MP4 without a total length, so players cannot show it or seek. Adds the `mehd` box."""
    d = bytearray(d)
    find = lambda name, a, b: next((x, y) for n, x, y in boxes(d, a, b) if n == name)
    moov = find(b"moov", 0, len(d))
    mvhd, mvex = find(b"mvhd", moov[0] + 8, moov[1]), find(b"mvex", moov[0] + 8, moov[1])
    if any(n == b"mehd" for n, *_ in boxes(d, mvex[0] + 8, mvex[1])):
        return bytes(d)
    scale = struct.unpack(">I", d[mvhd[0] + (28 if d[mvhd[0] + 8] else 20):][:4])[0]
    box = struct.pack(">I4sII", 16, b"mehd", 0, round(seconds * scale))
    # Everything after this point moves, so absolute offsets in the index at the end have to move too.
    for n, a, b in boxes(d, 0, len(d)):
        if n == b"moof":
            for m, x, y in boxes(d, a + 8, b):
                if m == b"traf":
                    h = find(b"tfhd", x + 8, y)[0]
                    if d[h + 11] & 1:
                        raise ValueError("fragments use absolute offsets")
        if n == b"mfra":
            for m, x, y in boxes(d, a + 8, b):
                if m == b"tfra":
                    w, fmt = (8, ">Q") if d[x + 8] else (4, ">I")
                    lengths, count = struct.unpack(">II", d[x + 16:x + 24])
                    step = 2 * w + sum(((lengths >> s) & 3) + 1 for s in (4, 2, 0))
                    for i in range(count):
                        o = x + 24 + i * step + w
                        d[o:o + w] = struct.pack(fmt, struct.unpack(fmt, d[o:o + w])[0] + len(box))
    for a, b in (moov, mvex):
        d[a:a + 4] = struct.pack(">I", b - a + len(box))
    d[mvex[0] + 8:mvex[0] + 8] = box
    return bytes(d)


def main(raw, docs):
    (docs / "images").mkdir(exist_ok=True)
    (docs / "media").mkdir(exist_ok=True)
    for p in sorted(raw.glob("[0-9][0-9]-*.png")):
        im = Image.open(p).convert("RGB")
        im = im.resize((1800, round(im.height * 1800 / im.width)), Image.LANCZOS)
        im.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(docs / "images" / p.name, optimize=True)
    if not (raw / "video.json").exists():
        return
    info = json.loads((raw / "video.json").read_text("utf-8"))
    video = (raw / f"demo.{info['ext']}").read_bytes()
    if info["ext"] == "mp4":
        video = add_duration(video, info["seconds"])
    (docs / "media" / f"lattice-demo.{info['ext']}").write_bytes(video)
    frames = sorted((raw / "small").glob("*.jpg"))
    keep = []
    for name, a, b in PARTS:
        t = next(e["t"] for e in info["said"] if e["say"].startswith(name)) / 1000
        keep += [i for i in range(int((t + a) * 10), min(int((t + b) * 10), len(frames)), STEP)]
    pictures = [Image.open(frames[i]).convert("RGB") for i in keep]
    size = (GIF_WIDTH, round(pictures[0].height * GIF_WIDTH / pictures[0].width))
    pictures = [p.resize(size, Image.LANCZOS) for p in pictures]
    sheet = Image.new("RGB", (size[0], size[1] * 9))  # one palette for all scenes, so colours do not flicker
    for k in range(8):
        sheet.paste(pictures[k * (len(pictures) - 1) // 7], (0, k * size[1]))
    for k, c in enumerate(ACCENTS * 8):  # small coloured marks would otherwise be merged into browns and greys
        sheet.paste(c, (k * 20, 8 * size[1], k * 20 + 20, 9 * size[1]))
    palette = sheet.quantize(192, method=Image.Quantize.MEDIANCUT)
    out = [p.quantize(palette=palette, dither=Image.Dither.NONE) for p in pictures]
    out[0].save(docs / "media" / "lattice-demo.gif", save_all=True, append_images=out[1:], duration=100 * STEP, loop=0, optimize=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
