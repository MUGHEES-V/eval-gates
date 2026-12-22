"""Draws media/clip.gif, the teaser at the top of the README.

    python tools/clip.py --out media/clip.gif [--mp4 clip.mp4]

The headlines are the clip's own words. Everything in monospace is quoted from a real run: the
script runs two of the README's example commands (seal, then the check on the sealed results) the
way tools/make_sample.py does, on a copy of examples/ in a temporary folder with the clock fixed, and
looks up each quote in the output of the command it names. If a quote is not there, the script stops
instead of drawing it. The tables show two columns of the check's own table, row for row. The README's
sample blocks show the other runs, including a check that fails.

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
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_sample import BASE, CHECK, CLOCK, ROOT, run_flow  # noqa: E402

SEAL = ["seal", "gates.toml"]
SEALED_CHECK = CHECK + ["results_sealed.json"] + BASE
SOURCE = "evalgates seal, then evalgates check"
NAME = "eval-gates"
TAGLINE = "Seal the pass marks before you look."
CREDIT = "Made-up example numbers"
ACCENT = (63, 185, 80)


@dataclass
class Chip:
    block: str  # the start of the command whose output holds the quote
    text: str  # the quote: part of one line of that output
    marks: tuple[str, ...] = ()  # parts of the quote drawn in the accent colour


@dataclass
class Table:
    block: str
    rows: tuple[tuple[str, ...], ...]  # each row holds parts of one output line, the first at its start
    marks: tuple[str, ...] = ()


@dataclass
class Beat:
    headline: str
    chips: tuple[Chip, ...] = ()
    table: Table | None = None
    ghost: str = ""  # a quote drawn large and faint behind the beat
    ghost_size: float = 0.46  # its height as a share of the frame's
    ghost_drift: float = 0.05  # how far it moves to the left over the beat, as a share of the width
    stamp: str = ""  # a quote that lands as a stamp to the right of the headline
    fit: float = 0.76  # the headline's width as a share of the frame's
    invert: bool = False
    length: float = 2.2


GATES = "$ evalgates check"
BEATS = [
    Beat("Write the pass marks.",
         table=Table(GATES, (("accuracy, lower bound", ">= 0.85"), ("macro F1", ">= 0.8"),
                             ("p95 latency (ms)", "<= 120")), (">= 0.85", ">= 0.8", "<= 120")),
         ghost="gates.toml", ghost_size=0.3, invert=True),
    Beat("Seal them.",
         (Chip("$ evalgates seal", "sha256 d89874291b9a7586", ("d89874291b9a7586",)),
          Chip("$ evalgates seal", "sealed_at 2026-12-08T09:00:00Z")),
         ghost="d89874291b9a7586405f253aa6a793bafff9f356c7c6e7f5472536868b1a8285", ghost_size=0.3,
         ghost_drift=0.9, stamp="sealed", fit=0.5),
    Beat("Check the seal.",
         (Chip(GATES, "seal: sealed 2026-12-08T09:00:00Z, the gates file matches its lock",
               ("the gates file matches its lock",)),
          Chip(GATES, "results: carry the hash of these gates, and it matches", ("it matches",))),
         ghost="sha256"),
    Beat("A verdict per mark.",
         table=Table(GATES, (("accuracy, lower bound", "PASS"), ("macro F1", "PASS"), ("prediction bias", "PASS"),
                             ("p95 latency (ms)", "PASS"), ("held out by site", "PASS"),
                             ("no worse than the baseline (macro F1)", "PASS")), ("PASS",)),
         invert=True, length=2.6),
    Beat("The build passes.",
         (Chip(GATES, "6 of 6 gates passed. PASS", ("PASS",)), Chip(GATES, "[exit code 0]", ("exit code 0",))),
         ghost="PASS", length=1.9),
]
CARD = (Chip("$ evalgates seal", "sealed gates.toml", ("sealed",)),)

INTRO, OUTRO = 1.2, 2.6  # the name card before the beats, and again after them; the loop joins the two
BG, FG, CHIP, DARK = (11, 13, 17), (240, 246, 252), (24, 29, 37), (13, 15, 19)
DISPLAY = ["seguibl.ttf", "ariblk.ttf", "Arial Black.ttf", "/System/Library/Fonts/Supplemental/Arial Black.ttf",
           "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
TEXT = ["segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
MONO = ["consola.ttf", "CascadiaMono.ttf", "Menlo.ttc", "/System/Library/Fonts/Menlo.ttc", "DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
MONO_BOLD = ["consolab.ttf", "DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"]


def record() -> None:
    """Run the two commands on a temporary copy of examples/ and check every quote against the output."""
    os.environ["SOURCE_DATE_EPOCH"] = str(CLOCK)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "examples"
        shutil.copytree(ROOT / "examples", folder, ignore=shutil.ignore_patterns("*.lock", "*.ledger.jsonl"))
        block = run_flow([("clip", [("run", SEAL), ("run", SEALED_CHECK)])], folder)["clip"]
        lines = block.removeprefix("```text\n").removesuffix("\n```").split("\n")
        if any(str(tmp) in line or str(Path.home()) in line for line in lines):
            raise SystemExit("clip: the output names a local folder; it will not be drawn")
    blocks: dict[str, list[str]] = {}
    for line in lines:
        if line.startswith("$ "):
            blocks[line] = []
        elif blocks:
            blocks[list(blocks)[-1]].append(line)

    def output(key: str) -> list[str]:
        heads = [h for h in blocks if h.startswith(key)]
        if len(heads) != 1:
            raise SystemExit(f"clip: no single command starting {key!r}")
        return blocks[heads[0]]

    for chip in [c for beat in BEATS for c in beat.chips] + list(CARD):
        if not any(chip.text in line for line in output(chip.block)) or not all(m in chip.text for m in chip.marks):
            raise SystemExit(f"clip: {chip.text!r} or one of its marks is not in the output of {chip.block!r}")
    for beat in BEATS:
        if beat.table:
            for row in beat.table.rows:
                hits = [line for line in output(beat.table.block) if line.startswith(row[0] + "  ")]
                if len(hits) != 1 or not all(part in hits[0] for part in row):
                    raise SystemExit(f"clip: no single line of {beat.table.block!r} holds {row!r}")
        for quote in (beat.ghost, beat.stamp):
            if quote and not any(quote in line for line in lines):
                raise SystemExit(f"clip: {quote!r} is not in the output")


@lru_cache(maxsize=None)
def font(chain: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    for name in chain:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def ease(p: float) -> float:
    p = min(1.0, max(0.0, p))
    return 1 - (1 - p) ** 4


def mix(a: tuple[int, ...], b: tuple[int, ...], k: float) -> tuple[int, ...]:
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


@lru_cache(maxsize=None)
def word_mask(word: str, chain: tuple[str, ...], size: int) -> tuple[Image.Image, int]:
    f = font(chain, size)
    ascent, descent = f.getmetrics()
    lead = round(size * 0.08)
    mask = Image.new("L", (round(f.getlength(word)) + 2 * lead, ascent + descent))
    ImageDraw.Draw(mask).text((lead, ascent), word, font=f, fill=255, anchor="ls")
    return mask, lead


def land(img: Image.Image, word: str, chain: tuple[str, ...], size: int, x: float, top: float, colour,
         p: float) -> None:
    """Draw a word rising into its line from below the line's lower edge; p runs from 0 to 1."""
    if p <= 0:
        return
    mask, lead = word_mask(word, chain, size)
    drop = round((1 - ease(p)) * mask.height)
    if drop >= mask.height:
        return
    part = mask.crop((0, 0, mask.width, mask.height - drop))
    x0, y0 = round(x) - lead, round(top) + drop
    img.paste(colour, (x0, y0, x0 + part.width, y0 + part.height), part)


