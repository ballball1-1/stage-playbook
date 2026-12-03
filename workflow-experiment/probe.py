"""Run one frozen-plan unittest file against each controlled fixture revision."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one replacement for {old!r}")
    return source.replace(old, new)


def variants(scenario):
    base = (ROOT / "inputs" / f"{scenario}.py").read_text()
    if scenario == "feature":
        gated = '''    if (headers or {}).get("X-Api-Version") == "2":
        rank = row.get("rank")
        body["priority_rank"] = 5 if rank is None else rank
'''
        fixed = replace(base, "    return 200", gated + "    return 200")
        return {
            "r0": base,
            "r1": replace(fixed, '(headers or {}).get("X-Api-Version") == "2"', "True"),
            "r2": fixed,
            "r3": replace(fixed, 'rank = row.get("rank")', 'rank = row["rank"]'),
            "r4": replace(fixed, "5 if rank is None else rank", "rank or 5"),
        }
    fixed = replace(
        base,
        """            if error is None:
                self.items = data
            if self.active != request_id:
                return
""",
        """            if self.active != request_id:
                return
            if error is None:
                self.items = data
""",
    )
    stale_error = replace(
        fixed,
        """            if self.active != request_id:
                return
""",
        """            if self.active != request_id:
                if error is not None:
                    self.error = error
                return
""",
    )
    wrong_identity = replace(fixed, "self.active != request_id", "self.key != key")
    wrong_retry = replace(fixed, "return self.select(self.key)", 'return self.select("all")')
    stuck_loading = replace(
        fixed,
        "            self.loading = False",
        "            if error is None:\n                self.loading = False",
    )
    return {
        "r0": base,
        "r1": stuck_loading,
        "r2": wrong_retry,
        "r3": fixed,
        "r4": wrong_identity,
        "r5": stale_error,
    }


def run(scenario, suite):
    runs = {}
    for revision, source in variants(scenario).items():
        with tempfile.TemporaryDirectory() as directory:
            sandbox = Path(directory)
            (sandbox / f"{scenario}.py").write_text(source)
            local_suite = sandbox / "suite.py"
            local_suite.write_bytes(suite.read_bytes())
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            result = subprocess.run(
                [sys.executable, "-m", "unittest", "-v", "suite"],
                cwd=sandbox, capture_output=True, text=True, env=env, timeout=10,
            )
            runs[revision] = {
                "exit": result.returncode,
                "output": result.stdout + result.stderr,
            }
    return runs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("feature", "bug_fix"))
    parser.add_argument("suite", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.scenario, args.suite), ensure_ascii=False, indent=2))
