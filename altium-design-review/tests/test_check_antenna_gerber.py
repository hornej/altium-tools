import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_antenna_gerber.py"


class GerberCheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.gerber = Path(temp.name) / "top.GTL"
        self.features = Path(temp.name) / "features"
        self.original = b"\r\n".join([
            b"%FSLAX25Y25*%", b"%MOIN*%", b"%ADD10C,0.010*%", b"G75*", b"D10*",
            b"X0Y0D02*", b"G36*", b"G02*", b"X1000Y0I500J0D01*", b"X0Y0I-500J0D01*",
            b"G37*", b"X1000Y0D01*", b"M02*", b"",
        ])
        self.gerber.write_bytes(self.original)

    def run_check(self, *args):
        return subprocess.run([sys.executable, "-B", SCRIPT, self.gerber, self.features, *args],
                              capture_output=True, text=True)

    def test_check_then_apply_verified_draw(self):
        self.features.write_text("UNITS=INCH\n$0 r10\nL 0 0 0.01 0 0 P 0\n", encoding="ascii")
        check = self.run_check()
        self.assertEqual(check.returncode, 1, check.stderr)
        self.assertEqual(self.gerber.read_bytes(), self.original)
        applied = self.run_check("--apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        corrected = self.original.replace(b"G37*\r\n", b"G37*\r\nG01*\r\n")
        self.assertEqual(self.gerber.read_bytes(), corrected)
        recheck = self.run_check()
        self.assertEqual(recheck.returncode, 0, recheck.stderr)
        self.assertEqual(self.gerber.read_bytes(), corrected)

    def test_apply_rejects_mismatched_stroke(self):
        self.features.write_text("UNITS=INCH\n$0 r10\nL 0 0 0.02 0 0 P 0\n", encoding="ascii")
        result = self.run_check("--apply")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No matching ODB++ straight stroke", result.stderr)
        self.assertEqual(self.gerber.read_bytes(), self.original)
