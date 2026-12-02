"""Review two committed Altium revisions in isolated Backplane checkouts."""
import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
import zipfile

REV = "712ce4e351d688437a418d0935aeb6c68e296f86"
VERSION = "0.16.5"
RUNTIME_VERSIONS = {REV: VERSION, "f3b6ca53f421eeb62ebac09c7f35b61348380a7d": "0.16.4"}
ZIP = f"backplane-v{VERSION}-windows-x64-native.zip"
ARCHIVE_HASH = "f3b878e59b31dcc5dcfe093710c7b1b6b81dca9b709be77f0221ce051cd470b1"
CODEC = {
    "scripts/lat/cbor.ts": "59e10e8717aac81c8a13effbfa7a7e7b46d10533b19938bb73fbecd329e03ad4",
    "test/wire.mjs": "a1eaf8090a6bf746f4b3b00558358ecbad365368ba2f2086efa8aab9d8afd4b1",
    "test/wire-codec.js": "bc1c21c89ad6dca8c61da3b0a88e2d1566b4614392c5d6e3ccf452cae90518db",
    "native/host/src/wire_dict.rs": "52885ef33260550ea0d8f0aa43ae16f2ffa7f4ca0d87b2597b2bee0b32207f24",
    "LICENSE": "76a13ffbc9260d4ac36501cbf9034a1219d41b6dfae840ab15772428ce0ca5c7",
}
DEFAULT_RUNTIME = Path(__file__).resolve().parents[2] / f".cache/backplane/runtime-{VERSION}"


def fetch(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=60) as src, dest.open("xb") as out:
        shutil.copyfileobj(src, out)


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def install(runtime, archive):
    if runtime.exists():
        raise ValueError(f"Runtime directory already exists: {runtime}")
    runtime.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runtime.parent) as temp:
        tmp = Path(temp)
        if archive is None:
            archive = tmp / ZIP
            fetch(f"https://github.com/BackplaneWorks/Backplane/releases/download/v{VERSION}/{ZIP}", archive)
        if digest(archive) != ARCHIVE_HASH:
            raise ValueError("Backplane release hash mismatch")
        dest = tmp / "install"
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
        for name, expected in CODEC.items():
            file = dest / "api" / name
            fetch(f"https://raw.githubusercontent.com/BackplaneWorks/Backplane/{REV}/{name}", file)
            if digest(file) != expected:
                raise ValueError(f"Backplane codec hash mismatch: {name}")
        if (dest / "COMMIT").read_text().strip() != REV:
            raise ValueError("Unexpected Backplane build revision")
        dest.rename(runtime)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], encoding="utf-8", errors="surrogateescape", check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.strip()


