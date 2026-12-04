# STORM Walkthrough Demo Script (~3 Minutes)

## 1. Problem & Architecture (30s)
- **Talk track:** "STORM is an automated Python pipeline that turns a real repository—`pallets/click` pinned at commit `cf19179e`—into verified, containerized Harbor benchmark tasks without prohibited frameworks."
- **Show:** `docs/architecture.md` and `config.py` / `generator/pipeline.py`.

## 2. Inspecting Generated Tasks & Sample Outputs (45s)
- **Talk track:** "First, `analyzer/analyze_repo.py` parses `repos/click` with Python's `ast` module and records exact classes, functions, and export boundaries. Gemini then generates 5 distinct tasks, validated by `quality_checker.py` across 9 checks."
- **Run:**
  ```powershell
  python -m generator.quality_checker
  ```
- **Show:** `output/latest_tasks.json` (5 tasks: `task_01`–`task_05`, `easy`/`medium`/`hard`).

## 3. Pre-Flight & Harbor Packaging (45s)
- **Talk track:** "For each task, `harbor_packager.py` synthesizes exact search-and-replace edits and a standalone pytest feature test, then verifies in an isolated git clone that `fail_to_pass` fails pre-patch, `pass_to_pass` passes pre-patch, and both pass post-patch before emitting a Harbor package."
- **Show:** `artifacts/tasks/task_01/` (`task.toml`, `instruction.md`, `solution/solution.patch`, `tests/fail_to_pass.json`, `tests/pass_to_pass.json`).
- **Run:**
  ```powershell
  .\.venv-harbor\Scripts\harbor.exe lint artifacts\tasks\task_01 --json
  ```

## 4. Dual-Agent Harbor Verification Results (45s)
- **Talk track:** "Finally, `pipeline.py` runs both Harbor `nop` (expecting `0.0`) and `oracle` (expecting `1.0`) in Docker with zero errors, keeping `structure_valid`, `test_verified`, and `is_valid` strictly separate."
- **Run:**
  ```powershell
  python -c "import json; from pathlib import Path; d=json.loads(Path('output/latest_tasks.json').read_text()); print([(x['task_id'], x['harbor_verification']['nop_reward'], x['harbor_verification']['oracle_reward'], x['validation']['is_valid']) for x in d['harbor_packages']])"
  ```
- **Highlight:** All 5 tasks (`task_01`–`task_05`) report `nop=0.0`, `oracle=1.0`, `errors=0`, `is_valid=True`.

## 5. Unit Tests & Closing (15s)
- **Run:**
  ```powershell
  python -m unittest tests\test_quality_and_grounding.py tests\test_pipeline_oracle_verification.py tests\test_task_generator_retry.py -v
  ```
- **Talk track:** "12/12 unit tests pass, 5/5 Harbor tasks are verified, and all raw `result.json` evidence is preserved in `jobs/` and `output/latest_tasks.json`."
