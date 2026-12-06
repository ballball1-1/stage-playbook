#!/bin/sh
# Stage Playbook 通用单命令本地验证模板
# 用法：复制到业务仓库 scripts/verify-local.sh，赋予可执行权限（chmod +x scripts/verify-local.sh），
# 并按项目语言取消注释或替换下方 run_step 校验项。
set -eu

if [ "$#" -ne 0 ]; then
    echo "usage: verify-local.sh" >&2
    exit 2
fi

project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)

if command -v python3 >/dev/null 2>&1; then
    now_ms() {
        python3 -B -c 'import time; print(int(time.time() * 1000))'
    }
    fmt_ms() {
        python3 -B -c 'import sys; d = max(0, int(sys.argv[2]) - int(sys.argv[1])); print(f"{d / 1000:.2f}")' "$1" "$2"
    }
else
    now_ms() {
        printf '%s000\n' "$(date +%s)"
    }
    fmt_ms() {
        diff=$(( ($2 - $1) / 1000 ))
        if [ "$diff" -lt 0 ]; then
            diff=0
        fi
        printf '%d.00\n' "$diff"
    }
fi

step_count=0

run_step() {
    step_name=$1
    shift
    step_count=$((step_count + 1))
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

check_git_diff() {
    if ! command -v git >/dev/null 2>&1; then
        return 0
    fi
    if ! git -C "$project" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        return 0
    fi
    git -C "$project" diff --check &&
        git -C "$project" diff --cached --check
}

total_start=$(now_ms)

# ---------------------------------------------------------------------------
# 按项目技术栈替换为你的快速确定性校验步骤（目标总耗时 < 60s，任一项失败快停）
#
# Node / TypeScript:
#   run_step "lint"      npm --prefix "$project" run lint
#   run_step "typecheck" npm --prefix "$project" run typecheck
#   run_step "test"      npm --prefix "$project" test
#
# Python:
#   run_step "lint"      ruff check "$project"
#   run_step "test"      pytest -q "$project"
#
# Go:
#   run_step "vet"       sh -c 'cd "$1" && go vet ./...' _ "$project"
#   run_step "test"      sh -c 'cd "$1" && go test ./...' _ "$project"
#
# Rust:
#   run_step "clippy"    cargo clippy --manifest-path "$project/Cargo.toml" --all-targets -- -D warnings
#   run_step "test"      cargo test --manifest-path "$project/Cargo.toml"
# ---------------------------------------------------------------------------

run_step "git-diff-check" check_git_diff

total_end=$(now_ms)
total_elapsed=$(fmt_ms "$total_start" "$total_end")
printf 'ALL PASS (%d/%d) total=%ss\n' "$step_count" "$step_count" "$total_elapsed"
