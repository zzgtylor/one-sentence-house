"""Rectangular, south-facing homes. Dimensions in metres, room areas on wall axes."""

import json
import math
from pathlib import Path

from pydantic import BaseModel, ConfigDict

RANGES = {1: (44, 64), 2: (68, 96), 3: (90, 128)}
NAMES = {1: "一居室", 2: "两居室", 3: "三居室"}
DEPTH = 8
ROW = DEPTH / 2
TEMPLATE = Path(__file__).with_name("layout.json")


class Brief(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    width: float
    depth: float
    bedrooms: int
    southLiving: bool
    minSecond: float | None = None
    minMain: float | None = None

    @property
    def focus(self):
        return "main" if self.bedrooms == 1 else "second"

    @property
    def start(self):
        # The first 2.5 m of the northern service/bedroom pair is the bath.
        return 2.5 if self.bedrooms == 1 else self.width - 3

    @property
    def base(self):
        return (self.width - self.start) * ROW

    @property
    def target(self):
        specified = self.minMain if self.bedrooms == 1 else self.minSecond
        return self.base + 2 if specified is None else specified

    @property
    def title(self):
        return f"{self.width * self.depth:g}㎡{NAMES[self.bedrooms]}"


def validate(value):
    b = Brief.model_validate(value)
    if b.bedrooms not in RANGES or b.depth != DEPTH or not b.southLiving:
        raise ValueError(
            "Choose 1–3 bedrooms, 8 m depth and south-facing living space."
        )
    lo, hi = RANGES[b.bedrooms]
    area = b.width * b.depth
    if not lo <= area <= hi or not area.is_integer():
        raise ValueError(f"{NAMES[b.bedrooms]}需要 {lo}–{hi} ㎡，总面积取整数。")
    if (b.bedrooms == 1 and b.minSecond is not None) or (
        b.bedrooms != 1 and b.minMain is not None
    ):
        raise ValueError("一居室调整主卧，两居室和三居室调整次卧。")
    # Moving the divider by at most 0.75 m leaves a 1.75 m × 4 m bath.
    if not 12 <= b.target <= b.base + 3 or not (b.target * 2).is_integer():
        raise ValueError(f"卧室面积下限可选 12–{b.base + 3:g} ㎡，按 0.5 ㎡ 递增。")
    return b


def brief_for(bedrooms, area, minimum=None):
    if (
        isinstance(area, bool)
        or not isinstance(area, (float, int))
        or not math.isfinite(area)
    ):
        raise ValueError("Expected a total floor area in m².")
    key = "minMain" if bedrooms == 1 else "minSecond"
    brief = validate(
        {
            "width": area / DEPTH,
            "depth": DEPTH,
            "bedrooms": bedrooms,
            "southLiving": True,
            key: minimum,
        }
    )
    return brief.model_copy(update={key: brief.target})


def make_plan(brief, prompt, divider=None):
    """Build both snapshots from the same wall and opening schedule."""
    w = brief.width
    n = brief.bedrooms
    x = brief.start if divider is None else divider
    west = brief.start - 2.5
    # Keep the fixed wall on the same 1/8 m grid for odd area requests.
    split = math.floor(west * 4) / 8 if n == 3 else 0
    p = json.loads(TEMPLATE.read_text(encoding="utf8"))
    p.update(prompt=prompt, width=w, bedrooms=n, focus=brief.focus, target=brief.target)
    walls = {wall["id"]: wall for wall in p["walls"]}
    for name in ("north", "south", "hall", "east"):
        walls[name]["b"][0] = w
    walls["east"]["a"][0] = w
    for side in ("a", "b"):
        walls["divider"][side][0] = x
        walls["main-bath"][side][0] = west
    if n == 1:
        p["walls"].remove(walls["main-bath"])
        walls["west"]["openings"] = walls["west"]["openings"][:1]
    if n == 3:
        p["walls"].insert(
            -2,
            {
                "id": "third-main",
                "a": [split, ROW],
                "b": [split, DEPTH],
                "openings": [],
            },
        )
        walls["west"]["openings"][1]["id"] = "third-w"

    living, entry, dining = walls["south"]["openings"]
    entry["at"] = round(w * (0.49 if n == 1 else 0.545), 4)
    if n == 1:
        living.update(at=round(w * 0.20, 4), width=round(w * 0.24, 4))
    else:
        living.update(at=round(w * 0.26, 4), width=round(w * 0.36, 4))
    dining.update(at=round(w * 0.79, 4), width=round(w * 0.24, 4))

    def room(key, name, left, right, bottom=ROW, top=DEPTH):
        return {
            "id": key,
            "name": name,
            "rect": [left, bottom, right, top],
            "area": (right - left) * (top - bottom),
        }

    p["rooms"] = [room("living", "客餐厨", 0, w, 0, ROW)]
    doors = walls["hall"]["openings"]
    windows = walls["north"]["openings"]
    main_door, bath_door, east_door = doors
    main_win, bath_win, east_win = windows
    doors.clear()
    windows.clear()
    if n == 3:
        p["rooms"].append(room("third", "第三卧", 0, split))
        doors.append(dict(main_door, id="third-door", at=round(split - 0.82, 4)))
        windows.append(
            dict(main_win, id="third-n", at=split / 2, width=min(2.4, split - 1))
        )
    if n > 1:
        p["rooms"].append(room("main", "主卧", split, west))
        doors.append(dict(main_door, at=round(west - 0.82, 4)))
        windows.append(
            dict(
                main_win,
                at=round((west + split) / 2 - 0.05, 4),
                width=min(2.6, west - split - 1),
            )
        )

    # Door and window centres stay fixed when Pascal moves the shared wall.
    p["rooms"].append(room("bath", "卫生间", west, x))
    p["rooms"].append(room(brief.focus, "主卧" if n == 1 else "次卧", x, w))
    doors.append(dict(bath_door, at=round(west + 0.98, 4)))
    doors.append(dict(east_door, id=brief.focus + "-door", at=round(w - 2.26, 4)))
    windows.append(dict(bath_win, at=west + 1))
    windows.append(dict(east_win, id=brief.focus + "-n", at=round(w - 1.6, 4)))
    return p
