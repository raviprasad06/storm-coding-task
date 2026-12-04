import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from google.genai import errors as genai_errors

from generator import pipeline, task_generator
from generator.task_generator import GeminiGenerationError, generate_task


def _sample_tasks_payload() -> str:
    return json.dumps(
        {
            "tasks": [
                {
                    "task_id": f"task_{i:02d}",
                    "title": f"Task title {i}",
                    "description": f"Implement Click improvement {i}.",
                    "rationale": f"Improves Click behavior {i}.",
                    "requirements": [f"Update module {i}."],
                    "acceptance_criteria": [f"Behavior {i} passes."],
                    "affected_files": ["src/click/core.py"],
                    "tests_to_add": [f"test_feature_{i}"],
                    "difficulty": "easy",
                }
                for i in range(1, 6)
            ]
        }
    )


def _sample_context() -> dict:
    return {
        "project": {"repository": "pallets/click"},
        "source_analysis": [{"file": "src/click/core.py", "classes": [], "functions": []}],
        "test_analysis": [{"file": "tests/test_basic.py", "functions": []}],
    }


def _make_api_error(status_code: int, message: str = "Service Unavailable") -> Exception:
    if 500 <= status_code < 600:
        return genai_errors.ServerError(
            status_code,
            {"error": {"code": status_code, "message": message, "status": "UNAVAILABLE"}},
        )
    return genai_errors.ClientError(
        status_code,
        {"error": {"code": status_code, "message": message, "status": "RESOURCE_EXHAUSTED"}},
    )


class TaskGeneratorRetryTests(unittest.TestCase):
    def test_retries_transient_errors_with_exponential_backoff_and_succeeds(self) -> None:
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            _make_api_error(503, "Model overloaded"),
            _make_api_error(429, "Rate limit"),
            _make_api_error(504, "Gateway timeout"),
            SimpleNamespace(text=_sample_tasks_payload()),
        ]

        with (
            patch.object(task_generator, "get_gemini_client", return_value=mock_client),
            patch.object(task_generator.time, "sleep") as mock_sleep,
        ):
            result = generate_task(_sample_context(), max_attempts=4, backoff_base_seconds=2.0)

        self.assertEqual(result["mode"], "gemini_api")
        self.assertEqual(result["repository"], "pallets/click")
        self.assertEqual(len(result["tasks"]), 5)
        self.assertEqual(mock_client.models.generate_content.call_count, 4)
        self.assertEqual([call.args[0] for call in mock_sleep.call_args_list], [2.0, 4.0, 8.0])

    def test_retries_500_and_502_errors(self) -> None:
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            _make_api_error(500, "Internal error"),
            _make_api_error(502, "Bad gateway"),
            SimpleNamespace(text=_sample_tasks_payload()),
        ]

        with (
            patch.object(task_generator, "get_gemini_client", return_value=mock_client),
            patch.object(task_generator.time, "sleep") as mock_sleep,
        ):
            result = generate_task(_sample_context(), max_attempts=4, backoff_base_seconds=1.5)

        self.assertEqual(result["mode"], "gemini_api")
        self.assertEqual(mock_client.models.generate_content.call_count, 3)
        self.assertEqual([call.args[0] for call in mock_sleep.call_args_list], [1.5, 3.0])

    def test_exhausted_retries_raises_error_and_redacts_key(self) -> None:
        fake_key = "AIzaSyFakeSecretKey1234567890"
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = _make_api_error(
            503, f"Service unavailable for key {fake_key}"
        )

        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": fake_key}),
            patch.object(task_generator, "get_gemini_client", return_value=mock_client),
            patch.object(task_generator, "_generate_mock_tasks") as mock_fallback,
            patch.object(task_generator.time, "sleep") as mock_sleep,
        ):
            with self.assertRaises(GeminiGenerationError) as ctx:
                generate_task(_sample_context(), max_attempts=3, backoff_base_seconds=1.0)

        msg = str(ctx.exception)
        self.assertIn("failed after 3 attempts", msg)
        self.assertIn("503", msg)
        self.assertNotIn(fake_key, msg)
        self.assertIn("[REDACTED]", msg)
        self.assertEqual(mock_client.models.generate_content.call_count, 3)
        self.assertEqual([call.args[0] for call in mock_sleep.call_args_list], [1.0, 2.0])
        mock_fallback.assert_not_called()

    def test_non_retryable_error_fails_immediately_without_sleep(self) -> None:
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = _make_api_error(400, "Invalid argument")

        with (
            patch.object(task_generator, "get_gemini_client", return_value=mock_client),
            patch.object(task_generator.time, "sleep") as mock_sleep,
        ):
            with self.assertRaises(GeminiGenerationError) as ctx:
                generate_task(_sample_context(), max_attempts=4)

        self.assertIn("400", str(ctx.exception))
        self.assertEqual(mock_client.models.generate_content.call_count, 1)
        mock_sleep.assert_not_called()

    def test_pipeline_aborts_safely_on_generation_failure(self) -> None:
        with (
            patch.object(pipeline, "load_repository_context", return_value=_sample_context()),
            patch.object(
                pipeline,
                "generate_task",
                side_effect=GeminiGenerationError("HTTP 503 after retries"),
            ),
            patch.object(pipeline, "generate_harbor_task_package") as mock_packager,
            patch.object(Path, "write_text") as mock_write,
        ):
            with self.assertRaises(GeminiGenerationError):
                pipeline.run_task_generation(package_harbor=True, max_packages=1)

        mock_packager.assert_not_called()
        mock_write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
