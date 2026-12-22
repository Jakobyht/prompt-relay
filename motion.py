"""Isolated local animation worker. Input is a validated storyboard on stdin."""

import functools
import json
import math
import os
import random
import shutil
import subprocess as sp
import sys
import sysconfig
import tempfile
import wave
from array import array
from pathlib import Path

# Python 3.11–3.13 with -S reports the base prefix, even inside a virtualenv.
prefix = Path(sys.executable).parent.parent
if (prefix / "pyvenv.cfg").is_file():
    sys.path.append(
        str(
            prefix
            / "lib"
            / f"python{sys.version_info.major}.{sys.version_info.minor}"
            / "site-packages"
        )
    )
else:
    sys.path.append(sysconfig.get_path("purelib"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

MEDIA_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin"
FF = shutil.which("ffmpeg", path=MEDIA_PATH) or "/usr/bin/ffmpeg"
PROBE = shutil.which("ffprobe", path=MEDIA_PATH) or "/usr/bin/ffprobe"
SAY = "/usr/bin/say"
FONT = "/System/Library/Fonts/Avenir Next.ttc"
MONO = "/System/Library/Fonts/Menlo.ttc"
FPS = 24
RATE = 44100
TAU = math.tau
W = 1920
H = 1080
PALETTES = {
    "ocean": ("071323", "123952", "5FE8C5", "FFB376", "EEF8FF", "ADC5D3"),
    "ember": ("1B101E", "502034", "FF8561", "FFDC8C", "FFF6E6", "DDBFC6"),
    "violet": ("100D24", "28245C", "A8A3FF", "70F3D0", "F8F5FF", "C6C3E5"),
}


def blend(a, b, t):
    t = min(1, max(0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def ease(t):
    t = min(max(0, t), 1)
    return t * t * (3 - 2 * t)


def disk(d, x, y, r, fill=None, outline=None, w=1):
    d.ellipse((x - r, y - r, x + r, y + r), fill=fill, outline=outline, width=w)


@functools.lru_cache(maxsize=60)
def font(size, idx=5):
    return ImageFont.truetype(MONO if idx == -1 else FONT, int(size), index=0 if idx == -1 else idx)


def label(d, xy, text, width, size, col, idx=5, anchor="mm"):
    f = font(size, idx)
    if f.getlength(text) > width:
        f = font(max(8, int(size * width / f.getlength(text))), idx)
    d.text(xy, text, font=f, anchor=anchor, fill=col)


def lines(d, xy, text, width, maxheight, size, col, idx):
    # Wrap by glyph width, including single unbroken words.
    for fs in range(size, 15, -2):
        f = font(fs, idx)
        parts = []
        for word in text.split():
            if parts and f.getlength(parts[-1] + " " + word) <= width:
                parts[-1] += " " + word
            else:
                parts.append(word)
        step = round(fs * 1.22)
        if max(f.getlength(p) for p in parts) <= width and len(parts) * step <= maxheight:
            break
    for i, part in enumerate(parts):
        label(d, (xy[0], xy[1] + step * (i + 0.48)), part, width, fs, col, idx, "lm")
    return step * len(parts)


def bg(fmt):
    global W, H
    W, H = {"landscape": (1920, 1080), "portrait": (1080, 1920), "square": (1080, 1080)}[fmt]
    im = Image.new("RGB", (W // 6, H // 6))
    pos = (0.76, 0.49) if W > H else (0.5, 0.61)
    pixels = []
    for j in range(im.height):
        for i in range(im.width):
            x, y = i / im.width, j / im.height
            q = ((x - pos[0]) * W / min(W, H)) ** 2 + ((y - pos[1]) * H / min(W, H)) ** 2
            c = blend(C0, C1, 0.82 * math.exp(-3.2 * q))
            pixels.append(blend(c, B, 0.056 * math.exp(-7 * (x * x + y * y))))
    im.putdata(pixels)
    im = im.resize((W, H), Image.Resampling.BICUBIC)
    d = ImageDraw.Draw(im)
    rnd = random.Random(44)
    for _ in range(1250):
        x, y = rnd.randrange(W), rnd.randrange(H)
        d.point((x, y), fill=blend(im.getpixel((x, y)), LIGHT, rnd.random() * 0.17))
    return im


def backdrop(base, board, s, i):
    im = base.copy()
    d = ImageDraw.Draw(im)
    wide = W > H
    pad = 103 if wide else 68
    top = 93 if wide else (118 if H > W else 63)
    for k, h in enumerate((16, 30, 44, 26, 12)):
        d.rounded_rectangle(
            (pad + k * 10, top - h / 2, pad + k * 10 + 5, top + h / 2),
            radius=2,
            fill=A if k < 3 else B,
        )
    label(
        d,
        (pad + 72, top),
        board["series"].upper(),
        W - 2 * pad - 275,
        25 if wide else 22,
        LIGHT,
        -1,
        "lm",
    )
    label(d, (W - pad, top), f"{i + 1:02d} / {len(board['scenes']):02d}", 170, 24, MUTED, -1, "rm")
    txw = 682 if wide else W - 2 * pad
    y = 325 if wide else (231 if H > W else 121)
    th = lines(
        d,
        (pad, y),
        s["title"],
        txw,
        314 if wide else (290 if H > W else 146),
        90 if wide else 76 if H > W else 62,
        LIGHT,
        0,
    )
    y += th + (40 if wide else 23 if H > W else 9)
    lines(
        d,
        (pad, y),
        s["caption"],
        txw,
        253 if wide else (250 if H > W else 132),
        40 if wide else 42 if H > W else 31,
        MUTED,
        5,
    )
    return im


def viewport():
    if W > H:
        return (832, 213, 1010, 606)
    if H > W:
        return (50, 814, 980, 588)
    return (78, 408, 924, 554)


def waveform(d, s, t, p):
    freqs = s["values"]
    # The carrier spans 40 ms. The real-time envelope uses half the tone separation.
    center = sum(freqs) / len(freqs)
    delta = 0 if len(freqs) == 1 else abs(freqs[1] - freqs[0])
    c = 315
    for k in range(21):
        x = 40 + k * 46
        d.line((x, 129, x, 501), fill=blend(C1, MUTED, 0.15 if k % 5 == 0 else 0.025), width=1)
    for j in range(9):
        y = c + (j - 4) * 46
        d.line((40, y, 960, y), fill=blend(C1, MUTED, 0.26 if j == 4 else 0.06), width=1)
    for k, hz in enumerate(freqs):
        x = 68 + 250 * k
        col = (A, B)[k]
        disk(d, x, 61, 8, col)
        label(d, (x + 22, 61), f"{hz:g} Hz", 206, 32, col, -1, "lm")
    if len(freqs) == 2:
        label(d, (940, 61), f"Δ {delta:g} Hz", 250, 32, LIGHT, -1, "rm")
    points = []
    envelopes = [[], []]
    for j in range(921):
        x = j + 40
        tm = (j / 920 - 0.5) * 0.04
        amp = math.cos(math.pi * delta * (t + tm))
        y = c - 169 * amp * math.sin(TAU * (center * tm - t * 0.75))
        points.append((x, y))
        for k, sign in enumerate((-1, 1)):
            envelopes[k].append((x, c + sign * abs(amp) * 169))
    if delta:
        for edge in envelopes:
            d.line(edge, fill=blend(C1, B, 0.53), width=2)
    for w, col in [(13, blend(C1, A, 0.14)), (7, blend(C1, A, 0.5)), (4, A)]:
        d.line(points, fill=col, width=w, joint="curve")
    for x, txt in ((40, "0"), (500, "20"), (960, "40 ms")):
        label(d, (x, 546), txt, 145, 23, MUTED, -1, "lm" if x == 40 else "rm" if x == 960 else "mm")


def picture(d, s, t, p):
    v, labels, values = s["visual"], s["labels"], s["values"]
    arrive = ease(p * 3.4)
    if v == "wave":
        waveform(d, s, t, p)
    elif v == "bars":
        span = 910 / len(values)
        for k, (name, n) in enumerate(zip(labels, values)):
            x = 45 + span * (k + 0.5)
            h = 362 * n / max(values) * ease(3.3 * p - k * 0.085)
            col = B if n == max(values) else A
            if h > 0:
                d.rounded_rectangle(
                    (x - span * 0.28, 490 - h, x + span * 0.28, 490),
                    radius=min(h * 0.5, 14),
                    fill=col,
                )
            label(d, (x, 442 - h), f"{n:g}", span * 0.83, 39, LIGHT, 0)
            label(d, (x, 535), name, span * 0.92, 29, MUTED, 2)
        d.line((45, 493, 955, 493), fill=blend(C1, MUTED, 0.36), width=2)
    elif v == "flow":
        n = len(labels)
        xs = [130 + k * 740 / (n - 1) for k in range(n)]
        d.line((130, 264, 870, 264), fill=blend(C1, A, 0.4), width=4)
        signal = (t * 0.36) % 1
        for j in range(30):
            x = 130 + 740 * ((signal - j * 0.003) % 1)
            disk(d, x, 264, 9 - j * 0.23, blend(A, C1, j / 29))
        for k, x in enumerate(xs):
            glow = math.exp(-120 * (signal - k / (n - 1)) ** 2)
            disk(d, x, 264, 86 + 7 * glow, C1, blend(A, B, glow), 4)
            disk(d, x, 264, 70, C0)
            label(d, (x, 264), str(k + 1), 102, 44, LIGHT, 2)
            label(d, (x, 408), labels[k], 212, 32, LIGHT, 2)
    elif v == "network":
        rnd = random.Random(231)
        cols = [
            [
                (100 + k * 266, 295 + (j - (n - 1) / 2) * 90 + 10 * math.cos(t + j + k))
                for j in range(n)
            ]
            for k, n in enumerate((3, 6, 5, 2))
        ]
        for k, layer in enumerate(cols[:-1]):
            for x, y in layer:
                for a, b in cols[k + 1]:
                    d.line((x, y, a, b), fill=blend(C1, MUTED, 0.18), width=2)
                    u = (t * 0.61 + rnd.random()) % 1
                    if rnd.random() > 0.64:
                        disk(d, x + (a - x) * u, y + (b - y) * u, 5, B)
        for k, layer in enumerate(cols):
            for x, y in layer:
                disk(d, x, y, 23, C0, B if k == 3 else A, 3)
                disk(d, x, y, 8 + 4 * math.sin(t * 5 + x + y), B if k == 3 else A)
            if k < len(labels):
                label(d, (layer[0][0], 567), labels[k], 182, 23, MUTED, 2)
    elif v == "orbit":
        # A tilted circular orbit with projected depth and a moving satellite.
        th = t * 0.63 - 1.1

        def pos(a):
            return (500 + 369 * math.cos(a), 287 + 171 * math.sin(a))

        for k in range(100):
            a = TAU * k / 100
            d.line([pos(a), pos(a + 0.039)], fill=blend(C1, MUTED, 0.58), width=2)
        for k in range(80):
            d.line(
                [pos(th - k * 0.014), pos(th - (k + 1) * 0.014)], fill=blend(A, C1, k / 80), width=5
            )
        for r in range(128, 0, -1):
            disk(d, 500, 287, r, blend(C1, B, min(1, (1 - r / 129) ** 2 * 5)))
        disk(d, 500, 287, 68, blend(B, LIGHT, 0.34))
        x, y = pos(th)
        r = 44 + 8 * math.sin(th)
        disk(d, x, y, r, A)
        disk(d, x + (0.09 if x > 500 else -0.09) * r, y, 0.91 * r, blend(C1, A, 0.52))
        disk(d, x + 81 * math.sin(t * 2.9), y + 53 * math.cos(t * 2.9), 11, LIGHT)
        if labels:
            label(d, (500, 540), "   ·   ".join(labels[:2]), 800, 30, LIGHT, 2)
    elif v == "drawing":
        for k, x, y, xx, yy, size, c, txt in s["marks"]:
            x += (xx - x) * arrive
            y += (yy - y) * arrive
            col = (A, B, LIGHT)[c]
            if k == "text":
                label(d, (x, y), txt, min(x, 1000 - x) * 2, size, col, 2)
            elif k == "dot":
                disk(d, x, y, size / 2, col)
            else:
                d.rounded_rectangle(
                    (x - size / 2, y - size / 2, x + size / 2, y + size / 2),
                    radius=size * 0.14,
                    fill=col,
                )
    else:
        for k in range(7):
            u = (t * 0.22 + k / 7) % 1
            r = 285 * u
            disk(d, 500, 300, r, None, blend(C1, A, (1 - u) ** 1.4), max(1, int(6 * (1 - u))))
        if v == "type":
            disk(d, 500, 300, 182, blend(C0, C1, 0.75))
            label(d, (500, 300), labels[0], 880, round(90 + 48 * arrive), LIGHT, 0)
        else:
            disk(d, 500, 300, 21 + 4 * math.sin(t * 4), B)
            if labels:
                label(d, (500, 550), labels[0], 750, 30, LIGHT, 2)


def make_soundtrack(board, counts, dest):
    mode = board["settings"]["audio"]
    if mode == "silent":
        return
    with wave.open(str(dest), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for index, (s, n) in enumerate(zip(board["scenes"], counts)):
            length = n / FPS
            ns = n * RATE // FPS
            if mode == "voice":
                # Plain text over stdin. All commands, filenames and options are local constants.
                talk = dest.with_name("speech.aiff")
                sp.run(
                    [SAY, "-r", "165", "-v", "Samantha", "-o", str(talk), "-f", "-"],
                    input=s["caption"].encode(),
                    check=True,
                    timeout=45,
                )
                dur = float(
                    sp.check_output(
                        [
                            PROBE,
                            "-v",
                            "error",
                            "-show_entries",
                            "format=duration",
                            "-of",
                            "csv=p=0",
                            str(talk),
                        ]
                    )
                )
                tempo = max(1, dur / (length - 0.27))
                if tempo > 1.45:
                    raise ValueError("Shorten the caption for voice mode")
                audio = sp.check_output(
                    [
                        FF,
                        "-v",
                        "error",
                        "-i",
                        str(talk),
                        "-af",
                        f"atempo={tempo:.5f}",
                        "-f",
                        "s16le",
                        "-ar",
                        str(RATE),
                        "-ac",
                        "1",
                        "-",
                    ],
                    timeout=45,
                )
                silence = ns - len(audio) // 2
                if silence < 0:
                    raise ValueError("Narration too long")
                lead = min(silence // 2, round(RATE * 0.22))
                w.writeframesraw(bytes(lead * 2) + audio + bytes((silence - lead) * 2))
                continue
            notes = [
                (146.832, 220, 293.665, 369.994),
                (110, 164.814, 277.183, 329.628),
                (123.471, 184.997, 293.665, 369.994),
                (98, 146.832, 246.942, 293.665),
            ][index % 4]
            tones = [TAU * f for f in s["values"]] if mode == "tones" else []
            sin = math.sin
            for start in range(0, ns, 4096):
                a = array("h")
                for j in range(start, min(start + 4096, ns)):
                    t = j / RATE
                    if tones:
                        pulse = sum(sin(o * t) for o in tones) / len(tones)
                        sample = 0.24 * pulse * min(1, t * 20, (length - t) * 14)
                    else:
                        q = int(t / 0.625)
                        k = (0, 2, 1, 3, 2, 1, 3, 2)[q % 8]
                        age = t - q * 0.625
                        hz = TAU * notes[k]
                        pluck = (
                            (sin(hz * age) + 0.14 * sin(2 * hz * age))
                            * math.exp(-5.4 * age)
                            * min(1, age * 60, (0.625 - age) * 50)
                        )
                        pad = sum(sin(TAU * f * t) for f in notes)
                        sample = (0.039 * pad + 0.106 * pluck) * min(1, t * 4, (length - t) * 2)
                    a.append(round(32767 * sample))
                w.writeframesraw(a.tobytes())


def timecode(frame):
    ms = round(frame * 1000 / FPS)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def timing(board):
    weights = [s["weight"] for s in board["scenes"]]
    total = board["settings"]["seconds"] * FPS
    extra = total - len(weights) * 2 * FPS
    stops = [
        i * 2 * FPS + round(extra * sum(weights[:i]) / sum(weights))
        for i in range(len(weights) + 1)
    ]
    counts = [b - a for a, b in zip(stops, stops[1:])]
    assert min(counts) >= FPS * 2 and sum(counts) == total
    captions = [
        f"{i + 1}\n{timecode(stops[i])} --> {timecode(stops[i + 1])}\n{s['caption']}\n\n"
        for i, s in enumerate(board["scenes"])
    ]
    Path("captions.srt").write_text("".join(captions), encoding="utf-8")
    return counts


def draw_scene(d, panel, scene, t, p):
    x, y, w, h = viewport()
    # Vector artwork is drawn at its native design size, then fitted to the aspect ratio.
    tile = panel.crop((x, y, x + w, y + h)).resize((1000, 600), Image.Resampling.BILINEAR)
    picture(ImageDraw.Draw(tile), scene, t, p)
    panel.paste(tile.resize((w, h), Image.Resampling.BILINEAR), (x, y))


def render_frames(pipe, board, base, counts):
    last = None
    pad = 103 if W > H else 68
    left = 0
    frames = sum(counts)
    for i, (scene, n) in enumerate(zip(board["scenes"], counts)):
        bg_i = backdrop(base, board, scene, i)
        for j in range(n):
            t = j / FPS
            im = bg_i.copy()
            draw_scene(None, im, scene, t, j / n)
            if last is not None and j < 8:
                im = Image.blend(last, im, ease((j + 1) / 8))
            if j == n - 1:
                last = im.copy()
            d = ImageDraw.Draw(im)
            y = H - (80 if H >= 1080 else 58)
            span = W - 2 * pad
            pos = pad + int((left + j + 1) / frames * span)
            d.rounded_rectangle((pad, y, W - pad, y + 4), radius=2, fill=blend(C1, MUTED, 0.24))
            d.rounded_rectangle((pad, y, pos, y + 4), radius=2, fill=A)
            disk(d, pos, y + 2, 6, A)
            if i == 0 and j == round(n * 0.43):
                im.save("preview.jpg", quality=92, subsampling=0)
            pipe.write(im.tobytes())
        left += n


def render(board):
    global C0, C1, A, B, LIGHT, MUTED
    opt = board["settings"]
    C0, C1, A, B, LIGHT, MUTED = [tuple(bytes.fromhex(c)) for c in PALETTES[board["palette"]]]
    base = bg(opt["format"])
    counts = timing(board)
    audio = opt["audio"] != "silent"
    with tempfile.TemporaryDirectory(dir=".") as scratch:
        temp = Path(scratch).resolve()
        target = temp / "encode.mp4"
        sound = temp / "audio.wav"
        make_soundtrack(board, counts, sound)
        cmd = [
            FF,
            "-nostdin",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "pipe:0",
        ]
        if audio:
            cmd += ["-i", str(sound), "-c:a", "aac", "-b:a", "160k"]
        cmd += [
            "-filter_threads",
            "2",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-threads",
            "3",
            "-crf",
            "17",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(target),
        ]
        with sp.Popen(cmd, stdin=sp.PIPE) as encoder:
            try:
                render_frames(encoder.stdin, board, base, counts)
            finally:
                encoder.stdin.close()
            if encoder.wait() != 0:
                raise ValueError("Encoding failed")
        info = json.loads(
            sp.check_output(
                [PROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(target)]
            )
        )
        streams = info["streams"]
        video = next(s for s in streams if s["codec_type"] == "video")
        if (
            video["codec_name"] != "h264"
            or video["width"] != W
            or video["height"] != H
            or int(video["nb_frames"]) != sum(counts)
            or abs(float(info["format"]["duration"]) - opt["seconds"]) > 0.08
            or any(s["codec_name"] == "aac" for s in streams) != audio
        ):
            raise ValueError("File validation failed")
        sp.run(
            [
                FF,
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-threads",
                "2",
                "-i",
                str(target),
                "-f",
                "null",
                "-",
            ],
            check=True,
        )
        if Path("film.mp4").exists():
            raise ValueError("Output exists")
        target.rename("film.mp4")
    return {
        "verified": True,
        "seconds": opt["seconds"],
        "scenes": len(counts),
        "dimensions": [W, H],
        "frames": sum(counts),
        "audio": opt["audio"],
        "bytes": Path("film.mp4").stat().st_size,
    }


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["check"]:
        ok = all(os.access(p, os.X_OK) for p in (FF, PROBE, SAY)) and all(
            font(25, i) for i in (0, 2, 5, -1)
        )
        print(json.dumps({"ready": ok}))
    elif sys.argv[1:] == ["render"]:
        # Called only by production.py with already validated input in a new private folder.
        data = json.load(sys.stdin)
        print(json.dumps(render(data)))
