"""Prepare dimension-driven IPC batches and generate them in a new native PcbLib."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re


COLUMNS = Path(__file__).with_name("ipc_batch_columns.txt")


def package_columns():
    lines = COLUMNS.read_text(encoding="utf-8").splitlines()
    return {line.split(",", 1)[0]: lines[i + 1].split(",")
            for i, line in enumerate(lines) if line.endswith(",Package Specifications")}


def batch(spec):
    package = spec["package"]
    fields = package_columns().get(package)
    if not fields or not isinstance(spec["footprints"], list) or not spec["footprints"]:
        raise ValueError("Expected a supported package and one or more footprint rows")
    names, rows = set(), []
    for values in spec["footprints"]:
        if not isinstance(values, dict):
            raise ValueError("Each footprint row must be an object")
        unknown = set(values) - set(fields)
        if unknown:
            raise ValueError(f"Unknown {package} columns: {sorted(unknown)}")
        name = values.get("FootprintName", "")
        if not isinstance(name, str) or not name.strip() or name.casefold() in names:
            raise ValueError("FootprintName must be nonempty and unique in each batch")
        if package == "SOIC":
            required = ("Hmin", "Hmax", "Bmin", "Bmax", "Lmin", "Lmax", "Emin", "Emax",
                        "Dmin", "Dmax", "Amax", "PinCount", "Pitch")
            missing = [k for k in required if values.get(k) in (None, "")]
            if missing:
                raise ValueError(f"Missing SOIC dimensions for {name}: {missing}")
        names.add(name.casefold())
        row = [(str(values[f]) if f in values and values[f] is not None else "") for f in fields]
        if any(not s.isascii() or any(c in s for c in ',\r\n"\t') for s in row):
            raise ValueError("The native batch format requires plain ASCII cells without commas or quotes")
        numbers = {}
        for key, cell in zip(fields, row):
            if cell and (re.search(r"(min|max)$", key, re.I) or key.startswith("Pitch") or key == "PinCount"):
                try:
                    value = Decimal(cell)
                except InvalidOperation as exc:
                    raise ValueError(f"Invalid {key}: {cell}") from exc
                if not value.is_finite() or (key.startswith("Pitch") and value <= 0):
                    raise ValueError(f"Invalid {key}: {cell}")
                if key == "PinCount" and (value <= 0 or value != value.to_integral_value()):
                    raise ValueError("PinCount must be a positive integer")
                numbers[key] = value
        for key, value in numbers.items():
            other = key[:-3] + "max"
            if key.endswith("min") and other in numbers and value > numbers[other]:
                raise ValueError(f"{key} exceeds {other} for {name}")
        if "PinCount" in numbers:
            row[fields.index("PinCount")] = str(int(numbers["PinCount"]))
        rows.append(row)
    return [[package, "Package Specifications"], fields, *rows]


def prepare(spec, stage):
    rows = batch(spec)
    stage.mkdir(parents=True, exist_ok=False)
    with (stage / "batch.csv").open("x", newline="", encoding="ascii") as out:
        csv.writer(out).writerows(rows)
    (stage / "input.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return stage / "batch.csv"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "generate"))
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new staging directory")
    parser.add_argument("--mcp-server", type=Path, help="patched altium-mcp server directory for generate")
    args = parser.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        stage = args.out.resolve()
        prepare(spec, stage)
        if args.action == "generate":
            from ipc_native import generate
            server = args.mcp_server or Path.home() / ".codex/vendor_imports/altium-mcp-7754716/server"
            generate(spec, stage, server.resolve())
        print(stage)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError) as exc:
        parser.exit(1, f"ipc_footprints: {exc}\n")


if __name__ == "__main__":
    main()
