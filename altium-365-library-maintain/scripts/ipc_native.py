"""Run the installed Altium IPC wizard in a fresh library through the pinned sandbox."""
import hashlib
from decimal import Decimal
import json
from pathlib import Path
import sys
import time


def readback(text, spec):
    footprints = {}
    mm = 0.0254 / 10000
    for line in text.splitlines():
        kind, name, *data = line.split("\t")
        if kind == "footprint":
            if name in footprints:
                raise ValueError(f"Duplicate footprint in saved library: {name}")
            footprints[name] = {"pads": [], "tracks": []}
        elif kind == "pad":
            pin, x, y, width, height, rotation, layer, shape = data
            values = [round(int(v) * mm, 6) for v in (x, y, width, height)]
            footprints[name]["pads"].append(dict(pin=pin, x=values[0], y=values[1], width=values[2], height=values[3],
                rotation_deg=float(rotation.replace(",", ".")), layer=layer, shape=int(shape)))
        elif kind == "track":
            layer, *coords = data
            footprints[name]["tracks"].append(dict(layer=layer, xy=[round(int(v) * mm, 6) for v in coords]))
        else:
            raise ValueError(f"Unexpected readback record: {kind}")
    for row in spec["footprints"]:
        name = row["FootprintName"]
        pads = footprints.get(name, {}).get("pads", [])
        if not pads or any(p["width"] <= 0 or p["height"] <= 0 for p in pads):
            raise ValueError(f"Missing footprint or invalid pad dimensions: {name}")
        if row.get("PinCount") and not (row.get("AbsentPins") or row.get("DepopulateBalls")):
            pin_count = int(Decimal(str(row["PinCount"])))
            if len(pads) < pin_count:
                raise ValueError(f"Fewer pads than the requested pin count on {name}")
            if spec.get("package") == "SOIC" and not row.get("PinOrder"):
                missing = {str(n) for n in range(1, pin_count + 1)} - {p["pin"] for p in pads}
                if missing:
                    raise ValueError(f"Missing numbered pads on {name}: {sorted(missing)}")
    return footprints


def windows(parent=None):
    import win32gui as gui
    hits = []
    def collect(handle, _):
        if gui.IsWindowVisible(handle):
            hits.append(handle)
        return True
    if parent is None:
        gui.EnumWindows(collect, None)
    else:
        gui.EnumChildWindows(parent, collect, None)
    return hits


