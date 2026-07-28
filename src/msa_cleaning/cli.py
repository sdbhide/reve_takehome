"""Command-line entry point for the cleaning pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import (
    DEFAULT_INPUT,
    DEFAULT_PROCESSED_DIR,
    DEFAULT_REPORT_DIR,
    VARIANTS,
    CleaningConfig,
)
from .pipeline import run_cleaning


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="msa-clean",
        description=(
            "Clean the Revelio Labs location sample into the model-ready "
            "settlement-node table consumed by the MSA generation pipeline."
        ),
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help=f"Raw CSV to clean (default: {DEFAULT_INPUT}).",
    )
    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=DEFAULT_PROCESSED_DIR,
        help="Directory for cleaned datasets.",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DEFAULT_REPORT_DIR,
        help="Directory for cleaning diagnostics and QA reports.",
    )
    parser.add_argument(
        "--variant",
        default="baseline",
        choices=VARIANTS,
        help="Sensitivity set to produce (Roadmap section 10).",
    )
    parser.add_argument(
        "--all-variants",
        action="store_true",
        help="Run the baseline plus every sensitivity variant.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if a blocking acceptance gate fails.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    base = CleaningConfig(
        input_path=args.input,
        processed_dir=args.processed_dir,
        report_dir=args.report_dir,
        strict_qa=args.strict,
    )

    variants = list(VARIANTS) if args.all_variants else [args.variant]
    exit_code = 0
    for variant in variants:
        config = base.with_variant(variant) if variant != "baseline" else base
        result = run_cleaning(config)
        print(result.summary())
        if not result.blocking_failures.empty:
            exit_code = 1
            print(
                "Blocking acceptance gates failed: "
                + ", ".join(result.blocking_failures["check_id"]),
                file=sys.stderr,
            )
        print("-" * 60)
    return exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
