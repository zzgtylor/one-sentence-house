"""Optional integration test with real local Pascal MCP and Blender, without an LLM."""

import asyncio
import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

import house
from layouts import RANGES, brief_for, make_plan


@pytest.mark.skipif(
    os.getenv("HOUSE_MATRIX") != "1", reason="requires Pascal and Blender"
)
def test_original_seven_targets(tmp_path):
    fixtures = []
    for half_steps in range(24, 31):
        goal = half_steps / 2
        out = tmp_path / f"pascal-{goal:g}"
        out.mkdir()
        brief = house.validate(
            {
                "width": 10,
                "depth": 8,
                "bedrooms": 2,
                "southLiving": True,
                "minSecond": goal,
            }
        )
        args = SimpleNamespace(
            hosted=False,
            out=out,
            prompt=house.SAMPLE.replace("14平方", f"{goal:g}平方"),
            fixture=True,
        )
        asyncio.run(house.run(args, brief, ""))
        receipt = json.loads((out / "receipt.json").read_text())
        plan = json.loads((out / "after.json").read_text())
        rooms = {room["id"]: room["area"] for room in plan["rooms"]}
        assert receipt["mode"] == "local" and receipt["verified"] is True
        assert receipt["after"] == rooms["second"] == goal
        assert receipt["westMetres"] == (goal - 12) / 4
        assert rooms["bath"] == 22 - goal and sum(rooms.values()) == 80
        print(f"PASS Pascal {goal:g} m², moved {receipt['westMetres']} m")
        fixture = tmp_path / f"blender-{goal:g}"
        fixture.mkdir()
        shutil.copyfile(out / "after.json", fixture / "after.json")
        fixtures.append(fixture)

    check_models(fixtures)


def check_models(fixtures):
    blender = (
        os.getenv("BLENDER")
        or shutil.which("blender")
        or "/Applications/Blender.app/Contents/MacOS/Blender"
    )
    subprocess.run(
        [
            blender,
            "-b",
            "-t",
            "2",
            "--python-exit-code",
            "1",
            "-P",
            str(house.ROOT / "tests/blender_clearance.py"),
            "--",
            *fixtures,
        ],
        check=True,
        timeout=600,
    )


@pytest.mark.skipif(os.getenv("HOUSE_SWEEP") != "1", reason="full Blender size sweep")
@pytest.mark.parametrize("beds", (1, 2, 3))
def test_every_size_in_blender(tmp_path, beds):
    # Geometry only. The separate MCP round-trip tests exercise serialization.
    fixtures = []
    lo, hi = RANGES[beds]
    for area in range(lo, hi + 1):
        brief = brief_for(beds, area)
        x = house.adjust(brief.base, brief.target, brief.start)
        plan = make_plan(brief, "size sweep", x)
        path = tmp_path / f"home-{beds}-{area}"
        path.mkdir()
        house.save(path / "after.json", plan)
        fixtures.append(path)
    for i in range(0, len(fixtures), 10):
        check_models(fixtures[i : i + 10])
