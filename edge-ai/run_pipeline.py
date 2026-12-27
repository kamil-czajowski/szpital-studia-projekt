#!/usr/bin/env python3
"""Run the complete Smart-Med Edge AI data import, generation, training and evaluation."""
from pathlib import Path
import json
import sys
import shutil

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.log_import import import_repository_logs
from src.dataset import generate_splits
from src.model import train_and_evaluate
from src.oxygen import train as train_oxygen
from src.integrity_guard import analyse_imported_telemetry


def main() -> None:
    imported_path = ROOT / "data" / "imported" / "cleaned_captured_telemetry.csv"
    imported_count = import_repository_logs(REPO, imported_path)
    findings = analyse_imported_telemetry(imported_path, ROOT / "reports" / "integrity_findings.json")
    split_sizes = generate_splits(ROOT / "data" / "generated")
    metrics = train_and_evaluate(ROOT / "data" / "generated", ROOT / "models", ROOT / "reports")
    train_oxygen(ROOT / "models" / "oxygen_int8.json")
    firmware_header = ROOT / "firmware" / "edge_ai_esp32" / "model_int8.h"
    firmware_header.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "models" / "model_int8.h", firmware_header)
    summary = {
        "imported_repository_log_rows": imported_count,
        "generated_dataset": split_sizes,
        "integrity_findings": len(findings),
        "accuracy": metrics["accuracy"],
        "detection_rate": metrics["detection_rate_sample_level"],
        "false_positive_rate": metrics["false_positive_rate"],
        "false_alarms_per_day": metrics["false_alarms_per_day_normal_operation"],
        "episode_detection_rate": metrics["episode_detection_rate"],
        "mean_detection_latency_seconds": metrics["mean_detection_latency_seconds_detected_episodes_only"],
    }
    print(json.dumps(summary, indent=2))
    print(f"\nModel header: {ROOT / 'models' / 'model_int8.h'}")
    print(f"Metrics:      {ROOT / 'reports' / 'metrics.md'}")


if __name__ == "__main__":
    main()
