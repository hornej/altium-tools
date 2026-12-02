import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from backplane_review import REV, git, prepare, verify_bundle, view


class ReviewBundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.repo = self.directory / "source"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        self.project = self.repo / "Board.PrjPcb"
        self.project.write_text("[Document1]\nDocumentPath=PCB.PcbDoc\n[Document2]\nDocumentPath=Sheet.SchDoc\n")
        (self.repo / "PCB.PcbDoc").write_bytes(b"base")
        (self.repo / "Sheet.SchDoc").write_bytes(b"same sheet")
        self.commit()
        self.base = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "PCB.PcbDoc").write_bytes(b"head")
        self.commit()
        self.head = git(self.repo, "rev-parse", "HEAD")
        (self.repo / "PCB.PcbDoc").write_bytes(b"local edits")
        self.bundle = self.directory / "review"

    def commit(self):
        git(self.repo, "add", "-f", "--", "Board.PrjPcb", "PCB.PcbDoc", "Sheet.SchDoc")
        git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
            "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")

    def test_independent_committed_views_and_unchanged_source(self):
        status = git(self.repo, "status", "--porcelain")
        prepare(self.project, self.base, self.head, self.bundle, "PCB.PcbDoc", "Sheet.SchDoc")
        self.assertEqual(git(self.repo, "status", "--porcelain"), status)
        times = []
        for side, content in [("base", b"base"), ("head", b"head")]:
            clone = self.bundle / side
            self.assertEqual((clone / "PCB.PcbDoc").read_bytes(), content)
            self.assertEqual(git(clone, "remote"), "")
            self.assertEqual(json.loads((clone / ".backplane.json").read_text())["project"], self.project.name)
            times.append((clone / "Sheet.SchDoc").stat().st_mtime_ns)
        self.assertEqual(times[0], times[1])
        verify_bundle(self.bundle)
        with self.assertRaisesRegex(ValueError, "new output"):
            prepare(self.project, self.base, self.head, self.bundle)
        (self.bundle / "base/PCB.PcbDoc").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Review input changed"):
            verify_bundle(self.bundle)

    def test_refuses_outside_document_and_source_tree_output(self):
        with self.assertRaisesRegex(ValueError, "declared"):
            prepare(self.project, self.base, self.head, self.bundle, "Other.PcbDoc")
        self.assertFalse(self.bundle.exists())
        with self.assertRaisesRegex(ValueError, "outside the source"):
            prepare(self.project, self.base, self.head, self.repo / "new")

    def test_legacy_bundle_requires_its_recorded_runtime(self):
        prepare(self.project, self.base, self.head, self.bundle)
        manifest = self.bundle / "review.json"
        data = json.loads(manifest.read_text())
        self.assertEqual(data["backplane_commit"], REV)
        legacy_commit = "f3b6ca53f421eeb62ebac09c7f35b61348380a7d"
        data["backplane_commit"] = legacy_commit
        manifest.write_text(json.dumps(data))
        self.assertEqual(verify_bundle(self.bundle), legacy_commit)
        runtime = self.directory / "runtime"
        runtime.mkdir()
        (runtime / "COMMIT").write_text(REV)
        with self.assertRaisesRegex(ValueError, r"requires the v0\.16\.4 Windows runtime"):
            view(self.bundle, runtime, check=True, probe="")
        data["backplane_commit"] = "unrecognized"
        manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "Prepare a new review bundle"):
            verify_bundle(self.bundle)