def strips(beat_or_card) -> list[tuple[list[tuple[int, str]], tuple[str, ...], bool]]:
    """The monospace lines of a beat as (parts at character columns, marks, is a table row)."""
    if isinstance(beat_or_card, tuple):
        return [([(0, c.text)], c.marks, False) for c in beat_or_card]
    beat = beat_or_card
    out = [([(0, c.text)], c.marks, False) for c in beat.chips]
    if beat.table:
        cols, at = [], 0
        for k in range(max(len(row) for row in beat.table.rows)):
            cols.append(at)
            at += max(len(row[k]) for row in beat.table.rows if len(row) > k) + 4
        out += [([(cols[k], part) for k, part in enumerate(row)], beat.table.marks, True)
                for row in beat.table.rows]
    return out


def strip_chars(parts: list[tuple[int, str]]) -> int:
    return max(col + len(text) for col, text in parts)


class Look:
    """Sizes and fonts for one frame width; every length is given for 800 pixels and scaled."""

    def __init__(self, width: int):
        self.w, self.h = width, round(width * 9 / 16) // 2 * 2
        self.s = s = width / 800
        self.margin = round(48 * s)
        room = self.w - 2 * self.margin - round(40 * s)
        longest = max(strip_chars(parts) for item in BEATS + [CARD] for parts, _, _ in strips(item))
        size = round(20 * s)
        while size > 8 and font(tuple(MONO), size).getlength("M" * longest) > room:
            size -= 1
        self.mono = font(tuple(MONO), size)
        self.adv = self.mono.getlength("M" * longest) / longest
        self.small_mono = font(tuple(MONO), round(13 * s))
        self.small = font(tuple(TEXT), round(12 * s))

    def headline_size(self, text: str, target: float, cap: float) -> int:
        probe = font(tuple(DISPLAY), 100).getlength(text)
        return max(12, round(min(cap * self.s, 100 * target * self.w / probe)))

    def strip_height(self, row: bool) -> int:
        return round(self.mono.size * (1.6 if row else 1.9))


