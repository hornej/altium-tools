"""Check the Altium 2:5 imperial top Gerber against matching ODB++ straight draws."""

import argparse
from hashlib import sha256
from math import dist
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


def odb_lines(features):
    rows = features.read_text(encoding="ascii").splitlines()
    if "UNITS=INCH" not in rows:
        raise ValueError("Expected the imperial top_layer/features from the same OutJob run")
    # ODB++ defines round symbol sizes in mils and feature coordinates in inches.
    widths = {}
    for row in rows:
        symbol = re.fullmatch(r"\$(\d+) r([\d.]+)", row)
        if symbol:
            widths[symbol[1]] = float(symbol[2]) * 0.0254
    result = []
    for row in rows:
        if row.startswith("L "):
            fields = row.split()
            if fields[6] == "P" and fields[5] in widths:
                x, y, end_x, end_y = (float(v) * 25.4 for v in fields[1:5])
                result.append(((x, y), (end_x, end_y), widths[fields[5]]))
    return result


def matching_stroke(start, end, width, lines):
    # Tolerances include coordinate and circular-aperture rounding in a 2:5 file.
    for a, b, diameter in lines:
        if abs(diameter - width) > 0.0003:
            continue
        if dist(start, a) <= 0.0004 and dist(end, b) <= 0.0004:
            return True
        if dist(start, b) <= 0.0004 and dist(end, a) <= 0.0004:
            return True
    return False


def verified_linear_mode(source, features):
    lines = source.decode("ascii").splitlines(keepends=True)
    commands = {s.rstrip() for s in lines}
    if not {"%FSLAX25Y25*%", "%MOIN*%", "G75*"} <= commands:
        raise ValueError("Expected the Altium absolute, 2:5 imperial Gerber")
    strokes = odb_lines(features)
    widths = {}
    point = (0.0, 0.0)
    mode = aperture = last_region_end = None
    in_region = False
    insert_after = set()
    matches = 0
    for index, raw in enumerate(lines):
        command = raw.rstrip()
        circle = re.fullmatch(r"%ADD(\d+)C,([\d.]+)\*%", command)
        if circle:
            widths[circle[1]] = float(circle[2]) * 25.4
        if command in {"G36*", "G37*"}:
            in_region = command == "G36*"
            last_region_end = None if in_region else index
            continue
        select = re.fullmatch(r"(?:G54)?D(\d{2,})\*", command)
        if select and int(select[1]) >= 10:
            aperture = select[1]
            continue
        plot_mode = re.match(r"G0([123])", command)
        if plot_mode:
            mode = plot_mode[1]
            last_region_end = None
            command = command[3:]
        op = re.fullmatch(r"((?:[XYIJ][-+]?\d+)*)D0([123])\*", command)
        if not op:
            continue
        args = {k: int(v) * 0.000254 for k, v in re.findall(r"([XYIJ])([-+]?\d+)", op[1])}
        end = (args.get("X", point[0]), args.get("Y", point[1]))
        if op[2] == "1" and mode in {"2", "3"}:
            if "I" in args or "J" in args:
                if last_region_end in insert_after:
                    raise ValueError(f"Line {index + 1} needs the previous circular mode")
                last_region_end = None
            else:
                if in_region or last_region_end is None or aperture not in widths:
                    raise ValueError(f"Unsupported ambiguous draw at line {index + 1}")
                if not matching_stroke(point, end, widths[aperture], strokes):
                    raise ValueError(f"No matching ODB++ straight stroke at line {index + 1}")
                insert_after.add(last_region_end)
                matches += 1
        point = end
    for index in insert_after:
        eol = "\r\n" if lines[index].endswith("\r\n") else "\n"
        lines[index] += "G01*" + eol
    return "".join(lines).encode("ascii"), matches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gerber", type=Path, help="Top copper .GTL from the Fab Files container")
    parser.add_argument("features", type=Path, help="Matching ODB/odb/steps/pcb/layers/top_layer/features")
    parser.add_argument("--apply", action="store_true", help="Write the verified linear-mode command")
    args = parser.parse_args()
    original = args.gerber.read_bytes()
    corrected, count = verified_linear_mode(original, args.features)
    if not count:
        print("No ambiguous straight draws found.")
        return 0
    print(f"Matched {count} ambiguous draws to ODB++ endpoints and widths.")
    if not args.apply:
        print("The Gerber needs explicit linear mode. Pass --apply to write it.")
        return 1
    if verified_linear_mode(corrected, args.features)[1]:
        raise ValueError("The corrected data still contain ambiguous draws")
    with NamedTemporaryFile(dir=args.gerber.parent, delete=False) as tmp:
        tmp.write(corrected)
    temporary = Path(tmp.name)
    try:
        if args.gerber.read_bytes() != original:
            raise ValueError("The Gerber changed during verification")
        os.replace(temporary, args.gerber)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Corrected Gerber SHA-256 {sha256(corrected).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
