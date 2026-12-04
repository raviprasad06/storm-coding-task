
import json
import logging
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai

from generator.prompt_builder import build_task_generation_prompt

logger = logging.getLogger("storm.task_generator")

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
DEFAULT_MAX_ATTEMPTS = 4
DEFAULT_BACKOFF_BASE_SECONDS = 2.0


class GeminiGenerationError(RuntimeError):
    """Raised when Gemini API task generation fails after retry handling."""


# Load environment variables
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.5-flash-lite"
)


# Connect to Gemini
def get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if not api_key:
        print("Gemini API key not found!")
        return None

    print("Gemini API key loaded!")
    return genai.Client(api_key=api_key)


# Offline mock generator
def _generate_mock_tasks(task_config: dict) -> dict:
    repository = task_config.get(
        "repository", "pallets/click"
    )

    tasks = []

    for number in range(1, 6):
        tasks.append({
            "task_id": f"task_{number:02d}",
            "title": f"Repository task {number}",
            "description": (
                f"Create a development task for {repository}. "
                "Replace this demonstration task with an AI-generated task."
            ),
            "rationale": "Offline demonstration only.",
            "requirements": [
                "Use the existing repository architecture."
            ],
            "acceptance_criteria": [
                "The implementation works correctly."
            ],
            "affected_files": [],
            "tests_to_add": [
                "Add appropriate pytest tests."
            ],
            "difficulty": task_config.get("difficulty", "easy")
        })

    return {
        "repository": repository,
        "tasks": tasks,
        "mode": "offline_mock"
    }


# Validate Gemini response
def validate_generated_tasks(data: dict) -> None:
    if not isinstance(data, dict):
        raise ValueError("Gemini response must be a JSON object.")

    tasks = data.get("tasks")

    if not isinstance(tasks, list) or len(tasks) != 5:
        raise ValueError("Gemini must generate exactly five tasks.")

    required_fields = [
        "task_id",
        "title",
        "description",
        "rationale",
        "requirements",
        "acceptance_criteria",
        "affected_files",
        "tests_to_add",
        "difficulty"
    ]

    task_ids = set()
    titles = set()

    for index, task in enumerate(tasks, start=1):
        if not isinstance(task, dict):
            raise ValueError(f"Task {index} is not a JSON object.")

        for field in required_fields:
            if field not in task:
                raise ValueError(
                    f"Task {index} is missing field: {field}"
                )

        for field in [
            "task_id",
            "title",
            "description",
            "rationale"
        ]:
            if not isinstance(task[field], str) or not task[field].strip():
                raise ValueError(
                    f"Task {index} has an invalid {field}."
                )

        for field in [
            "requirements",
            "acceptance_criteria",
            "affected_files",
            "tests_to_add"
        ]:
            if not isinstance(task[field], list):
                raise ValueError(
                    f"Task {index} field {field} must be a list."
                )

        if task["task_id"] in task_ids:
            raise ValueError("Duplicate task IDs detected.")

        if task["title"].strip().lower() in titles:
            raise ValueError("Duplicate task titles detected.")

        task_ids.add(task["task_id"])
        titles.add(task["title"].strip().lower())

        if task["difficulty"].lower() not in [
            "easy", "medium", "hard"
        ]:
            raise ValueError(
                f"Task {index} has an invalid difficulty."
            )


def _extract_http_status(error: Exception) -> int | None:
    """Extract an HTTP status code from a Gemini SDK or transport exception."""
    for attr in ("code", "status_code"):
        val = getattr(error, attr, None)
        if isinstance(val, int) and 100 <= val <= 599:
            return val

    response = getattr(error, "response", None)
    if response is not None:
        val = getattr(response, "status_code", None)
        if isinstance(val, int) and 100 <= val <= 599:
            return val

    match = re.search(r"\b([45]\d{2})\b", str(error))
    return int(match.group(1)) if match else None


def _is_retryable_error(error: Exception) -> bool:
    """Return True for transient Gemini API status codes or network timeouts."""
    status_code = _extract_http_status(error)
    if status_code is not None:
        return status_code in RETRYABLE_STATUS_CODES
    return isinstance(error, (TimeoutError, ConnectionError))


def _sanitize_error_message(error: Exception) -> str:
    """Format an exception message without ever exposing API keys."""
    raw = str(getattr(error, "message", None) or error)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        raw = raw.replace(api_key, "[REDACTED]")
    raw = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED]", raw)
    return raw


