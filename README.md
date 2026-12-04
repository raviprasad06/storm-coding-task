# STORM — Automated Coding Task Factory (`pallets/click`)

**STORM** (`storm-coding-task`) is a Python-based automated software engineering benchmark task generation, synthesis, and Harbor verification pipeline targeting **`pallets/click`** (pinned at commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).

All **5** generated benchmark tasks (`task_01`–`task_05`) have passed structural validation, `harbor lint`, local pytest pre-verification, and full Harbor Docker runtime verification (`nop` reward `0.0`, `oracle` reward `1.0`, `0` errors).

---

## Problem Statement

Evaluating coding agents on real-world repositories requires benchmark tasks that are:
1. **Grounded in real APIs** (no hallucinated classes or nonexistent symbols),
2. **Non-trivial feature implementations** (not simple bug fixes or rewordings),
3. **Verifiably fail-before / pass-after** (baseline `nop` fails, reference `oracle` passes without breaking existing regression tests), and
4. **Container-isolated** so evaluated agents only see `instruction.md` and the base repository.

STORM automates this end-to-end from AST repository analysis through Harbor Docker verification.

---

## Key Features

- **AST-Grounded Repository Analysis:** Extracts module structure, classes, functions, export boundaries (`src/click/__init__.py`), and baseline test telemetry from `repos/click`.
- **Gemini-Powered Task & Patch Synthesis:** Generates 5 distinct, repository-specific coding tasks (`gemini-2.5-flash`) with retry/backoff handling (`429`, `500`, `502`, `503`, `504`) and strict JSON schema validation.
- **Pre-Flight Pytest Verification:** Verifies every synthesized task in an isolated temporary clone at the pinned Click commit (`fail_to_pass` fails pre-patch, `pass_to_pass` passes pre-patch, and both pass post-patch).
- **Automated Harbor Packaging & Dual-Agent Verification:** Builds Harbor task packages (`task.toml`, `instruction.md`, `environment/Dockerfile`, `solution/solve.sh`, `solution/solution.patch`, `tests/test.sh`, `tests/*.py`, `fail_to_pass.json`, `pass_to_pass.json`) and executes `harbor lint`, `harbor run -a nop`, and `harbor run -a oracle`.
- **Hackathon Compliance:** Pure Python CLI & pipeline — no prohibited web/app frameworks (Django, Flask, FastAPI, React, Java, Kotlin).

---

## Technology Stack

- **Language & Runtime:** Python 3.11+ (`python-dotenv`, `pydantic`, `PyYAML`, `requests`, `pytest`)
- **LLM & SDK:** Google Gemini (`gemini-2.5-flash`) via `google-genai`
- **Target Foundation Repository:** `pallets/click` (pinned commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, release `8.5.1`)
- **Container & Benchmark Harness:** Docker + Harbor CLI (`0.25.0`, `nop` & `oracle` agents)

---

## Installation

### Prerequisites
- **Python 3.11+** (tested with Python 3.14.2 for pipeline execution and Python 3.11.9 in `.venv` for Click pytest pre-verification)
- **Git** and **Docker Desktop** (required for Harbor container builds and `nop`/`oracle` runs)
- **Harbor CLI** (`0.25.0`, installed in `.venv-harbor\Scripts\harbor.exe`)

### Setup

1. **Create and activate virtual environment / install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   pip install google-genai
   ```

2. **Install Click test dependencies (for local pre-verification):**
   ```powershell
   pip install -e .\repos\click
   ```

3. **Configure environment variables:**
   Copy `.env.example` to `.env` and add your Gemini API key:
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env`:
   ```env
   GEMINI_API_KEY=your_actual_gemini_api_key
   ```

---

## Execution

### 1. Analyze Target Repository
```powershell
python -m analyzer.analyze_repo
```
Writes repository context to `artifacts/repository_context.json` (and/or `output/repository_context.json`).

### 2. Run the Full STORM Pipeline
Generate tasks, validate quality, synthesize Harbor packages, and run Harbor `lint` + `nop` + `oracle` verification:
```powershell
python -m generator.pipeline --max-packages 5
```

### Useful Pipeline Flags
- `--from-existing`: Package tasks already saved in `output/latest_tasks.json` without regenerating tasks via Gemini.
- `--max-packages N`: Package and verify up to `N` tasks (default: `1`).
- `--skip-harbor`: Skip Harbor package creation.
- `--skip-verify`: Package tasks without running Harbor Docker verification.
- `--verify-existing`: Run Harbor `lint`, `nop`, and `oracle` on already-packaged tasks under `artifacts/tasks/` and update `output/latest_tasks.json`.

---

## Verification

### Run STORM Unit Tests
```powershell
python -m unittest tests\test_quality_and_grounding.py tests\test_pipeline_oracle_verification.py tests\test_task_generator_retry.py -v
```

### Run Quality Checker
```powershell
python -m generator.quality_checker
```

### Run Harbor Lint Manually
```powershell
.\.venv-harbor\Scripts\harbor.exe lint artifacts\tasks\task_01 --json
```

### Run Harbor NOP & Oracle Manually
```powershell
.\.venv-harbor\Scripts\harbor.exe run -p artifacts\tasks\task_01 -a nop -n 1 --job-name storm-task_01-verify-nop
.\.venv-harbor\Scripts\harbor.exe run -p artifacts\tasks\task_01 -a oracle -n 1 --job-name storm-task_01-verify-oracle
```

---

## Judge Reproduction & Result Inspection

1. **Inspect consolidated verification results (`output/latest_tasks.json`):**
   ```powershell
   python -c "import json; from pathlib import Path; d=json.loads(Path('output/latest_tasks.json').read_text(encoding='utf-8')); [print(p['task_id'], '| nop:', p['harbor_verification']['nop_reward'], '| oracle:', p['harbor_verification']['oracle_reward'], '| errors:', p['harbor_verification']['nop_errors'], p['harbor_verification']['oracle_errors'], '| valid:', p['validation']['is_valid']) for p in d['harbor_packages']]"
   ```
2. **Lint all five packaged Harbor tasks:**
   ```powershell
   foreach ($t in @('task_01','task_02','task_03','task_04','task_05')) { Write-Host $t; .\.venv-harbor\Scripts\harbor.exe lint "artifacts\tasks\$t" --json }
   ```
3. **Re-run Harbor verification across all five existing packages (requires Docker Desktop):**
   ```powershell
   python -m generator.pipeline --verify-existing --max-packages 5
   ```
4. **Re-run full end-to-end generation + packaging + verification (requires `GEMINI_API_KEY` and Docker Desktop):**
   ```powershell
   python -m generator.pipeline --max-packages 5
   ```

---

## Sample Outputs & Retained Artifacts

- **Consolidated Pipeline Output:** `output/latest_tasks.json` (contains all 5 generated task specs, 9/9 quality checks, and Harbor `nop`/`oracle` verification records).
- **Pre-Flight Verification Sample (`task_04`, `task_05`):** `output/task_04_05_preflight.json`.
- **Verified Harbor Task Packages:** `artifacts/tasks/task_01/` through `artifacts/tasks/task_05/`.
- **Raw Harbor Job Result JSONs:** `jobs/storm-task_*-verify-*/result.json`.

---

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Five-Task Validation Results](docs/validation-results.md)
- [Technical Explanation](docs/technical-explanation.md)
- [Failure Cases & Fixes](docs/failure-cases.md)
- [Walkthrough Demo Script](docs/demo-script.md)
