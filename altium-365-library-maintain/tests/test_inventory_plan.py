import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "inventory_plan.py"


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


class InventoryPlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "snapshot.sqlite"
        template = {"FolderParameters": {"$values": [{"HRID": "TemplateItemGUID", "DefaultValue": "template"}]}}
        with closing(sqlite3.connect(self.cache)) as db:
            db.executescript("""
                CREATE TABLE Folders (Guid, Hrid, ParentFolderGuid, Content, FolderTypeGuid, UpdatedAt, ExpireAt);
                CREATE TABLE Tags (Guid, Content);
                CREATE TABLE ScoredDocuments (Guid, CategoryId);
                CREATE TABLE ItemRevisions (Content);
            """)
            db.executemany("INSERT INTO Folders (Guid, Hrid, ParentFolderGuid, Content) VALUES (?, ?, ?, ?)", [
                ("main", "Components", None, "{}"),
                ("import", "Import", None, "{}"),
                ("destination", "Diodes", "main", json.dumps(template)),
                ("source", "Diodes", "import", json.dumps(template)),
            ])
            for item, folder in (("D1", "source"), ("D2", "destination")):
                revision = {"ItemGUID": item, "ItemHRID": item, "GUID": item + "-r1", "HRID": item + "-1",
                            "FolderGUID": folder, "ContentTypeGUID": "unclassified"}
                db.execute("INSERT INTO ItemRevisions VALUES (?)", (json.dumps(revision),))
            db.commit()

    def run_planner(self, output, *args):
        return subprocess.run([sys.executable, "-B", SCRIPT, self.cache, output, *args],
                              capture_output=True, text=True)

    def test_workspace_id_and_folder_selections_reach_reports(self):
        before = self.cache.read_bytes()
        for name, filters in (("default", []), ("filtered", ["--diode-pilot-folder", "Import/Diodes",
                                                              "--template-root-prefix", "Import/"])):
            with self.subTest(name=name):
                output = self.root / name
                workspace_id = str(uuid4())
                result = self.run_planner(output, "--workspace-id", workspace_id.upper(), *filters)
                self.assertEqual(result.returncode, 0, result.stderr)
                summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
                self.assertEqual(summary["vault_guid"], workspace_id)
                for filename in ("item-destination-map.csv", "review-holds.csv"):
                    rows = read_rows(output / filename)
                    self.assertEqual({r["item_id"] for r in rows}, {"D1", "D2"})
                    self.assertEqual({r["vault_guid"] for r in rows}, {workspace_id})
                templates = {r["path"] for r in read_rows(output / "folder-template-followups.csv")}
                pilot = output / "diode-pilot-candidates.csv"
                if filters:
                    self.assertEqual(templates, {"Components/Diodes", "Import/Diodes"})
                    self.assertEqual([(r["item_id"], r["vault_guid"]) for r in read_rows(pilot)],
                                     [("D1", workspace_id)])
                else:
                    self.assertEqual(templates, {"Components/Diodes"})
                    self.assertFalse(pilot.exists())
        self.assertEqual(self.cache.read_bytes(), before)

    def test_missing_or_invalid_workspace_id_creates_no_output(self):
        output = self.root / "plan"
        for args in ([], ["--workspace-id", "bad-guid"]):
            with self.subTest(args=args):
                result = self.run_planner(output, *args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("--workspace-id", result.stderr)
                self.assertFalse(output.exists())
