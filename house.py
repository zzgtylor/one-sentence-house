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
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parent
SAMPLE = "设计一套东西宽10米、南北深8米的两居室，客餐厅朝南，次卧至少14平方米。"
URL = "https://editor.pascal.app/api/mcp"
NAME = "半米之间 · 80㎡两居室"


# Absolute tolerances for metre coordinates and square-metre areas.
LENGTH_TOL = 1e-6
AREA_TOL = 1e-5


def close_lengths(actual, expected):
    return len(actual) == len(expected) and all(
        math.isclose(a, b, rel_tol=0, abs_tol=LENGTH_TOL)
        for a, b in zip(actual, expected)
    )


class Brief(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    width: float
    depth: float
    bedrooms: int
    southLiving: bool
    minSecond: float


def validate(value):
    b = Brief.model_validate(value)
    if (b.width, b.depth, b.bedrooms, b.southLiving) != (10, 8, 2, True):
        raise ValueError(
            "This scene supports a 10 × 8 m two-bedroom home with south-facing living space."
        )
    if not (12 <= b.minSecond <= 15 and b.minSecond * 2 == int(b.minSecond * 2)):
        raise ValueError(
            "Choose 12 to 15 m² in 0.5 m² steps to preserve bathroom space."
        )
    return b


def extract(prompt, model):
    instruction = (
        "从用户的户型要求中提取数据，width是东西宽度（米），depth是南北深度（米），"
        "bedrooms是卧室数量，两居室是2，southLiving表示客餐厅是否朝南，"
        "minSecond是次卧最小面积（平方米）。未说明的数字填0。仅返回JSON。"
    )
    response = httpx.post(
        "http://127.0.0.1:11434/api/chat",
        timeout=120,
        trust_env=False,
        json={
            "model": model,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_ctx": 2048},
            "format": Brief.model_json_schema(),
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": prompt},
            ],
        },
    )
    response.raise_for_status()
    return validate(json.loads(response.json()["message"]["content"]))


def plan(prompt, divider):
    p = json.loads((ROOT / "layout.json").read_text(encoding="utf8"))
    p["prompt"] = prompt
    rooms = {r["id"]: r for r in p["rooms"]}
    rooms["bath"]["rect"][2] = rooms["second"]["rect"][0] = divider
    for r in rooms.values():
        x, y, x2, y2 = r["rect"]
        r["area"] = (x2 - x) * (y2 - y)
    wall = next(w for w in p["walls"] if w["id"] == "divider")
    wall["a"][0] = wall["b"][0] = divider
    return p


def adjust(measured, target):
    gap = target - measured
    return 7 if gap <= AREA_TOL else 7 - gap / 4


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
    out = args.out
    first = plan(args.prompt, 7)
    project = await call("create_project", name=NAME, isPrivate=True)
    pid = project["projectId"]
    save(out / "project.json", {"id": pid, "editorUrl": project["editorUrl"]})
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
    before = verify_geometry(first, initial)
    save(out / "before.json", before)
    save(out / "initial.json", initial)
    measured = next(r["area"] for r in before["rooms"] if r["id"] == "second")
    x = adjust(measured, brief.minSecond)
    if x != 7:
        await call(
            "apply_patch",
            patches=[
                {
                    "op": "update",
                    "id": divider_id,
                    "data": {"start": [x, -4], "end": [x, -8]},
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
        name=NAME,
        expectedVersion=status["version"],
        saveMode="checkpoint",
        publish=False,
    )
    loaded = await call("load_scene", id=pid)
    if saved["version"] != loaded["version"] or saved["id"] != loaded["id"]:
        raise ValueError("Saved version could not be confirmed")
    scene = await call("get_scene")
    result = verify_geometry(plan(args.prompt, x), scene)
    # A scene may match the solver perfectly even when the solver is wrong.
    actual = next(r["area"] for r in result["rooms"] if r["id"] == "second")
    if actual < brief.minSecond - AREA_TOL:
        raise ValueError(
            f"Reloaded bedroom area {actual} below minimum {brief.minSecond}"
        )
    save(out / "scene.json", scene)
    save(out / "after.json", result)
    return {
        "before": measured,
        "after": actual,
        "westMetres": 7 - x,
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
    if args.fixture and args.prompt:
        parser.error("--fixture uses the built-in prompt only")
    args.prompt = args.prompt or SAMPLE
    if args.out.exists():
        parser.error("Use a new output directory. No files or projects were changed.")
    brief = (
        validate(
            {
                "width": 10,
                "depth": 8,
                "bedrooms": 2,
                "southLiving": True,
                "minSecond": 14,
            }
        )
        if args.fixture
        else extract(args.prompt, args.model)
    )
    args.out.mkdir(parents=True)
    save(args.out / "brief.json", brief.model_dump())
    asyncio.run(run(args, brief, key))
    if not args.plan_only:
        media(args.out)


if __name__ == "__main__":
    main()
