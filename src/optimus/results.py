# Copyright (c) 2026 Joshua Almeida
"""Findings recorded by the `record` action, with JSON and CSV export."""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class ResultsRecorder:
    """Appends one JSON line per finding to ``results.jsonl`` in the run folder.

    Recording is not input to the desktop, so it runs in dry-run as well as live.
    """

    def __init__(self, run_dir: str | Path, fields: tuple[str, ...] | list[str] = ()) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "results.jsonl"
        self.fields = tuple(fields)
        self.count = 0
        self._seen: set[str] = set()

    def record(self, data: dict[str, Any], *, step: int, source: str = "loop") -> bool:
        """Append a finding. Returns False (and writes nothing) for an exact duplicate."""
        key = json.dumps(data, sort_keys=True, default=str)
        if key in self._seen:
            return False
        self._seen.add(key)
        self.count += 1
        line = {
            "n": self.count,
            "time": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "step": step,
            "source": source,
            "data": data,
        }
        with self.path.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(line, default=str) + "\n")
        return True

    def rows(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        return [json.loads(x)["data"] for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def export(self) -> tuple[Path, Path]:
        """Write results.json and results.csv. Columns: declared fields first, then any extras."""
        rows = self.rows()
        columns = list(self.fields)
        for r in rows:
            for k in r:
                if k not in columns:
                    columns.append(k)
        json_path = self.run_dir / "results.json"
        csv_path = self.run_dir / "results.csv"
        json_path.write_text(json.dumps(rows, indent=2, default=str) + "\n", encoding="utf-8")
        with csv_path.open("w", encoding="utf-8", newline="") as fp:
            w = csv.DictWriter(fp, fieldnames=columns, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in columns})
        return json_path, csv_path
