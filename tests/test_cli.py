import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from dawai.cli import main
from dawai.core import load_csv

CSV = """person,medicine,tablets_in_hand,pattern,strip_size,price_per_strip,expiry,schedule,taken_today
Papa,BP tablet 5mg,23,1-0-1,10,85,08/2027,daily,1
Mummy,Sugar tablet,40,1-0-1,15,62,03/2027,daily,0
"""


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.csv = Path(self.tmp.name) / "medicines.csv"
        self.csv.write_text(CSV, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_text_plan_and_chemist_list(self):
        code, out, _ = self.run_cli("plan", "--file", str(self.csv),
                                    "--from", "2026-12-25")
        self.assertEqual(code, 0)
        self.assertIn("Runs out: 2027-01-06", out)  # Papa, morning taken
        self.assertIn("One chemist trip", out)
        self.assertIn("Counting only", out)

    def test_json_shape(self):
        code, out, _ = self.run_cli("plan", "--file", str(self.csv),
                                    "--from", "2026-12-25", "--format", "json")
        data = json.loads(out)
        self.assertEqual(len(data["medicines"]), 2)
        self.assertTrue(data["chemist_list"])

    def test_ics_and_chemist_files(self):
        ics = Path(self.tmp.name) / "reminders.ics"
        chemist = Path(self.tmp.name) / "list.txt"
        code, _, _ = self.run_cli("plan", "--file", str(self.csv),
                                  "--from", "2026-12-25",
                                  "--ics", str(ics), "--chemist", str(chemist))
        self.assertEqual(code, 0)
        self.assertIn("BEGIN:VEVENT", ics.read_text(encoding="utf-8"))
        self.assertIn("strip(s)", chemist.read_text(encoding="utf-8"))

    def test_buy_now_exit_code(self):
        self.csv.write_text(CSV.replace("23,1-0-1", "2,1-0-1"), encoding="utf-8")
        code, out, _ = self.run_cli("plan", "--file", str(self.csv),
                                    "--from", "2026-12-25")
        self.assertEqual(code, 1)
        self.assertIn("BUY NOW", out)

    def test_bad_row_reports_line(self):
        self.csv.write_text(CSV.replace("1-0-1,10", "banana,10", 1), encoding="utf-8")
        code, _, err = self.run_cli("plan", "--file", str(self.csv))
        self.assertEqual(code, 2)
        self.assertIn("line 2", err)

    def test_missing_column(self):
        self.csv.write_text("medicine,pattern\nX,1-0-1\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_csv(self.csv)

    def test_duplicate_row_warns(self):
        self.csv.write_text(CSV + "Papa,BP tablet 5mg,10,1-0-1,10,85,,daily,0\n",
                            encoding="utf-8")
        _, warnings = load_csv(self.csv)
        self.assertTrue(any("twice" in w for w in warnings))


if __name__ == "__main__":
    unittest.main()
