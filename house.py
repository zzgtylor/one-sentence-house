"""Turn a supported Chinese brief into a verified Pascal scene and a short film."""

import argparse
import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
from contextlib import AsyncExitStack
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from layouts import NAMES, ROW, brief_for, make_plan, validate

ROOT = Path(__file__).resolve().parent
SAMPLE = "设计一套东西宽10米、南北深8米的两居室，客餐厅朝南，次卧至少14平方米。"
URL = "https://editor.pascal.app/api/mcp"


# Absolute tolerances for metre coordinates and square-metre areas.
LENGTH_TOL = 1e-6
AREA_TOL = 1e-5


def close_lengths(actual, expected):
    return len(actual) == len(expected) and all(
        math.isclose(a, b, rel_tol=0, abs_tol=LENGTH_TOL)
        for a, b in zip(actual, expected)
    )


def extract(prompt, model):
    from prompts import parse

    return brief_for(*parse(prompt, model))


def plan(prompt, divider):
    """Original 80 m² example kept for callers using the two-argument API."""
    layout = make_plan(brief_for(2, 80), prompt, divider)
    # This API has no minimum argument. Legacy films infer it from the final area.
    del layout["target"]
    return layout


def adjust(measured, target, start=7):
    gap = target - measured
    return start if gap <= AREA_TOL else start - gap / ROW


def project_name(brief):
    return "半米之间 · " + brief.title


def bounds(polygon):
    if len(polygon) < 3 or any(
        len(point) != 2 or not all(map(math.isfinite, point)) for point in polygon
    ):
        raise ValueError("Invalid zone polygon")
    xs, ys = zip(*polygon)
    return [min(xs), -max(ys), max(xs), -min(ys)]


def follows_rectangle(polygon, rect):
    """Allow split collinear edges, but no deep notches hidden by area tolerance."""
    x0, y0, x1, y1 = rect
    sides = ((0, x0), (0, x1), (1, -y0), (1, -y1))
    return all(
        any(
            abs(a[axis] - edge) <= LENGTH_TOL and abs(b[axis] - edge) <= LENGTH_TOL
            for axis, edge in sides
        )
        for a, b in zip(polygon, polygon[1:] + polygon[:1])
    )


