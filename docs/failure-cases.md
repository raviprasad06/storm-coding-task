# Documented Failure Cases & Fixes

This document records actual failure cases encountered during STORM development and verification on `pallets/click` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`), along with the root causes and implemented fixes.

---

## 1. Nonexistent / Unexported Symbol Reference (`FuncParamType`)
- **Symptom:** Generated feature tests imported or accessed `click.FuncParamType`, failing with `AttributeError: FuncParamType` in `src/click/__init__.py` (`__getattr__`), while `229` existing tests passed.
- **Root Cause:** `FuncParamType` exists in `src/click/types.py`, not as a top-level re-export in `src/click/__init__.py` (or tasks assumed APIs without inspecting the defining module).
- **Fix:**
  - Updated `generator/prompt_builder.py` to inject AST-extracted classes/methods and `src/click/__init__.py` export boundaries into task generation prompts.
  - Updated `generator/harbor_packager.py` to pass read-only reference files (`src/click/__init__.py`) and reject `fail_to_pass` tests that fail with `ImportError`, `ModuleNotFoundError`, or `AttributeError` in `__init__.py` during pre-flight verification.

---

## 2. Skipped `fail_to_pass` Test & Private Submodule Import (`task_04`)
- **Symptom:**
  - Attempt 1 failed with `AttributeError: _termui_impl` on `monkeypatch.setattr(click._termui_impl, ...)`.
  - Attempt 2 failed search-block matching in `src/click/_termui_impl.py`.
  - Attempt 3 exited `0` (`1 skipped in 0.06s`) on the unmodified base commit because Gemini emitted a skip marker for Windows.
- **Root Cause:** `click/__init__.py` does not re-export `_termui_impl`, and skipping a `fail_to_pass` test causes pytest to exit `0` on the unmodified base commit, violating fail-before-patch semantics.
- **Fix:**
  - Updated `_synthesize_patch_and_tests()` in `generator/harbor_packager.py` to forbid `pytest.skip()`, `@pytest.mark.skip`, and `@pytest.mark.skipif`, and to require explicit `import click._termui_impl`.
  - Clarified `task_04` requirements in `output/latest_tasks.json` to support `timeout: float | None = None` returning `""` via `msvcrt.kbhit()` (Windows) and `select.select()` (POSIX).
- **Verified Outcome:** `fail_to_pass` failed pre-patch (`1 failed in 0.25s`), `pass_to_pass` passed pre-patch (`476 passed, 25 skipped`), both passed post-patch (`477 passed, 25 skipped`), and Harbor passed (`nop=0.0`, `oracle=1.0`, `0` errors).

---

## 3. Missing Public Wrapper in `affected_files` (`task_05`)
- **Symptom:** `Tests failed after applying solution.patch`: `TypeError: progressbar() got an unexpected keyword argument 'finish_message'` (`1 failed, 509 passed, 24 skipped`).
- **Root Cause:** `task_05` originally listed only `src/click/_termui_impl.py` (`ProgressBar`), omitting `src/click/termui.py` where the public `click.progressbar()` wrapper is defined. Because `src/click/termui.py` was not in `affected_files`, `click.progressbar()` did not forward `finish_message` to `ProgressBar`.
- **Fix:** Added `src/click/termui.py` to `task_05`'s `affected_files` and requirements in `output/latest_tasks.json` so both `ProgressBar` and `click.progressbar()` (including `@t.overload` signatures) were updated.
- **Verified Outcome:** `fail_to_pass` failed pre-patch (`2 failed in 0.14s`), `pass_to_pass` passed pre-patch (`509 passed, 24 skipped`), both passed post-patch (`511 passed, 24 skipped`), and Harbor passed (`nop=0.0`, `oracle=1.0`, `0` errors).

---

## 4. Transient Gemini API `503` / `429` Errors
- **Symptom:** High-demand spikes returned HTTP `503` during synthesis.
- **Root Cause:** Upstream API capacity transients.
- **Fix:** `_generate_content_with_retry()` in `generator/task_generator.py` retries `429`, `500`, `502`, `503`, and `504` with exponential backoff (`2.0s`, `4.0s`, `8.0s`) and redacts API keys from any error output.
