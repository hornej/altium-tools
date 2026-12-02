import copy
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from ipc_footprints import batch, prepare
from ipc_native import readback


class IpcBatchTests(unittest.TestCase):
    def setUp(self):
        self.example = json.loads((ROOT / "examples/ipc-soic8.json").read_text())

    def test_real_column_order_and_exclusive_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory) / "batch"
            csv_path = prepare(self.example, stage)
            with csv_path.open(newline="") as f:
                kind, fields, row = list(csv.reader(f))
            self.assertEqual(kind, ["SOIC", "Package Specifications"])
            self.assertEqual(len(fields), len(row))
            values = dict(zip(fields, row))
            self.assertEqual((values["PinCount"], values["Pitch"], values["DensityLevel"]), ("8", "1.27", "N"))
            with self.assertRaises(FileExistsError):
                prepare(self.example, stage)

    def test_bad_cells_and_dimension_errors(self):
        for key, value in [("Typo", 5), ("Pitch", 0), ("PinCount", 2.25), ("Bmin", 0.9),
                           ("Hmin", ""), ("Bmax", "NaN"), ("FootprintName", "bad,name")]:
            with self.subTest(key=key):
                spec = copy.deepcopy(self.example)
                spec["footprints"][0][key] = value
                with self.assertRaises(ValueError):
                    batch(spec)
        self.example["footprints"].append(self.example["footprints"][0].copy())
        with self.assertRaisesRegex(ValueError, "unique"):
            batch(self.example)

    def test_readback_coordinates_rotation_and_missing_pads(self):
        name = self.example["footprints"][0]["FootprintName"]
        rows = ["footprint\t" + name] + [f"pad\t{name}\t{i}\t0\t10000\t20000\t30000\t90\tTop Layer\t2"
                                            for i in range(1, 9)]
        with self.assertRaisesRegex(ValueError, "Fewer pads"):
            readback("\n".join(rows[:-1]), self.example)
        fp = readback("\n".join(rows), self.example)[name]
        self.assertEqual([pad["pin"] for pad in fp["pads"]], list("12345678"))
        self.assertEqual((fp["pads"][0]["y"], fp["pads"][0]["rotation_deg"]), (0.0254, 90))
