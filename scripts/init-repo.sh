#!/bin/sh
set -eu

usage() {
    cat <<'EOF'
usage: init-repo.sh [--target DIR] [--verify-cmd CMD] [--playbook-ref REF]
                    [--install-skill SKILLS_DIR] [--dry-run]
EOF
}

die_usage() {
    printf 'error: %s\n' "$1" >&2
    usage >&2
    exit 2
}

has_control_newline() {
    cr=$(printf '\r')
    case "$1" in
        *"
"*|*"$cr"*) return 0 ;;
        *) return 1 ;;
    esac
}

ensure_trailing_newline() {
    file_path=$1
    if [ -s "$file_path" ]; then
        if [ "$(tail -c 1 "$file_path" | wc -l)" -eq 0 ]; then
            printf '\n' >> "$file_path"
        fi
    fi
}

target_dir="."
verify_cmd="./scripts/verify-local.sh"
playbook_ref='$STAGE_PLAYBOOK_DIR'
install_skill_dir=""
install_skill_set=false
dry_run=false

while [ "$#" -gt 0 ]; do
    case "$1" in
        --target)
            [ "$#" -ge 2 ] || die_usage "--target requires a directory"
            target_dir=$2
            shift 2
            ;;
        --target=*)
            target_dir=${1#*=}
            shift
            ;;
        --verify-cmd)
            [ "$#" -ge 2 ] || die_usage "--verify-cmd requires a command"
            verify_cmd=$2
            shift 2
            ;;
        --verify-cmd=*)
            verify_cmd=${1#*=}
            shift
            ;;
        --playbook-ref)
            [ "$#" -ge 2 ] || die_usage "--playbook-ref requires a reference"
            playbook_ref=$2
            shift 2
            ;;
        --playbook-ref=*)
            playbook_ref=${1#*=}
            shift
            ;;
        --install-skill)
            [ "$#" -ge 2 ] || die_usage "--install-skill requires a directory"
            install_skill_dir=$2
            install_skill_set=true
            shift 2
            ;;
        --install-skill=*)
            install_skill_dir=${1#*=}
            install_skill_set=true
            shift
            ;;
        --dry-run)
            dry_run=true
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die_usage "unknown option or unexpected argument: $1"
            ;;
    esac
done

[ -n "$target_dir" ] || die_usage "--target cannot be empty"
[ -n "$verify_cmd" ] || die_usage "--verify-cmd cannot be empty"
[ -n "$playbook_ref" ] || die_usage "--playbook-ref cannot be empty"
if "$install_skill_set" && [ -z "$install_skill_dir" ]; then
    die_usage "--install-skill cannot be empty"
fi

if has_control_newline "$verify_cmd"; then
    die_usage "--verify-cmd cannot contain newlines"
fi
if has_control_newline "$playbook_ref"; then
    die_usage "--playbook-ref cannot contain newlines"
fi

if [ ! -d "$target_dir" ]; then
    printf 'error: target directory does not exist: %s\n' "$target_dir" >&2
    exit 1
fi

playbook_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
target_abs=$(CDPATH= cd -- "$target_dir" && pwd -P)

playbooks_src="$playbook_root/.agents/playbooks"
snippet_template="$playbook_root/templates/AGENTS.snippet.md"
verify_template="$playbook_root/templates/verify-local.template.sh"
skill_src="$playbook_root/skills/stage-playbook"

if [ ! -d "$playbooks_src" ]; then
    printf 'error: team playbooks directory is missing: %s\n' "$playbooks_src" >&2
    exit 1
fi
if [ ! -f "$snippet_template" ] || [ ! -f "$verify_template" ]; then
    printf 'error: required Stage Playbook templates are missing under %s/templates\n' "$playbook_root" >&2
    exit 1
fi

