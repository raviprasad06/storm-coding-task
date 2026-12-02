def check_task_quality(task: dict) -> dict:
    """
    Checks basic quality rules for a generated task dictionary.
    Returns a dict with 'is_valid' (bool) and 'issues' (list of str).
    """
    issues: list[str] = []

    title = str(task.get("title", "")).strip()
    statement = str(task.get("problem_statement", "")).strip()
    requirements = task.get("requirements", [])

    if len(title) < 5:
        issues.append("Title too short or missing.")

    if len(statement) < 25:
        issues.append("Problem statement is too short or missing.")

    if not isinstance(requirements, list) or len(requirements) == 0:
        issues.append("Requirements list is empty or invalid.")

    return {
        "is_valid": len(issues) == 0,
        "issues": issues,
    }


if __name__ == "__main__":
    sample_good = {
        "title": "Fix Lists Logic",
        "problem_statement": "Write a Python function to remove duplicate items from a list safely.",
        "requirements": ["Handle empty list", "Return a new list"],
    }
    sample_bad = {
        "title": "Hi",
        "problem_statement": "Too short",
        "requirements": [],
    }

    print("Good task check:", check_task_quality(sample_good))
    print("Bad task check:", check_task_quality(sample_bad))