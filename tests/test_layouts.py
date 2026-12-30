import json
from pathlib import Path

import pytest

from layouts import brief_for, make_plan, validate

RANGES = {1: (44, 64), 2: (68, 96), 3: (90, 128)}


@pytest.mark.parametrize(
    "beds,total",
    [(beds, a) for beds, (lo, hi) in RANGES.items() for a in range(lo, hi + 1)],
)
def test_supported_sizes_and_end_positions(beds, total):
    base = total / 2 - 10 if beds == 1 else 12
    for minimum in (base, base + 0.5, base + 2, base + 3):
        brief = brief_for(beds, total, minimum)
        assert validate(brief.model_dump()) == brief
        original = make_plan(brief, "test")
        final = make_plan(brief, "test", brief.start - (minimum - base) / 4)
        assert final["bedrooms"] == beds and final["target"] == minimum
        assert final["focus"] == ("main" if beds == 1 else "second")
        assert len(final["walls"]) == 5 + beds
        assert len(final["rooms"]) == 2 + beds
        rooms = {r["id"]: r for r in final["rooms"]}
        assert rooms[brief.focus]["area"] == minimum
        assert sum(r["area"] for r in rooms.values()) == total
        assert rooms["bath"]["area"] >= 7
        assert final["width"] * final["depth"] == total
        for layout in (original, final):
            walls = {w["id"]: w for w in layout["walls"]}
            assert walls["divider"]["a"][0] == layout["rooms"][-1]["rect"][0]
            for r in layout["rooms"][1:]:
                x1, y1, x2, y2 = r["rect"]
                assert (y1, y2) == (4, 8)
                for wall, suffix in (("hall", "-door"), ("north", "-n")):
                    slot = next(
                        o
                        for o in walls[wall]["openings"]
                        if o["id"] == r["id"] + suffix
                    )
                    assert x1 + 0.14 <= slot["at"] - slot["width"] / 2
                    assert x2 - 0.14 >= slot["at"] + slot["width"] / 2
            for w in layout["walls"]:
                end = 0
                for slot in sorted(w["openings"], key=lambda o: o["at"]):
                    assert slot["at"] - slot["width"] / 2 >= end + 0.14
                    end = slot["at"] + slot["width"] / 2
            assert {w["id"]: w["openings"] for w in original["walls"]} == {
                w["id"]: w["openings"] for w in layout["walls"]
            }


def test_legacy_geometry_preserved():
    base = json.loads((Path(__file__).parents[1] / "layout.json").read_text())
    initial = make_plan(brief_for(2, 80), base["prompt"])
    for field in base:
        assert initial[field] == base[field]


@pytest.mark.parametrize(
    "bad",
    [
        (1, 43),
        (1, 65),
        (2, 67),
        (2, 97),
        (3, 89),
        (3, 129),
        (0, 80),
        (4, 108),
        (2, 80.25),
        (True, 50),
        (1, 52, 19.5),
        (2, 80, 15.5),
        (3, 110, 11),
        (2, 90, 12.75),
        (1, 64, float("nan")),
        (2, 80, False),
    ],
)
def test_invalid_sizes(bad):
    with pytest.raises(ValueError):
        brief_for(*bad)


def test_target_has_correct_room():
    assert brief_for(1, 52).target == 18
    assert brief_for(2, 88).target == 14
    assert brief_for(3, 112).target == 14
    for beds, area, key in ((1, 52, "minSecond"), (3, 110, "minMain")):
        with pytest.raises(ValueError):
            validate(brief_for(beds, area).model_dump() | {key: 14})
