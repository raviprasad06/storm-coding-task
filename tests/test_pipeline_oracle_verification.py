import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from generator import pipeline


def _make_valid_package(task_dir: Path) -> None:
    (task_dir / "environment").mkdir(parents=True, exist_ok=True)
    (task_dir / "solution").mkdir(exist_ok=True)
    (task_dir / "tests").mkdir(exist_ok=True)
    (task_dir / "instruction.md").write_text("# Task\nImplement feature.\n", encoding="utf-8")
    (task_dir / "task.toml").write_text(
        'schema_version = "1.4"\n'
        'artifacts = ["/app/src"]\n\n'
        "[task]\n"
        'name = "storm/task-01"\n'
        'version = "1.0.0"\n\n'
        "[metadata]\n"
        'task_id = "task_01"\n'
        'title = "Task 1"\n'
        'difficulty = "easy"\n'
        'repository = "pallets/click"\n'
        'repository_url = "https://github.com/pallets/click"\n'
        'base_commit = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"\n'
        'license = "BSD-3-Clause"\n'
        'release_tag = "8.5.1"\n'
        'affected_files = ["src/click/core.py"]\n\n'
        "[verifier]\n"
        'environment_mode = "separate"\n\n'
        "[agent]\n"
        "timeout_sec = 600.0\n\n"
        "[environment]\n"
        'os = "linux"\n',
        encoding="utf-8",
    )
    (task_dir / "environment" / "Dockerfile").write_text(
        "FROM python:3.11-slim\nRUN echo cf19179e8e2fd54c601378cec9e0d21bb12b6fb1\n",
        encoding="utf-8",
    )
    (task_dir / "solution" / "solve.sh").write_text("#!/bin/bash\n", encoding="utf-8", newline="\n")
    (task_dir / "solution" / "solution.patch").write_text("--- a/x\n+++ b/x\n", encoding="utf-8")
    (task_dir / "tests" / "test.sh").write_text("#!/bin/bash\n", encoding="utf-8", newline="\n")
    (task_dir / "tests" / "test_feat.py").write_text("def test_feat(): pass\n", encoding="utf-8")
    (task_dir / "tests" / "fail_to_pass.json").write_text(
        '{"tests": ["tests/test_feat.py::test_feat"]}\n', encoding="utf-8"
    )
    (task_dir / "tests" / "pass_to_pass.json").write_text(
        '{"tests": ["tests/test_basic.py"]}\n', encoding="utf-8"
    )


def _sample_generated() -> dict:
    return {
        "repository": "pallets/click",
        "mode": "gemini_api",
        "tasks": [
            {
                "task_id": f"task_{i:02d}",
                "title": f"Task title {i}",
                "description": f"Description {i}",
                "rationale": f"Rationale {i}",
                "requirements": [f"Req {i}"],
                "acceptance_criteria": [f"Criteria {i}"],
                "affected_files": ["src/click/core.py"],
                "tests_to_add": [f"test_feat_{i}"],
                "difficulty": "easy",
            }
            for i in range(1, 6)
        ],
    }


def _write_result_json(path: Path, agent: str, reward: float, errors: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "stats": {
                    "n_completed_trials": 1,
                    "n_errored_trials": errors,
                    "evals": {f"{agent}__adhoc": {"metrics": [{"mean": reward}]}},
                }
            }
        ),
        encoding="utf-8",
    )


