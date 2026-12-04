# STORM Pipeline Architecture

STORM (`storm-coding-task`) is structured as a modular, Python-only pipeline that converts a real open-source repository (`pallets/click` at commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) into verified, containerized Harbor benchmark tasks.

## End-to-End Flow

```text
  repos/click (pinned commit cf19179e...)
        │
        ▼
  1. analyzer/analyze_repo.py
     ├─ Collects git metadata, Python modules, AST classes/functions, and baseline pytest results
     └─ Outputs artifacts/repository_context.json
        │
        ▼
  2. generator/prompt_builder.py + generator/task_generator.py
     ├─ Builds AST-grounded API summaries & Click export boundaries
     ├─ Calls Gemini (gemini-2.5-flash) with strict JSON schema + exponential backoff
     └─ Produces 5 distinct tasks (easy / medium / hard)
        │
        ▼
  3. generator/quality_checker.py  (check_task_quality)
     ├─ Validates 9 specification checks (count=5, unique IDs/titles, valid difficulty, real affected_files)
     └─ Rejects hallucinated file paths or duplicate tasks
        │
        ▼
  4. generator/harbor_packager.py  (generate_harbor_task_package)
     ├─ Reads exact affected source files + read-only reference files (src/click/__init__.py, etc.)
     ├─ Synthesizes search/replace file_edits + standalone pytest feature test + fail_to_pass node IDs
     ├─ Runs local isolated git-clone pre-flight verification (up to 3 attempts with error feedback):
     │    • fail_to_pass MUST fail with exit code 1 (no ImportError/AttributeError/skip) on base commit
     │    • pass_to_pass MUST pass on base commit
     │    • git apply solution.patch MUST apply cleanly
     │    • fail_to_pass + pass_to_pass MUST pass post-patch
     └─ Writes Harbor package under artifacts/tasks/<task_id>/
        │
        ▼
  5. generator/pipeline.py  (verify_harbor_package) + Harbor CLI
     ├─ harbor lint artifacts/tasks/<task_id> --json   (0 findings required)
     ├─ harbor run -a nop -n 1                         (expected reward = 0.0, errors = 0, trials >= 1)
     └─ harbor run -a oracle -n 1                      (expected reward = 1.0, errors = 0, trials >= 1)
        │
        ▼
  6. generator/quality_checker.py  (validate_harbor_task_package)
     ├─ Separately tracks structure_valid, test_verified, verification_status, and is_valid
     └─ Persists full results & raw job result paths in output/latest_tasks.json
```

## Module Responsibilities

| Module | Responsibility |
| :--- | :--- |
| `config.py` | Shared paths, `RepoConfig`, environment loading via `python-dotenv`, directory initialization. |
| `main.py` | Workspace setup CLI entry point (`--check-setup`, `--repo`). |
| `analyzer/analyze_repo.py` | Git inspection, AST parsing of `repos/click`, and repository context generation. |
| `generator/prompt_builder.py` | Constructs grounded prompts with real Click API definitions and export rules. |
| `generator/task_generator.py` | Gemini API client initialization, retry/backoff (`429`/`500`/`502`/`503`/`504`), structured task generation. |
| `generator/quality_checker.py` | 9-point task specification validator (`check_task_quality`) and Harbor package/verification validator (`validate_harbor_task_package`). |
| `generator/harbor_packager.py` | Patch & test synthesis, isolated temp-clone pytest pre-verification, and Harbor package rendering (`task.toml`, `instruction.md`, `Dockerfile`, `solve.sh`, `test.sh`, manifests). |
| `generator/pipeline.py` | End-to-end orchestration, Harbor CLI invocation (`lint`, `nop`, `oracle`), result parsing, and `output/latest_tasks.json` persistence. |
| `tests/` | Unit tests for API grounding, Gemini retry/backoff, and Harbor NOP/Oracle verification (`test_quality_and_grounding.py`, `test_pipeline_oracle_verification.py`, `test_task_generator_retry.py`). |

## Generated Harbor Package Layout

Each verified task under `artifacts/tasks/<task_id>/` follows the Harbor specification:

```text
artifacts/tasks/<task_id>/
├── task.toml                  # Task metadata, timeouts, environment & verifier settings
├── instruction.md             # Problem description, requirements, acceptance criteria, base commit
├── environment/
│   └── Dockerfile             # python:3.11-slim + pinned pallets/click checkout + pytest
├── solution/
│   ├── solve.sh               # Applies /solution/solution.patch inside container
│   └── solution.patch         # Unified git diff verified against base commit
└── tests/
    ├── test.sh                # Executes fail_to_pass + pass_to_pass and writes /logs/verifier/reward.txt
    ├── test_*.py              # Standalone feature test module
    ├── fail_to_pass.json      # New feature test node IDs
    └── pass_to_pass.json      # Existing Click regression test files
```
