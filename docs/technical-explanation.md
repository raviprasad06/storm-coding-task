# Technical Explanation: Gemini Synthesis, Testing & Harbor Verification

## 1. Gemini Integration & Resilience
- **Model & SDK:** `generator/task_generator.py` uses `google-genai` (`gemini-2.5-flash`) with `response_mime_type: "application/json"` and `response_json_schema` so outputs conform to strict machine-readable schemas.
- **Credential Safety:** `GEMINI_API_KEY` is loaded from `.env` via `python-dotenv` (`config.py`) and never logged or written to output artifacts; error sanitization redacts any key material if an exception occurs.
- **Retry & Backoff:** `_generate_content_with_retry()` handles transient HTTP errors (`429`, `500`, `502`, `503`, `504`) with exponential backoff (`2.0s`, `4.0s`, `8.0s`), while failing fast on non-retryable client errors.

## 2. AST Grounding & Task Generation
- `analyzer/analyze_repo.py` parses `repos/click` using Python's `ast` module and records exact module paths, classes, functions, and git commit (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).
- `generator/prompt_builder.py` injects real API definitions and `src/click/__init__.py` export boundaries so Gemini only targets real classes, functions, and files.
- `generator/quality_checker.py` (`check_task_quality`) enforces 9 checks before packaging: valid input, exact 5-task count, required fields, non-empty fields, unique `task_id`s, unique titles, valid difficulty (`easy`/`medium`/`hard`), existing repository, and verified `affected_files`.

## 3. Patch & Test Synthesis (`generator/harbor_packager.py`)
- **Search-and-Replace Edits:** Instead of asking the LLM to hand-format raw unified diffs (which frequently break line numbers/hunk headers), `_synthesize_patch_and_tests()` asks Gemini for exact `{"path", "search", "replace"}` blocks against the verbatim source files from `repos/click`.
- **Unified Diff Generation:** `_verify_and_build_patch()` applies the edits in an isolated temporary clone of `repos/click` at the pinned base commit, runs `git diff` to produce `solution.patch`, resets tracked files, and verifies `git apply solution.patch` succeeds cleanly.
- **Regression Protection:** Edits targeting `tests/` are rejected outright (`Solution file_edits must not modify existing regression tests`), and `pass_to_pass` tests are selected from Click's real test suite (`SOURCE_TO_TEST_HINTS` + keyword matching).

## 4. Two-Stage Verification (Pre-Flight + Harbor Docker)
1. **Local Pre-Flight (`_verify_and_build_patch`, up to 3 attempts with feedback):**
   - `fail_to_pass` MUST fail with pytest exit code `1` on the unmodified base commit (rejecting `ImportError`, `ModuleNotFoundError`, `AttributeError` on `__init__.py`, or exit code `0` from skipped tests).
   - `pass_to_pass` MUST pass on the unmodified base commit.
   - Both `fail_to_pass` and `pass_to_pass` MUST pass after applying `solution.patch`.
2. **Harbor Runtime Verification (`generator/pipeline.py`):**
   - `harbor lint` must report `0` findings.
   - `harbor run -a nop -n 1` must complete at least `1` trial with `0` errors and reward `0.0`.
   - `harbor run -a oracle -n 1` must complete at least `1` trial with `0` errors and reward `1.0`.
   - `validate_harbor_task_package()` keeps `structure_valid`, `test_verified`, `verification_status`, and `is_valid` strictly separate; `is_valid` is `True` only when structure, lint, `nop`, and `oracle` all pass.

---

## 5. Known Failure Cases & Applied Fixes

1. **Nonexistent / Unexported Click Symbols (`FuncParamType` / `click._termui_impl`)**
   - *Symptom:* Tests referenced `click.FuncParamType` or `click._termui_impl` without importing the defining submodule, raising `AttributeError` in `src/click/__init__.py` (`__getattr__`).
   - *Fix:* Grounded prompts with `src/click/__init__.py` export boundaries and added explicit import instructions (`from click.types import ...`, `import click._termui_impl`) plus an `AttributeError` pre-flight guard.

2. **Skipped `fail_to_pass` Tests on Windows (`task_04`)**
   - *Symptom:* Gemini emitted `@pytest.mark.skipif` / `pytest.skip()` for terminal `getchar` tests on Windows, causing `fail_to_pass` to exit `0` (`1 skipped`) on the unmodified base commit.
   - *Fix:* Updated `_synthesize_patch_and_tests()` prompt rules to forbid `pytest.skip()` / `@pytest.mark.skip*` and clarified `task_04` requirements to support `timeout` via `msvcrt.kbhit()` (Windows) and `select.select()` (POSIX) with cross-platform mocks.

3. **Missing Public Wrapper in `affected_files` (`task_05`)**
   - *Symptom:* `task_05` originally listed only `src/click/_termui_impl.py` (`ProgressBar`), while tests called `click.progressbar(..., finish_message="Done!")` in `src/click/termui.py`, raising `TypeError: progressbar() got an unexpected keyword argument 'finish_message'`.
   - *Fix:* Added `src/click/termui.py` to `task_05`'s `affected_files` and requirements so both `ProgressBar` and `click.progressbar()` (including `@t.overload` signatures) were updated together.