class PipelineHarborVerificationTests(unittest.TestCase):
    def test_automatic_nop_and_oracle_verification_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            task_dir = tmp_path / "artifacts" / "tasks" / "task_01"
            _make_valid_package(task_dir)

            nop_json = tmp_path / "jobs" / "nop" / "result.json"
            oracle_json = tmp_path / "jobs" / "oracle" / "result.json"
            _write_result_json(nop_json, "nop", 0.0)
            _write_result_json(oracle_json, "oracle", 1.0)

            out_dir = tmp_path / "output"
            payload = {
                "lint": {"exit_code": 0, "findings": [], "passed": True, "stdout": "[]", "stderr": ""},
                "nop_exit_code": 0,
                "nop_stdout": "nop 0.0",
                "nop_stderr": "",
                "nop_reward": 0.0,
                "nop_errors": 0,
                "nop_completed_trials": 1,
                "nop_result_file": str(nop_json),
                "nop_error_reason": None,
                "oracle_exit_code": 0,
                "oracle_stdout": "oracle 1.0",
                "oracle_stderr": "",
                "oracle_reward": 1.0,
                "oracle_errors": 0,
                "oracle_completed_trials": 1,
                "oracle_result_file": str(oracle_json),
                "oracle_error_reason": None,
            }

            with (
                patch.object(pipeline, "OUTPUT_DIR", out_dir),
                patch.object(
                    pipeline,
                    "load_repository_context",
                    return_value={"project": {"repository": "pallets/click"}},
                ),
                patch.object(pipeline, "generate_task", return_value=_sample_generated()),
                patch.object(
                    pipeline,
                    "get_verified_base_commit",
                    return_value="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
                ),
                patch.object(pipeline, "generate_harbor_task_package", return_value=task_dir),
                patch.object(pipeline, "verify_harbor_package", return_value=payload),
            ):
                res = pipeline.run_task_generation(max_packages=1)

            pkg = res["harbor_packages"][0]
            self.assertTrue(pkg["validation"]["structure_valid"])
            self.assertTrue(pkg["validation"]["test_verified"])
            self.assertTrue(pkg["validation"]["is_valid"])
            self.assertEqual(pkg["harbor_verification"]["nop_reward"], 0.0)
            self.assertEqual(pkg["harbor_verification"]["oracle_reward"], 1.0)

            saved = json.loads((out_dir / "latest_tasks.json").read_text(encoding="utf-8"))
            self.assertTrue(saved["harbor_packages"][0]["validation"]["test_verified"])

    def test_missing_or_failed_nop_marks_test_verified_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            task_dir = tmp_path / "artifacts" / "tasks" / "task_01"
            _make_valid_package(task_dir)

            oracle_json = tmp_path / "jobs" / "oracle" / "result.json"
            _write_result_json(oracle_json, "oracle", 1.0)

            out_dir = tmp_path / "output"
            payload = {
                "lint": {"exit_code": 0, "findings": [], "passed": True, "stdout": "[]", "stderr": ""},
                "oracle_exit_code": 0,
                "oracle_stdout": "oracle 1.0",
                "oracle_stderr": "",
                "oracle_reward": 1.0,
                "oracle_errors": 0,
                "oracle_completed_trials": 1,
                "oracle_result_file": str(oracle_json),
                "oracle_error_reason": None,
            }

            with (
                patch.object(pipeline, "OUTPUT_DIR", out_dir),
                patch.object(
                    pipeline,
                    "load_repository_context",
                    return_value={"project": {"repository": "pallets/click"}},
                ),
                patch.object(pipeline, "generate_task", return_value=_sample_generated()),
                patch.object(
                    pipeline,
                    "get_verified_base_commit",
                    return_value="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
                ),
                patch.object(pipeline, "generate_harbor_task_package", return_value=task_dir),
                patch.object(pipeline, "verify_harbor_package", return_value=payload),
            ):
                res = pipeline.run_task_generation(max_packages=1)

            pkg = res["harbor_packages"][0]
            self.assertTrue(pkg["validation"]["structure_valid"])
            self.assertFalse(pkg["validation"]["test_verified"])
            self.assertFalse(pkg["validation"]["is_valid"])

    def test_failed_oracle_preserves_package_and_records_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            task_dir = tmp_path / "artifacts" / "tasks" / "task_01"
            _make_valid_package(task_dir)

            nop_json = tmp_path / "jobs" / "nop" / "result.json"
            oracle_json = tmp_path / "jobs" / "oracle" / "result.json"
            _write_result_json(nop_json, "nop", 0.0)
            _write_result_json(oracle_json, "oracle", 0.0)

            out_dir = tmp_path / "output"
            payload = {
                "lint": {"exit_code": 0, "findings": [], "passed": True, "stdout": "[]", "stderr": ""},
                "nop_exit_code": 0,
                "nop_stdout": "nop 0.0",
                "nop_stderr": "",
                "nop_reward": 0.0,
                "nop_errors": 0,
                "nop_completed_trials": 1,
                "nop_result_file": str(nop_json),
                "nop_error_reason": None,
                "oracle_exit_code": 0,
                "oracle_stdout": "1 failed",
                "oracle_stderr": "AssertionError",
                "oracle_reward": 0.0,
                "oracle_errors": 0,
                "oracle_completed_trials": 1,
                "oracle_result_file": str(oracle_json),
                "oracle_error_reason": "Harbor oracle reward was 0.0 (expected 1.0).",
            }

            with (
                patch.object(pipeline, "OUTPUT_DIR", out_dir),
                patch.object(
                    pipeline,
                    "load_repository_context",
                    return_value={"project": {"repository": "pallets/click"}},
                ),
                patch.object(pipeline, "generate_task", return_value=_sample_generated()),
                patch.object(
                    pipeline,
                    "get_verified_base_commit",
                    return_value="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
                ),
                patch.object(pipeline, "generate_harbor_task_package", return_value=task_dir),
                patch.object(pipeline, "verify_harbor_package", return_value=payload),
            ):
                res = pipeline.run_task_generation(max_packages=1)

            self.assertTrue(task_dir.is_dir())
            pkg = res["harbor_packages"][0]
            self.assertTrue(pkg["validation"]["structure_valid"])
            self.assertFalse(pkg["validation"]["test_verified"])
            self.assertFalse(pkg["validation"]["is_valid"])
            self.assertEqual(pkg["validation"]["verification_status"], "failed")


if __name__ == "__main__":
    unittest.main()
