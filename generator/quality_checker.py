
import json
import re
import tomllib
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_REPO_DIR = BASE_DIR / "repos" / "click"
REQUIRED_TASK_COUNT = 5

REQUIRED_FIELDS = (
    "task_id",
    "title",
    "description",
    "rationale",
    "requirements",
    "acceptance_criteria",
    "affected_files",
    "tests_to_add",
    "difficulty",
)
NON_EMPTY_STRING_FIELDS = ("task_id", "title", "description", "rationale")
NON_EMPTY_LIST_FIELDS = ("requirements", "acceptance_criteria", "tests_to_add")
LIST_FIELDS = ("requirements", "acceptance_criteria", "affected_files", "tests_to_add")
ALLOWED_DIFFICULTIES = frozenset({"easy", "medium", "hard"})


def _build_checks(
    *,
    valid_input: bool = False,
    exact_task_count: bool = False,
    required_fields: bool = False,
    non_empty_fields: bool = False,
    unique_task_ids: bool = False,
    unique_titles: bool = False,
    valid_difficulty: bool = False,
    repository_exists: bool = False,
    affected_files_exist: bool = False,
) -> dict[str, bool]:
    """Return a consistent dictionary of individual validation check results."""
    return {
        "valid_input": valid_input,
        "exact_task_count": exact_task_count,
        "required_fields": required_fields,
        "non_empty_fields": non_empty_fields,
        "unique_task_ids": unique_task_ids,
        "unique_titles": unique_titles,
        "valid_difficulty": valid_difficulty,
        "repository_exists": repository_exists,
        "affected_files_exist": affected_files_exist,
    }


def _validate_affected_file(
    file_path: object,
    task_index: int,
    repo_root: Path | None,
) -> str | None:
    """Validate that an affected file path resolves to an existing file inside repos/click."""
    if not isinstance(file_path, str) or not file_path.strip():
        return f"Task {task_index}: affected_files entries must be non-empty strings."

    raw_path = Path(file_path.strip())
    if raw_path.is_absolute():
        return (
            f"Task {task_index}: affected file '{file_path}' must be relative "
            "to the Click repository root."
        )

    if repo_root is None:
        return (
            f"Task {task_index}: cannot verify affected file '{file_path}' "
            "because the Click repository directory is missing."
        )

    resolved_target = (repo_root / raw_path).resolve()
    if not resolved_target.is_relative_to(repo_root):
        return (
            f"Task {task_index}: affected file '{file_path}' escapes the "
            "Click repository directory."
        )

    if not resolved_target.exists() or not resolved_target.is_file():
        return (
            f"Task {task_index}: affected file does not exist in Click "
            f"repository: '{file_path}'."
        )

    return None


