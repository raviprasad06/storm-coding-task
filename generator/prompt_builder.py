import json


def build_task_generation_prompt(repository_analysis):
    """
    Creates an AI prompt using repository analysis
    received from Member 1.
    """

    if not isinstance(repository_analysis, dict):
        raise TypeError("Repository analysis must be a dictionary.")

    if not repository_analysis:
        raise ValueError("Repository analysis cannot be empty.")

    system_prompt = """
You are an expert Python software engineering task generator.

Your job is to create realistic software development tasks
based ONLY on the repository analysis provided.

Rules:
1. Generate exactly 5 tasks.
2. Every task must be unique.
3. Do not generate duplicate or similar tasks.
4. Do not invent missing features or files.
5. Tasks must be technically feasible.
6. Tasks must be clear and implementable.
7. Use evidence from the repository analysis.
8. Return valid JSON only.
9. Do not include Markdown code fences.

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

    user_prompt = f"""
Analyze the following actual repository analysis
and generate exactly 5 unique software development tasks.

REPOSITORY ANALYSIS:

{json.dumps(repository_analysis, indent=2)}

Remember:
- Use only the supplied repository information.
- Do not assume features are missing without evidence.
- Generate exactly 5 different tasks.
"""

    return system_prompt, user_prompt