def save(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


def pascal(xy):
    return [xy[0], -xy[1]]


def building_position(graph):
    buildings = [n for n in graph["nodes"].values() if n["type"] == "building"]
    if len(buildings) != 1 or not close_lengths(buildings[0]["rotation"], [0, 0, 0]):
        raise ValueError(
            "Expected one unrotated building for south-facing living space"
        )
    return buildings[0]["position"]


def verify_geometry(expected, graph):
    nodes = graph["nodes"]
    walls = [n for n in nodes.values() if n["type"] == "wall"]
    zone_nodes = [n for n in nodes.values() if n["type"] == "zone"]
    zones = {n["name"]: n for n in zone_nodes}
    if (
        len(walls) != len(expected["walls"])
        or len(zone_nodes) != len(expected["rooms"])
        or set(zones) != {r["name"] for r in expected["rooms"]}
    ):
        raise ValueError("Unexpected walls or zones")
    for r in expected["rooms"]:
        z = zones[r["name"]]
        x, y, X, Y = bounds(z["polygon"])
        area = (
            abs(
                sum(
                    a[0] * b[1] - b[0] * a[1]
                    for a, b in zip(z["polygon"], z["polygon"][1:] + z["polygon"][:1])
                )
            )
            / 2
        )
        if (
            z.get("holes")
            or not close_lengths([x, y, X, Y], r["rect"])
            or not follows_rectangle(z["polygon"], r["rect"])
            or not math.isclose(area, r["area"], rel_tol=0, abs_tol=AREA_TOL)
        ):
            raise ValueError(f"Unexpected boundary for {r['name']}")
        r.update(area=area, rect=[x, y, X, Y])
    for w in expected["walls"]:
        matches = [
            n
            for n in walls
            if close_lengths(n["start"], pascal(w["a"]))
            and close_lengths(n["end"], pascal(w["b"]))
        ]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous wall: {w['id']}")
        node = matches[0]
        walls.remove(node)
        if not close_lengths(
            [node["height"], node["thickness"]],
            [expected["wallHeight"], expected["thickness"]],
        ):
            raise ValueError("Wall section differs from brief")
        w["a"], w["b"] = pascal(node["start"]), pascal(node["end"])
        children = node.get("children", [])
        openings = {nodes[k]["name"]: nodes[k] for k in children}
        if len(children) != len(w["openings"]) or set(openings) != {
            o["id"] for o in w["openings"]
        }:
            raise ValueError("Unexpected openings")
        for o in w["openings"]:
            actual = openings[o["id"]]
            # Both the animation and the clearance test assume this swing.
            if o["kind"] == "door" and (
                actual.get("doorType"),
                actual.get("leafCount"),
                actual.get("hingesSide"),
                actual.get("swingDirection"),
            ) != ("hinged", 1, "left", "inward"):
                raise ValueError(f"Unexpected door swing: {o['id']}")
            if (
                actual["type"] != o["kind"]
                or not close_lengths(
                    [actual["width"], actual["height"]], [o["width"], o["height"]]
                )
                or not close_lengths(
                    actual["position"], [o["at"], o["sill"] + o["height"] / 2, 0]
                )
            ):
                raise ValueError(f"Opening mismatch: {o['id']}")
    return expected


async def build(args, brief, call):
    brief = validate(brief)
    out = args.out
    first = make_plan(brief, args.prompt)
    project = await call("create_project", name=project_name(brief), isPrivate=True)
    pid = project["projectId"]
    save(out / "project.json", {"id": pid, "editorUrl": project["editorUrl"]})
    # Coordinates stay local to the floor. Centre the building on the lot
    # before drawing so the widest homes also fit the new-project site.
    w, d = brief.width, brief.depth
    placement = await call(
        "place_building", outline=[[0, 0], [w, 0], [w, -d], [0, -d]], rotationDeg=0
    )
    if placement["fit"] not in ("buildable", "lot"):
        raise ValueError("Building footprint exceeds the Pascal lot")
    walls = await call(
        "run_batch",
        calls=[
            {
                "tool": "add_wall",
                "input": {
                    "start": pascal(w["a"]),
                    "end": pascal(w["b"]),
                    "thickness": first["thickness"],
                    "height": first["wallHeight"],
                },
            }
            for w in first["walls"]
        ],
    )
    ids = [c["result"]["wallId"] for c in walls["calls"]]
    paint = await call("paint", targets=ids, color="#eee8dc", exact=True)
    floor = "scene:" + paint["createdMaterial"]["id"]
    return await complete(
        args,
        brief,
        call,
        pid,
        first,
        ids,
        walls["calls"][0]["result"]["levelId"],
        floor,
    )


async def complete(args, brief, call, pid, first, ids, level_id, floor):
    out = args.out
    patches = []
    for w, wall_id in zip(first["walls"], ids, strict=True):
        if w["id"] == "divider":
            divider_id = wall_id
        for op in w["openings"]:
            kind = op["kind"]
            opening = await call(
                "add_" + kind,
                wallId=wall_id,
                t=op["at"] / math.dist(w["a"], w["b"]),
                width=op["width"],
                height=op["height"],
                sillHeight=op["sill"],
            )
            if opening["clamped"]:
                raise ValueError(f"Pascal moved the requested {kind}")
            patches.append(
                {"op": "update", "id": opening[kind + "Id"], "data": {"name": op["id"]}}
            )
    zones = await call("get_zones", levelId=level_id)
    remaining = first["rooms"].copy()
    for zone in zones["zones"]:
        rect = bounds(zone["polygon"])
        matches = [r for r in remaining if close_lengths(r["rect"], rect)]
        if len(matches) != 1:
            raise ValueError("Unexpected or duplicate zone boundary")
        room = matches[0]
        remaining.remove(room)
        patches.append(
            {
                "op": "update",
                "id": zone["id"],
                "data": {"name": room["name"], "floor": {"finish": floor}},
            }
        )
    if remaining:
        raise ValueError("Missing zone")
    await call("apply_patch", patches=patches)
    initial = await call("get_scene")
    origin = building_position(initial)
    before = verify_geometry(first, initial)
    save(out / "before.json", before)
    save(out / "initial.json", initial)
    measured = next(r["area"] for r in before["rooms"] if r["id"] == brief.focus)
    x = adjust(measured, brief.target, brief.start)
    if x != brief.start:
        await call(
            "apply_patch",
            patches=[
                {
                    "op": "update",
                    "id": divider_id,
                    "data": {"start": [x, -ROW], "end": [x, -brief.depth]},
                }
            ],
        )
    report = await call("verify_scene")
    save(out / "checks.json", report)
    if not report["valid"] or report["hasIssues"]:
        raise ValueError("Inspect checks.json before using the design")
    status = await call("get_project_status", id=pid)
    saved = await call(
        "save_scene",
        name=project_name(brief),
        expectedVersion=status["version"],
        saveMode="checkpoint",
        publish=False,
    )
    loaded = await call("load_scene", id=pid)
    if saved["version"] != loaded["version"] or saved["id"] != loaded["id"]:
        raise ValueError("Saved version could not be confirmed")
    scene = await call("get_scene")
    if not close_lengths(building_position(scene), origin):
        raise ValueError("Reloaded building changed position on the lot")
    result = verify_geometry(make_plan(brief, args.prompt, x), scene)
    total = math.fsum(r["area"] for r in result["rooms"])
    if not math.isclose(total, brief.width * brief.depth, rel_tol=0, abs_tol=AREA_TOL):
        raise ValueError("Reloaded total area differs from requested area")
    # A scene may match the solver perfectly even when the solver is wrong.
    actual = next(r["area"] for r in result["rooms"] if r["id"] == brief.focus)
    if actual < brief.target - AREA_TOL:
        raise ValueError(f"Reloaded bedroom area {actual} below minimum {brief.target}")
    save(out / "scene.json", scene)
    save(out / "after.json", result)
    return {
        "before": measured,
        "after": actual,
        "westMetres": brief.start - x,
        "focus": brief.focus,
        "target": brief.target,
        "bedrooms": brief.bedrooms,
        "totalArea": total,
        "version": loaded["version"],
    }


async def run(args, brief, key):
    tools = []
    async with AsyncExitStack() as stack:
        if args.hosted:
            http = await stack.enter_async_context(
                httpx.AsyncClient(
                    headers={"Authorization": "Bearer " + key}, timeout=90
                )
            )
            channel = streamable_http_client(URL, http_client=http)
        else:
            server = ROOT / "node_modules/@pascal-app/cli/dist/services/pascal-mcp.mjs"
            channel = stdio_client(
                StdioServerParameters(
                    command="node",
                    args=[str(server), "--stdio"],
                    env={"PASCAL_DATA_DIR": str(args.out.resolve() / ".pascal")},
                )
            )
        streams = await stack.enter_async_context(channel)
        session = await stack.enter_async_context(ClientSession(*streams[:2]))
        await session.initialize()
        await session.read_resource("pascal://agent-guide")

        async def call(tool, **kw):
            print(tool, flush=True)
            ans = await session.call_tool(tool, kw)
            if ans.isError:
                raise RuntimeError(tool + ": " + ans.content[0].text[:500])
            data = ans.structuredContent or json.loads(ans.content[0].text)
            if data.get("ok") is False or data.get("refused") or data.get("error"):
                raise ValueError(f"{tool} refused")
            tools.append(tool)
            return data

        record = await build(args, brief, call)
    save(
        args.out / "receipt.json",
        dict(
            record,
            verified=True,
            mode="hosted" if args.hosted else "local",
            model=None if args.fixture else args.model,
            tools=tools,
        ),
    )


def media(out):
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
            "4",
            "--python-exit-code",
            "1",
            "-P",
            str(ROOT / "render.py"),
            "--",
            str(out),
        ],
        check=True,
    )
    subprocess.run([sys.executable, str(ROOT / "film.py"), str(out)], check=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(out / "demo.mp4"),
            "-i",
            str(ROOT / "score.m4a"),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out / "house.mp4"),
        ],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--bedrooms", type=int, choices=tuple(NAMES))
    parser.add_argument(
        "--area", type=int, help="Whole square metres, paired with --bedrooms"
    )
    parser.add_argument(
        "--minimum", type=float, help="Min. m² for the primary (1BR) or second bedroom"
    )
    parser.add_argument("--model", default="qwen3:0.6b")
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument(
        "--fixture", action="store_true", help="Replay the sample brief without an LLM"
    )
    parser.add_argument(
        "--hosted",
        action="store_true",
        help="Create one private cloud project using PASCAL_API_KEY",
    )
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    key = os.environ.pop("PASCAL_API_KEY", "")
    if args.hosted and not key:
        parser.error("Missing PASCAL_API_KEY")
    if args.out.exists():
        parser.error("Use a new output directory. No files or projects were changed.")
    explicit = any(v is not None for v in (args.area, args.bedrooms, args.minimum))
    if explicit and (args.area is None or args.bedrooms is None):
        parser.error("Provide --area and --bedrooms together.")
    if sum((args.fixture, explicit, args.prompt is not None)) > 1:
        parser.error("Choose a sentence, --fixture, or --area and --bedrooms.")
    try:
        if explicit:
            brief = brief_for(args.bedrooms, args.area, args.minimum)
            room = "主卧" if brief.bedrooms == 1 else "次卧"
            args.prompt = (
                f"设计一套总面积{args.area}平方米的{NAMES[brief.bedrooms]}，"
                f"客餐厅朝南，{room}至少{brief.target:g}平方米。"
            )
            args.fixture = True
        else:
            args.prompt = args.prompt or SAMPLE
            brief = (
                brief_for(2, 80, 14)
                if args.fixture
                else extract(args.prompt, args.model)
            )
    except ValueError as exc:
        parser.error(str(exc))
    args.out.mkdir(parents=True)
    save(args.out / "brief.json", brief.model_dump(exclude_none=True))
    asyncio.run(run(args, brief, key))
    if not args.plan_only:
        media(args.out)


if __name__ == "__main__":
    main()
