import ast
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CLICK_SRC = BASE_DIR / "repos" / "click" / "src" / "click"


def _extract_top_level_exports(init_file: Path) -> set[str]:
    """Extract symbols re-exported at top-level click.__init__."""
    if not init_file.is_file():
        return set()
    try:
        tree = ast.parse(init_file.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return set()

    exports: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                exports.add(alias.asname or alias.name)
    return exports


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Format a compact Python function/method signature from AST."""
    parts = [arg.arg for arg in node.args.posonlyargs]
    if node.args.posonlyargs:
        parts.append("/")
    parts.extend(arg.arg for arg in node.args.args)
    if node.args.vararg:
        parts.append(f"*{node.args.vararg.arg}")
    elif node.args.kwonlyargs:
        parts.append("*")
    parts.extend(arg.arg for arg in node.args.kwonlyargs)
    if node.args.kwarg:
        parts.append(f"**{node.args.kwarg.arg}")
    return f"{node.name}({', '.join(parts)})"


def _build_api_grounding_summary(click_src_dir: Path | None = None) -> str:
    """Build a compact AST-verified summary of Click exports, classes, and signatures."""
    src_dir = click_src_dir or DEFAULT_CLICK_SRC
    if not src_dir.is_dir():
        return ""

    exports = _extract_top_level_exports(src_dir / "__init__.py")
    lines = [
        f"Top-level click.* exports ({len(exports)}): {', '.join(sorted(exports))}",
        "Note: Symbols NOT listed above must be imported from their defining submodule "
        "(for example, click.types.FuncParamType or click.types.IntParamType).",
        "",
        "Module API signatures:",
    ]

    for py_file in sorted(src_dir.glob("*.py")):
        if py_file.name == "__init__.py":
            continue
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue

        rel_file = f"src/click/{py_file.name}"
        module_name = f"click.{py_file.stem}"
        module_entries: list[str] = []

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases = [ast.unparse(b) for b in node.bases]
                base_str = f"({', '.join(bases)})" if bases else ""
                access = (
                    f"click.{node.name}"
                    if node.name in exports
                    else f"{module_name}.{node.name}"
                )
                methods = [
                    _format_signature(item)
                    for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and (not item.name.startswith("_") or item.name == "__init__")
                ]
                method_str = "; ".join(methods[:25])
                module_entries.append(
                    f"  class {node.name}{base_str} [{access}]: {method_str}"
                )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                access = (
                    f"click.{node.name}"
                    if node.name in exports
                    else f"{module_name}.{node.name}"
                )
                module_entries.append(f"  def {_format_signature(node)} [{access}]")

        if module_entries:
            lines.append(f"- {rel_file}:")
            lines.extend(module_entries)

    return "\n".join(lines)


def build_task_generation_prompt(repository_analysis):
    """
    Creates an AI prompt using repository analysis
    received from Member 1.
    """

    if not isinstance(repository_analysis, dict):
        raise TypeError("Repository analysis must be a dictionary.")

    if not repository_analysis:
        raise ValueError("Repository analysis cannot be empty.")

    api_grounding = _build_api_grounding_summary()

    system_prompt = """
You are an expert Python software engineering task generator.

Your job is to create realistic software development tasks
based ONLY on the repository analysis and verified API signatures provided.

Rules:
1. Generate exactly 5 tasks.
2. Every task must be unique.
3. Do not generate duplicate or similar tasks.
4. Do not invent missing features or files.
5. Tasks must be technically feasible.
6. Tasks must be clear and implementable.
7. Use evidence from the repository analysis and verified API signatures.
8. Return valid JSON only.
9. Do not include Markdown code fences.
10. For affected_files, choose existing Python source files from source_analysis (for example under src/click/) where a genuinely NEW, unimplemented feature, parameter, or behavior enhancement should be added.
11. Do NOT propose features that already exist in Click 8.5.1 (for example, Choice case_sensitive, CliRunner stderr separation, DateTime metavars, IntRange/FloatRange min/max bounds, or hidden command completion filtering already exist). Respect Click's class hierarchy (e.g., IntParamType/FloatParamType are parameterless base singletons while IntRange/FloatRange handle range bounds).
12. Explicitly name the target existing Click class/function from source_analysis, its exact module/import path (note which symbols are in click.* vs click.types.* / click.exceptions.*), and the concrete new parameter, method, or behavior in description/requirements/acceptance_criteria so an engineer can implement it unambiguously.
13. For tests_to_add, invent NEW pytest function names (starting with test_) that do NOT already appear in test_analysis.

Each task must contain:
- task_id
- title
- description
- rationale
- requirements
- acceptance_criteria
- affected_files
- tests_to_add
- difficulty

Return a JSON object with this structure:

{
    "tasks": [
        {
            "task_id": "task_01",
            "title": "Task title",
            "description": "Task description",
            "rationale": "Why this task is useful",
            "requirements": ["Requirement 1"],
            "acceptance_criteria": ["Criteria 1"],
            "affected_files": ["file.py"],
            "tests_to_add": ["Test description"],
            "difficulty": "easy"
        }
    ]
}

The tasks array must contain exactly 5 tasks.
"""

    grounding_block = (
        f"\nVERIFIED CLICK API & SIGNATURES:\n\n{api_grounding}\n"
        if api_grounding
        else ""
    )

    user_prompt = f"""
Analyze the following actual repository analysis
and generate exactly 5 unique software development tasks.

REPOSITORY ANALYSIS:

{json.dumps(repository_analysis, indent=2)}
{grounding_block}
Remember:
- Use only the supplied repository information and verified API signatures.
- Do not assume features are missing without evidence.
- Generate exactly 5 different tasks.
"""

    return system_prompt, user_prompt