
import argparse
import json
import logging
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from generator.harbor_packager import (
    DEFAULT_REPO_DIR,
    DEFAULT_TASKS_DIR,
    generate_harbor_task_package,
    get_verified_base_commit,
)
from generator.quality_checker import (
    check_task_quality,
    validate_harbor_task_package,
)
from generator.task_generator import generate_task

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "output"
CONTEXT_FILE = BASE_DIR / "artifacts" / "repository_context.json"

logger = logging.getLogger("storm.pipeline")


def _configure_logging() -> None:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )


def load_repository_context():
    if not CONTEXT_FILE.exists():
        raise FileNotFoundError(
            "Repository analysis not found. Run Member 1's analyzer first."
        )

    with open(CONTEXT_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def load_existing_tasks() -> dict:
    """Load previously generated tasks from output/latest_tasks.json."""
    output_path = OUTPUT_DIR / "latest_tasks.json"
    if not output_path.exists():
        raise FileNotFoundError(
            f"Existing generated tasks file not found: {output_path}"
        )
    with open(output_path, "r", encoding="utf-8") as file:
        data = json.load(file)
    task_generation = data.get("task_generation")
    if not isinstance(task_generation, dict):
        raise ValueError("output/latest_tasks.json is missing 'task_generation'.")
    return task_generation


def _find_harbor_executable() -> str:
    """Locate the Harbor CLI executable in .venv-harbor or PATH."""
    candidates = [
        BASE_DIR / ".venv-harbor" / "Scripts" / "harbor.exe",
        BASE_DIR / ".venv-harbor" / "bin" / "harbor",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("harbor")
    if found:
        return found
    raise FileNotFoundError(
        "Harbor CLI executable not found in .venv-harbor or PATH."
    )


def parse_harbor_result_file(result_file: Path) -> dict:
    """Parse a raw Harbor result.json file without modifying it."""
    if not result_file.is_file():
        raise FileNotFoundError(f"Harbor result.json not found: {result_file}")

    data = json.loads(result_file.read_text(encoding="utf-8"))
    stats = data.get("stats", {})
    n_errors = int(stats.get("n_errored_trials", 1))
    n_completed = int(stats.get("n_completed_trials", 0))
    evals = stats.get("evals", {})
    reward_mean: float | None = None
    for eval_entry in evals.values():
        metrics = eval_entry.get("metrics", [])
        if metrics and "mean" in metrics[0]:
            reward_mean = float(metrics[0]["mean"])
            break

    return {
        "reward": reward_mean,
        "errors": n_errors,
        "completed_trials": n_completed,
        "result_file": str(result_file),
    }


def _harbor_env() -> dict[str, str]:
    """Build environment with Docker Desktop CLI available on PATH."""
    env = os.environ.copy()
    docker_bin = Path(
        r"C:\Users\ASUS\AppData\Local\Programs\DockerDesktop\resources\bin"
    )
    if docker_bin.is_dir() and str(docker_bin) not in env.get("PATH", ""):
        env["PATH"] = f"{env.get('PATH', '')};{docker_bin}"
    return env


def _run_harbor_lint(harbor_exe: str, task_dir: Path) -> dict:
    """Run Harbor static linter on a generated task package."""
    cmd = [harbor_exe, "lint", str(task_dir), "--json"]
    proc = subprocess.run(
        cmd,
        cwd=BASE_DIR,
        env=_harbor_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    findings: list[dict] = []
    try:
        parsed = json.loads(proc.stdout or "[]")
        if isinstance(parsed, list):
            findings = parsed
    except json.JSONDecodeError:
        findings = []

    return {
        "exit_code": proc.returncode,
        "findings": findings,
        "passed": proc.returncode == 0 and len(findings) == 0,
        "stdout": (proc.stdout or "")[-2000:],
        "stderr": (proc.stderr or "")[-2000:],
    }


def _run_harbor_agent(
    harbor_exe: str,
    task_dir: Path,
    agent: str,
    job_name: str,
) -> dict:
    """Run Harbor evaluation for a single agent while preserving raw result.json files."""
    jobs_dir = BASE_DIR / "jobs"
    job_dir = jobs_dir / job_name
    if job_dir.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        job_name = f"{job_name}-{stamp}"
        job_dir = jobs_dir / job_name

    cmd = [
        harbor_exe,
        "run",
        "-p",
        str(task_dir),
        "-a",
        agent,
        "-e",
        "docker",
        "-o",
        str(jobs_dir),
        "--job-name",
        job_name,
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=BASE_DIR,
            env=_harbor_env(),
            capture_output=True,
            text=True,
            timeout=600,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "exit_code": -1,
            "stdout": (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else "",
            "stderr": (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else "",
            "reward": None,
            "errors": 1,
            "completed_trials": 0,
            "result_file": None,
            "error_reason": f"Harbor {agent} run timed out after 600s.",
        }

    stdout_tail = (proc.stdout or "")[-4000:]
    stderr_tail = (proc.stderr or "")[-4000:]
    result_file = job_dir / "result.json"

    if not result_file.is_file():
        return {
            "exit_code": proc.returncode,
            "stdout": stdout_tail,
            "stderr": stderr_tail,
            "reward": None,
            "errors": 1,
            "completed_trials": 0,
            "result_file": None,
            "error_reason": (
                f"Harbor {agent} run exited with code {proc.returncode} "
                f"and did not produce {result_file}."
            ),
        }

    parsed = parse_harbor_result_file(result_file)
    error_reason = None
    if proc.returncode != 0:
        error_reason = f"Harbor {agent} CLI exited with code {proc.returncode}."
    elif parsed["errors"] != 0:
        error_reason = f"Harbor {agent} reported {parsed['errors']} errored trial(s)."
    elif agent == "oracle" and parsed["reward"] != 1.0:
        error_reason = f"Harbor oracle reward was {parsed['reward']} (expected 1.0)."
    elif agent == "nop" and parsed["reward"] != 0.0:
        error_reason = f"Harbor nop reward was {parsed['reward']} (expected 0.0)."

    return {
        "exit_code": proc.returncode,
        "stdout": stdout_tail,
        "stderr": stderr_tail,
        "reward": parsed["reward"],
        "errors": parsed["errors"],
        "completed_trials": parsed["completed_trials"],
        "result_file": parsed["result_file"],
        "error_reason": error_reason,
    }


def verify_harbor_package(task_dir: Path, task_id: str) -> dict:
    """Execute Harbor lint, nop (baseline), and oracle evaluations for a packaged task."""
    harbor_exe = _find_harbor_executable()
    lint_res = _run_harbor_lint(harbor_exe, task_dir)
    logger.info(
        "Harbor lint for %s: passed=%s (exit=%s, findings=%d)",
        task_id,
        lint_res["passed"],
        lint_res["exit_code"],
        len(lint_res["findings"]),
    )
    nop_res = _run_harbor_agent(
        harbor_exe, task_dir, "nop", f"storm-{task_id}-verify-nop"
    )
    logger.info(
        "Harbor nop for %s: exit=%s, reward=%s, errors=%s, completed=%s, result_file=%s",
        task_id,
        nop_res["exit_code"],
        nop_res["reward"],
        nop_res["errors"],
        nop_res["completed_trials"],
        nop_res["result_file"],
    )
    oracle_res = _run_harbor_agent(
        harbor_exe, task_dir, "oracle", f"storm-{task_id}-verify-oracle"
    )
    logger.info(
        "Harbor oracle for %s: exit=%s, reward=%s, errors=%s, completed=%s, result_file=%s",
        task_id,
        oracle_res["exit_code"],
        oracle_res["reward"],
        oracle_res["errors"],
        oracle_res["completed_trials"],
        oracle_res["result_file"],
    )
    return {
        "lint": lint_res,
        "nop_exit_code": nop_res["exit_code"],
        "nop_stdout": nop_res["stdout"],
        "nop_stderr": nop_res["stderr"],
        "nop_reward": nop_res["reward"],
        "nop_errors": nop_res["errors"],
        "nop_completed_trials": nop_res["completed_trials"],
        "nop_result_file": nop_res["result_file"],
        "nop_error_reason": nop_res["error_reason"],
        "oracle_exit_code": oracle_res["exit_code"],
        "oracle_stdout": oracle_res["stdout"],
        "oracle_stderr": oracle_res["stderr"],
        "oracle_reward": oracle_res["reward"],
        "oracle_errors": oracle_res["errors"],
        "oracle_completed_trials": oracle_res["completed_trials"],
        "oracle_result_file": oracle_res["result_file"],
        "oracle_error_reason": oracle_res["error_reason"],
    }


def verify_existing_harbor_packages(max_packages: int = 1) -> dict:
    """Run Harbor verification on existing packaged tasks without modifying task files."""
    _configure_logging()
    print("\n========== STORM HARBOR VERIFICATION ==========")
    context = load_repository_context()
    output_path = OUTPUT_DIR / "latest_tasks.json"
    if not output_path.is_file():
        raise FileNotFoundError(
            f"Existing pipeline output not found: {output_path}"
        )

    result = json.loads(output_path.read_text(encoding="utf-8"))
    base_commit = get_verified_base_commit(DEFAULT_REPO_DIR, context)
    tasks = result.get("task_generation", {}).get("tasks", [])[:max_packages]
    harbor_packages: list[dict] = []

    for task in tasks:
        task_id = task["task_id"]
        task_dir = DEFAULT_TASKS_DIR / task_id
        print(f"Running Harbor nop & oracle verification for existing {task_id}...")
        harbor_verification = verify_harbor_package(
            task_dir=task_dir,
            task_id=task_id,
        )
        pkg_validation = validate_harbor_task_package(
            task_dir=task_dir,
            expected_commit=base_commit,
            repo_path=DEFAULT_REPO_DIR,
            harbor_verification=harbor_verification,
        )
        harbor_packages.append(
            {
                "task_id": task_id,
                "path": str(task_dir),
                "harbor_verification": harbor_verification,
                "validation": pkg_validation,
            }
        )

    result["harbor_packages"] = harbor_packages
    output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    for pkg in harbor_packages:
        val = pkg["validation"]
        hv = pkg["harbor_verification"]
        print(
            f"  - {pkg['task_id']}: structure_valid={val['structure_valid']}, "
            f"test_verified={val['test_verified']} ({val['verification_status']}), "
            f"valid={val['is_valid']} "
            f"[nop_reward={hv['nop_reward']}, oracle_reward={hv['oracle_reward']}]"
        )
        if not val["is_valid"]:
            raise RuntimeError(
                f"Harbor verification failed for {pkg['task_id']}: {val['issues']}"
            )

    print("Saved verification results to:", output_path)
    print("===============================================")
    return result


def run_task_generation(
    package_harbor: bool = True,
    max_packages: int = 1,
    from_existing: bool = False,
    verify_harbor: bool = True,
) -> dict:
    _configure_logging()
    print("\n========== STORM PIPELINE ==========")

    # Step 1: Load actual repository analysis
    context = load_repository_context()

    project = context.get("project", {})

    repository = project.get("repository")

    if repository != "pallets/click":
        raise ValueError(
            f"Unexpected repository: {repository}"
        )

    print("Repository:", repository)

    # Step 2: Load existing or generate five repository-specific tasks
    if from_existing:
        print("\nLoading existing generated tasks from output/latest_tasks.json...")
        generated = load_existing_tasks()
    else:
        print("\nGenerating five repository-specific tasks...")
        try:
            generated = generate_task(context)
        except Exception as exc:
            logger.error("Task generation failed; stopping pipeline safely: %s", exc)
            print(f"\n[ERROR] Task generation failed: {exc}")
            print("Harbor task packaging aborted safely; no tasks were written.")
            raise

    # Step 3: Validate all generated tasks
    print("\nChecking task quality...")

    quality = check_task_quality(generated)

    harbor_packages: list[dict] = []

    result = {
        "repository": repository,
        "task_generation": generated,
        "quality": quality,
        "harbor_packages": harbor_packages,
    }

    # Step 4: Save initial 5-task JSON result so JSON output is always preserved
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / "latest_tasks.json"
    output_path.write_text(
        json.dumps(result, indent=2),
        encoding="utf-8"
    )

    # Step 5: Package validated tasks into Harbor format (starting with 1 task by default)
    if package_harbor and max_packages > 0:
        if not quality["is_valid"]:
            logger.error(
                "Skipping Harbor packaging because task quality validation failed."
            )
        else:
            base_commit = get_verified_base_commit(DEFAULT_REPO_DIR, context)
            selected_tasks = generated.get("tasks", [])[:max_packages]
            print(
                f"\nPackaging {len(selected_tasks)} Harbor task(s) "
                f"into {DEFAULT_TASKS_DIR}..."
            )
            for task in selected_tasks:
                logger.info(
                    "Packaging %s (%s) affecting %s",
                    task["task_id"],
                    task["title"],
                    task["affected_files"],
                )
                task_dir = generate_harbor_task_package(
                    task=task,
                    context=context,
                    tasks_dir=DEFAULT_TASKS_DIR,
                    repo_dir=DEFAULT_REPO_DIR,
                )
                harbor_verification = None
                if verify_harbor:
                    print(f"Linting and running Harbor NOP + Oracle verification for {task['task_id']}...")
                    harbor_verification = verify_harbor_package(
                        task_dir=task_dir,
                        task_id=task["task_id"],
                    )
                pkg_validation = validate_harbor_task_package(
                    task_dir=task_dir,
                    expected_commit=base_commit,
                    repo_path=DEFAULT_REPO_DIR,
                    harbor_verification=harbor_verification,
                )
                harbor_packages.append(
                    {
                        "task_id": task["task_id"],
                        "path": str(task_dir),
                        "harbor_verification": harbor_verification,
                        "validation": pkg_validation,
                    }
                )
                output_path.write_text(
                    json.dumps(result, indent=2),
                    encoding="utf-8",
                )
                if not pkg_validation["structure_valid"]:
                    logger.error(
                        "Harbor package structure validation failed for %s: %s",
                        task["task_id"],
                        pkg_validation["issues"],
                    )
                elif verify_harbor and not pkg_validation["test_verified"]:
                    logger.error(
                        "Harbor verification failed for %s (package preserved at %s): %s",
                        task["task_id"],
                        task_dir,
                        pkg_validation["issues"],
                    )
                else:
                    logger.info(
                        "Task %s validation complete: structure_valid=%s, test_verified=%s, valid=%s",
                        task["task_id"],
                        pkg_validation["structure_valid"],
                        pkg_validation["test_verified"],
                        pkg_validation["is_valid"],
                    )

            output_path.write_text(
                json.dumps(result, indent=2),
                encoding="utf-8"
            )

    print("\n========== PIPELINE RESULTS ==========")
    print("Repository:", repository)
    print("Tasks generated:", len(generated.get("tasks", [])))
    print("Quality valid:", quality["is_valid"])

    if quality["issues"]:
        print("\nValidation issues:")
        for issue in quality["issues"]:
            print("-", issue)

    if harbor_packages:
        print("Harbor packages created:", len(harbor_packages))
        for pkg in harbor_packages:
            val = pkg["validation"]
            print(
                f"  - {pkg['task_id']}: structure_valid={val['structure_valid']}, "
                f"test_verified={val['test_verified']} ({val['verification_status']}), "
                f"valid={val['is_valid']} ({pkg['path']})"
            )

    print("\nSaved to:", output_path)
    print("======================================")

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the STORM task generation pipeline.")
    parser.add_argument(
        "--max-packages",
        type=int,
        default=1,
        help="Maximum number of validated tasks to package for Harbor (default: 1).",
    )
    parser.add_argument(
        "--skip-harbor",
        action="store_true",
        help="Skip Harbor task package creation.",
    )
    parser.add_argument(
        "--from-existing",
        action="store_true",
        help="Regenerate Harbor packages from output/latest_tasks.json without calling Gemini task generation.",
    )
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="Skip automatic Harbor Oracle verification after packaging.",
    )
    parser.add_argument(
        "--verify-harbor",
        action="store_true",
        help="(Default enabled) Run Harbor Oracle Docker verification after packaging.",
    )
    parser.add_argument(
        "--verify-existing",
        action="store_true",
        help="Verify existing packaged Harbor task(s) without modifying task files and update output/latest_tasks.json.",
    )
    args = parser.parse_args()
    if args.verify_existing:
        verify_existing_harbor_packages(max_packages=args.max_packages)
    else:
        run_task_generation(
            package_harbor=not args.skip_harbor,
            max_packages=args.max_packages,
            from_existing=args.from_existing,
            verify_harbor=not args.skip_verify,
        )
