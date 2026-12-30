import json
import tempfile
import unittest
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw

import film
from layouts import brief_for, make_plan

sample = Path(__file__).resolve().parents[1] / "example"


class FilmTest(unittest.TestCase):
    def test_receipt(self):
        with tempfile.TemporaryDirectory(dir=sample) as root:
            path = Path(root)
            self.assertEqual(film.source(path), "本地户型生成")
            for entry in [
                None,
                True,
                [],
                {},
                {"verified": 1},
                {"verified": "true"},
                {"verified": False},
                {"verified": True},
            ]:
                (path / "receipt.json").write_text(json.dumps(entry))
                expected = (
                    "Pascal MCP"
                    if entry == {"verified": True} and entry.get("verified") is True
                    else "本地户型生成"
                )
                self.assertEqual(film.source(path), expected)
            for mode, label in [("local", "本地"), ("hosted", "云端")]:
                (path / "receipt.json").write_text(
                    json.dumps({"verified": True, "mode": mode})
                )
                self.assertEqual(film.source(path), "Pascal MCP · " + label)
            (path / "receipt.json").write_text("{")
            self.assertEqual(film.source(path), "本地户型生成")

    def test_shots(self):
        movie = film.Film(sample)
        for i in (0, 6, 12, 18, 25, 30, 36, 43):
            frame = movie.frame(i)
            self.assertEqual(frame.size, (1920, 1080))
            self.assertEqual(frame.mode, "RGB")
            self.assertGreater(
                frame.convert("L").getextrema()[1] - frame.convert("L").getextrema()[0],
                120,
            )
        self.assertIsNotNone(
            ImageChops.difference(movie.frame(17), movie.frame(20))
            .crop((1250, 160, 1650, 540))
            .getbbox()
        )

    def test_variable_targets(self):
        original = film.Film(sample)
        for target in (12, 13.5, 14, 15):
            plan = json.loads((sample / "after.json").read_text())
            plan["rooms"][-1]["area"] = target
            plan["rooms"][-2]["area"] = 22 - target
            plan["rooms"][-1]["rect"][0] = 10 - target / 4
            plan["rooms"][-2]["rect"][2] = 10 - target / 4
            for p in ["a", "b"]:
                plan["walls"][-1][p][0] = 10 - target / 4
            with tempfile.TemporaryDirectory(dir=sample) as tmp:
                root = Path(tmp)
                for name in ["before.json", "hero.png", "overhead.png", "detail.png"]:
                    (root / name).symlink_to((sample / name).resolve())
                (root / "after.json").write_text(json.dumps(plan))
                movie = film.Film(root)
                self.assertEqual(movie.delta, (target - 12) / 4)
                self.assertEqual(movie.baths[1], 22 - target)
                changed = ImageChops.difference(
                    movie.frame(24), original.frame(24)
                ).crop((1250, 165, 1650, 540))
                self.assertEqual(bool(changed.getbbox()), target != 14)

    def test_model_and_tool_credit(self):
        with tempfile.TemporaryDirectory(dir=sample) as tmp:
            root = Path(tmp)
            for name in [
                "before.json",
                "after.json",
                "hero.png",
                "overhead.png",
                "detail.png",
            ]:
                (root / name).symlink_to((sample / name).resolve())
            local = film.Film(root)
            (root / "receipt.json").write_text(
                json.dumps({"verified": True, "mode": "hosted"})
            )
            plain = film.Film(root)
            for verified in (True, False):
                data = {
                    "verified": verified,
                    "mode": "hosted",
                    "model": "sample-model",
                    "tools": ["run_batch", "apply_patch"],
                }
                (root / "receipt.json").write_text(json.dumps(data))
                stamped = film.Film(root)
                difference = ImageChops.difference(stamped.frame(7), local.frame(7))
                self.assertTrue(difference.crop((80, 40, 900, 180)).getbbox())
                for t in (12, 19, 25):
                    diff = ImageChops.difference(stamped.frame(t), plain.frame(t))
                    self.assertEqual(
                        bool(diff.crop((65, 830, 608, 895)).getbbox()),
                        verified and t != 25,
                    )

    def test_credit_clearance(self):
        movie = film.Film(sample)
        hero = movie.frame(43)
        self.assertEqual(hero.getpixel((35, 830)), hero.getpixel((35, 1020)))
        overhead = movie.frame(31)
        self.assertNotEqual(overhead.getpixel((200, 83)), overhead.getpixel((380, 83)))


def test_trailing_comma():
    movie = film.Film(sample)
    movie.end["prompt"] = movie.end["prompt"].rstrip("。") + "，"
    frame = movie.frame(7.8)
    assert frame.size == (1920, 1080)


def test_bathroom_hinge_on_inside_face():
    from PIL import Image, ImageColor

    movie = film.Film(sample)
    frame = Image.new("RGB", (1920, 1080))
    movie.plan(frame, 12)
    # Door in the 96 px/m drawing. Its open tip must reach past the
    # centreline-based tip, at 4.07 + 0.86 m from the south edge.
    expected_y = round(166 + (8 - 4.07 - 0.86) * 96)
    expected_x = round(772 + (5.48 - 0.86 / 2) * 96)
    # The sweep arc is drawn over the first two pixels of the open leaf.
    colors = {ImageColor.getrgb(c) for c in (film.GREEN, film.MUTED)}
    tip = next(
        y
        for y in range(expected_y - 12, expected_y + 12)
        if frame.getpixel((expected_x, y)) in colors
    )
    assert abs(tip - expected_y) <= 1


