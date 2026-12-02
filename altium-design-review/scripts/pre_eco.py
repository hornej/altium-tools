"""Compare a saved physical schematic netlist with the pads of its project PCB."""
import argparse
import configparser
from collections import Counter, defaultdict
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import tempfile

from audit_exports import decode, stamp, write_new


def project_documents(project, portable=False):
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read_string(decode(project.read_bytes())[0])
    docs = set()
    for section in config:
        raw = config.get(section, "DocumentPath", fallback="")
        name = raw.split("|")[0].strip().strip('"').replace("\\", "/")
        if name:
            path = (project.parent / name).resolve()
            if portable and (Path(name).anchor or not path.is_relative_to(project.parent)
                             or path != (project.parent / name).absolute()):
                raise ValueError(f"Native compile copy requires a project-local relative document: {name}")
            docs.add(path)
    return docs


def compare(parts, pins, patterns, pads):
    """Multiple physical pads may share a pin number. Preserve every pad."""
    if not parts or not pins or not patterns:
        raise ValueError("Empty schematic or PCB component coverage")
    by_pin = defaultdict(list)
    for ref, pin, net in pads:
        if ref is not None:
            by_pin[ref, pin].append(net)
    net_size = Counter(pins.values())
    differences, unassigned, unchecked = [], [], []
    counts = Counter()
    for ref in sorted(parts.keys() | patterns.keys()):
        if ref not in parts:
            differences.append(dict(kind="pcb_only_component", ref=ref, footprint=patterns[ref]))
        elif ref not in patterns:
            differences.append(dict(kind="schematic_only_component", ref=ref, footprint=parts[ref]))
        elif not parts[ref] or not patterns[ref]:
            unchecked.append(dict(ref=ref, check="footprint", schematic=parts[ref], pcb=patterns[ref]))
        elif parts[ref].casefold() != patterns[ref].casefold():
            differences.append(dict(kind="footprint", ref=ref, schematic=parts[ref], pcb=patterns[ref]))
    for (ref, pin), expected in sorted(pins.items()):
        if ref not in patterns:
            continue
        actual = by_pin.get((ref, pin), [])
        entry = dict(ref=ref, pin=pin, schematic_net=expected, pcb_pad_nets=actual)
        if not actual:
            differences.append(dict(kind="missing_pad", **entry))
        elif all(net == expected for net in actual):
            counts["matching_pins"] += 1
            if net_size[expected] == 1:
                counts["matching_single_pin_nets"] += 1
        elif (net_size[expected] == 1 and expected == f"Net{ref}_{pin}"
              and all(net is None for net in actual)):
            # This matches Altium's generated isolated-pin name. Retain it as
            # individual review evidence; a name alone cannot prove design intent.
            unassigned.append(entry)
        else:
            differences.append(dict(kind="pad_net", **entry))
    for (ref, pin), actual in sorted(by_pin.items()):
        if ref in parts and (ref, pin) not in pins and any(net is not None for net in actual):
            differences.append(dict(kind="pcb_only_connected_pad", ref=ref, pin=pin, pcb_pad_nets=actual))
    return dict(differences=differences, unassigned_single_pin_nets=unassigned, unchecked=unchecked,
                counts=dict(schematic_components=len(parts), pcb_components=len(patterns),
                            schematic_pins=len(pins), pcb_pads=len(pads),
                            single_pin_nets=sum(n == 1 for n in net_size.values()),
                            matching_pins=counts["matching_pins"],
                            matching_single_pin_nets=counts["matching_single_pin_nets"],
                            unassigned_single_pin_nets=len(unassigned), differences=len(differences)))


def schematic_parts(report, sources):
    from altium_monkey import AltiumSchDoc
    # The companion has already resolved sheet instances, annotation and physical refs.
    # Read model names from that exact source symbol; a logical designator alone is ambiguous.
    indexes, models = {}, defaultdict(list)
    for identity in report["physical_identities"]:
        document = Path(identity["document"]).resolve()
        if document not in sources:
            raise ValueError(f"Unbound source sheet: {document}")
        if document not in indexes:
            index = defaultdict(list)
            for c in AltiumSchDoc(document).get_components():
                index[c.unique_id, c.designator, str(c.record.current_part_id)].append(c.footprint)
            indexes[document] = index
        key = (identity["uid_path"].split("/")[-1], identity["logical_refdes"], str(identity["part"]))
        choices = indexes[document].get(key, [])
        models[identity["refdes"]].append(choices[0] if len(choices) == 1 else None)
    answer = {}
    for ref in report["components"]:
        names = models.get(ref, [])
        answer[ref] = names[0] if names and all(n == names[0] for n in names) else None
    return answer


def read_pcb(path):
    from altium_monkey import AltiumPcbDoc
    board = AltiumPcbDoc.from_file(path)
    parts = {}
    for comp in board.components:
        if not comp.designator or comp.designator in parts:
            raise ValueError(f"Blank or ambiguous PCB designator: {comp.designator!r}")
        parts[comp.designator] = comp.raw_record.get("PATTERN") or None

    def lookup(index, items, field):
        if index in (None, -1, 65535):
            return None
        if not 0 <= index < len(items):
            raise ValueError(f"Invalid PCB {field} index: {index}")
        return getattr(items[index], field)
    pads = [(lookup(p.component_index, board.components, "designator"), p.designator,
             lookup(p.net_index, board.nets, "name")) for p in board.pads]
    return parts, pads


