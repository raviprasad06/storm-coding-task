#!/bin/bash
set -u

mkdir -p /logs/verifier
cd /app

cp /tests/test_click_exception_custom_format.py /app/tests/test_click_exception_custom_format.py

python - <<'PY'
import json
import subprocess
import sys
from pathlib import Path

fail_to_pass = json.loads(Path("/tests/fail_to_pass.json").read_text(encoding="utf-8")).get("tests", [])
pass_to_pass = json.loads(Path("/tests/pass_to_pass.json").read_text(encoding="utf-8")).get("tests", [])

if not fail_to_pass or not pass_to_pass:
    Path("/logs/verifier/reward.txt").write_text("0\n", encoding="utf-8")
    sys.exit(0)

all_tests = fail_to_pass + pass_to_pass
proc = subprocess.run(
    [sys.executable, "-m", "pytest", "-rA", *all_tests],
    cwd="/app",
)
reward = "1" if proc.returncode == 0 else "0"
Path("/logs/verifier/reward.txt").write_text(reward + "\n", encoding="utf-8")
sys.exit(0)
PY
