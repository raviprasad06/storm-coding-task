import json
from pathlib import Path
from generator.task_generator import generate_task
from generator.quality_checker import check_task_quality

OUTPUT_DIR = Path("output")


def run_task_generation(task_config: dict | None = None, output_filename: str = "latest_task.json") -> dict:
    """
    Main Member 2 integration function:
    1. Accepts task_config dict (from Member 1 or caller)
    2. Generates task via task_generator
    3. Validates quality via quality_checker
    4. Saves result to output/ folder for downstream use (Member 3)
    """
    if task_config is None:
        task_config = {"repository": "test", "difficulty": "beginner", "topic": "lists"}

    task = generate_task(task_config)
    quality = check_task_quality(task)

    result = {
        "task": task,
        "quality": quality,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / output_filename
    output_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    return result


if __name__ == "__main__":
    sample_output = run_task_generation({"repository": "test", "difficulty": "beginner", "topic": "lists"})
    print("Quality Valid:", sample_output["quality"]["is_valid"])
    print("Saved to:", OUTPUT_DIR / "latest_task.json")