def strip_image(look: Look, parts, marks, chars: int, row: bool, m: float) -> Image.Image:
    """One monospace line on its dark ground, its marks wiped in to the fraction m."""
    s, adv = look.s, look.adv
    bar, pad = max(2, round(3 * s)), round(14 * s)
    w, h = round(bar + 2 * pad + chars * adv), look.strip_height(row)
    img = Image.new("RGB", (w, h), CHIP)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, bar - 1, h), fill=ACCENT)
    x0, mid = bar + pad, h / 2
    for col, text in parts:
        draw.text((x0 + col * adv, mid), text, font=look.mono, fill=FG, anchor="lm")
    if m <= 0:
        return img
    for col, text in parts:
        for mark in marks:
            a = text.find(mark)
            while a >= 0:
                b, reach = a + len(mark), a + m * len(mark)
                left = x0 + (col + a) * adv
                draw.rectangle((left, round(h * 0.14), max(left, x0 + (col + reach) * adv - 1), round(h * 0.86)),
                               fill=ACCENT)
                for k in range(a, b):
                    if k + 0.5 <= reach:
                        draw.text((x0 + (col + k) * adv, mid), text[k], font=look.mono, fill=DARK, anchor="lm")
                a = text.find(mark, b)
    return img


def place_strips(img: Image.Image, look: Look, item, top: float, u: float, start: float) -> None:
    lines = strips(item)
    table_chars = max([strip_chars(p) for p, _, row in lines if row] or [0])
    y, gap, j = top, round(10 * look.s), 0
    for parts, marks, row in lines:
        at = start + (0.12 if row else 0.22) * j
        full = strip_image(look, parts, marks, table_chars if row else strip_chars(parts), row,
                           ease((u - at - 0.3) / 0.25))
        shown = round(full.width * ease((u - at) / 0.22))
        if shown > 0:
            img.paste(full.crop((0, 0, shown, full.height)), (look.margin, round(y)))
        y += full.height + (0 if row else gap)
        j += 1


