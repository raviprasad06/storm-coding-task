
import ast
import json
import platform
import subprocess
import sys
from pathlib import Path

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPO = PROJECT_ROOT / "repos" / "click"
OUTPUT = PROJECT_ROOT / "output" / "repository_context.json"


def run_git(command):
    """Run a Git command inside the Click repository."""
    result = subprocess.run(
        ["git"] + command,
        cwd=REPO,
        capture_output=True,
        text=True
    )

    return result.stdout.strip() if result.returncode == 0 else None


def get_git_info():
    """Collect repository release and commit information."""
    return {
        "repository": "pallets/click",
        "release_tag": run_git(
            ["describe", "--tags", "--exact-match", "HEAD"]
        ),
        "commit": run_git(["rev-parse", "HEAD"]),
        "branch": run_git(["branch", "--show-current"]),
        "working_tree_status": run_git(["status", "--short"])
    }


def run_tests():
    """Run the existing pytest suite and record its result."""
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-ra",
                "--tb=short"
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
            timeout=600
        )

        test_output = result.stdout + "\n" + result.stderr

        return {
            "command": "python -m pytest -q -ra --tb=short",
            "exit_code": result.returncode,
            "status": "passed" if result.returncode == 0 else "failed",
            "output": test_output[-12000:]
        }

    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "error": "Pytest exceeded the 600-second limit."
        }


def scan_folder(folder):
    """Scan Python files and extract classes and functions."""
    results = []

    for file in sorted(folder.rglob("*.py")):

        try:
            source = file.read_text(encoding="utf-8")
            tree = ast.parse(source)

            classes = []
            functions = []

            for node in ast.walk(tree):

                if isinstance(node, ast.ClassDef):
                    classes.append({
                        "name": node.name,
                        "line": node.lineno
                    })

                elif isinstance(
                    node,
                    (ast.FunctionDef, ast.AsyncFunctionDef)
                ):
                    functions.append({
                        "name": node.name,
                        "line": node.lineno
                    })

            results.append({
                "file": file.relative_to(REPO).as_posix(),
                "lines": len(source.splitlines()),
                "classes": classes,
                "functions": functions,
                "docstring": ast.get_docstring(tree)
            })

        except (SyntaxError, UnicodeDecodeError) as error:

            results.append({
                "file": file.relative_to(REPO).as_posix(),
                "error": str(error)
            })

    return results


def get_project_configuration():
    """Read important project configuration files."""
    config_files = [
        "pyproject.toml",
        "README.rst",
        "README.md"
    ]

    configuration = {}

    for filename in config_files:
        path = REPO / filename

        if path.exists():
            configuration[filename] = path.read_text(
                encoding="utf-8",
                errors="replace"
            )[:15000]

    return configuration


def analyze_project():

    if not REPO.exists():
        raise FileNotFoundError(
            f"Click repository not found: {REPO}"
        )

    source_folder = REPO / "src" / "click"
    test_folder = REPO / "tests"

    if not source_folder.exists() or not test_folder.exists():
        raise FileNotFoundError(
            "Expected src/click or tests folder is missing."
        )

    print("Starting repository analysis...")

    print("1. Collecting Git information...")
    git_info = get_git_info()

    print("2. Scanning source files...")
    source_analysis = scan_folder(source_folder)

    print("3. Scanning test files...")
    test_analysis = scan_folder(test_folder)

    print("4. Running pytest...")
    test_results = run_tests()

    print("5. Reading project configuration...")
    configuration = get_project_configuration()

    context = {
        "project": {
            "name": "Click",
            "repository": "pallets/click",
            "description": "Python package for creating command-line interfaces."
        },

        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform()
        },

        "git": git_info,

        "statistics": {
            "source_python_files": len(source_analysis),
            "test_python_files": len(test_analysis),
            "total_classes": sum(
                len(item.get("classes", []))
                for item in source_analysis
            ),
            "total_source_functions": sum(
                len(item.get("functions", []))
                for item in source_analysis
            ),
            "total_test_functions": sum(
                len(item.get("functions", []))
                for item in test_analysis
            )
        },

        "test_results": test_results,

        "source_analysis": source_analysis,

        "test_analysis": test_analysis,

        "project_configuration": configuration
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    OUTPUT.write_text(
        json.dumps(context, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\nRepository analysis completed!")
    print(f"Source files: {len(source_analysis)}")
    print(f"Test files: {len(test_analysis)}")
    print(f"Pytest status: {test_results['status']}")
    print(f"JSON saved at: {OUTPUT}")


if __name__ == "__main__":
    analyze_project()
