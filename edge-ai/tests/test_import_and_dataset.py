from pathlib import Path
import csv
import unittest
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

class PipelineDataTests(unittest.TestCase):
    def test_existing_logs_import(self):
        from src.log_import import import_repository_logs
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "capture.csv"
            count = import_repository_logs(REPO, out)
            self.assertGreaterEqual(count, 5)
            with out.open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertTrue(all(r["metric"] == "dp_pa" for r in rows))
            self.assertTrue(any(r["source_client"] == "test-injector-01" for r in rows))
            from src.integrity_guard import analyse_imported_telemetry
            findings = analyse_imported_telemetry(out, Path(td) / "findings.json")
            self.assertTrue(any(x["code"] == "UNEXPECTED_PUBLISHER" for x in findings))
            self.assertTrue(any(x["code"] == "SEQUENCE_GAP" for x in findings))
            self.assertEqual(len(findings), 2)

    def test_train_and_validation_are_normal_only(self):
        from src.dataset import generate_splits
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            generate_splits(out, seed=7, length=60)
            for filename in ("train_normal.csv", "train_setpoints.csv", "validation_normal.csv"):
                with (out / filename).open(newline="", encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                self.assertTrue(rows)
                self.assertTrue(all(r["label"] == "0" and r["scenario"] == "normal" for r in rows))
            with (out / "test_labeled.csv").open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertTrue(any(r["label"] == "1" for r in rows))

if __name__ == "__main__":
    unittest.main()
