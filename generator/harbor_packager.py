import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from generator.task_generator import (
    GEMINI_MODEL,
    _generate_content_with_retry,
    get_gemini_client,
)

logger = logging.getLogger("storm.harbor_packager")

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_REPO_DIR = BASE_DIR / "repos" / "click"
DEFAULT_TASKS_DIR = BASE_DIR / "artifacts" / "tasks"

REPOSITORY_SLUG = "pallets/click"
REPOSITORY_URL = "https://github.com/pallets/click"
REPOSITORY_LICENSE = "BSD-3-Clause"

DEFAULT_FALLBACK_TESTS = (
    "tests/test_basic.py",
    "tests/test_commands.py",
    "tests/test_info_dict.py",
)

SOURCE_TO_TEST_HINTS: dict[str, tuple[str, ...]] = {
    "src/click/core.py": ("tests/test_commands.py", "tests/test_context.py"),
    "src/click/decorators.py": ("tests/test_command_decorators.py",),
    "src/click/exceptions.py": ("tests/test_exceptions/test_FileError.py",),
    "src/click/formatting.py": ("tests/test_formatting.py",),
    "src/click/parser.py": ("tests/test_parser.py",),
    "src/click/shell_completion.py": ("tests/test_shell_completion.py",),
    "src/click/termui.py": ("tests/test_termui.py",),
    "src/click/_termui_impl.py": ("tests/test_termui.py",),
    "src/click/testing.py": ("tests/test_testing.py",),
    "src/click/types.py": (
        "tests/test_types/test_ParamType.py",
        "tests/test_types/test_IntRange.py",
    ),
    "src/click/utils.py": ("tests/test_utils/test_format_filename.py",),
    "src/click/_compat.py": ("tests/test_compat.py",),
}