skill_action=""
skill_dest=""
if [ -n "$install_skill_dir" ]; then
    if [ ! -f "$skill_src/SKILL.md" ]; then
        printf 'error: source skill is missing: %s\n' "$skill_src/SKILL.md" >&2
        exit 1
    fi
    if [ -e "$install_skill_dir" ] && [ ! -d "$install_skill_dir" ]; then
        printf 'error: --install-skill path is not a directory: %s\n' "$install_skill_dir" >&2
        exit 1
    fi
    skill_dest="$install_skill_dir/stage-playbook"
    if [ -L "$skill_dest" ] || [ -e "$skill_dest" ]; then
        if [ -L "$skill_dest" ] && [ -d "$skill_dest" ]; then
            existing_real=$(CDPATH= cd -- "$skill_dest" && pwd -P)
            src_real=$(CDPATH= cd -- "$skill_src" && pwd -P)
            if [ "$existing_real" = "$src_real" ]; then
                skill_action="already_linked"
            else
                printf 'error: skill destination already exists and points elsewhere: %s\n' "$skill_dest" >&2
                exit 1
            fi
        else
            printf 'error: skill destination already exists (will not overwrite): %s\n' "$skill_dest" >&2
            exit 1
        fi
    else
        skill_action="create"
    fi
fi

# 1. Copy team .agents/playbooks/*.md patches (preserve existing files)
playbooks_dest="$target_abs/.agents/playbooks"
if [ -e "$playbooks_dest" ] && [ ! -d "$playbooks_dest" ]; then
    printf 'error: .agents/playbooks exists and is not a directory: %s\n' "$playbooks_dest" >&2
    exit 1
fi

