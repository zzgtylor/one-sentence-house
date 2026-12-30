"""Create a 44-second silent 1080p film from the two plans and three Blender views."""

import argparse
import glob
import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from layouts import NAMES

W, H, FPS, LENGTH = 1920, 1080, 24, 44
INK, GREEN, PAPER = "#143831", "#235549", "#f7f4ec"
VERM, MUTED, WHITE = "#c54024", "#526b60", "#fffdf6"
FONTS = Path("/System/Library/Fonts")


def receipt(root):
    try:
        record = json.loads((root / "receipt.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        record = None
    return record if isinstance(record, dict) else {}


def source(root):
    record = receipt(root)
    if record.get("verified") is not True:
        return "本地户型生成"
    return "Pascal MCP" + {"local": " · 本地", "hosted": " · 云端"}.get(
        record.get("mode"), ""
    )


@lru_cache(None)
def face(size, style):
    override = os.getenv("FILM_FONT")
    if override and style in ("cn", "bold", "book"):
        return ImageFont.truetype(
            override, size, index=int(os.getenv("FILM_FONT_INDEX", "0"))
        )
    if style in ("num", "small"):
        p = FONTS / "Avenir Next.ttc"
        if p.exists():
            return ImageFont.truetype(str(p), size, index=2 if style == "num" else 5)
        return ImageFont.truetype("DejaVuSans.ttf", size)
    if style == "book":
        p = FONTS / "Supplemental/Songti.ttc"
        if p.exists():
            return ImageFont.truetype(str(p), size, index=0)
    for pattern in (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc",
    ):
        matches = glob.glob(pattern)
        if matches:
            return ImageFont.truetype(
                matches[0], size, index=7 if style == "cn" else 11
            )
    raise FileNotFoundError(
        "Chinese font unavailable. Use --font PATH [--font-index N]."
    )


@lru_cache(maxsize=360)
def glyphs(s, size, style):
    font = face(size, style)
    l, t, r, b = font.getbbox(s)
    mask = Image.new("L", (r - l, b - t))
    ImageDraw.Draw(mask).text((-l, -t), s, font=font, fill=255)
    return mask


def text(im, x, y, s, size, style="cn", color=INK, anchor="l"):
    mask = glyphs(s, size, style)
    x = round(x - mask.width * {"l": 0, "m": 0.5, "r": 1}[anchor])
    y = round(y - mask.height / 2)
    im.paste(color, (x, y, x + mask.width, y + mask.height), mask)
    return mask.width


def fit(s, size, style, limit):
    """Reduce the point size when a label would cross a wall or column edge."""
    width = glyphs(s, size, style).width
    return min(size, int(size * limit / width))


def ease(t, a, b):
    x = min(1, max(0, (t - a) / (b - a)))
    return x * x * (3 - 2 * x)


def mix(x, y, f):
    return x + (y - x) * f


def number(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


def signature(im, name, dark=False):
    d = ImageDraw.Draw(im)
    color = WHITE if dark else INK
    d.line([(80, 128), (80, 94), (122, 94), (122, 136), (96, 136)], fill=color, width=5)
    d.line([(102, 95), (102, 114), (120, 114)], fill=color, width=4)
    d.rectangle((75, 130, 85, 140), fill="#ff865f" if dark else VERM)
    text(im, 148, 116, name, 33, "bold", color)


def dim(im, start, end, label, vertical=False):
    d = ImageDraw.Draw(im)
    x, y = start
    u, v = end
    d.line([start, end], fill=MUTED, width=2)
    for a, b in [start, end]:
        d.line([(a - 7, b + 7), (a + 7, b - 7)], fill=MUTED, width=3)
        d.line(
            [(a - 16, b), (a + 16, b)] if vertical else [(a, b - 16), (a, b + 16)],
            fill=MUTED,
            width=1,
        )
    x, y = (x + u) / 2, (y + v) / 2
    gap = glyphs(label, 29, "num").width / 2 + 10
    d.rectangle((x - gap, y - 24, x + gap, y + 24), fill=PAPER)
    text(im, x, y, label, 29, "num", INK, "m")


def arrow(d, x, y, dx, color, width=5):
    sign = 1 if dx > 0 else -1
    d.line((x, y, x + dx, y), fill=color, width=width)
    d.line(
        [(x + dx - sign * 18, y - 15), (x + dx, y), (x + dx - sign * 18, y + 15)],
        fill=color,
        width=width,
        joint="curve",
    )


def hatch(d, left, top, right, bottom):
    """Clip diagonal strokes to the gained area, even for a 12.5 cm shift."""
    width, height = right - left, bottom - top
    for offset in range(8, width + height, 17):
        start = max(0, offset - height)
        end = min(width, offset)
        d.line(
            [(left + i, top + offset - i) for i in (start, end)],
            fill="#d98559",
            width=2,
        )


def photo(img, width, height, zoom=1, cx=0.5, cy=0.5):
    scale = min(img.width / width, img.height / height) / zoom
    w, h = width * scale, height * scale
    l, t = (img.width - w) * cx, (img.height - h) * cy
    return img.resize(
        (width, height), Image.Resampling.BICUBIC, box=(l, t, l + w, t + h)
    )


class Film:
    def __init__(self, root):
        self.start, self.end = (
            json.loads((root / name).read_text(encoding="utf-8"))
            for name in ("before.json", "after.json")
        )
        self.shots = {
            key: Image.open(root / (key + ".png")).convert("RGB")
            for key in ["hero", "overhead", "detail"]
        }
        self.source = source(root)
        record = receipt(root)
        self.ai = bool(str(record.get("model") or "").strip())
        tools = record.get("tools")
        self.tools = (
            tools if record.get("verified") is True and isinstance(tools, list) else []
        )
        self.rooms = [
            {r["id"]: r for r in plan["rooms"]} for plan in (self.start, self.end)
        ]
        self.walls = [
            {w["id"]: w for w in plan["walls"]} for plan in (self.start, self.end)
        ]
        self.delta = self.walls[0]["divider"]["a"][0] - self.walls[1]["divider"]["a"][0]
        if abs(self.delta) <= 2e-6:  # both wall endpoints can carry readback noise
            self.delta = 0
        # Published two-bedroom plans predate these three metadata fields.
        self.focus = self.end.get("focus", "second")
        self.kind = NAMES[self.end.get("bedrooms", 2)]
        self.room = self.rooms[1][self.focus]["name"]
        self.old, self.new = [rooms[self.focus]["area"] for rooms in self.rooms]
        self.target = self.end.get("target", self.new)
        self.baths = [rooms["bath"]["area"] for rooms in self.rooms]
        self.width, self.depth = self.end["width"], self.end["depth"]
        self.summary = f"{self.width * self.depth:g} 平方米 · {self.kind}"

    def cover(self, t):
        im = Image.new("RGB", (W, H), PAPER)
        signature(im, "AI 户型设计" if self.ai else self.kind + "设计")
        # Gradually widen the cover crop to show both ends of a large home.
        wide = ease(self.width, 10, 14)
        h = round(mix(880, 712, wide))
        z = 1 + mix(0.065, 0.02, wide) * (1 - ease(t, 0, 4.3))
        im.paste(photo(self.shots["hero"], 1264, h, z), (656, (H - h) // 2))
        d = ImageDraw.Draw(im)
        x = 80
        text(im, x, 382, "一句话", 111, "book")
        text(im, x, 533 + 20 * (1 - ease(t, 0, 0.6)), "画出一个家", 107, "book")
        d.rectangle((x, 642, x + round(510 * ease(t, 0.15, 1.1)), 649), fill=VERM)
        text(im, x, 734, self.room + "至少", 43, "cn")
        xx = text(im, x + 193, 728, number(self.target), 77, "num", VERM)
        text(im, x + 201 + xx, 736, "平方米", 43, "cn")
        text(im, x, 865, self.summary, 40, "bold", GREEN)
        text(
            im,
            x,
            943,
            f"{self.width:g} m  ×  {self.depth:g} m",
            39,
            "small",
            MUTED,
        )
        return im

    def prompt(self, t):
        im = Image.new("RGB", (W, H), INK)
        d = ImageDraw.Draw(im)
        signature(im, "本地 AI · 提取需求" if self.ai else "提取需求", True)
        d.line((80, 188, 1840, 188), fill="#5d7970", width=2)
        lines = [
            part.strip() for part in self.end["prompt"].split("，") if part.strip()
        ] or [self.kind]
        if len(lines) > 4:
            lines = ["，".join(lines)]
        lines = [s + "，" for s in lines[:-1]] + [lines[-1]]
        if len(lines) == 4:
            lines = [lines[0], lines[1] + lines[2], lines[3]]
        size = max(1, min(100, int(1520 / max(map(len, lines)))))
        text(im, 72, 344, "“", 180, "book", "#ff865f")
        for i, line in enumerate(lines):
            y = 533 + (i - (len(lines) - 1) / 2) * 160
            p = ease(t, 4 + i * 0.28, 4.47 + i * 0.28)
            x = 245 + (1 - p) * 45
            color = "#ff986f" if i == len(lines) - 1 else WHITE
            w = text(im, x, y, line, size, "book", color)
            if i == len(lines) - 1:
                d.rectangle(
                    (
                        x,
                        y + 80,
                        x + round(max(0, w - size * 0.8) * ease(t, 6.4, 7.8)),
                        y + 86,
                    ),
                    fill="#ff865f",
                )
        text(im, 1826, 835, "”", 180, "book", "#ff865f", "r")
        return im

    def plan(self, im, t):
        d = ImageDraw.Draw(im)
        k = ease(t, 17.6, 20.3)
        scale = min(960 / self.width, 768 / self.depth)
        # Centre the plan and its annotations in the original 960 × 768 panel.
        left = round(1252 - self.width * scale / 2)
        top = round(550 - self.depth * scale / 2)

        def pos(x, y):
            return round(left + x * scale), round(top + (self.depth - y) * scale)

        right, bottom = pos(self.width, 0)
        dim(im, (left, top - 70), (right, top - 70), f"{self.width:g} m")
        dim(im, (right + 81, top), (right + 81, bottom), f"{self.depth:g} m", True)
        labels = []
        thick = round(self.end["thickness"] * scale)
        focus_fill = "#bdd8b5" if t >= 20.3 or not self.delta else "#f3cbb6"
        fills = {
            "living": "#eae0ca",
            "bath": "#c9ddd7",
            "main": "#e0e7d7",
            "third": "#e1e5ec",
            self.focus: focus_fill,
        }
        for key, a in self.rooms[0].items():
            b = self.rooms[1][key]
            x0, y0, x1, y1 = [mix(i, j, k) for i, j in zip(a["rect"], b["rect"])]
            d.rectangle([pos(x0, y1), pos(x1, y0)], fill=fills[key])
            # Keep bedroom text outside the hatched strip throughout the move.
            label_left = a["rect"][0]
            cx, cy = pos((label_left + x1) / 2, (y0 + y1) / 2)
            space = (b["rect"][2] - label_left) * scale - thick - 14
            area = mix(a["area"], b["area"], k)
            labels.append((key, a["name"], cx, cy, area, space))
        if self.delta and t >= 17.6:
            x, y = pos(self.walls[0]["divider"]["a"][0], self.depth)
            xx, yy = pos(
                mix(
                    self.walls[0]["divider"]["a"][0],
                    self.walls[1]["divider"]["a"][0],
                    k,
                ),
                self.walls[0]["divider"]["a"][1],
            )
            for z in range(y + 8, yy - 7, 16):
                d.line((x, z, x, z + 7), fill=VERM, width=2)
            if xx < x:
                hatch(d, xx, y + 4, x - 1, yy - 4)
        half = thick // 2
        for key, a in self.walls[0].items():
            b = self.walls[1][key]
            x, y = pos(*[mix(i, j, k) for i, j in zip(a["a"], b["a"])])
            u, v = pos(*[mix(i, j, k) for i, j in zip(a["b"], b["b"])])
            line = VERM if key == "divider" and 16 <= t < 22 and self.delta else INK
            d.rectangle(
                (
                    min(x, u) - half,
                    min(y, v) - half,
                    max(x, u) + half,
                    max(y, v) + half,
                ),
                fill=line,
            )
            for opening in a["openings"]:
                offset = round(scale * opening["at"])
                r = round(scale * opening["width"] / 2)
                if opening["kind"] == "window":
                    if y == v:
                        d.rectangle(
                            (
                                x + offset - r,
                                y - half + 2,
                                x + offset + r,
                                y + half - 2,
                            ),
                            fill=WHITE,
                        )
                        d.line(
                            (x + offset - r, y, x + offset + r, y), fill=GREEN, width=2
                        )
                        d.line(
                            (x + offset, y - half, x + offset, y + half),
                            fill=INK,
                            width=3,
                        )
                    else:
                        d.rectangle(
                            (
                                x - half + 2,
                                y - offset - r,
                                x + half - 2,
                                y - offset + r,
                            ),
                            fill=WHITE,
                        )
                        d.line(
                            (x, y - offset - r, x, y - offset + r), fill=GREEN, width=2
                        )
                        d.line(
                            (x - half, y - offset, x + half, y - offset),
                            fill=INK,
                            width=3,
                        )
                else:
                    hinge = x + offset - r
                    # Show the full nominal leaf swinging from the inside face.
                    pivot_y = y - half
                    radius = round(scale * opening["width"])
                    d.rectangle((hinge, y - half, hinge + radius, y + half), fill=WHITE)
                    d.line(
                        (hinge, y + half, hinge, pivot_y - radius), fill=GREEN, width=4
                    )
                    d.arc(
                        (
                            hinge - radius,
                            pivot_y - radius,
                            hinge + radius,
                            pivot_y + radius,
                        ),
                        270,
                        360,
                        fill=MUTED,
                        width=2,
                    )
        for key, name, cx, cy, area, space in labels:
            size = fit(name, 34, "bold", space)
            text(im, cx, cy - min(40, scale / 2), name, size, "bold", INK, "m")
            label = number(area) + " m²"
            color = VERM if key == self.focus and t < 20.3 and self.delta else INK
            # Reserve decimal places during interpolation to prevent pulsing.
            sample = label
            if 0 < k < 1 and self.delta and key in ("bath", self.focus):
                sample = "9.99 m²" if key == "bath" else "19.99 m²"
            size = fit(sample, 41, "num", space)
            text(im, cx, cy + 15, label, size, "num", color, "m")
        if self.delta and 16 <= t < 22:
            x, y = pos(
                mix(
                    self.walls[0]["divider"]["a"][0],
                    self.walls[1]["divider"]["a"][0],
                    k,
                ),
                self.depth,
            )
            arrow(d, x + 0.64 * scale, y + 0.55 * scale, -1.2 * scale, VERM, 6)
        nx, ny = left - 73, top + 69
        d.polygon(
            [(nx, ny - 25), (nx - 14, ny + 28), (nx, ny + 18), (nx + 14, ny + 28)],
            fill=INK,
        )
        text(im, nx, ny - 55, "北", 25, "bold", INK, "m")
        text(im, (left + right) / 2, bottom + 56, "南", 27, "bold", MUTED, "m")
        if self.delta and t >= 20.3:
            y = bottom + 42
            d.rectangle((left, y, left + 28, y + 28), fill=focus_fill)
            hatch(d, left, y, left + 28, y + 28)
            text(im, left + 40, y + 14, self.room + "新增面积", 26, "cn", MUTED)

    def drawing(self, t):
        im = Image.new("RGB", (W, H), PAPER)
        d = ImageDraw.Draw(im)
        self.plan(im, t)
        x = 80
        signature(im, self.source)
        d.line((x, 182, 573, 182), fill=MUTED, width=2)
        section = 0 if t < 16 else 1 if t < 22 else 2
        y = 325 + 22 * (1 - ease(t, [10, 16, 22][section], [10.4, 16.4, 22.4][section]))
        old, new = number(self.old), number(self.new)
        if section == 0:
            text(im, x, y, "初稿的" + self.room, 83, "book")
            width = text(im, x, 524, old, 171, "num", VERM if self.delta else GREEN)
            text(im, x + width + 16, 561, "m²", 61, "small", INK)
            text(
                im,
                x,
                728,
                ("还差 " + number(self.new - self.old) + " 平方米")
                if self.delta
                else f"已满足 {number(self.target)} 平方米的要求",
                46,
                "bold",
            )
        elif not self.delta:
            text(im, x, y, "隔墙位置不变" if section == 1 else "卫生间", 80, "book")
            text(
                im,
                x,
                529,
                (old if section == 1 else number(self.baths[1])) + " m²",
                117,
                "num",
                GREEN,
            )
            text(
                im,
                x,
                720,
                self.room + "符合要求" if section == 1 else "户型外轮廓不变",
                44,
                "cn",
            )
        else:
            text(im, x, y, "隔墙向西移" if section == 1 else "卫生间变小", 83, "book")
            a, b = (old, new) if section == 1 else tuple(map(number, self.baths))
            size = fit(a + b, 113, "num", 350)
            first = text(im, x, 507, a, size, "num", MUTED)
            arrow(d, x + first + 24, 504, 74, VERM)
            right = x + first + 122
            n = text(im, right, 507, b, size, "num", GREEN if section == 1 else VERM)
            text(im, right + n + 6, 507 + size * 0.2, "m²", 44, "small")
            if section == 1:
                text(
                    im,
                    x,
                    711,
                    "向西移 " + f"{self.delta:.4f}".rstrip("0").rstrip(".") + " 米",
                    50,
                    "bold",
                )
                text(
                    im,
                    x,
                    798,
                    self.room + "增加 " + number(self.new - self.old) + " 平方米",
                    36,
                    "cn",
                    MUTED,
                )
            else:
                text(im, x, 711, "外轮廓不变", 50, "bold")
                text(im, x, 798, "其他房间面积不变", 36, "cn", MUTED)
        d.line((x, 902, 573, 902), fill="#a6b5aa", width=2)
        text(im, x, 961, "面积按墙体中线计算", 31, "cn", MUTED)
        tool = ["run_batch", "apply_patch", "get_scene"][section]
        if tool in self.tools and (section != 1 or self.delta):
            text(im, x, 864, tool, 31, "num", GREEN)
        p = ease(t, 10, 10.8)
        if p < 1:
            d.rectangle((655, round(30 + p * 1000), W, H), fill=PAPER)
        return im

    def render_shot(self, t):
        name, start, end = (
            ("overhead", 27, 33)
            if t < 33
            else ("detail", 33, 39)
            if t < 39
            else ("hero", 39, 44)
        )
        p = (t - start) / (end - start)
        wide = self.width > 10
        if name == "hero" or (name == "overhead" and wide):
            im = Image.new("RGB", (W, H), INK)
            zoom = 1.022 - 0.022 * p if name == "hero" else 1 + 0.018 * p
            im.paste(photo(self.shots[name], 1746, 982, zoom), (87, 0))
            if name == "overhead":
                text(im, 87, 1032, "Blender · 俯视全屋", 38, "bold", WHITE)
                text(im, 1833, 1032, self.summary, 38, "bold", WHITE, "r")
                return im
            if wide:
                text(im, 1380, 1032, self.kind + "概念方案", 39, "book", WHITE, "m")
            else:
                ImageDraw.Draw(im).rectangle((0, 0, 450, 116), fill=INK)
                text(im, 61, 62, self.kind + "概念方案", 43, "book", WHITE)
            text(
                im, 87, 1032, "github.com/zzgtylor/one-sentence-house", 40, "num", WHITE
            )
            text(im, 1833, 1032, "@ZzgTylor", 35, "num", WHITE, "r")
        else:
            zoom = 1 + 0.018 * p if name == "overhead" else 1.115 - 0.092 * p
            im = photo(self.shots[name], W, H, zoom, 0.46 if name == "detail" else 0.5)
            d = ImageDraw.Draw(im)
            d.rectangle((0, 55, 264, 220), fill=PAPER)
            d.rectangle((0, 55, 13, 220), fill=VERM)
            text(im, 40, 106, "Blender", 33, "num", MUTED)
            text(
                im,
                40,
                167,
                "俯视全屋" if name == "overhead" else self.room + "与书桌",
                41,
                "book",
            )
        return im

    def frame(self, t):
        if t < 4:
            return self.cover(t)
        if t < 10:
            return self.prompt(t)
        if t < 27:
            return self.drawing(t)
        return self.render_shot(t)


def encode(movie, dst):
    tmp = dst.with_suffix(".partial.mp4")
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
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
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
            for i in range(FPS * LENGTH):
                proc.stdin.write(movie.frame(i / FPS).tobytes())
            proc.stdin.close()
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode, command)
        tmp.replace(dst)
    finally:
        if tmp.exists():
            tmp.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--font", help="Chinese TTF, OTF or TTC path (or FILM_FONT)")
    parser.add_argument("--font-index", type=int, default=0)
    args = parser.parse_args()
    if args.font:
        os.environ["FILM_FONT"] = args.font
        os.environ["FILM_FONT_INDEX"] = str(args.font_index)
    encode(Film(args.run_dir), args.run_dir / "demo.mp4")