def check_task_quality(
    result: dict,
    repo_path: Path | str | None = None,
) -> dict:
    """Validate a collection of five generated repository tasks."""
    issues: list[str] = []
    repo_dir = Path(repo_path) if repo_path is not None else DEFAULT_REPO_DIR
    repo_exists = repo_dir.exists() and repo_dir.is_dir()
    repo_root = repo_dir.resolve() if repo_exists else None

    if not isinstance(result, dict):
        issues.append("Result must be a dictionary.")
        checks = _build_checks(repository_exists=repo_exists)
        return {"is_valid": False, "issues": issues, "checks": checks}

    tasks = result.get("tasks")
    if not isinstance(tasks, list):
        issues.append("Missing or invalid tasks list.")
        checks = _build_checks(repository_exists=repo_exists)
        return {"is_valid": False, "issues": issues, "checks": checks}

    exact_task_count = len(tasks) == REQUIRED_TASK_COUNT
    if not exact_task_count:
        issues.append(
            f"Exactly {REQUIRED_TASK_COUNT} tasks must be generated "
            f"(found {len(tasks)})."
        )

    if not repo_exists:
        issues.append(f"Click repository directory not found: {repo_dir}")

    has_tasks = len(tasks) > 0
    required_fields_ok = has_tasks
    non_empty_fields_ok = has_tasks
    unique_task_ids_ok = has_tasks
    unique_titles_ok = has_tasks
    valid_difficulty_ok = has_tasks
    affected_files_ok = has_tasks and repo_exists

    seen_task_ids: set[str] = set()
    seen_titles: set[str] = set()

    for index, task in enumerate(tasks, start=1):
        if not isinstance(task, dict):
            issues.append(f"Task {index} must be a dictionary.")
            required_fields_ok = False
            non_empty_fields_ok = False
            unique_task_ids_ok = False
            unique_titles_ok = False
            valid_difficulty_ok = False
            affected_files_ok = False
            continue

        for field in REQUIRED_FIELDS:
            if field not in task:
                issues.append(f"Task {index}: missing field '{field}'.")
                required_fields_ok = False

        for field in NON_EMPTY_STRING_FIELDS:
            value = task.get(field)
            if not isinstance(value, str) or not value.strip():
                issues.append(f"Task {index}: invalid or empty '{field}'.")
                non_empty_fields_ok = False
                if field == "task_id":
                    unique_task_ids_ok = False
                elif field == "title":
                    unique_titles_ok = False

        for field in LIST_FIELDS:
            value = task.get(field)
            if not isinstance(value, list):
                issues.append(f"Task {index}: '{field}' must be a list.")
                if field == "affected_files":
                    affected_files_ok = False
                else:
                    non_empty_fields_ok = False
                continue

            if field in NON_EMPTY_LIST_FIELDS:
                if not value:
                    issues.append(f"Task {index}: '{field}' cannot be empty.")
                    non_empty_fields_ok = False
                else:
                    for item_index, item in enumerate(value, start=1):
                        if not isinstance(item, str) or not item.strip():
                            issues.append(
                                f"Task {index}: '{field}' entry {item_index} "
                                "must be a non-empty string."
                            )
                            non_empty_fields_ok = False

        task_id = task.get("task_id")
        if isinstance(task_id, str) and task_id.strip():
            normalized_id = task_id.strip()
            if normalized_id in seen_task_ids:
                issues.append(f"Duplicate task ID: {normalized_id}.")
                unique_task_ids_ok = False
            seen_task_ids.add(normalized_id)

        title = task.get("title")
        if isinstance(title, str) and title.strip():
            normalized_title = title.strip().lower()
            if normalized_title in seen_titles:
                issues.append(f"Duplicate task title: {title}.")
                unique_titles_ok = False
            seen_titles.add(normalized_title)

        difficulty = task.get("difficulty")
        if not isinstance(difficulty, str) or difficulty not in ALLOWED_DIFFICULTIES:
            issues.append(
                f"Task {index}: difficulty must be easy, medium, or hard."
            )
            valid_difficulty_ok = False

        affected_files = task.get("affected_files")
        if isinstance(affected_files, list):
            for file_path in affected_files:
                file_issue = _validate_affected_file(file_path, index, repo_root)
                if file_issue is not None:
                    issues.append(file_issue)
                    affected_files_ok = False

    checks = _build_checks(
        valid_input=True,
        exact_task_count=exact_task_count,
        required_fields=required_fields_ok,
        non_empty_fields=non_empty_fields_ok,
        unique_task_ids=unique_task_ids_ok,
        unique_titles=unique_titles_ok,
        valid_difficulty=valid_difficulty_ok,
        repository_exists=repo_exists,
        affected_files_exist=affected_files_ok,
    )

    is_valid = len(issues) == 0 and all(checks.values())

    return {
        "is_valid": is_valid,
        "issues": issues,
        "checks": checks,
    }