def check(project, board, variant, report):
    project, board = project.resolve(), board.resolve()
    if (report.get("schema_version") != 1 or report.get("format") != "altium"
            or report.get("coverage", {}).get("source_stability") != "unchanged"
            or report.get("coverage", {}).get("saved_pin_net_membership") != "parsed"
            or Path(report["design"]).resolve() != project or report["design_variant"] != variant):
        raise ValueError("Connectivity report does not identify this project, variant and saved-source capture")
    if report.get("comparison", {}).get("status") not in ("not_supplied", "matches_supplied_membership"):
        raise ValueError("Saved schematic membership disagrees with the supplied comparison or lacks comparison status")
    sources = {Path(s["path"]).resolve(): s["sha256"] for s in report["sources"]}
    docs = project_documents(project)
    if project not in sources or board.suffix.lower() != ".pcbdoc" or board not in docs:
        raise ValueError("PCB must be a declared member of the recorded project")
    sheets = {p for p in docs if p.suffix.lower() in (".schdoc", ".annotation")}
    adjacent = project.with_suffix(".Annotation")
    if adjacent.is_file():
        sheets.add(adjacent)
    if not sheets or not sheets.issubset(sources):
        raise ValueError("Connectivity report is missing a project source sheet or annotation")
    # Hash both sides before parsing and again after all reads.
    pcb_stamp = stamp(board)
    def verify_sources():
        for path, digest in sources.items():
            if stamp(path)["sha256"] != digest:
                raise ValueError(f"Stale source in connectivity report: {path}")
    verify_sources()
    parts = schematic_parts(report, sources)
    pins = {}
    for row in report["connections"]:
        key = (row["refdes"], row["pin"])
        if key in pins or key[0] not in parts or not key[1] or not row["net"]:
            raise ValueError(f"Invalid or duplicate schematic pin: {key}")
        pins[key] = row["net"]
    patterns, pads = read_pcb(board)
    result = compare(parts, pins, patterns, pads)
    verify_sources()
    if stamp(board)["sha256"] != pcb_stamp["sha256"]:
        raise ValueError("PCB changed during comparison")
    return dict(schema_version=1, project=str(project), variant=variant, pcb=pcb_stamp,
                sources=report["sources"], schematic_engine=report["engine"],
                pcb_engine=dict(name="altium-monkey", version=version("altium-monkey")),
                schematic_comparison=report["comparison"],
                coverage=dict(pin_mapping="physical designator and pin/pad number",
                              footprints="saved base-board models", routing_geometry="not checked"),
                **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("project", "pcb", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--variant", required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--connectivity", type=Path, help="existing inspect_connectivity.mjs JSON")
    group.add_argument("--connectivity-tool", type=Path, help="path to inspect_connectivity.mjs")
    parser.add_argument("--native-comparison", type=Path, help="normalized Altium compile membership for this capture")
    parser.add_argument("--compile-in", type=Path, help="force a native default-variant compile in a new scratch directory")
    parser.add_argument("--mcp-python", type=Path, help="Python environment of the Altium MCP server for --compile-in")
    parser.add_argument("--mcp-launcher", type=Path, help="stdio launcher for the Altium MCP server for --compile-in")
    args = parser.parse_args()
    try:
        if args.compile_in and (args.native_comparison or args.connectivity):
            raise ValueError("--compile-in creates its own comparison and connectivity capture")
        if args.native_comparison and args.connectivity:
            raise ValueError("Supply native membership when creating a new schematic capture")
        if args.out.exists():
            raise ValueError(f"Output already exists: {args.out}")
        native = None
        if args.compile_in:
            from pre_eco_native import compile_saved
            native = compile_saved(args.project.resolve(), args.pcb.resolve(), args.variant, args.compile_in.resolve(),
                                   args.mcp_python, args.mcp_launcher)
        with tempfile.TemporaryDirectory() as temp:
            report_path = args.connectivity or Path(temp) / "schematic.json"
            if not args.connectivity:
                tool = args.connectivity_tool or (Path.home() / ".codex/skills/hardware-design-review"
                                                   / "scripts/inspect_connectivity.mjs")
                command = ["node", str(tool), "--design", str(args.project.resolve()), "--variant",
                           args.variant, "--out", str(report_path)]
                comparison = native["membership"] if native else args.native_comparison
                if comparison:
                    command.extend(["--compare", str(Path(comparison).resolve())])
                completed = subprocess.run(command, capture_output=True, text=True)
                if completed.returncode:
                    detail = completed.stderr.strip() or completed.stdout.strip()
                    if native and report_path.is_file():
                        mismatch = Path(native["membership"]).with_name("schematic-comparison.json")
                        write_new(mismatch, json.loads(report_path.read_text(encoding="utf-8")))
                        detail = f"{detail}. Full comparison: {mismatch}"
                    raise ValueError(f"Schematic capture failed: {detail}")
            result = check(args.project, args.pcb, args.variant, json.loads(report_path.read_text(encoding="utf-8")))
        if native:
            for source in result["sources"]:
                path = Path(source["path"]).resolve()
                if (path.suffix.lower() in (".prjpcb", ".schdoc", ".annotation")
                        and native["source_hashes"].get(str(path)) != source["sha256"]):
                    raise ValueError(f"Saved and native captures used different sources: {path}")
            for path, expected in native["source_hashes"].items():
                if stamp(path)["sha256"] != expected:
                    raise ValueError(f"Source changed since native compile: {path}")
            result["native_compile"] = native
        write_new(args.out, result)
        print(json.dumps(result["counts"]))
    except (OSError, ValueError, ImportError, KeyError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"pre_eco: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
