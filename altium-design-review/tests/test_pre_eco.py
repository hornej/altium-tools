import asyncio
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pre_eco import check, compare
from pre_eco_native import capture, normalize


class ComparisonTests(unittest.TestCase):
    def test_native_retries_only_proven_unstarted_work_without_partial_evidence(self):
        for safe, partial, calls in ((True, False, 2), (False, False, 1), (True, True, 1)):
            with self.subTest(safe=safe, partial=partial), tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                (folder / "capture.pas").touch()
                if partial:
                    (folder / "workspace-states.tsv").touch()
                replies = [{"safe_to_retry": safe}, {"success": True}]
                session = SimpleNamespace(call_tool=AsyncMock(side_effect=[
                    SimpleNamespace(content=[SimpleNamespace(text=json.dumps(reply))]) for reply in replies]))
                with patch("pre_eco_native.asyncio.sleep", new_callable=AsyncMock):
                    asyncio.run(capture(session, folder))
                self.assertEqual(session.call_tool.await_count, calls)
                self.assertEqual(json.loads((folder / "execution.json").read_text()), replies[calls - 1])

    def test_native_export_rejects_duplicates_or_status_without_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            path = folder / "native-connectivity.tsv"
            header = "refdes\tpin\tnet\tlocal_net\n"
            data = "U1\t1\tGND\tGND\n"
            result = {"success": True, "result": "native_components=2;native_pins=1"}
            path.write_text(header + data)
            normalized = normalize(folder, result, "hash", "<Default>")
            self.assertEqual(normalized["connections"], [{"refdes": "U1", "pin": "1", "net": "GND"}])
            self.assertEqual(normalized["component_count"], 2)  # a second component can have no pins
            for bad in (header, header + data + data):
                path.write_text(bad)
                with self.assertRaisesRegex(ValueError, "compiled membership"):
                    normalize(folder, result, "hash", "<Default>")

    def test_attached_unassigned_and_miswired_singletons(self):
        pins = {("U1", "1"): "PB6", ("U1", "2"): "NetU1_2", ("U1", "3"): "PB7",
                ("U1", "4"): "NC4", ("U1", "5"): "GPIO"}
        pads = [("U1", "1", "PB6"), ("U1", "2", None), ("U1", "3", "PB6"), ("U1", "4", None),
                ("U1", "4", "NC4"), ("U1", "5", None)]
        result = compare({"U1": "SOIC"}, pins, {"U1": "soic"}, pads)
        self.assertEqual(result["counts"]["matching_single_pin_nets"], 1)
        self.assertEqual([x["pin"] for x in result["unassigned_single_pin_nets"]], ["2"])
        self.assertEqual([(x["kind"], x["pin"]) for x in result["differences"]],
                         [("pad_net", "3"), ("pad_net", "4"), ("pad_net", "5")])

    def test_component_footprint_and_pad_coverage(self):
        parts = {"U1": "QFN", "R1": "0402", "X1": None}
        patterns = {"U1": "BGA", "LOGO": "art", "X1": "crystal"}
        pins = {("U1", "1"): "GND", ("U1", "2"): "GND", ("U1", "3"): "GND", ("R1", "1"): "IO"}
        pads = [("U1", "1", "GND"), ("U1", "1", "GND"), ("U1", "2", None),
                ("U1", "EP", "GND"), ("U1", "M1", None), (None, "free", "GND")]
        result = compare(parts, pins, patterns, pads)
        self.assertCountEqual([x["kind"] for x in result["differences"]],
                              ["footprint", "missing_pad", "pad_net", "pcb_only_connected_pad",
                               "pcb_only_component", "schematic_only_component"])
        self.assertEqual(result["counts"]["matching_pins"], 1)
        self.assertEqual([x["ref"] for x in result["unchecked"]], ["X1"])

    def test_rejects_stale_cross_project_or_incomplete_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            project, board, sheet = [folder / p for p in ("Test.PrjPcb", "X.PcbDoc", "X.SchDoc")]
            project.write_text("[Document1]\nDocumentPath=X.PcbDoc\n[DeviceSheet1]\nDocumentPath=X.SchDoc\n")
            board.write_bytes(b"PCB")
            sheet.write_bytes(b"sheet")
            report = {"schema_version": 1, "format": "altium", "comparison": {"status": "not_supplied"},
                      "design": str(project), "design_variant": "<Default>",
                      "coverage": {"source_stability": "unchanged", "saved_pin_net_membership": "parsed"},
                      "sources": [{"path": str(x), "sha256": hashlib.sha256(x.read_bytes()).hexdigest()}
                                  for x in (project, sheet)]}
            with self.assertRaisesRegex(ValueError, "variant"):
                check(project, board, "assembly", report)
            with self.assertRaisesRegex(ValueError, "declared"):
                check(project, folder / "another.PcbDoc", "<Default>", report)
            with self.assertRaisesRegex(ValueError, "missing a project source"):
                check(project, board, "<Default>", dict(report, sources=report["sources"][:1]))
            with self.assertRaisesRegex(ValueError, "disagrees"):
                check(project, board, "<Default>", dict(report, comparison={"status":"different"}))
            sheet.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Stale"):
                check(project, board, "<Default>", report)
