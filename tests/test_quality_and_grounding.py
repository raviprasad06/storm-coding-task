import json
import unittest
from pathlib import Path

from generator.harbor_packager import (
    DEFAULT_REPO_DIR,
    _select_pass_to_pass_tests,
    _verify_and_build_patch,
)
from generator.prompt_builder import _build_api_grounding_summary
from generator.quality_checker import (
    check_task_quality,
    validate_harbor_task_package,
)


class QualityAndGroundingTests(unittest.TestCase):
    def test_api_grounding_includes_full_methods_and_export_boundaries(self) -> None:
        summary = _build_api_grounding_summary()
        self.assertIn("Top-level click.* exports", summary)
        self.assertIn("click.types.FuncParamType", summary)
        self.assertIn("click.types.IntParamType", summary)
        self.assertIn("render_finish(", summary)
        self.assertIn("write_paragraph(", summary)

    def test_termui_impl_and_info_dict_regression_selection(self) -> None:
        p2p = _select_pass_to_pass_tests(
            DEFAULT_REPO_DIR,
            ["src/click/_termui_impl.py"],
            task={"title": "ProgressBar render_finish", "description": "", "requirements": []},
        )
        self.assertIn("tests/test_termui.py", p2p)
        self.assertIn("tests/test_basic.py", p2p)

    def test_rejects_solution_edits_targeting_tests_directory(self) -> None:
        synthesis = {
            "test_file_name": "test_storm_guard_check.py",
            "test_code": "def test_guard():\n    assert False\n",
            "fail_to_pass": ["tests/test_storm_guard_check.py::test_guard"],
            "file_edits": [
                {
                    "path": "tests/test_basic.py",
                    "search": "x",
                    "replace": "y",
                }
            ],
        }
        with self.assertRaises(ValueError) as ctx:
            _verify_and_build_patch(
                repo_dir=DEFAULT_REPO_DIR,
                base_commit="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
                synthesis=synthesis,
                pass_to_pass=["tests/test_basic.py"],
                pytest_python="python",
            )
        self.assertIn("must not modify existing regression tests", str(ctx.exception))

    def test_existing_latest_tasks_and_task_01_remain_valid(self) -> None:
        base_dir = Path(__file__).resolve().parent.parent
        data = json.loads((base_dir / "output" / "latest_tasks.json").read_text(encoding="utf-8"))

        quality = check_task_quality(data["task_generation"])
        self.assertTrue(quality["is_valid"], quality)

        pkg_entry = data["harbor_packages"][0]
        pkg_val = validate_harbor_task_package(
            base_dir / "artifacts" / "tasks" / "task_01",
            expected_commit="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
            harbor_verification=pkg_entry["harbor_verification"],
        )
        self.assertTrue(pkg_val["structure_valid"], pkg_val)
        self.assertTrue(pkg_val["test_verified"], pkg_val)
        self.assertTrue(pkg_val["is_valid"], pkg_val)


if __name__ == "__main__":
    unittest.main()
