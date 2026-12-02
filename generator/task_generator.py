import os
import json
from pathlib import Path

from dotenv import load_dotenv
from google import genai

from generator.prompt_builder import build_task_generation_prompt


# Load environment variables
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

# Gemini model
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")


# Connect to Gemini API
def get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if not api_key:
        print("Gemini API key not found!")
        return None

    print("Gemini API key loaded!")
    return genai.Client(api_key=api_key)


# Offline mock generator
def _generate_mock_task(
    task_config: dict,
    system_prompt: str,
    user_prompt: str
) -> dict:

    repo = task_config.get("repository", "sample-repo")
    difficulty = task_config.get("difficulty", "beginner")
    topic = task_config.get("topic", "functions")

    return {
        "title": f"Fix and Extend {topic.title()} Logic in {repo}",
        "difficulty": difficulty,
        "topic": topic,
        "repository": repo,
        "problem_statement": (
            f"Implement a clean Python helper function for '{topic}' "
            f"in the '{repo}' repository. "
            "Handle invalid inputs safely and return structured output."
        ),
        "requirements": [
            "Write modular, readable Python code with type hints.",
            "Handle empty or invalid input without crashing.",
            "Include at least 3 unit test cases."
        ],
        "starter_code": (
            "def solve_task(data):\n"
            "    # TODO: Implement solution\n"
            "    pass\n"
        ),
        "mode": "offline_mock"
    }


# Main task generation function
def generate_task(task_config: dict | None = None) -> dict:

    if task_config is None:
        task_config = {
            "repository": "test",
            "difficulty": "beginner",
            "topic": "lists"
        }

    # Build prompts
    system_prompt, user_prompt = build_task_generation_prompt(
        task_config
    )

    # Connect to Gemini
    client = get_gemini_client()

    # Use mock generator if API key is unavailable
    if client is None:
        return _generate_mock_task(
            task_config,
            system_prompt,
            user_prompt
        )

    print("Generating task using Gemini AI...")

    # Define required JSON structure
    response_schema = {
        "type": "OBJECT",
        "properties": {
            "title": {"type": "STRING"},
            "problem_statement": {"type": "STRING"},
            "requirements": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "starter_code": {"type": "STRING"}
        },
        "required": [
            "title",
            "problem_statement",
            "requirements",
            "starter_code"
        ]
    }

    # Generate task using Gemini
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=user_prompt,
        config={
            "system_instruction": system_prompt,
            "response_mime_type": "application/json",
            "response_json_schema": response_schema,
            "temperature": 0.7
        }
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    generated_data = json.loads(response.text)

    # Prepare final task
    result = {
        "title": generated_data["title"],
        "difficulty": task_config.get("difficulty", "beginner"),
        "topic": task_config.get("topic", "general"),
        "repository": task_config.get("repository", "repo"),
        "problem_statement": generated_data["problem_statement"],
        "requirements": generated_data["requirements"],
        "starter_code": generated_data["starter_code"],
        "mode": "gemini_api"
    }

    return result


# Run independently for testing
if __name__ == "__main__":

    sample_config = {
        "repository": "test",
        "difficulty": "beginner",
        "topic": "lists"
    }

    try:
        sample_task = generate_task(sample_config)

        print("\n========== GENERATED TASK ==========")
        print("Mode:", sample_task["mode"])
        print("Title:", sample_task["title"])
        print("Difficulty:", sample_task["difficulty"])
        print("Topic:", sample_task["topic"])
        print("\nProblem:")
        print(sample_task["problem_statement"])

        print("\nRequirements:")
        for requirement in sample_task["requirements"]:
            print("-", requirement)

        print("\nStarter Code:")
        print(sample_task["starter_code"])

        print("\n====================================")

    except Exception as error:
        print("Task generation failed:", error)