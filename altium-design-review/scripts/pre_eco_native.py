"""Force a default-variant native compile on copies of the saved project documents."""
import asyncio
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from audit_exports import decode, stamp, write_new


def normalize(capture, result, digest, variant):
    match = re.fullmatch(r"native_components=(\d+);native_pins=(\d+)", result.get("result", ""))
    if not result.get("success") or not match or result.get("dialogs_dismissed", 0):
        raise ValueError(f"Native compile did not complete cleanly, inspect {capture / 'execution.json'}")
    with (capture / "native-connectivity.tsv").open("rb") as f:
        rows = csv.DictReader(decode(f.read())[0].splitlines(), delimiter="\t")
        connections = [{key: row[key] for key in ("refdes", "pin", "net")} for row in rows]
    keys = {(r["refdes"], r["pin"]) for r in connections}
    if (not connections or any(not all(r.values()) for r in connections) or len(keys) != len(connections)
            or len(connections) != int(match[2]) or len({ref for ref, _ in keys}) > int(match[1])):
        raise ValueError("Incomplete or duplicate compiled membership in the native export")
    return dict(source=str(capture / "native-connectivity.tsv"), design_sha256=digest,
                design_variant=variant, component_count=int(match[1]), connections=connections)


def compile_saved(project, pcb, variant, stage, python, launcher):
    from pre_eco import project_documents
    if sys.platform != "win32" or variant != "<Default>":
        raise ValueError("Automatic native compile is qualified on Windows for the <Default> variant")
    if stage.is_relative_to(project.parent):
        raise ValueError("Choose a new compile directory outside the design tree")
    codex = Path.home() / ".codex"
    python = python or codex / "venvs/altium-mcp-7754716/Scripts/python.exe"
    launcher = launcher or codex / "tools/altium-mcp-7754716/serve.py"
    if not python.is_file() or not launcher.is_file():
        raise ValueError("Select the installed server's --mcp-python and --mcp-launcher")
    docs = project_documents(project, portable=True)
    if pcb not in docs or pcb.suffix.lower() != ".pcbdoc":
        raise ValueError("PCB must be a declared member of this project")
    sources = docs | {project}
    annotation = project.with_suffix(".Annotation")
    if annotation.is_file():
        sources.add(annotation)
    hashes = {str(p): stamp(p)["sha256"] for p in sorted(sources)}
    stage.mkdir(parents=True, exist_ok=False)
    clone = stage / "design"
    for source in sorted(sources):
        dest = clone / source.relative_to(project.parent)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        if stamp(dest)["sha256"] != hashes[str(source)]:
            raise ValueError(f"Source changed while staging: {source}")
    target = clone / project.name
    script = Path(__file__).with_name("native_membership_capture.pas").read_text(encoding="utf-8")
    script = script.replace("__OUTPUT_DIRECTORY__", str(stage).replace("'", "''"))
    script = script.replace("__PROJECT_PATH__", str(target).replace("'", "''"))
    (stage / "capture.pas").write_text(script, encoding="utf-8")
    with (stage / "server.log").open("w", encoding="utf-8") as log:
        subprocess.run([str(python), "-B", str(Path(__file__).resolve()), str(launcher.resolve()), str(stage)],
                       check=True, stderr=log)
    execution = json.loads((stage / "execution.json").read_text(encoding="utf-8"))
    membership = normalize(stage, execution, hashes[str(project)], variant)
    for source in sources:
        if stamp(clone / source.relative_to(project.parent))["sha256"] != hashes[str(source)]:
            raise ValueError(f"Staged source changed during native compile: {source}")
    membership_path = stage / "membership.json"
    write_new(membership_path, membership)
    return dict(membership=str(membership_path), execution=str(stage / "execution.json"), source_hashes=hashes)


async def capture(session, stage):
    params = {"script": (stage / "capture.pas").read_text(encoding="utf-8"), "timeout_seconds": 90}
    for attempt in (1, 2):
        response = await session.call_tool("run_altium_script", params)
        result = json.loads(response.content[0].text)
        write_new(stage / f"execution-{attempt}.json", result)
        if (result.get("safe_to_retry") is not True or attempt == 2
                or any((stage / name).exists() for name in ("workspace-states.tsv", "native-connectivity.tsv"))):
            break
        await asyncio.sleep(1)
    write_new(stage / "execution.json", result)


async def execute(launcher, stage):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable, args=[str(launcher)])
    async with stdio_client(params) as (rx, tx):
        async with ClientSession(rx, tx) as session:
            await session.initialize()
            await capture(session, stage)


if __name__ == "__main__":
    asyncio.run(execute(Path(sys.argv[1]), Path(sys.argv[2])))