def _find_pytest_python() -> str:
    """Return a Python executable that has pytest installed."""
    candidates = [
        sys.executable,
        str(BASE_DIR / ".venv" / "Scripts" / "python.exe"),
        str(BASE_DIR / ".venv" / "bin" / "python"),
    ]
    for candidate in candidates:
        if not Path(candidate).exists() and candidate != sys.executable:
            continue
        try:
            proc = subprocess.run(
                [candidate, "-m", "pytest", "--version"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0:
                return candidate
        except OSError:
            continue
    raise RuntimeError(
        "No Python interpreter with pytest available was found for pre-flight verification."
    )


def get_verified_base_commit(repo_dir: Path, context: dict) -> str:
    """Verify the Click repository exists and return its recorded base commit."""
    if not repo_dir.exists() or not repo_dir.is_dir():
        raise FileNotFoundError(f"Click repository directory not found: {repo_dir}")

    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=True,
    )
    actual_commit = proc.stdout.strip()
    context_commit = str(context.get("git", {}).get("commit", "")).strip()

    if context_commit and actual_commit != context_commit:
        raise ValueError(
            f"Repository HEAD ({actual_commit}) does not match "
            f"repository_context.json commit ({context_commit})."
        )
    return actual_commit


def _select_pass_to_pass_tests(
    repo_dir: Path,
    affected_files: list[str],
    task: dict | None = None,
) -> list[str]:
    """Select existing Click regression test files verified to exist in repos/click."""
    selected: list[str] = []

    if task is not None:
        task_text = " ".join(
            [
                str(task.get("title", "")),
                str(task.get("description", "")),
                " ".join(str(r) for r in task.get("requirements", [])),
            ]
        )
        for test_file in sorted((repo_dir / "tests").rglob("test_*.py")):
            stem_name = test_file.stem.removeprefix("test_")
            if stem_name and len(stem_name) >= 3 and stem_name in task_text:
                rel_test = test_file.relative_to(repo_dir).as_posix()
                if rel_test not in selected:
                    selected.append(rel_test)

    for rel_src in affected_files:
        for candidate in SOURCE_TO_TEST_HINTS.get(rel_src, ()):
            if (repo_dir / candidate).is_file() and candidate not in selected:
                selected.append(candidate)

    for fallback in DEFAULT_FALLBACK_TESTS:
        if (repo_dir / fallback).is_file() and fallback not in selected:
            selected.append(fallback)

    if not selected:
        raise FileNotFoundError(
            f"Could not locate any regression test files inside {repo_dir / 'tests'}."
        )
    return selected[:4]


def _read_reference_context(
    repo_dir: Path,
    pass_to_pass: list[str],
    max_chars: int = 12000,
) -> dict[str, str]:
    """Read Click's __init__.py exports and relevant test files as read-only grounding."""
    refs: dict[str, str] = {}
    candidates = ["src/click/__init__.py", *pass_to_pass[:2]]
    for rel_path in candidates:
        target = repo_dir / rel_path
        if target.is_file():
            content = target.read_text(encoding="utf-8")
            if len(content) > max_chars:
                content = content[:max_chars] + "\n# ... [truncated] ...\n"
            refs[rel_path] = content
    return refs


def _read_affected_sources(
    repo_dir: Path,
    affected_files: list[str],
    max_chars_per_file: int = 160000,
) -> dict[str, str]:
    """Read verified affected files from repos/click for grounded Gemini synthesis."""
    sources: dict[str, str] = {}
    repo_root = repo_dir.resolve()
    for rel_path in affected_files:
        target = (repo_root / rel_path).resolve()
        if not target.is_relative_to(repo_root) or not target.is_file():
            raise FileNotFoundError(
                f"Affected file does not exist inside Click repository: {rel_path}"
            )
        content = target.read_text(encoding="utf-8")
        if len(content) > max_chars_per_file:
            content = (
                content[:max_chars_per_file]
                + "\n# ... [truncated due to file length] ...\n"
            )
        sources[rel_path] = content
    return sources


def _synthesize_patch_and_tests(
    task: dict,
    source_contents: dict[str, str],
    base_commit: str,
    pass_to_pass_candidates: list[str],
    client,
    reference_contents: dict[str, str] | None = None,
    feedback: str | None = None,
) -> dict:
    """Use Gemini to synthesize exact file edits and pytest feature tests."""
    system_prompt = """You are a senior Python maintainer for pallets/click creating a verified Harbor benchmark task.

You will receive a task specification and the exact source files from pallets/click at the verified base commit.
Produce:
1. `file_edits`: exact search-and-replace edits on the affected source file(s) implementing the task cleanly.
2. `test_file_name`: a single pytest filename (e.g., `test_storm_task_01.py`) that does NOT collide with existing files.
3. `test_code`: a complete, standalone pytest module testing ONLY the new behavior.
   - It MUST fail (AssertionError / TypeError / ValueError / AttributeError, NOT SyntaxError or ImportError) on the unmodified base commit.
   - It MUST pass once `file_edits` are applied.
   - Use standard Click imports (e.g., `import click`, `from click.testing import CliRunner`).
4. `fail_to_pass`: list of full pytest node IDs in `tests/<test_file_name>::<test_name>` format matching the functions in `test_code`.

Strict rules:
- Check the provided source code carefully: `test_code` MUST test the NEW behavior introduced by `file_edits` (such as a new keyword parameter, new helper method, new validation/error, or new return behavior) that is NOT present in the unmodified source code, so `fail_to_pass` MUST FAIL before `file_edits` and PASS after `file_edits`.
- Never write `test_code` that merely tests existing Click behavior.
- Every `search` string MUST match a verbatim, unique substring in the provided source file content (exact whitespace and indentation).
- Inspect class inheritance, MRO, and `__init__` chains carefully before adding attributes or overriding `convert()` / `__init__()`:
  - In Click (for example `IntRange(_NumberRangeBase, IntParamType)` and `FloatRange(_NumberRangeBase, FloatParamType)`), a mixin's `__init__` may NOT call `super().__init__()`, while its `convert()` DOES call `super().convert()`.
  - Therefore, whenever you add an instance attribute to a base class (such as `IntParamType`), ALWAYS also define a class-level default attribute on the class body (e.g., `min_value: int | None = None`) AND use `getattr(self, "attr", None)` or safe defaults so subclasses (`IntRange`, `count=True` options) and pre-constructed instances never raise `AttributeError`.
- Do not break any existing Click behavior or public APIs.
- Preserve Click's existing message formatting, localization (`_()`), and parameter-hint quoting verbatim:
  - In `BadParameter`, `_join_param_hints(param_hint)` leaves a `str` `param_hint` UNQUOTED (e.g., `BadParameter("msg", param_hint="foo")` produces `"Invalid value for foo: msg"` WITHOUT quotes around `foo`), while a list/sequence `param_hint=["foo"]` IS quoted (`"Invalid value for 'foo': msg"`). Formatting hooks like `format_fn` must wrap/transform the already-formatted message without altering or stripping quotes.
  - In `test_code`, if your assertion expects `'foo'` in quotes, pass `param_hint=["foo"]` or `param_hint="'foo'"` or a `click.Option(["--foo"])` parameter — NEVER pass bare string `param_hint="foo"` when asserting `'foo'` in quotes!
- In `test_code`, check `src/click/__init__.py` carefully: only symbols explicitly re-exported in `src/click/__init__.py` can be accessed as `click.<Symbol>`. Module-specific classes (such as `FuncParamType`, `IntParamType`, `FloatParamType`, `ProgressBar`) or private submodules (such as `click._termui_impl`) MUST be imported explicitly from their defining module (e.g., `from click.types import FuncParamType` or `import click._termui_impl`).
- NEVER use `pytest.skip()`, `@pytest.mark.skip`, or `@pytest.mark.skipif` in `test_code`. Every `fail_to_pass` test MUST run and FAIL on the unmodified base commit and PASS after `file_edits` on both Windows and Linux (use cross-platform mocks where needed).
- Preserve existing `to_info_dict()` return dictionaries unless the task explicitly requires modifying them, so `tests/test_info_dict.py` stays backwards-compatible.
- Keep `file_edits` focused, minimal, and backward-compatible.
- Return valid JSON matching the schema only."""

    sources_block = "\n\n".join(
        f"=== FILE: {path} ===\n```python\n{text}\n```"
        for path, text in source_contents.items()
    )
    refs_block = ""
    if reference_contents:
        refs_block = "\n\nRead-only reference files (exports & existing test conventions — do NOT edit these unless listed in affected_files):\n" + "\n\n".join(
            f"=== REFERENCE FILE: {path} ===\n```python\n{text}\n```"
            for path, text in reference_contents.items()
        )
    feedback_block = (
        f"\n\nPREVIOUS ATTEMPT FAILED VERIFICATION WITH:\n{feedback}\n"
        "Fix the search block, implementation, or test assertions so pre-patch fails and post-patch passes."
        if feedback
        else ""
    )

    user_prompt = f"""Task specification:
{json.dumps(task, indent=2)}

Base commit: {base_commit}
Existing regression tests that must continue to pass: {json.dumps(pass_to_pass_candidates)}

Source file contents from repos/click:
{sources_block}{refs_block}{feedback_block}
"""

    response_schema = {
        "type": "object",
        "properties": {
            "file_edits": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "search": {"type": "string"},
                        "replace": {"type": "string"},
                    },
                    "required": ["path", "search", "replace"],
                },
            },
            "test_file_name": {"type": "string"},
            "test_code": {"type": "string"},
            "fail_to_pass": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["file_edits", "test_file_name", "test_code", "fail_to_pass"],
    }

    response = _generate_content_with_retry(
        client,
        model=GEMINI_MODEL,
        contents=user_prompt,
        config={
            "system_instruction": system_prompt,
            "response_mime_type": "application/json",
            "response_json_schema": response_schema,
            "temperature": 0.2,
        },
    )
    if not response.text:
        raise RuntimeError("Gemini returned an empty response during Harbor synthesis.")
    return json.loads(response.text)


