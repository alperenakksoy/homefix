"""Syntax-check every Code node in n8n/workflows/*.json with `node --check` (run before importing).

    python scripts/check_workflows.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ok = True
for wf in sorted(Path(__file__).resolve().parents[1].glob("n8n/workflows/*.json")):
    for n in json.loads(wf.read_text())["nodes"]:
        code = n.get("parameters", {}).get("jsCode")
        if not code:
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write("(async function () {\n" + code + "\n});\n")   # n8n runs Code nodes inside an async function
        r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
        Path(f.name).unlink()
        status = "ok" if r.returncode == 0 else "SYNTAX ERROR"
        ok &= r.returncode == 0
        print(f"{status:12} {wf.name} :: {n['name']}")
        if r.returncode:
            print("   ", r.stderr.strip().splitlines()[-1] if r.stderr.strip() else r.stderr)
sys.exit(0 if ok else 1)
