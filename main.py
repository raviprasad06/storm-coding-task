"""CLI entry point for the STORM AI Coding Task Factory pipeline."""

from __future__ import annotations

import argparse
import logging
import sys

from config import DEFAULT_CONFIG, ensure_directories


def configure_logging() -> None:
    """Configure console logging for the pipeline entry point."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="storm-coding-task",
        description="STORM AI Coding Task Factory (Track 1: pallets/click)",
    )
    parser.add_argument(
        "--repo",
        default=DEFAULT_CONFIG.target_repo,
        help=f"Target repository slug (default: {DEFAULT_CONFIG.target_repo})",
    )
    parser.add_argument(
        "--check-setup",
        action="store_true",
        help="Verify directory structure and print shared configuration.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the STORM pipeline entry point."""
    configure_logging()
    logger = logging.getLogger("storm")
    args = build_parser().parse_args(argv)

    ensure_directories(DEFAULT_CONFIG)

    logger.info("Project root: %s", DEFAULT_CONFIG.project_root)
    logger.info("Target repository: %s", args.repo)
    logger.info("Pipeline language: %s", DEFAULT_CONFIG.pipeline_language)

    if args.check_setup:
        logger.info("Workspace setup verified.")
        return 0

    logger.info(
        "Pipeline scaffolding initialized. Stage modules are ready for implementation."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