def _generate_content_with_retry(
    client,
    *,
    model: str,
    contents: str,
    config: dict,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    backoff_base_seconds: float = DEFAULT_BACKOFF_BASE_SECONDS,
):
    """Call Gemini generate_content with exponential backoff for transient errors."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1.")

    for attempt in range(1, max_attempts + 1):
        try:
            return client.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            status_code = _extract_http_status(exc)
            detail = _sanitize_error_message(exc)
            if not _is_retryable_error(exc):
                raise GeminiGenerationError(
                    f"Gemini API request failed (status={status_code}): {detail}"
                ) from exc

            if attempt >= max_attempts:
                raise GeminiGenerationError(
                    f"Gemini API task generation failed after {max_attempts} attempts "
                    f"(last status={status_code}): {detail}"
                ) from exc

            delay = backoff_base_seconds * (2 ** (attempt - 1))
            logger.warning(
                "Temporary Gemini API error (status=%s) on attempt %d/%d; retrying in %.1fs.",
                status_code,
                attempt,
                max_attempts,
                delay,
            )
            print(
                f"Temporary Gemini API error (HTTP {status_code or 'transient'}) "
                f"on attempt {attempt}/{max_attempts}. Retrying in {delay:.1f}s..."
            )
            time.sleep(delay)

    raise GeminiGenerationError("Gemini API task generation failed unexpectedly.")


# Main task generation function
def generate_task(
    task_config: dict | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    backoff_base_seconds: float = DEFAULT_BACKOFF_BASE_SECONDS,
) -> dict:

    if task_config is None:
        raise ValueError(
            "Repository analysis configuration is required."
        )

    # Build prompts from repository analysis
    system_prompt, user_prompt = build_task_generation_prompt(
        task_config
    )

    client = get_gemini_client()

    if client is None:
        return _generate_mock_tasks(task_config)

    print("Generating five coding tasks using Gemini AI...")

    # Required JSON structure
    response_schema = {
        "type": "object",
        "properties": {
            "tasks": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "rationale": {"type": "string"},
                        "requirements": {
                            "type": "array",
                            "items": {"type": "string"}
                        },
                        "acceptance_criteria": {
                            "type": "array",
                            "items": {"type": "string"}
                        },
                        "affected_files": {
                            "type": "array",
                            "items": {"type": "string"}
                        },
                        "tests_to_add": {
                            "type": "array",
                            "items": {"type": "string"}
                        },
                        "difficulty": {
                            "type": "string",
                            "enum": ["easy", "medium", "hard"]
                        }
                    },
                    "required": [
                        "task_id",
                        "title",
                        "description",
                        "rationale",
                        "requirements",
                        "acceptance_criteria",
                        "affected_files",
                        "tests_to_add",
                        "difficulty"
                    ]
                }
            }
        },
        "required": ["tasks"]
    }

    # Generate tasks using Gemini with exponential backoff on transient failures
    response = _generate_content_with_retry(
        client,
        model=GEMINI_MODEL,
        contents=user_prompt,
        config={
            "system_instruction": system_prompt,
            "response_mime_type": "application/json",
            "response_json_schema": response_schema,
            "temperature": 0.7,
        },
        max_attempts=max_attempts,
        backoff_base_seconds=backoff_base_seconds,
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    generated_data = json.loads(response.text)

    # Check generated response
    validate_generated_tasks(generated_data)

    return {
        "repository": task_config.get(
            "repository", "pallets/click"
        ),
        "tasks": generated_data["tasks"],
        "mode": "gemini_api"
    }


# Independent test
if __name__ == "__main__":

    context_file = BASE_DIR / "artifacts" / "repository_context.json"

    if not context_file.exists():
        raise FileNotFoundError(
            "Run the repository analyzer first."
        )

    with open(context_file, "r", encoding="utf-8") as file:
        repository_context = json.load(file)

    try:
        generated = generate_task(repository_context)

        print("\n========== STORM GENERATED TASKS ==========")
        print("Repository:", generated["repository"])
        print("Mode:", generated["mode"])
        print("Total tasks:", len(generated["tasks"]))

        for task in generated["tasks"]:
            print("\nTask ID:", task["task_id"])
            print("Title:", task["title"])
            print("Difficulty:", task["difficulty"])
            print("Description:", task["description"])

        print("\n============================================")

    except Exception as error:
        print("Task generation failed:", error)
        raise
