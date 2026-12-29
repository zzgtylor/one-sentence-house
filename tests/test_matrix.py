"""Optional integration test with real local Pascal MCP and Blender, without an LLM."""

import asyncio
import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

import house


@pytest.mark.skipif(
    os.getenv("HOUSE_MATRIX") != "1", reason="requires Pascal and Blender"
)
def test_all_supported_plans(tmp_path):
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