def prepare(project, base, head, out, pcb=None, sheet=None):
    if project.suffix.lower() != ".prjpcb":
        raise ValueError("Select a .PrjPcb in its child Git checkout")
    root = Path(git(project.parent, "rev-parse", "--show-toplevel")).resolve()
    rel = project.relative_to(root)
    if out.is_relative_to(root) or out.exists():
        raise ValueError("Use a new output directory outside the source repository")
    revs = {side: git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
            for side, ref in (("base", base), ("head", head))}
    for oid in revs.values():
        if git(root, "cat-file", "-t", f"{oid}:{rel.as_posix()}") != "blob":
            raise ValueError(f"Project missing at {oid}")
    changed = git(root, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z",
                  revs["base"], revs["head"], "--").split("\0")
    # A board-only commit leaves every possible schematic and project input
    # byte-identical. Render-time clocks and checkout paths can still differ.
    same_schematic_inputs = all(not path or path.lower().endswith(".pcbdoc") for path in changed)
    render_time = int(git(root, "show", "-s", "--format=%ct", revs["head"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "review"
        stage.mkdir()
        hashes = {}
        for side, oid in revs.items():
            clone = stage / side
            clone.mkdir()
            git(clone, "init", "-q", "-b", "main")
            git(clone, "fetch", "--quiet", "--no-tags", str(root), oid)
            git(clone, "checkout", "-q", "-B", "main", "FETCH_HEAD")
            directory = clone / rel.parent
            if not (directory / rel.name).resolve().is_relative_to(clone) or directory.resolve() != directory:
                raise ValueError("Project must be inside its independent checkout")
            config = directory / ".backplane.json"
            if config.is_symlink():
                raise ValueError("Refusing a linked Backplane project configuration")
            original = json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {}
            settings = {"project": rel.name}
            from audit_exports import decode
            ini = configparser.ConfigParser(interpolation=None, strict=False)
            ini.read_string(decode((clone / rel).read_bytes())[0])
            docs = set()
            for section in ini:
                raw = ini.get(section, "DocumentPath", fallback="")
                name = raw.split("|")[0].strip().strip('"').replace("\\", "/")
                doc = (directory / name).resolve()
                if doc.suffix.lower() not in (".pcbdoc", ".schdoc"):
                    continue
                if not doc.is_relative_to(clone) or not doc.is_file():
                    raise ValueError(f"CAD document missing from independent checkout: {name}")
                docs.add(doc)
                # Git does not store file mtimes. Altium sheet title blocks can print
                # them; use the same timestamp on both sides of this comparison.
                os.utime(doc, (render_time, render_time))
            for field, selected, suffix in (("pcb", pcb, ".pcbdoc"), ("schematic", sheet, ".schdoc")):
                value = selected or original.get(field)
                if value:
                    doc = (directory / value).resolve()
                    if doc not in docs or doc.suffix.lower() != suffix:
                        raise ValueError(f"{field} must name a declared project document: {value}")
                    settings[field] = os.path.relpath(doc, directory).replace(os.sep, "/")
            config.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
            hashes[side] = {f.relative_to(clone).as_posix(): digest(f) for f in sorted(docs | {clone / rel, config})}
        (stage / "review.json").write_text(json.dumps({"schema_version": 1, "project": rel.as_posix(),
            "revisions": revs, "backplane_commit": REV, "sources": hashes,
            "same_schematic_inputs": same_schematic_inputs}, indent=2) + "\n", encoding="utf-8")
        stage.rename(out)


def verify_bundle(bundle):
    data = json.loads((bundle / "review.json").read_text(encoding="utf-8"))
    if data.get("backplane_commit") not in RUNTIME_VERSIONS or not data.get("sources"):
        raise ValueError("Prepare a new review bundle with this version")
    for side in ("base", "head"):
        checkout = bundle / side
        if not (checkout / ".git").is_dir() or git(checkout, "rev-parse", "HEAD") != data["revisions"][side]:
            raise ValueError(f"Revision checkout changed: {side}")
        for name, expected in data["sources"][side].items():
            source = (checkout / name).resolve()
            if not source.is_relative_to(checkout) or digest(source) != expected:
                raise ValueError(f"Review input changed: {side}/{name}")
    return data["backplane_commit"]


def view(bundle, runtime, check, probe):
    revision = verify_bundle(bundle)
    version = RUNTIME_VERSIONS[revision]
    runtime = runtime or DEFAULT_RUNTIME.with_name(f"runtime-{version}")
    if (runtime / "COMMIT").read_text().strip() != revision:
        raise ValueError(f"This review bundle requires the v{version} Windows runtime")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = dict(os.environ, BACKPLANE_COPY="1", BACKPLANE_NO_UPDATE="1", BACKPLANE_TELEMETRY="0")
    with tempfile.TemporaryDirectory(dir=bundle, prefix=".hub-") as temp:
        home = Path(temp)
        env["BACKPLANE_HOME"] = str(home)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        with (bundle / "viewer.log").open("ab") as log:
            hub = subprocess.Popen([str(runtime / "backplane-hub.exe"), "--home", str(home), "--port", str(port),
                                     "--host", "127.0.0.1", "--no-tailscale", "--headless"], cwd=runtime,
                                    env=env, stdout=log, stderr=log, creationflags=flags)
            try:
                for _ in range(200):
                    if hub.poll() is not None:
                        raise RuntimeError(f"Backplane hub exited ({hub.returncode}), see viewer.log")
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=.3):
                            if (home / "token").is_file():
                                break
                    except OSError:
                        pass
                    time.sleep(.1)
                else:
                    raise RuntimeError("Backplane hub did not become ready")
                args = ["node", str(Path(__file__).with_name("backplane_view.mjs")), str(runtime), str(bundle),
                        str(home / "token"), str(port), probe]
                subprocess.run(args, check=True, timeout=150, env=env)
                if not check:
                    subprocess.run([str(runtime / "backplane-gpui.exe"), "--url", f"http://127.0.0.1:{port}",
                                    "--token-file", str(home / "token")], cwd=runtime, env=env, check=True)
            finally:
                if hub.poll() is None:
                    hub.terminate()
                try:
                    hub.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    hub.kill()
                    hub.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    setup = subs.add_parser("install")
    setup.add_argument("--archive", type=Path)
    stage = subs.add_parser("prepare")
    stage.add_argument("--project", type=Path, required=True)
    stage.add_argument("--base", required=True)
    stage.add_argument("--head", default="HEAD")
    stage.add_argument("--out", type=Path, required=True)
    stage.add_argument("--pcb", help="project-relative board to compare in both revisions")
    stage.add_argument("--sheet", help="project-relative schematic sheet to compare in both revisions")
    show = subs.add_parser("view")
    show.add_argument("--bundle", type=Path, required=True)
    show.add_argument("--check", action="store_true", help="verify actual viewer streams headlessly and exit")
    show.add_argument("--probe-ref", default="", help="record cross-probe hits for a designator on each drawing")
    setup.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    show.add_argument("--runtime", type=Path, help="Override the matching runtime recorded by the bundle")
    args = parser.parse_args()
    try:
        if args.action == "install":
            install(args.runtime.resolve(), args.archive)
            print(args.runtime.resolve())
        elif args.action == "prepare":
            prepare(args.project.resolve(), args.base, args.head, args.out.resolve(), args.pcb, args.sheet)
            print(args.out.resolve())
        else:
            view(args.bundle.resolve(), args.runtime.resolve() if args.runtime else None, args.check, args.probe_ref)
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"backplane_review: {error.stderr or str(error)}\n")
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"backplane_review: {error}\n")


if __name__ == "__main__":
    main()