def _reject_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate JSON object keys during parsing."""
    obj: dict[str, object] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key detected: '{key}'.")
        obj[key] = value
    return obj


def _find_duplicate_toml_sections(toml_text: str) -> list[str]:
    """Detect duplicate TOML table section headers in raw text."""
    seen: set[str] = set()
    duplicates: list[str] = []
    section_pattern = re.compile(r"^\s*\[([^\[\]\r\n]+)\]\s*(?:#.*)?$")
    for line in toml_text.splitlines():
        match = section_pattern.match(line)
        if not match:
            continue
        section_name = match.group(1).strip()
        if section_name in seen and section_name not in duplicates:
            duplicates.append(section_name)
        seen.add(section_name)
    return duplicates


def _validate_test_json_file(
    json_path: Path,
    label: str,
    issues: list[str],
    repo_root: Path | None = None,
    require_existing_files: bool = False,
) -> bool:
    """Validate fail_to_pass.json or pass_to_pass.json structure and contents."""
    if not json_path.is_file():
        issues.append(f"Missing required test manifest: {label}")
        return False

    try:
        data = json.loads(
            json_path.read_text(encoding="utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        issues.append(f"Invalid JSON in {label}: {exc}")
        return False

    if not isinstance(data, dict):
        issues.append(f"{label} must contain a JSON object.")
        return False

    if set(data.keys()) != {"tests"}:
        issues.append(
            f"{label} must have a single top-level 'tests' key (found {sorted(data.keys())})."
        )
        return False

    tests = data.get("tests")
    if not isinstance(tests, list) or not tests:
        issues.append(f"{label} must contain a non-empty 'tests' list.")
        return False

    valid = True
    for idx, entry in enumerate(tests, start=1):
        if not isinstance(entry, str) or not entry.strip():
            issues.append(
                f"{label}: test entry {idx} must be a non-empty string (nested objects are invalid)."
            )
            valid = False
            continue

        if require_existing_files and repo_root is not None:
            rel_file = entry.split("::", 1)[0].strip()
            raw_path = Path(rel_file)
            if raw_path.is_absolute():
                issues.append(
                    f"{label}: test path '{rel_file}' must be relative to repository."
                )
                valid = False
                continue
            target = (repo_root / raw_path).resolve()
            if not target.is_relative_to(repo_root) or not target.is_file():
                issues.append(
                    f"{label}: referenced test file does not exist in Click repo: '{rel_file}'."
                )
                valid = False

    return valid


def validate_harbor_task_package(
    task_dir: Path | str,
    expected_commit: str | None = None,
    repo_path: Path | str | None = None,
    harbor_verification: dict | None = None,
) -> dict:
    """Strictly validate a generated Harbor-compatible task package directory.

    Separates static ``structure_valid`` from runtime ``test_verified`` so a
    package is never marked overall ``is_valid`` when Harbor tests fail or
    have not been verified.
    """
    package_dir = Path(task_dir)
    repo_dir = Path(repo_path) if repo_path is not None else DEFAULT_REPO_DIR
    repo_root = repo_dir.resolve() if repo_dir.exists() and repo_dir.is_dir() else None

    issues: list[str] = []
    checks: dict[str, bool] = {
        "task_dir_exists": False,
        "instruction_valid": False,
        "task_toml_valid": False,
        "dockerfile_valid": False,
        "solution_valid": False,
        "tests_valid": False,
        "fail_to_pass_valid": False,
        "pass_to_pass_valid": False,
        "harbor_tests_verified": False,
    }

    if not package_dir.exists() or not package_dir.is_dir():
        issues.append(f"Harbor task directory not found: {package_dir}")
        return {
            "is_valid": False,
            "structure_valid": False,
            "test_verified": False,
            "verification_status": "not_run",
            "issues": issues,
            "checks": checks,
        }

    checks["task_dir_exists"] = True

    # 1. instruction.md
    instruction_path = package_dir / "instruction.md"
    if not instruction_path.is_file() or not instruction_path.read_text(encoding="utf-8").strip():
        issues.append("instruction.md is missing or empty.")
    else:
        checks["instruction_valid"] = True

    # 2. task.toml
    toml_path = package_dir / "task.toml"
    recorded_commit = expected_commit
    if not toml_path.is_file():
        issues.append("task.toml is missing.")
    else:
        toml_text = toml_path.read_text(encoding="utf-8")
        dup_sections = _find_duplicate_toml_sections(toml_text)
        if dup_sections:
            issues.append(
                f"task.toml contains duplicate sections: {', '.join(dup_sections)}."
            )
        try:
            toml_data = tomllib.loads(toml_text)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            issues.append(f"task.toml has invalid TOML syntax: {exc}")
            toml_data = None

        if isinstance(toml_data, dict):
            toml_ok = not dup_sections
            for section in ("task", "metadata", "verifier", "agent", "environment"):
                if not isinstance(toml_data.get(section), dict):
                    issues.append(f"task.toml is missing [{section}] section.")
                    toml_ok = False

            verifier = toml_data.get("verifier", {})
            if isinstance(verifier, dict):
                if verifier.get("environment_mode") != "separate":
                    issues.append(
                        "task.toml [verifier].environment_mode must be 'separate'."
                    )
                    toml_ok = False

            metadata = toml_data.get("metadata", {})
            if isinstance(metadata, dict):
                for key in (
                    "task_id",
                    "title",
                    "difficulty",
                    "repository",
                    "repository_url",
                    "base_commit",
                    "license",
                    "release_tag",
                ):
                    val = metadata.get(key)
                    if not isinstance(val, str) or not val.strip():
                        issues.append(f"task.toml [metadata] missing or empty '{key}'.")
                        toml_ok = False

                affected = metadata.get("affected_files")
                if not isinstance(affected, list) or not affected:
                    issues.append(
                        "task.toml [metadata] missing or empty 'affected_files' list."
                    )
                    toml_ok = False

                if metadata.get("difficulty") not in ALLOWED_DIFFICULTIES:
                    issues.append(
                        "task.toml [metadata].difficulty must be easy, medium, or hard."
                    )
                    toml_ok = False

                toml_commit = metadata.get("base_commit")
                if expected_commit and toml_commit != expected_commit:
                    issues.append(
                        f"task.toml base_commit ({toml_commit}) does not match "
                        f"expected commit ({expected_commit})."
                    )
                    toml_ok = False
                elif isinstance(toml_commit, str) and toml_commit.strip():
                    recorded_commit = toml_commit.strip()

            checks["task_toml_valid"] = toml_ok

    # 3. environment/Dockerfile
    dockerfile_path = package_dir / "environment" / "Dockerfile"
    if not dockerfile_path.is_file():
        issues.append("environment/Dockerfile is missing.")
    else:
        dockerfile_text = dockerfile_path.read_text(encoding="utf-8")
        docker_ok = bool(dockerfile_text.strip()) and "FROM " in dockerfile_text
        if not docker_ok:
            issues.append("environment/Dockerfile is empty or missing FROM instruction.")
        if recorded_commit and recorded_commit not in dockerfile_text:
            issues.append(
                f"environment/Dockerfile does not pin base commit {recorded_commit}."
            )
            docker_ok = False
        checks["dockerfile_valid"] = docker_ok

    # 4. solution/
    solution_dir = package_dir / "solution"
    solve_sh = solution_dir / "solve.sh"
    patch_file = solution_dir / "solution.patch"
    solution_ok = True
    if not solution_dir.is_dir():
        issues.append("solution/ directory is missing.")
        solution_ok = False
    else:
        if not solve_sh.is_file():
            issues.append("solution/solve.sh is missing.")
            solution_ok = False
        else:
            solve_bytes = solve_sh.read_bytes()
            if not solve_bytes.strip():
                issues.append("solution/solve.sh cannot be empty.")
                solution_ok = False
            if b"\r\n" in solve_bytes:
                issues.append("solution/solve.sh must use LF line endings.")
                solution_ok = False

        if not patch_file.is_file():
            issues.append("solution/solution.patch is missing.")
            solution_ok = False
        else:
            patch_text = patch_file.read_text(encoding="utf-8")
            if not patch_text.strip() or ("--- " not in patch_text and "diff --git" not in patch_text):
                issues.append("solution/solution.patch is empty or not a valid unified diff.")
                solution_ok = False
    checks["solution_valid"] = solution_ok

    # 5. tests/
    tests_dir = package_dir / "tests"
    test_sh = tests_dir / "test.sh"
    tests_ok = True
    if not tests_dir.is_dir():
        issues.append("tests/ directory is missing.")
        tests_ok = False
    else:
        if not test_sh.is_file():
            issues.append("tests/test.sh is missing.")
            tests_ok = False
        else:
            test_sh_bytes = test_sh.read_bytes()
            if not test_sh_bytes.strip():
                issues.append("tests/test.sh cannot be empty.")
                tests_ok = False
            if b"\r\n" in test_sh_bytes:
                issues.append("tests/test.sh must use LF line endings.")
                tests_ok = False

        if not list(tests_dir.glob("test_*.py")):
            issues.append("tests/ must contain at least one pytest feature test file (test_*.py).")
            tests_ok = False
    checks["tests_valid"] = tests_ok

    checks["fail_to_pass_valid"] = _validate_test_json_file(
        tests_dir / "fail_to_pass.json",
        "tests/fail_to_pass.json",
        issues,
    )
    checks["pass_to_pass_valid"] = _validate_test_json_file(
        tests_dir / "pass_to_pass.json",
        "tests/pass_to_pass.json",
        issues,
        repo_root=repo_root,
        require_existing_files=repo_root is not None,
    )

    structure_checks = (
        "task_dir_exists",
        "instruction_valid",
        "task_toml_valid",
        "dockerfile_valid",
        "solution_valid",
        "tests_valid",
        "fail_to_pass_valid",
        "pass_to_pass_valid",
    )
    structure_valid = len(issues) == 0 and all(checks[k] for k in structure_checks)

    test_verified = False
    verification_status = "not_run"

    if harbor_verification is not None:
        lint_info = harbor_verification.get("lint")
        lint_ok = True
        if lint_info is not None:
            lint_ok = bool(isinstance(lint_info, dict) and lint_info.get("passed") is True)
            if not lint_ok:
                issues.append(
                    "Harbor lint check failed: "
                    f"exit_code={lint_info.get('exit_code') if isinstance(lint_info, dict) else None}, "
                    f"findings={lint_info.get('findings') if isinstance(lint_info, dict) else lint_info}."
                )

        nop_completed = harbor_verification.get("nop_completed_trials")
        nop_result_file = harbor_verification.get("nop_result_file")
        nop_exit_code = harbor_verification.get("nop_exit_code")
        nop_error_reason = harbor_verification.get("nop_error_reason")
        nop_file_ok = bool(nop_result_file) and Path(str(nop_result_file)).is_file()
        nop_exit_ok = nop_exit_code is None or int(nop_exit_code) == 0
        nop_ok = (
            not nop_error_reason
            and nop_exit_ok
            and harbor_verification.get("nop_errors") == 0
            and harbor_verification.get("nop_reward") == 0.0
            and isinstance(nop_completed, int)
            and nop_completed >= 1
            and nop_file_ok
        )
        if not nop_ok:
            reason = (
                nop_error_reason
                or f"exit_code={nop_exit_code}, reward={harbor_verification.get('nop_reward')}, errors={harbor_verification.get('nop_errors')}, completed_trials={nop_completed}"
            )
            issues.append(f"Harbor baseline (nop) verification failed: {reason}.")

        oracle_completed = harbor_verification.get("oracle_completed_trials")
        oracle_result_file = harbor_verification.get("oracle_result_file")
        oracle_exit_code = harbor_verification.get("oracle_exit_code")
        oracle_error_reason = harbor_verification.get("oracle_error_reason")

        oracle_file_ok = (
            bool(oracle_result_file)
            and Path(str(oracle_result_file)).is_file()
        )
        oracle_exit_ok = oracle_exit_code is None or int(oracle_exit_code) == 0
        oracle_ok = (
            not oracle_error_reason
            and oracle_exit_ok
            and harbor_verification.get("oracle_errors") == 0
            and harbor_verification.get("oracle_reward") == 1.0
            and isinstance(oracle_completed, int)
            and oracle_completed >= 1
            and oracle_file_ok
        )
        if not oracle_ok:
            reason = (
                oracle_error_reason
                or f"exit_code={oracle_exit_code}, reward={harbor_verification.get('oracle_reward')}, errors={harbor_verification.get('oracle_errors')}, completed_trials={oracle_completed}"
            )
            issues.append(f"Harbor oracle verification failed: {reason}.")

        test_verified = lint_ok and nop_ok and oracle_ok
        verification_status = "passed" if test_verified else "failed"
        checks["harbor_tests_verified"] = test_verified

    is_valid = structure_valid and test_verified and len(issues) == 0
    return {
        "is_valid": is_valid,
        "structure_valid": structure_valid,
        "test_verified": test_verified,
        "verification_status": verification_status,
        "issues": issues,
        "checks": checks,
    }


if __name__ == "__main__":
    sample_good = {
        "tasks": [
            {
                "task_id": f"task_{i:02d}",
                "title": f"Click task {i}",
                "description": "Implement a feature in Click.",
                "rationale": "Improves command-line functionality.",
                "requirements": ["Use existing Click architecture."],
                "acceptance_criteria": ["Feature works correctly."],
                "affected_files": ["src/click/core.py"],
                "tests_to_add": ["Add pytest coverage."],
                "difficulty": "easy",
            }
            for i in range(1, 6)
        ]
    }

    print("Good result:", check_task_quality(sample_good))