found_playbook=false
for src_file in "$playbooks_src"/*.md; do
    [ -f "$src_file" ] || continue
    found_playbook=true
    base_name=$(basename -- "$src_file")
    dest_file="$playbooks_dest/$base_name"
    if [ -e "$dest_file" ] || [ -L "$dest_file" ]; then
        printf '[skip] .agents/playbooks/%s already exists (preserved)\n' "$base_name"
    elif "$dry_run"; then
        printf '[dry-run] create .agents/playbooks/%s\n' "$base_name"
    else
        mkdir -p "$playbooks_dest"
        cp "$src_file" "$dest_file"
        printf '[create] .agents/playbooks/%s\n' "$base_name"
    fi
done
if ! "$found_playbook"; then
    printf 'error: no .md playbook patches found under %s\n' "$playbooks_src" >&2
    exit 1
fi

# 2. Scaffold scripts/verify-local.sh when using the default verification entry
need_verify_scaffold=false
case "$verify_cmd" in
    "./scripts/verify-local.sh"|"scripts/verify-local.sh")
        need_verify_scaffold=true
        ;;
esac

verify_dest="$target_abs/scripts/verify-local.sh"
if "$need_verify_scaffold"; then
    if [ -e "$verify_dest" ] || [ -L "$verify_dest" ]; then
        printf '[skip] scripts/verify-local.sh already exists (preserved)\n'
    elif "$dry_run"; then
        printf '[dry-run] create scripts/verify-local.sh (from templates/verify-local.template.sh, chmod +x)\n'
    else
        mkdir -p "$target_abs/scripts"
        cp "$verify_template" "$verify_dest"
        chmod +x "$verify_dest"
        printf '[create] scripts/verify-local.sh\n'
    fi
else
    printf '[skip] scripts/verify-local.sh (custom --verify-cmd: %s)\n' "$verify_cmd"
fi

# 3. Write, append, or update marker-wrapped Stage Playbook section in AGENTS.md
marker_start='<!-- stage-playbook:start -->'
marker_end='<!-- stage-playbook:end -->'
agents_file="$target_abs/AGENTS.md"

render_agents_block() {
    SP_PLAYBOOK_REF="$playbook_ref" \
    SP_VERIFY_CMD="$verify_cmd" \
    awk '
        function replace_all(str, pat, rep,    out, pos, pat_len) {
            out = ""
            pat_len = length(pat)
            while ((pos = index(str, pat)) > 0) {
                out = out substr(str, 1, pos - 1) rep
                str = substr(str, pos + pat_len)
            }
            return out str
        }
        BEGIN {
            in_body = 0
            started = 0
            print "<!-- stage-playbook:start -->"
        }
        {
            if (!in_body) {
                if ($0 == "---") {
                    in_body = 1
                }
                next
            }
            if (!started && $0 == "") {
                next
            }
            started = 1
            line = replace_all($0, "<STAGE_PLAYBOOK_DIR>", ENVIRON["SP_PLAYBOOK_REF"])
            line = replace_all(line, "<VERIFY_CMD>", ENVIRON["SP_VERIFY_CMD"])
            print line
        }
        END {
            if (!started) {
                exit 1
            }
            print "<!-- stage-playbook:end -->"
        }
    ' "$snippet_template"
}

if [ -d "$agents_file" ] || { [ -L "$agents_file" ] && [ ! -e "$agents_file" ]; }; then
    printf 'error: AGENTS.md path is not a writable regular file: %s\n' "$agents_file" >&2
    exit 1
fi

if [ -e "$agents_file" ]; then
    has_start=false
    has_end=false
    if grep -Fq "$marker_start" "$agents_file"; then
        has_start=true
    fi
    if grep -Fq "$marker_end" "$agents_file"; then
        has_end=true
    fi

    if "$has_start" && "$has_end"; then
        tmp_block=$(mktemp "${TMPDIR:-/tmp}/sp-block.XXXXXX")
        tmp_existing=$(mktemp "${TMPDIR:-/tmp}/sp-exist.XXXXXX")
        tmp_merged=$(mktemp "${TMPDIR:-/tmp}/sp-merge.XXXXXX")
        trap 'rm -f -- "$tmp_block" "$tmp_existing" "$tmp_merged"' EXIT
        render_agents_block > "$tmp_block"
        awk '
            $0 == "<!-- stage-playbook:start -->" { in_blk = 1 }
            in_blk { print }
            $0 == "<!-- stage-playbook:end -->" && in_blk { in_blk = 0; exit }
        ' "$agents_file" > "$tmp_existing"
        if cmp -s "$tmp_block" "$tmp_existing"; then
            printf '[skip] AGENTS.md Stage Playbook block is already up to date\n'
        elif "$dry_run"; then
            printf '[dry-run] update Stage Playbook block in AGENTS.md\n'
        else
            awk -v blk_file="$tmp_block" '
                BEGIN {
                    while ((getline line < blk_file) > 0) {
                        new_block = new_block line "\n"
                    }
                    close(blk_file)
                    replaced = 0
                    in_blk = 0
                }
                !replaced && $0 == "<!-- stage-playbook:start -->" {
                    printf "%s", new_block
                    in_blk = 1
                    next
                }
                in_blk {
                    if ($0 == "<!-- stage-playbook:end -->") {
                        in_blk = 0
                        replaced = 1
                    }
                    next
                }
                { print }
            ' "$agents_file" > "$tmp_merged"
            cp "$tmp_merged" "$agents_file"
            printf '[update] AGENTS.md (updated Stage Playbook block)\n'
        fi
        rm -f -- "$tmp_block" "$tmp_existing" "$tmp_merged"
        trap - EXIT
    elif "$has_start" || "$has_end"; then
        printf '[skip] AGENTS.md has incomplete Stage Playbook markers (preserved)\n'
    elif "$dry_run"; then
        printf '[dry-run] append Stage Playbook block to AGENTS.md\n'
    else
        if [ -s "$agents_file" ]; then
            ensure_trailing_newline "$agents_file"
            printf '\n' >> "$agents_file"
        fi
        render_agents_block >> "$agents_file"
        printf '[update] AGENTS.md (appended Stage Playbook block)\n'
    fi
elif "$dry_run"; then
    printf '[dry-run] create AGENTS.md with Stage Playbook block\n'
else
    render_agents_block > "$agents_file"
    printf '[create] AGENTS.md\n'
fi

# 4. Idempotently ensure .gitignore ignores /.audit/ and /.workflow-skills/
gitignore_file="$target_abs/.gitignore"
if [ -d "$gitignore_file" ] || { [ -L "$gitignore_file" ] && [ ! -e "$gitignore_file" ]; }; then
    printf 'error: .gitignore path is not a writable regular file: %s\n' "$gitignore_file" >&2
    exit 1
fi

ensure_gitignore_dir() {
    dir_base=$1
    canonical="/$dir_base/"
    ignore_present=false
    if [ -f "$gitignore_file" ]; then
        if SP_BASE="$dir_base" awk '
            BEGIN {
                found = 0
                b = ENVIRON["SP_BASE"]
            }
            {
                line = $0
                sub(/\r$/, "", line)
                sub(/^[ \t]+/, "", line)
                sub(/[ \t]+$/, "", line)
                if (line == "" || substr(line, 1, 1) == "#") {
                    next
                }
                if (line == b || line == b "/" || line == "/" b || line == "/" b "/" ||
                    line == b "/*" || line == b "/**" || line == "/" b "/*" || line == "/" b "/**") {
                    found = 1
                    exit 0
                }
            }
            END {
                exit(found ? 0 : 1)
            }
        ' "$gitignore_file"; then
            ignore_present=true
        fi
    fi

    if "$ignore_present"; then
        printf '[skip] .gitignore already ignores %s\n' "$canonical"
    elif "$dry_run"; then
        if [ -e "$gitignore_file" ]; then
            printf '[dry-run] append %s to .gitignore\n' "$canonical"
        else
            printf '[dry-run] create .gitignore with %s\n' "$canonical"
        fi
    else
        if [ -e "$gitignore_file" ]; then
            ensure_trailing_newline "$gitignore_file"
            printf '%s\n' "$canonical" >> "$gitignore_file"
            printf '[update] .gitignore (added %s)\n' "$canonical"
        else
            printf '%s\n' "$canonical" > "$gitignore_file"
            printf '[create] .gitignore (added %s)\n' "$canonical"
        fi
    fi
}

ensure_gitignore_dir ".audit"
ensure_gitignore_dir ".workflow-skills"

# 5. Optionally symlink skills/stage-playbook into SKILLS_DIR
if [ -n "$install_skill_dir" ]; then
    if [ "$skill_action" = "already_linked" ]; then
        printf '[skip] skill symlink already points to stage-playbook: %s\n' "$skill_dest"
    elif "$dry_run"; then
        printf '[dry-run] create skill symlink: %s -> %s\n' "$skill_dest" "$skill_src"
    else
        mkdir -p "$install_skill_dir"
        ln -s "$skill_src" "$skill_dest"
        printf '[link] %s -> %s\n' "$skill_dest" "$skill_src"
    fi
fi

# 6. Non-intrusive read-only checks
if "$playbook_root/scripts/fetch-skills.sh" --check >/dev/null 2>&1; then
    printf '[check] pinned upstream skills: OK\n'
else
    printf '[warn] pinned upstream skills are not ready; run: %s/scripts/fetch-skills.sh\n' "$playbook_ref"
fi

# 7. Concise next steps
printf '\nNext steps:\n'
if "$need_verify_scaffold"; then
    printf '  1. Edit scripts/verify-local.sh to add your project lint/test steps, then run: %s\n' "$verify_cmd"
else
    printf '  1. Confirm your local verification command passes: %s\n' "$verify_cmd"
fi
printf '  2. Review .agents/playbooks/*.md and verify anchors: %s/scripts/check-playbooks.py --root .\n' "$playbook_ref"
printf '  3. Ensure STAGE_PLAYBOOK_DIR points to your local stage-playbook checkout (or keep the stage-playbook skill symlink).\n'
printf '  4. Start your next task with stage-playbook (routes into poteto-mode + .agents/playbooks/ patches, stops at local_ready before push/PR).\n'
printf '  5. If this repo has UI, CLI, or service interactions, run pstack/create-verification-skill before coding to generate .agents/skills/verify/SKILL.md.\n'
