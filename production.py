"""One subscription answer becomes files. No generated shell, paths or executable templates."""

import json
import math
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEST = Path.home() / "Downloads" / "Claude Projects"
WORKER = Path(__file__).resolve().with_name("motion.py")
TYPES = ("wave", "orbit", "bars", "flow", "rings", "network", "type", "drawing")
TEXT_FILES = {
    "writing": "draft.txt",
    "analysis": "analysis.txt",
    "code": "source.txt",
    "data": "data.json",
}
STYLE = {
    "writing": "Write the finished long-form text requested. Use clear headings if useful.",
    "analysis": "Produce a complete analytical report. Explain assumptions, calculations, uncertainty and concrete checks. Never invent evidence, sources or measurements.",
    "code": "Produce a complete standalone code draft. Put test examples and usage in comments. No code fences. Do not claim to have run it.",
    "data": "Return exactly one valid JSON array or object. Use only supplied, derived or clearly labelled synthetic data.",
}


class Failed(Exception):
    pass


def instructions(opt):
    common = (
        "Produce the requested deliverable directly, without a preamble, hidden reasoning, follow-up questions "
        "or claims about files. Do not use semicolons or em dashes in prose. "
    )
    if opt["kind"] != "video":
        return common + STYLE[opt["kind"]]
    seconds = opt["seconds"]
    count = max(2, min(30, round(seconds / 5)))
    return (
        common
        + f"""Write a complete motion graphics storyboard for a {seconds}-second {opt["format"]} video.
Audio mode is {opt["audio"]}. Use the language of the brief unless otherwise requested.
Return JSON only. Schema (no extra fields)
{{"series":"short topic","palette":"ocean","scenes":[{{"title":"Short headline","caption":"One clear thought","visual":"wave","labels":[],"values":[220,222],"weight":1}}]}}
Use about {count} scenes unless directed otherwise, at least 2 and at most {min(seconds // 2, 36)}.
Give each scene a different meaningful insight. End with a concrete payoff. Avoid filler, numbering and stage directions.
Series up to 30 characters. Palette ocean, ember or violet. Title up to 34 characters. Caption up to 90 characters, normally under {max(4, int(seconds / count * 2.15))} words per scene. No markdown or control codes.
Each weight 0.6 to 2 controls relative duration. In voice mode captions are spoken in English. Use short natural sentences. Labels are short strings, maximum 16 characters, up to 5. Values are numbers. Use [] for unused fields.
Select the most meaningful animated visual per scene
wave = a synthesised waveform, values one or two frequencies in Hz from 80 to 880. Tones mode plays them exactly. Use only wave scenes for tones mode.
orbit = an orbiting planet with moon and trails, up to 2 labels.
bars = animated bar chart with 2 to 5 aligned labels and positive values. Only use supplied or computed numbers.
flow = a moving signal between 2 to 4 labelled steps. network = layered connected nodes with travelling signals.
rings = expanding ripples. type = a large number, short phrase or equation in the first label.
drawing = add a marks field of up to 32 simple shapes or words to assemble a bespoke animated diagram. Each mark is an array ["dot" or "box" or "text", startX,startY,endX,endY,size,colour,text]. Coordinates are centers on a 1000 by 600 canvas. X from 50 to 950, Y from 50 to 550. Size is diameter or font height from 8 to 150. Colour is 0, 1 or 2. Last value is an empty string except for text of at most 14 characters. Marks ease to final positions. Leave space between labels.
Never include files, paths, executable expressions or markup."""
    )


def root():
    d = DEST
    if d.parent.resolve() != d.parent or not d.parent.is_dir():
        raise Failed("Output parent unavailable.")
    d.mkdir(mode=0o700, exist_ok=True)
    s = d.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise Failed("Expected a private user-owned output directory.")
    return d


def create_dir(kind):
    prefix = time.strftime("%Y-%m-%d %H.%M.%S ") + kind.title() + " "
    return Path(tempfile.mkdtemp(prefix=prefix, dir=root()))


def worker(folder, board=None):
    cmd = [sys.executable, "-I", "-S", "-B", str(WORKER), "check" if board is None else "render"]
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(Path.home()), "LANG": "en_US.UTF-8"}
    with subprocess.Popen(
        cmd,
        cwd=folder,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as p:
        try:
            out, _ = p.communicate(json.dumps(board).encode(), timeout=35 if board is None else 970)
        except BaseException:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
            raise
        if p.returncode:
            raise Failed("Local renderer unavailable or failed.")
        return json.loads(out)


def check(opts):
    if opts["kind"] == "video":
        if not worker(root()).get("ready"):
            raise Failed("Rendering unavailable.")
    else:
        root()


def clean_string(value, limit, empty=False):
    if not isinstance(value, str) or len(value) > limit or (not value.strip() and not empty):
        raise ValueError("Invalid text length")
    if re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]|\[\[|\]\]", value):
        raise ValueError("Unexpected control sequence")
    return " ".join(value.split())


def numeric(n, lo, hi):
    if type(n) not in (int, float) or not math.isfinite(n) or not lo <= n <= hi:
        raise ValueError("Number outside bounds")
    return n