def storyboard(root, beds, area, minimum):
    brief = brief_for(beds, area, minimum)
    shift = max(0, minimum - brief.base) / 4
    for name, delta in (("before", 0), ("after", shift)):
        plan = make_plan(brief, "户型测试", brief.start - delta)
        (root / f"{name}.json").write_text(json.dumps(plan))
    # Stand-ins with markers at the outer edges of the wide camera framing.
    shot = Image.new("RGB", (320, 180))
    draw = ImageDraw.Draw(shot)
    for x in (16, 301):
        draw.rectangle((x, 16, x + 2, 163), fill="red")
    for name in ("hero", "detail", "overhead"):
        shot.save(root / f"{name}.png")
    return film.Film(root)


@pytest.fixture
def labels(monkeypatch):
    boxes = []
    draw_text = film.text

    def record(im, x, y, s, size, style="cn", color=film.INK, anchor="l"):
        mask = film.glyphs(s, size, style)
        left = round(x - mask.width * {"l": 0, "m": 0.5, "r": 1}[anchor])
        top = round(y - mask.height / 2)
        boxes.append((s, (left, top, left + mask.width, top + mask.height)))
        return draw_text(im, x, y, s, size, style, color, anchor)

    monkeypatch.setattr(film, "text", record)
    return boxes


@pytest.mark.parametrize(
    "beds,area,minimum,room,title",
    [
        (1, 44, 15, "主卧", "一居室"),
        (1, 63, 24.5, "主卧", "一居室"),
        (1, 64, 12, "主卧", "一居室"),
        (2, 69, 13.5, "次卧", "两居室"),
        (3, 91, 12, "次卧", "三居室"),
        (3, 128, 15, "次卧", "三居室"),
    ],
)
def test_storyboard(tmp_path, labels, beds, area, minimum, room, title):
    movie = storyboard(tmp_path, beds, area, minimum)
    initial = area / 2 - 10 if beds == 1 else 12
    assert movie.old == initial and movie.new == max(initial, minimum)
    for t in (0, 12, 18.5, 19.5, 21, 25, 31, 36, 43):
        labels.clear()
        movie.frame(t)
        lines = [s for s, _ in labels]
        if t == 0:
            assert room + "至少" in lines and f"{minimum:g}" in lines
            assert any(title in line and str(area) in line for line in lines)
        elif t == 12:
            assert "初稿的" + room in lines and f"{area / 8:g} m" in lines
            assert ("第三卧" in lines) == (beds == 3)
        elif t == 21:
            assert ("隔墙位置不变" in lines) == (minimum <= initial)
            assert ("隔墙向西移" in lines) == (minimum > initial)
            assert (room + "新增面积" in lines) == (minimum > initial)
        elif t == 31:
            assert any("俯视全屋" in line for line in lines)
        elif t == 36:
            assert room + "与书桌" in lines
        elif t == 43:
            assert any(title in line for line in lines)
        if beds == 1:
            assert not any(
                "次卧" in line or "主卧和客餐厨面积不变" in line for line in lines
            )
        for i, (label, (l, top, r, bottom)) in enumerate(labels):
            assert 0 <= l < r <= film.W and 0 <= top < bottom <= film.H, label
            for other, (x, y, u, v) in labels[:i]:
                assert r <= x or u <= l or bottom <= y or v <= top, (label, other)


def test_wide_plan_bath_labels_and_cover(tmp_path, labels):
    movie = storyboard(tmp_path, 3, 128, 15)
    for t in (17, 18.75, 19.75, 20.5):
        labels.clear()
        movie.plan(Image.new("RGB", (film.W, film.H)), t)
        # 960 drawing pixels / 16 m. Both bath labels must clear the moving wall.
        at = next(i for i, (s, _) in enumerate(labels) if s == "卫生间")
        west = 772 + 60 * 10.5
        east = 772 + 60 * (13 - 0.75 * film.ease(t, 17.6, 20.3))
        for _, (left, _, right, _) in labels[at : at + 2]:
            assert left > west + 5 and right < east - 5
    cover = movie.frame(0)
    for left in (656, 1750):
        edges = cover.crop((left, 500, left + 168, 520))
        assert (255, 0, 0) in edges.get_flattened_data()


def test_minimum_move_keeps_hatching(tmp_path):
    movie = storyboard(tmp_path, 3, 128, 12.5)
    assert movie.delta == 0.125
    # After accounting for the thick wall only 3 pixels of the strip are clear.
    west = round(772 + 60 * 12.875) + 5
    east = 772 + 60 * 13
    for t in (12, 24):
        strip = movie.frame(t).crop((west, 330, east, 530))
        assert ((217, 133, 89) in strip.get_flattened_data()) == (t == 24)


@pytest.mark.parametrize("goal", [12, 13.5, 14, 15])
def test_legacy_plan_film_uses_actual_goal(tmp_path, goal):
    import house

    prompt = house.SAMPLE.replace("14平方", f"{goal:g}平方")
    for name in ("hero.png", "overhead.png", "detail.png"):
        (tmp_path / name).symlink_to(sample / name)
    house.save(tmp_path / "before.json", house.plan(prompt, 7))
    house.save(tmp_path / "after.json", house.plan(prompt, house.adjust(12, goal)))
    movie = film.Film(tmp_path)
    assert movie.target == movie.new == goal
