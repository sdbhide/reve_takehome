"""Artifact collection and file helpers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .config import CleaningConfig


@dataclass
class Artifacts:
    """Named tables produced by the cleaning stages.

    ``outputs`` are datasets the modelling phase (or a reviewer) consumes;
    ``reports`` are diagnostics about the cleaning run itself.
    """

    outputs: dict[str, pd.DataFrame] = field(default_factory=dict)
    reports: dict[str, pd.DataFrame] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)

    def output(self, filename: str, frame: pd.DataFrame) -> None:
        self.outputs[filename] = frame

    def report(self, filename: str, frame: pd.DataFrame) -> None:
        self.reports[filename] = frame

    def text(self, filename: str, content: str) -> None:
        self.texts[filename] = content

    def write(self, config: CleaningConfig) -> dict[str, Path]:
        """Write every artifact to disk and return the written paths."""
        config.processed_dir.mkdir(parents=True, exist_ok=True)
        config.report_dir.mkdir(parents=True, exist_ok=True)
        written: dict[str, Path] = {}
        for filename, frame in self.outputs.items():
            path = config.processed_path(filename)
            frame.to_csv(path, index=False)
            written[filename] = path
        for filename, frame in self.reports.items():
            path = config.report_path(filename)
            frame.to_csv(path, index=False)
            written[filename] = path
        for filename, content in self.texts.items():
            path = config.report_path(filename)
            path.write_text(content, encoding="utf-8")
            written[filename] = path
        return written


def file_fingerprint(path: Path) -> dict[str, object]:
    """Stable identity of the source file (Roadmap Stage 0)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    stat = path.stat()
    return {
        "source_filename": path.name,
        "source_path": str(path),
        "size_bytes": stat.st_size,
        "modified_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(
            timespec="seconds"
        ),
        "sha256": digest.hexdigest(),
    }