def strips_height(look: Look, item) -> float:
    lines = strips(item)
    gaps = sum(1 for _, _, row in lines[:-1] if not row) * round(10 * look.s)
    return sum(look.strip_height(row) for _, _, row in lines) + gaps


def chrome(img: Image.Image, look: Look, fg, dim, mark, name: bool) -> None:
    draw = ImageDraw.Draw(img)
    s, y = look.s, round(28 * look.s)
    draw.text((look.margin, y), "$", font=look.small_mono, fill=mark, anchor="lm")
    draw.text((look.margin + look.small_mono.getlength("$ "), y), SOURCE, font=look.small_mono, fill=dim,
              anchor="lm")
    if name:
        draw.text((look.w - look.margin, y), NAME, font=look.small, fill=dim, anchor="rm")
    draw.text((look.w - look.margin, look.h - round(24 * s)), CREDIT, font=look.small, fill=dim, anchor="rm")


def stamp(img: Image.Image, look: Look, word: str, colour, cx: float, cy: float, u: float) -> None:
    """A word in a frame that lands like a rubber stamp: large and faint, then hard and tilted."""
    p = ease(u / 0.2)
    if p <= 0:
        return
    s = look.s
    f = font(tuple(MONO_BOLD), round(40 * s))
    pad, line = round(16 * s), max(3, round(5 * s))
    w, h = round(f.getlength(word)) + 2 * pad, round(f.size * 1.2) + 2 * pad
    mask = Image.new("L", (w, h))
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((line // 2, line // 2, w - 1 - line // 2, h - 1 - line // 2), radius=round(8 * s),
                           outline=255, width=line)
    draw.text((w / 2, h / 2), word, font=f, fill=255, anchor="mm")
    mask = mask.rotate(8, resample=Image.BICUBIC, expand=True)
    k = 1 + 0.7 * (1 - p)
    mask = mask.resize((round(mask.width * k), round(mask.height * k)), Image.BICUBIC)
    mask = mask.point(lambda v: round(v * p))
    x0, y0 = round(cx - mask.width / 2), round(cy - mask.height / 2)
    img.paste(colour, (x0, y0, x0 + mask.width, y0 + mask.height), mask)


def draw_beat(img: Image.Image, look: Look, index: int, u: float) -> None:
    beat = BEATS[index]
    bg, fg = (ACCENT, DARK) if beat.invert else (BG, FG)
    dim = mix(bg, fg, 0.55)
    img.paste(bg, (0, 0, look.w, look.h))
    draw = ImageDraw.Draw(img)
    if beat.ghost:
        ghost = font(tuple(MONO_BOLD), round(look.h * beat.ghost_size))
        x = look.w - ghost.getlength(beat.ghost) if beat.ghost_drift < 0.2 else look.w * 0.3
        draw.text((x + look.margin * 0.3 - beat.ghost_drift * look.w * u / beat.length, look.h - round(36 * look.s)),
                  beat.ghost, font=ghost, fill=mix(bg, fg, 0.07), anchor="ls")
    size = look.headline_size(beat.headline, beat.fit, 104)
    f = font(tuple(DISPLAY), size)
    ascent, descent = f.getmetrics()
    gap = round(24 * look.s)
    total = ascent + descent + gap + strips_height(look, beat)
    top = round(56 * look.s) + (look.h - round(106 * look.s) - total) / 2
    words = beat.headline.split(" ")
    for i, word in enumerate(words):
        x = look.margin + f.getlength(" ".join(words[:i]) + (" " if i else ""))
        land(img, word, tuple(DISPLAY), size, x, top, fg, (u - 0.04 - 0.1 * i) / 0.26)
    if beat.stamp:
        cx = (look.margin + f.getlength(beat.headline) + look.w - look.margin) / 2
        stamp(img, look, beat.stamp, ACCENT if not beat.invert else DARK, cx, top + (ascent + descent) / 2,
              u - 0.2 - 0.1 * len(words))
    place_strips(img, look, beat, top + ascent + descent + gap, u, 0.18 + 0.1 * len(words))
    chrome(img, look, fg, dim, fg if beat.invert else ACCENT, True)
    # one tick per beat along the bottom; the current one fills as the beat plays
    n, x0, span, th = len(BEATS), look.margin, round(150 * look.s), max(2, round(3 * look.s))
    gap_t = round(6 * look.s)
    tw = (span - (n - 1) * gap_t) / n
    y = look.h - round(24 * look.s) - th // 2
    for k in range(n):
        a = x0 + k * (tw + gap_t)
        draw.rectangle((a, y, a + tw, y + th), fill=mix(bg, fg, 0.55 if k < index else 0.18))
        if k == index:
            draw.rectangle((a, y, a + tw * min(1.0, u / beat.length), y + th), fill=fg if beat.invert else ACCENT)


def draw_card(img: Image.Image, look: Look, u: float) -> None:
    img.paste(BG, (0, 0, look.w, look.h))
    draw = ImageDraw.Draw(img)
    size = look.headline_size(NAME, 0.7, 84)
    f = font(tuple(DISPLAY), size)
    ascent, descent = f.getmetrics()
    tag = font(tuple(TEXT), round(22 * look.s))
    gap = round(18 * look.s)
    total = ascent + descent + gap + round(tag.size * 1.4) + gap + strips_height(look, CARD)
    top = round(56 * look.s) + (look.h - round(106 * look.s) - total) / 2
    rule = ease(u / 0.3)
    if rule > 0:
        y = top - round(14 * look.s)
        draw.rectangle((look.margin, y, look.margin + rule * 44 * look.s, y + max(2, round(4 * look.s))), fill=ACCENT)
    land(img, NAME, tuple(DISPLAY), size, look.margin, top, FG, (u - 0.05) / 0.3)
    y = top + ascent + descent + gap
    land(img, TAGLINE, tuple(TEXT), tag.size, look.margin, y, mix(BG, FG, 0.78), (u - 0.3) / 0.3)
    place_strips(img, look, CARD, y + round(tag.size * 1.4) + gap, u, 0.6)
    chrome(img, look, FG, mix(BG, FG, 0.55), ACCENT, False)


def timeline() -> tuple[list[float], float]:
    starts, t = [], INTRO
    for beat in BEATS:
        starts.append(t)
        t += beat.length
    return starts, t + OUTRO


def frame(t: float, look: Look) -> Image.Image:
    img = Image.new("RGB", (look.w, look.h), BG)
    starts, end = timeline()
    if t < INTRO:
        draw_card(img, look, 99.0)  # the first frame is the finished card, so the still looks complete
    elif t >= end - OUTRO:
        draw_card(img, look, t - (end - OUTRO))
    else:
        i = max(k for k, start in enumerate(starts) if t >= start)
        draw_beat(img, look, i, t - starts[i])
    return img


def encode(width: int, fps: int, args: list[str]) -> int:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("clip: ffmpeg is not on the PATH")
    look = Look(width)
    n = round(timeline()[1] * fps)
    cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{look.w}x{look.h}",
           "-framerate", str(fps), "-i", "-"] + args
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for i in range(n):
            proc.stdin.write(frame(i / fps, look).tobytes())
        proc.stdin.close()
        if proc.wait():
            raise SystemExit("clip: ffmpeg failed")
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, help="the GIF")
    ap.add_argument("--mp4", help="also write an MP4 at 1280 pixels wide")
    args = ap.parse_args()
    record()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = encode(800, 20, ["-vf", "split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=none"
                         ":diff_mode=rectangle", "-loop", "0", str(out)])
    print(out, out.stat().st_size, "bytes,", n, "frames")
    if args.mp4:
        n = encode(1280, 30, ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "slow",
                              "-movflags", "+faststart", "-an", args.mp4])
        print(args.mp4, Path(args.mp4).stat().st_size, "bytes,", n, "frames")


if __name__ == "__main__":
    main()