def storyboard(raw, opt):
    if (
        not isinstance(opt, dict)
        or set(opt) != {"kind", "seconds", "format", "audio"}
        or opt["kind"] != "video"
    ):
        raise ValueError("Bad settings")
    sec = opt["seconds"]
    if (
        type(sec) is not int
        or not 6 <= sec <= 180
        or opt["format"] not in ("landscape", "portrait", "square")
        or opt["audio"] not in ("music", "voice", "tones", "silent")
    ):
        raise ValueError("Bad media options")
    if not isinstance(raw, dict) or set(raw) - {"series", "palette", "scenes"}:
        raise ValueError("Invalid storyboard")
    scenes = raw["scenes"]
    if (
        not isinstance(scenes, list)
        or not 2 <= len(scenes) <= min(sec // 2, 36)
        or raw["palette"] not in ("ocean", "ember", "violet")
    ):
        raise ValueError("Bad storyboard size or palette")
    out = {
        "settings": opt,
        "series": clean_string(raw["series"], 48),
        "palette": raw["palette"],
        "scenes": [],
    }
    for s in scenes:
        if not isinstance(s, dict) or set(s) - {
            "title",
            "caption",
            "visual",
            "labels",
            "values",
            "weight",
            "marks",
        }:
            raise ValueError("Invalid scene")
        v = s["visual"]
        labels, values = s.get("labels", []), s.get("values", [])
        if (
            v not in TYPES
            or (opt["audio"] == "tones" and v != "wave")
            or type(labels) is not list
            or len(labels) > 5
            or type(values) is not list
            or len(values) > 5
        ):
            raise ValueError("Invalid visual")
        labels = [clean_string(a, 24) for a in labels]
        values = [numeric(n, 0, 1e9) for n in values]
        if v == "wave" and (len(values) not in (1, 2) or not all(80 <= n <= 880 for n in values)):
            raise ValueError("Bad frequencies")
        if (
            (
                v == "bars"
                and (not 2 <= len(values) <= 5 or len(labels) != len(values) or max(values) == 0)
            )
            or (v == "type" and not labels)
            or (v == "flow" and not 2 <= len(labels) <= 4)
        ):
            raise ValueError("Bad visual labels")
        scene = {
            "title": clean_string(s["title"], 55),
            "caption": clean_string(s["caption"], 138),
            "visual": v,
            "labels": labels,
            "values": values,
            "weight": numeric(s.get("weight", 1), 0.5, 2),
        }
        marks = s.get("marks", [])
        if not isinstance(marks, list) or len(marks) > 32 or bool(marks) != (v == "drawing"):
            raise ValueError("Bad drawing")
        if marks:
            scene["marks"] = []
            for item in marks:
                if type(item) is not list or len(item) != 8:
                    raise ValueError("Unknown drawing element")
                k, x, y, xx, yy, size, c, txt = item
                if k not in ("dot", "box", "text") or type(c) is not int or c not in (0, 1, 2):
                    raise ValueError("Bad mark")
                for n in (x, xx):
                    numeric(n, 50, 950)
                for n in (y, yy):
                    numeric(n, 50, 550)
                scene["marks"].append(
                    [k, x, y, xx, yy, numeric(size, 8, 150), c, clean_string(txt, 14, k != "text")]
                )
        out["scenes"].append(scene)
    return out


def parse_json(text):
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[1][:-3]

    def distinct(items):
        d = dict(items)
        if len(d) != len(items):
            raise ValueError("Duplicate key")
        return d

    return json.loads(text, object_pairs_hook=distinct)


def write_json(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8"
    )


def export_video(folder, board):
    source = folder / "storyboard.json"
    write_json(source, board)
    try:
        info = worker(folder, board)
        if info.get("verified") is not True:
            raise ValueError()
    except Exception:
        raise Failed(
            f"Local rendering failed. Edit or render {source} locally. Do not send the prompt again."
        )
    return {
        "file": str(folder / "film.mp4"),
        "storyboard": str(source),
        "subtitles": str(folder / "captions.srt"),
        "preview": str(folder / "preview.jpg"),
        **info,
    }


def rerender(path):
    try:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_size > 400000 or st.st_uid != os.getuid():
            raise ValueError()
        raw = parse_json(path.read_text(encoding="utf-8"))
        opts = raw.pop("settings")
        board = storyboard(raw, opts)
    except Exception:
        raise Failed(
            "Check the local storyboard. Only regular, valid storyboard JSON files are accepted."
        )
    return export_video(create_dir("video"), board)


def publish(opts, reply):
    kind = opts["kind"]
    folder = create_dir(kind)
    text = reply["claude_text"]
    meta = {k: v for k, v in reply.items() if k not in ("claude_text", "truncated")}
    meta["kind"] = kind
    try:
        if reply["truncated"] or not text.strip():
            raise ValueError()
        if kind == "video":
            files = export_video(folder, storyboard(parse_json(text), opts))
        else:
            p = folder / TEXT_FILES[kind]
            if kind == "data":
                data = parse_json(text)
                if type(data) not in (list, dict):
                    raise ValueError()
                write_json(p, data)
            else:
                p.write_text(text.strip() + "\n", encoding="utf-8")
            files = {"file": str(p), "characters": len(text), "verified": False}
    except Failed:
        raise
    except Exception:
        saved = folder / "unverified.txt"
        saved.write_text(text, encoding="utf-8", errors="replace")
        if kind == "video":
            write_json(folder / "settings.json", opts)
        raise Failed(
            f"Incomplete or invalid model output saved to {saved}. Repair locally. No retry."
        )
    return {**meta, **files}
