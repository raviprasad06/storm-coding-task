"""Shared configuration for the STORM AI Coding Task Factory project."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


PROJECT_ROOT: Path = Path(__file__).resolve().parent

# Pipeline package directories
ANALYZER_DIR: Path = PROJECT_ROOT / "analyzer"
GENERATOR_DIR: Path = PROJECT_ROOT / "generator"
SOLUTION_ENGINE_DIR: Path = PROJECT_ROOT / "solution_engine"
VALIDATOR_DIR: Path = PROJECT_ROOT / "validator"
PIPELINE_DIR: Path = PROJECT_ROOT / "pipeline"

# Runtime data directories
ARTIFACTS_DIR: Path = PROJECT_ROOT / "artifacts"
OUTPUT_DIR: Path = PROJECT_ROOT / "output"
LOGS_DIR: Path = PROJECT_ROOT / "logs"

# Track 1 repository configuration
PROJECT_NAME: str = "STORM AI Coding Task Factory"
PROJECT_REPO_URL: str = "https://github.com/raviprasad06/storm-coding-task"
TARGET_REPO: str = os.getenv("STORM_TARGET_REPO", "pallets/click")
TARGET_REPO_URL: str = os.getenv(
    "STORM_TARGET_REPO_URL", f"https://github.com/{TARGET_REPO}.git"
)
PIPELINE_LANGUAGE: str = "python"


@dataclass(frozen=True)
class RepoConfig:
    """Configuration values shared across pipeline stages."""

    project_root: Path = PROJECT_ROOT
    analyzer_dir: Path = ANALYZER_DIR
    generator_dir: Path = GENERATOR_DIR
    solution_engine_dir: Path = SOLUTION_ENGINE_DIR
    validator_dir: Path = VALIDATOR_DIR
    pipeline_dir: Path = PIPELINE_DIR
    artifacts_dir: Path = ARTIFACTS_DIR
    output_dir: Path = OUTPUT_DIR
    logs_dir: Path = LOGS_DIR
    target_repo: str = TARGET_REPO
    target_repo_url: str = TARGET_REPO_URL
    pipeline_language: str = PIPELINE_LANGUAGE


DEFAULT_CONFIG = RepoConfig()


def ensure_directories(cfg: RepoConfig = DEFAULT_CONFIG) -> None:
    """Ensure all required workspace directories exist."""
    for directory in (
        cfg.analyzer_dir,
        cfg.generator_dir,
        cfg.solution_engine_dir,
        cfg.validator_dir,
        cfg.pipeline_dir,
        cfg.artifacts_dir,
        cfg.output_dir,
        cfg.logs_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)
