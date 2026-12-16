#!/bin/sh
set -eu

if [ "$#" -ne 0 ]; then
    echo "usage: verify-local.sh" >&2
    exit 2
fi

project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)

now_ms() {
    python3 -B -c 'import time; print(int(time.time() * 1000))'
}

fmt_ms() {
    python3 -B -c 'import sys; d = max(0, int(sys.argv[2]) - int(sys.argv[1])); print(f"{d / 1000:.2f}")' "$1" "$2"
}

run_step() {
    step_name=$1
    shift
    step_start=$(now_ms)
    if "$@"; then
        step_end=$(now_ms)
        step_elapsed=$(fmt_ms "$step_start" "$step_end")
        printf 'PASS [%s] %ss\n' "$step_name" "$step_elapsed"
    else
        status=$?
        step_end=$(now_ms)
        step_elapsed=$(fmt_ms "$step_start" "$step_end")
        printf 'FAIL [%s] exit=%d (%ss)\n' "$step_name" "$status" "$step_elapsed" >&2
        exit "$status"
    fi
}

check_sh_syntax() {
    sh -n "$project/install.sh" &&
        sh -n "$project/scripts/verify-local.sh" &&
        sh -n "$project/templates/verify-local.template.sh"
}

check_py_syntax() {
    python3 -B - "$project" <<'PY'
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
targets = [root / "bin" / "sp"]
targets.extend(sorted((root / "lib").glob("*.py")))
targets.extend(sorted((root / "tests").glob("*.py")))

for path in targets:
    source = path.read_text(encoding="utf-8")
    compile(source, str(path), "exec")

print(f"py-syntax: {len(targets)} files OK")
PY
}

check_git_diff() {
    git -C "$project" diff --check &&
        git -C "$project" diff --cached --check
}

check_privacy_scan() {
    python3 -B - "$project" <<'PY'
import pathlib
import re
import subprocess
import sys

root = pathlib.Path(sys.argv[1])
proc = subprocess.run(
    ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
    check=True,
    capture_output=True,
)
paths = sorted({p.decode("utf-8", errors="surrogateescape") for p in proc.stdout.split(b"\0") if p})

patterns = [
    (
        "local-path",
        re.compile(
            r"(?:"
            + "/" + r"Users/"
            + r"|" + "/" + r"home/"
            + r"|" + "/" + r"private/var/"
            + r"|" + "Library/" + r"Application Support"
            + r"|[A-Za-z]:\\" + r"Users\\"
            + r")"
        ),
    ),
    (
        "local-host",
        re.compile(r"@[A-Za-z0-9._-]+\." + "local" + r"\b"),
    ),
    (
        "uuid",
        re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "credential",
        re.compile(
            r"(?:"
            + "gh" + r"[pousr]_[A-Za-z0-9]{20,}"
            + r"|" + "github_" + r"pat_[A-Za-z0-9_]{20,}"
            + r"|" + "sk-" + r"[A-Za-z0-9_-]{20,}"
            + r"|" + "AK" + r"IA[0-9A-Z]{16}"
            + r"|" + "xox" + r"[baprs]-[A-Za-z0-9-]{10,}"
            + r"|" + "-----BEGIN" + r" [A-Z ]*PRIVATE KEY-----"
            + r")"
        ),
    ),
]

allowed_email_suffixes = ("@example.invalid",)
findings = []

for rel in paths:
    full = root / rel
    if not full.is_file():
        continue
    text = full.read_text(encoding="utf-8", errors="replace")
    for lineno, line in enumerate(text.splitlines(), 1):
        for kind, regex in patterns:
            for match in regex.finditer(line):
                token = match.group(0)
                if kind == "email" and token.lower().endswith(allowed_email_suffixes):
                    continue
                findings.append(f"{rel}:{lineno}: [{kind}] {token}")

if findings:
    for item in findings:
        print(item, file=sys.stderr)
    sys.exit(1)

print(f"privacy-scan: {len(paths)} tracked files clean")
PY
}

total_start=$(now_ms)

run_step "sh-syntax" check_sh_syntax
run_step "py-syntax" check_py_syntax
run_step "sp-validate" "$project/bin/sp" validate --root "$project" --no-user-config
run_step "unit-tests" python3 -B -m unittest discover -s "$project/tests" -p "test_*.py" -v
run_step "git-diff-check" check_git_diff
run_step "privacy-scan" check_privacy_scan

total_end=$(now_ms)
total_elapsed=$(fmt_ms "$total_start" "$total_end")
printf 'ALL PASS (6/6) total=%ss\n' "$total_elapsed"
