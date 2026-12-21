"""Draws media/clip.gif, the loop at the top of the README.

    python tools/clip.py --out media/clip.gif [--mp4 clip.mp4]

The text on screen is not typed by hand. The script runs two of the README's example commands
(seal, then the check on the sealed results) the way tools/make_sample.py does: on a copy of
examples/ in a temporary folder, in-process, with the clock fixed. It then draws what they printed
into terminal frames, line for line, in the README's sample format. The pace is set for reading.
The README's sample blocks show the other runs, including a check that fails.

Needs Pillow and ffmpeg on the PATH. Neither is a dependency of the package.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_sample import BASE, CHECK, CLOCK, ROOT, run_flow  # noqa: E402

SEAL = ["seal", "gates.toml"]
SEALED_CHECK = CHECK + ["results_sealed.json"] + BASE

COLS, ROWS = 106, 22
TITLE = "eval-gates/examples"
CREDIT = "Made-up example numbers"
END = 11.0
CAPTIONS = [
    (0.2, 3.4, "The pass marks are written first, then sealed"),
    (3.4, 6.6, "The results are checked against the sealed marks"),
    (6.6, 8.8, "Each mark gets its own verdict"),
    (8.8, END, "Every mark holds, so the build passes"),
]
# (start, end, text in the line, first column, last column); columns None means the whole line
HIGHLIGHTS = [
    (6.6, 8.8, "accuracy, lower bound", 98, 105),
    (6.6, 8.8, "macro F1  ", 98, 105),
    (6.6, 8.8, "prediction bias", 98, 105),
    (6.6, 8.8, "p95 latency", 98, 105),
    (6.6, 8.8, "held out by site", 98, 105),
    (6.6, 8.8, "no worse than the baseline", 98, 105),
    (8.8, END, "gates passed.", None, None),
    (8.8, END, "[exit code 0]", None, None),
]
TYPING_AT = [0.5, 3.7]  # when each command starts to be typed
OUTPUT_AT = [1.4, 4.7]  # when its output starts to appear

BG, BAR, RULE = (13, 17, 23), (22, 27, 34), (48, 54, 61)
TEXT, BRIGHT, PROMPT, DIM = (201, 209, 217), (240, 246, 252), (63, 185, 80), (139, 148, 158)
MARK = (33, 62, 99)
DARK = (17, 20, 24)
MONO = ["consola.ttf", "C:/Windows/Fonts/consola.ttf", "CascadiaMono.ttf", "Menlo.ttc",
        "/System/Library/Fonts/Menlo.ttc", "DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]


@dataclass
class Step:
    command: str
    output: list[str]
    typing_at: float
    output_at: float


def record() -> list[Step]:
    """Run the two commands on a temporary copy of examples/, as make_sample.py does."""
    os.environ["SOURCE_DATE_EPOCH"] = str(CLOCK)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "examples"
        shutil.copytree(ROOT / "examples", folder, ignore=shutil.ignore_patterns("*.lock", "*.ledger.jsonl"))
        block = run_flow([("clip", [("run", SEAL), ("run", SEALED_CHECK)])], folder)["clip"]
        lines = block.removeprefix("```text\n").removesuffix("\n```").split("\n")
        if any(str(tmp) in line or str(Path.home()) in line for line in lines):
            raise SystemExit("clip: the output names a local folder; it will not be drawn")
    starts = [i for i, line in enumerate(lines) if line.startswith("$ ")] + [len(lines) + 1]
    steps = []
    for k in range(len(starts) - 1):
        body = lines[starts[k] + 1:starts[k + 1]]
        while body and body[-1] == "":
            body.pop()
        steps.append(Step(lines[starts[k]][2:], body + [""], TYPING_AT[k], OUTPUT_AT[k]))
    return steps


def ramp(t: float, start: float, length: float = 0.2) -> float:
    return min(1.0, max(0.0, (t - start) / length))


def mono_font(width: int) -> tuple[ImageFont.FreeTypeFont, float]:
    room = width - 2 * round(14 * width / 800)
    for name in MONO:
        try:
            font = ImageFont.truetype(name, 20)
        except OSError:
            continue
        size = 20 * room / font.getlength("M" * COLS)
        font = ImageFont.truetype(name, size)
        while font.getlength("M" * COLS) > room:  # hinting can round each character's width up
            size -= 0.25
            font = ImageFont.truetype(name, size)
        return font, font.getlength("M" * COLS) / COLS
    raise SystemExit("clip: no monospace font found; add one to MONO")


def screen(steps: list[Step], t: float) -> tuple[list[tuple[str, str]], bool]:
    """The lines on screen at time t as (text, kind), and whether the last line shows a cursor."""
    lines: list[tuple[str, str]] = []
    for step in steps:
        if t < step.typing_at:
            break
        rate = max(40.0, len(step.command) / 0.8)
        typed = step.command[: int((t - step.typing_at) * rate)]
        lines.append((typed, "command"))
        if t < step.output_at:
            return lines, True
        shown = int((t - step.output_at) * 90) + 1
        lines += [(line, "output") for line in step.output[:shown]]
        if shown < len(step.output):
            return lines, False
    lines.append(("", "command"))
    return lines, True


def wrap(lines: list[tuple[str, str]]) -> list[tuple[str, str, int]]:
    """Split lines longer than COLS, as a terminal does. Each piece keeps its source line index."""
    rows = []
    for i, (text, kind) in enumerate(lines):
        width = COLS - 2 if kind == "command" else COLS
        pieces = [text[j:j + width] for j in range(0, max(len(text), 1), width)]
        rows += [(piece, kind if j == 0 else "output", i) for j, piece in enumerate(pieces)]
    return rows


def frame(t: float, steps: list[Step], width: int, fonts) -> Image.Image:
    mono, adv, caption_font, credit_font, title_font = fonts
    s = width / 800
    bar, pad, line_h = round(26 * s), round(14 * s), round(mono.size * 1.32)
    area = bar + 2 * pad + ROWS * line_h
    height = area + round(58 * s)
    height += height % 2
    img = Image.new("RGB", (width, height), DARK)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle((0, 0, width, area), fill=BG)
    draw.rectangle((0, 0, width, bar), fill=BAR)
    draw.line((0, bar, width, bar), fill=RULE)
    draw.line((0, area, width, area), fill=RULE)
    draw.text((width / 2, bar / 2), TITLE, font=title_font, fill=DIM, anchor="mm")
    lines, cursor = screen(steps, t)
    rows = wrap(lines)[-ROWS:]
    top = bar + pad
    for start, end, needle, c0, c1 in HIGHLIGHTS:
        alpha = min(ramp(t, start), 1 - ramp(t, end - 0.2)) if end < END else ramp(t, start)
        if alpha <= 0:
            continue
        for r, (text, kind, _) in enumerate(rows):
            if kind == "output" and needle in text:
                a = 0 if c0 is None else c0
                b = len(text) if c1 is None else c1
                x0, x1 = pad + a * adv - 3 * s, pad + b * adv + 3 * s
                box = (x0, top + r * line_h, x1, top + (r + 1) * line_h - 1)
                draw.rectangle(box, fill=MARK + (round(255 * alpha),))
    for r, (text, kind, _) in enumerate(rows):
        y = top + r * line_h + line_h / 2
        if kind == "command":
            draw.text((pad, y), "$", font=mono, fill=PROMPT, anchor="lm")
            draw.text((pad + 2 * adv, y), text, font=mono, fill=BRIGHT, anchor="lm")
        else:
            draw.text((pad, y), text, font=mono, fill=TEXT, anchor="lm")
    if cursor and rows:
        r = len(rows) - 1
        col = len(rows[r][0]) + (2 if rows[r][1] == "command" else 0)
        y0 = top + r * line_h + round(line_h * 0.12)
        draw.rectangle((pad + col * adv, y0, pad + (col + 1) * adv - 1, y0 + round(line_h * 0.76)), fill=TEXT)
    mid = area + (height - area) / 2
    for start, end, text in CAPTIONS:
        alpha = min(ramp(t, start), 1 - ramp(t, end - 0.2)) if end < END else ramp(t, start)
        if alpha > 0:
            draw.text((round(18 * s), mid), text, font=caption_font, fill=(242, 242, 242, round(255 * alpha)),
                      anchor="lm")
    draw.text((width - round(14 * s), mid), CREDIT, font=credit_font, fill=(150, 156, 163), anchor="rm")
    return img


def encode(steps: list[Step], width: int, fps: int, args: list[str]) -> int:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("clip: ffmpeg is not on the PATH")
    mono, adv = mono_font(width)
    s = width / 800
    fonts = (mono, adv, ImageFont.load_default(size=round(21 * s)), ImageFont.load_default(size=round(12 * s)),
             ImageFont.load_default(size=round(12 * s)))
    first = frame(0, steps, width, fonts)
    n = round(END * fps)
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{first.width}x{first.height}",
           "-framerate", str(fps), "-i", "-"] + args
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for i in range(n):
            proc.stdin.write(frame(i / fps, steps, width, fonts).tobytes())
        proc.stdin.close()
        if proc.wait():
            raise SystemExit("clip: ffmpeg failed")
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, help="the GIF")
    ap.add_argument("--mp4", help="also write an MP4 at 1280 pixels wide")
    args = ap.parse_args()
    steps = record()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = encode(steps, 800, 12, ["-vf", "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=none"
                                ":diff_mode=rectangle", "-loop", "0", str(out)])
    print(out, out.stat().st_size, "bytes,", n, "frames")
    if args.mp4:
        n = encode(steps, 1280, 24, ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "slow",
                                     "-movflags", "+faststart", "-an", args.mp4])
        print(args.mp4, Path(args.mp4).stat().st_size, "bytes,", n, "frames")


if __name__ == "__main__":
    main()