def run_wizard(sb, script, csv_path, read_text):
    import sandbox
    import win32gui as gui
    import win32con as wc
    from win32process import GetWindowThreadProcessId

    before = set(windows())
    pids = {GetWindowThreadProcessId(w)[1] for w in before if sandbox._process_name(w).lower() == "x2.exe"}
    if len(pids) != 1:
        raise RuntimeError("Open one Altium Designer instance in this Windows session")
    pid = pids.pop()
    files = sb.new_run_files()
    owned = []
    deadline = time.monotonic() + 110

    def wait(get, description):
        while time.monotonic() < deadline:
            value = get()
            if value:
                return value
            if files.result.exists():
                break
            time.sleep(.15)
        steps = read_text(files.log) if files.log.exists() else ""
        raise RuntimeError(f"IPC wizard did not reach {description}. {steps[-500:]}")

    def dialog(title, cls=None):
        for w in windows():
            if w in before or GetWindowThreadProcessId(w)[1] != pid or not gui.GetWindow(w, wc.GW_OWNER):
                continue
            if title in gui.GetWindowText(w).casefold() and (cls is None or gui.GetClassName(w) == cls):
                return w
        return None

    def control(parent, predicate):
        return next((w for w in windows(parent) if gui.IsWindowEnabled(w) and predicate(w)), None)

    def button(parent, caption):
        caption = caption.lower()
        return wait(lambda: control(parent, lambda w: gui.GetWindowText(w).replace("&", "").strip().lower()
                                    .startswith(caption)), caption)

    def click(parent, handle):
        if (not gui.IsWindow(parent) or not gui.IsChild(parent, handle) or not gui.IsWindowEnabled(handle)
                or GetWindowThreadProcessId(parent)[1] != pid):
            raise RuntimeError("The expected Altium dialog changed")
        left, top, right, bottom = gui.GetClientRect(handle)
        point = ((bottom - top) // 2) << 16 | ((right - left) // 2)
        gui.PostMessage(handle, wc.WM_LBUTTONDOWN, wc.MK_LBUTTON, point)
        gui.PostMessage(handle, wc.WM_LBUTTONUP, 0, point)

    with sb.exclusive() as acquired:
        if not acquired or sb.unfinished():
            raise RuntimeError("The Altium sandbox has another active or unresolved run")
        try:
            sb.write(files, script)
            sb.launch(files)
            wait(lambda: files.log.exists() and "IPC batch ready" in sandbox.read_when_ready(files.log, read_text),
                 "the staged library")
            wizard = wait(lambda: dialog("batch generator"), "Batch generator")
            owned.append(wizard)
            click(wizard, button(wizard, "Add Files"))
            chooser = wait(lambda: dialog("open", "#32770"), "the generator's file chooser")
            owned.append(chooser)
            owner = gui.GetWindow(chooser, wc.GW_OWNER)
            if owner != wizard and gui.GetAncestor(owner, wc.GA_ROOTOWNER) != gui.GetAncestor(wizard, wc.GA_ROOTOWNER):
                raise RuntimeError("File chooser belongs to another window")
            edit = wait(lambda: control(chooser, lambda w: gui.GetClassName(w).lower() == "edit"), "file name")
            gui.SendMessageTimeout(edit, wc.WM_SETTEXT, 0, str(csv_path), wc.SMTO_ABORTIFHUNG, 3000)
            click(chooser, gui.GetDlgItem(chooser, wc.IDOK))
            wait(lambda: not gui.IsWindow(chooser) or not gui.IsWindowVisible(chooser), "selected input")
            click(wizard, button(wizard, "Generate all footprints in"))
            click(wizard, button(wizard, "Start"))
            wait(files.result.is_file, "saved library readback")
            result = sandbox.read_when_ready(files.result, read_text).strip()
            if result != "saved and reopened staged library":
                raise RuntimeError(result + "\n" + read_text(files.log)[-600:])
        finally:
            files.cancel_queued()
            for hwnd in reversed(owned):
                if (gui.IsWindow(hwnd) and gui.IsWindowVisible(hwnd) and GetWindowThreadProcessId(hwnd)[1] == pid
                        and ("batch generator" in gui.GetWindowText(hwnd).lower()
                             or (gui.GetClassName(hwnd) == "#32770" and gui.GetWindowText(hwnd).lower() == "open"))):
                    gui.PostMessage(hwnd, wc.WM_CLOSE, 0, 0)


def generate(spec, stage, server):
    if sys.platform != "win32":
        raise RuntimeError("Native generation requires Altium Designer on Windows")
    sys.path.insert(0, str(server))
    import main as mcp_server
    sb = mcp_server._sandbox()
    if not hasattr(sb, "exclusive"):
        raise RuntimeError("Apply the pinned Altium MCP run-admission patch first")
    lib = stage / "Generated.PcbLib"
    read_path = stage / "native-readback.tsv"
    script = Path(__file__).with_name("ipc_generate.pas").read_text(encoding="utf-8")
    for key, path in (("__LIB__", lib), ("__READBACK__", read_path)):
        script = script.replace(key, str(path).replace("'", "''"))
    run_wizard(sb, script, stage / "batch.csv", mcp_server.read_altium_text)
    shapes = readback(mcp_server.read_altium_text(read_path), spec)
    result = dict(library=str(lib), sha256=hashlib.sha256(lib.read_bytes()).hexdigest(),
                  units="mm", footprints=shapes)
    (stage / "readback.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