def _run_pytest(
    pytest_python: str,
    work_repo: Path,
    targets: list[str],
) -> subprocess.CompletedProcess[str]:
    """Run pytest against work_repo/src without modifying host Python packages."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(work_repo / "src")
    return subprocess.run(
        [pytest_python, "-m", "pytest", "-q", "--tb=short", *targets],
        cwd=work_repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _verify_and_build_patch(
    repo_dir: Path,
    base_commit: str,
    synthesis: dict,
    pass_to_pass: list[str],
    pytest_python: str,
) -> tuple[str, str, str, list[str]]:
    """Verify fail-before / pass-after semantics in an isolated temp clone and return patch."""
    test_file_name = Path(synthesis["test_file_name"]).name
    if not test_file_name.startswith("test_") or not test_file_name.endswith(".py"):
        raise ValueError(f"Invalid pytest filename: {test_file_name}")
    if (repo_dir / "tests" / test_file_name).exists():
        raise ValueError(
            f"Test filename collides with existing repo test: tests/{test_file_name}"
        )

    test_code = synthesis["test_code"].replace("\r\n", "\n")
    fail_to_pass = [str(item).strip() for item in synthesis["fail_to_pass"] if str(item).strip()]
    if not fail_to_pass:
        raise ValueError("fail_to_pass list cannot be empty.")

    expected_prefix = f"tests/{test_file_name}::"
    for node_id in fail_to_pass:
        if not node_id.startswith(expected_prefix):
            raise ValueError(
                f"fail_to_pass entry '{node_id}' must start with '{expected_prefix}'."
            )

    file_edits = synthesis.get("file_edits", [])
    if not file_edits:
        raise ValueError("file_edits cannot be empty.")

    for edit in file_edits:
        edit_path = Path(str(edit.get("path", ""))).as_posix().lstrip("./")
        if edit_path.startswith("tests/"):
            raise ValueError(
                f"Solution file_edits must not modify existing regression tests: {edit_path}"
            )

    with tempfile.TemporaryDirectory(prefix="storm_harbor_verify_") as tmp_dir:
        work_repo = Path(tmp_dir) / "click"
        subprocess.run(
            ["git", "clone", "--quiet", str(repo_dir), str(work_repo)],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", base_commit],
            cwd=work_repo,
            check=True,
            capture_output=True,
            text=True,
        )

        test_rel_path = Path("tests") / test_file_name
        (work_repo / test_rel_path).write_text(
            test_code, encoding="utf-8", newline="\n"
        )

        # 1. Verify fail_to_pass FAILS at base commit (returncode == 1 means test failure, not collection/import error)
        pre_f2p = _run_pytest(pytest_python, work_repo, fail_to_pass)
        if pre_f2p.returncode == 0:
            raise ValueError(
                "fail_to_pass tests unexpectedly PASSED on unmodified base commit:\n"
                + pre_f2p.stdout
            )
        if pre_f2p.returncode != 1:
            raise ValueError(
                f"fail_to_pass failed with pytest exit code {pre_f2p.returncode} "
                "(expected assertion/behavior failure exit code 1):\n"
                + pre_f2p.stdout
                + "\n"
                + pre_f2p.stderr
            )
        pre_output = f"{pre_f2p.stdout}\n{pre_f2p.stderr}"
        if (
            "ImportError:" in pre_output
            or "ModuleNotFoundError:" in pre_output
            or ("__init__.py" in pre_output and "AttributeError:" in pre_output)
        ):
            raise ValueError(
                "fail_to_pass failed due to an invalid Click import/export path on base commit:\n"
                + pre_output
            )

        # 2. Verify pass_to_pass PASSES at base commit
        pre_p2p = _run_pytest(pytest_python, work_repo, pass_to_pass)
        if pre_p2p.returncode != 0:
            raise ValueError(
                "pass_to_pass tests failed on base commit:\n"
                + pre_p2p.stdout
                + "\n"
                + pre_p2p.stderr
            )

        # 3. Apply exact search/replace edits and generate unified git diff
        for edit in file_edits:
            rel_file = edit["path"]
            target_file = (work_repo / rel_file).resolve()
            if not target_file.is_relative_to(work_repo.resolve()) or not target_file.is_file():
                raise ValueError(f"Edit target does not exist in repo: {rel_file}")
            original_text = target_file.read_text(encoding="utf-8")
            search_str = edit["search"]
            replace_str = edit["replace"]
            occurrences = original_text.count(search_str)
            if occurrences != 1:
                raise ValueError(
                    f"Search block in {rel_file} matched {occurrences} times (expected 1)."
                )
            updated_text = original_text.replace(search_str, replace_str, 1)
            target_file.write_text(updated_text, encoding="utf-8", newline="\n")

        diff_proc = subprocess.run(
            ["git", "diff"],
            cwd=work_repo,
            capture_output=True,
            text=True,
            check=True,
        )
        patch_text = diff_proc.stdout.replace("\r\n", "\n")
        if not patch_text.strip():
            raise ValueError("Generated solution.patch is empty.")

        # 4. Reset tracked files and verify patch applies cleanly via git apply
        subprocess.run(
            ["git", "checkout", "--", "."],
            cwd=work_repo,
            check=True,
            capture_output=True,
            text=True,
        )
        patch_file = Path(tmp_dir) / "solution.patch"
        patch_file.write_text(patch_text, encoding="utf-8", newline="\n")
        subprocess.run(
            ["git", "apply", str(patch_file)],
            cwd=work_repo,
            check=True,
            capture_output=True,
            text=True,
        )

        # 5. Verify both fail_to_pass and pass_to_pass PASS after patch
        post_all = _run_pytest(pytest_python, work_repo, fail_to_pass + pass_to_pass)
        if post_all.returncode != 0:
            raise ValueError(
                "Tests failed after applying solution.patch:\n"
                + post_all.stdout
                + "\n"
                + post_all.stderr
            )

    return patch_text, test_file_name, test_code, fail_to_pass


def _toml_str(value: str) -> str:
    """Serialize a Python string safely as a TOML basic string."""
    return json.dumps(value)


def _render_instruction_md(task: dict, base_commit: str) -> str:
    """Render instruction.md containing complete requirements without leaking solutions."""
    requirements = "\n".join(f"- {item}" for item in task["requirements"])
    acceptance = "\n".join(f"- {item}" for item in task["acceptance_criteria"])
    affected = "\n".join(f"- `{path}`" for path in task["affected_files"])

    return (
        f"# {task['title']}\n\n"
        f"- **Task ID**: `{task['task_id']}`\n"
        f"- **Repository**: `{REPOSITORY_SLUG}` ({REPOSITORY_URL})\n"
        f"- **Base Commit**: `{base_commit}`\n"
        f"- **Difficulty**: `{task['difficulty']}`\n\n"
        f"## Description\n\n{task['description']}\n\n"
        f"## Rationale\n\n{task['rationale']}\n\n"
        f"## Requirements\n\n{requirements}\n\n"
        f"## Acceptance Criteria\n\n{acceptance}\n\n"
        f"## Affected Files\n\n{affected}\n\n"
        f"## Environment Notes\n\n"
        f"- The `{REPOSITORY_SLUG}` repository is checked out at `/app` on commit `{base_commit}`.\n"
        f"- An editable installation of `click` and `pytest` are pre-installed in the environment.\n"
        f"- Implement the requested changes cleanly without breaking existing Click functionality.\n"
    )


def _extract_test_identifiers(raw_tests: object) -> list[str]:
    """Normalize a test manifest list and reject nested or non-string entries."""
    if isinstance(raw_tests, dict) and set(raw_tests.keys()) == {"tests"}:
        raw_tests = raw_tests["tests"]
    if not isinstance(raw_tests, list):
        raise ValueError("Test manifest 'tests' must be a flat list of test identifiers.")

    cleaned: list[str] = []
    for item in raw_tests:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(
                f"Test manifest entries must be non-empty strings, got: {type(item).__name__}"
            )
        val = item.strip()
        if val not in cleaned:
            cleaned.append(val)
    if not cleaned:
        raise ValueError("Test manifest 'tests' list cannot be empty.")
    return cleaned


def _artifact_paths_for_task(affected_files: list[str]) -> list[str]:
    """Return container paths to transfer from agent to separate verifier environment."""
    dirs: list[str] = []
    for rel_path in affected_files:
        parts = Path(rel_path).parts
        if not parts:
            continue
        top = parts[0]
        if top == ".git":
            continue
        container_path = f"/app/{top}" if len(parts) > 1 else f"/app/{rel_path}"
        if container_path not in dirs:
            dirs.append(container_path)
    if "/app/src" not in dirs:
        dirs.insert(0, "/app/src")
    return dirs


def _render_task_toml(task: dict, base_commit: str, release_tag: str) -> str:
    """Render Harbor 0.25.0 compliant task.toml with unique sections and separate verifier."""
    pkg_name = f"storm/{task['task_id'].replace('_', '-')}"
    affected_list = ", ".join(_toml_str(p) for p in task["affected_files"])
    artifact_list = ", ".join(
        _toml_str(p) for p in _artifact_paths_for_task(task["affected_files"])
    )
    return (
        'schema_version = "1.4"\n'
        f"artifacts = [{artifact_list}]\n\n"
        "[task]\n"
        f"name = {_toml_str(pkg_name)}\n"
        'version = "1.0.0"\n'
        f"description = {_toml_str(task['title'])}\n"
        'keywords = ["python", "click", "cli", "storm"]\n\n'
        "[metadata]\n"
        f"task_id = {_toml_str(task['task_id'])}\n"
        f"title = {_toml_str(task['title'])}\n"
        f"difficulty = {_toml_str(task['difficulty'])}\n"
        'category = "software_engineering"\n'
        f"repository = {_toml_str(REPOSITORY_SLUG)}\n"
        f"repository_url = {_toml_str(REPOSITORY_URL)}\n"
        f"base_commit = {_toml_str(base_commit)}\n"
        f"license = {_toml_str(REPOSITORY_LICENSE)}\n"
        f"release_tag = {_toml_str(release_tag)}\n"
        f"affected_files = [{affected_list}]\n\n"
        "[verifier]\n"
        "timeout_sec = 300.0\n"
        'environment_mode = "separate"\n\n'
        "[agent]\n"
        "timeout_sec = 600.0\n\n"
        "[environment]\n"
        "build_timeout_sec = 600.0\n"
        'os = "linux"\n'
    )


def _render_dockerfile(base_commit: str) -> str:
    """Render environment/Dockerfile pinned to the exact Click base commit."""
    return (
        "FROM python:3.11-slim\n\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends \\\n"
        "    git \\\n"
        "    patch \\\n"
        "    && rm -rf /var/lib/apt/lists/*\n\n"
        "WORKDIR /app\n\n"
        f"RUN git clone {REPOSITORY_URL}.git /app \\\n"
        f"    && git checkout {base_commit}\n\n"
        "RUN pip install --no-cache-dir flit_core==3.12.0 pytest==8.4.1 \\\n"
        "    && pip install --no-cache-dir --no-build-isolation -e .\n"
    )


def _render_solve_sh() -> str:
    """Render solution/solve.sh applying the verified solution patch."""
    return (
        "#!/bin/bash\n"
        "set -euo pipefail\n\n"
        "cd /app\n"
        "git apply /solution/solution.patch\n"
    )


def _render_test_sh(test_file_name: str) -> str:
    """Render tests/test.sh executing fail_to_pass and pass_to_pass suites."""
    return (
        "#!/bin/bash\n"
        "set -u\n\n"
        "mkdir -p /logs/verifier\n"
        "cd /app\n\n"
        f"cp /tests/{test_file_name} /app/tests/{test_file_name}\n\n"
        "python - <<'PY'\n"
        "import json\n"
        "import subprocess\n"
        "import sys\n"
        "from pathlib import Path\n\n"
        'fail_to_pass = json.loads(Path("/tests/fail_to_pass.json").read_text(encoding="utf-8")).get("tests", [])\n'
        'pass_to_pass = json.loads(Path("/tests/pass_to_pass.json").read_text(encoding="utf-8")).get("tests", [])\n\n'
        "if not fail_to_pass or not pass_to_pass:\n"
        '    Path("/logs/verifier/reward.txt").write_text("0\\n", encoding="utf-8")\n'
        "    sys.exit(0)\n\n"
        "all_tests = fail_to_pass + pass_to_pass\n"
        "proc = subprocess.run(\n"
        '    [sys.executable, "-m", "pytest", "-rA", *all_tests],\n'
        '    cwd="/app",\n'
        ")\n"
        'reward = "1" if proc.returncode == 0 else "0"\n'
        'Path("/logs/verifier/reward.txt").write_text(reward + "\\n", encoding="utf-8")\n'
        "sys.exit(0)\n"
        "PY\n"
    )


def generate_harbor_task_package(
    task: dict,
    context: dict,
    tasks_dir: Path | str | None = None,
    repo_dir: Path | str | None = None,
    client=None,
    max_attempts: int = 3,
) -> Path:
    """Generate and locally pre-verify a Harbor-compatible task package for one STORM task."""
    repo_path = Path(repo_dir) if repo_dir is not None else DEFAULT_REPO_DIR
    out_root = Path(tasks_dir) if tasks_dir is not None else DEFAULT_TASKS_DIR

    task_id = str(task.get("task_id", "")).strip()
    if not task_id:
        raise ValueError("Task is missing a valid 'task_id'.")

    base_commit = get_verified_base_commit(repo_path, context)
    release_tag = str(context.get("git", {}).get("release_tag") or "8.5.1")
    affected_files = list(task.get("affected_files", []))
    if not affected_files:
        raise ValueError(
            f"Task '{task_id}' must specify at least one verified affected file."
        )

    source_contents = _read_affected_sources(repo_path, affected_files)
    pass_to_pass = _select_pass_to_pass_tests(repo_path, affected_files, task=task)
    reference_contents = _read_reference_context(repo_path, pass_to_pass)
    pytest_python = _find_pytest_python()

    gemini_client = client or get_gemini_client()
    if gemini_client is None:
        raise RuntimeError(
            "Gemini API client unavailable; cannot synthesize Harbor solution and tests."
        )

    last_error: str | None = None
    verified_bundle: tuple[str, str, str, list[str]] | None = None

    for attempt in range(1, max_attempts + 1):
        logger.info(
            "Synthesizing Harbor solution & tests for %s (attempt %d/%d)...",
            task_id,
            attempt,
            max_attempts,
        )
        try:
            synthesis = _synthesize_patch_and_tests(
                task=task,
                source_contents=source_contents,
                base_commit=base_commit,
                pass_to_pass_candidates=pass_to_pass,
                client=gemini_client,
                reference_contents=reference_contents,
                feedback=last_error,
            )
            verified_bundle = _verify_and_build_patch(
                repo_dir=repo_path,
                base_commit=base_commit,
                synthesis=synthesis,
                pass_to_pass=pass_to_pass,
                pytest_python=pytest_python,
            )
            break
        except Exception as exc:
            last_error = str(exc)
            logger.warning(
                "Attempt %d/%d failed verification for %s: %s",
                attempt,
                max_attempts,
                task_id,
                last_error,
            )

    if verified_bundle is None:
        raise RuntimeError(
            f"Failed to synthesize a verified Harbor package for {task_id} "
            f"after {max_attempts} attempts. Last error: {last_error}"
        )

    patch_text, test_file_name, test_code, fail_to_pass = verified_bundle
    fail_to_pass = _extract_test_identifiers(fail_to_pass)
    pass_to_pass = _extract_test_identifiers(pass_to_pass)

    task_dir = out_root / task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)

    env_dir = task_dir / "environment"
    sol_dir = task_dir / "solution"
    tests_dir = task_dir / "tests"

    for directory in (env_dir, sol_dir, tests_dir):
        directory.mkdir(parents=True, exist_ok=True)

    (task_dir / "instruction.md").write_text(
        _render_instruction_md(task, base_commit), encoding="utf-8", newline="\n"
    )
    (task_dir / "task.toml").write_text(
        _render_task_toml(task, base_commit, release_tag), encoding="utf-8", newline="\n"
    )
    (env_dir / "Dockerfile").write_text(
        _render_dockerfile(base_commit), encoding="utf-8", newline="\n"
    )
    (sol_dir / "solution.patch").write_text(
        patch_text, encoding="utf-8", newline="\n"
    )
    (sol_dir / "solve.sh").write_text(
        _render_solve_sh(), encoding="utf-8", newline="\n"
    )
    (tests_dir / test_file_name).write_text(
        test_code, encoding="utf-8", newline="\n"
    )
    (tests_dir / "test.sh").write_text(
        _render_test_sh(test_file_name), encoding="utf-8", newline="\n"
    )
    (tests_dir / "fail_to_pass.json").write_text(
        json.dumps({"tests": fail_to_pass}, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (tests_dir / "pass_to_pass.json").write_text(
        json.dumps({"tests": pass_to_pass}, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    logger.info("Harbor task package written to %s", task_dir)
    return task_dir
