import json
import tempfile
import unittest
from pathlib import Path

from PIL import ImageChops

import film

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
