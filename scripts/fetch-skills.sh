#!/bin/sh
set -eu

check_only=false
local_source=
case "$#" in
    0) ;;
    1)
        [ "$1" = "--check" ] || { echo "usage: fetch-skills.sh [--check | --local-from CHECKOUT_ROOT]" >&2; exit 2; }
        check_only=true
        export GIT_OPTIONAL_LOCKS=0
        ;;
    2)
        [ "$1" = "--local-from" ] || { echo "usage: fetch-skills.sh [--check | --local-from CHECKOUT_ROOT]" >&2; exit 2; }
        local_source=$(cd -- "$2" && pwd -P)
        ;;
    *) echo "usage: fetch-skills.sh [--check | --local-from CHECKOUT_ROOT]" >&2; exit 2 ;;
esac

project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
deps="$project/.workflow-skills"
if ! "$check_only"; then
    mkdir -p "$deps"
fi

install_skill_repo() (
    name=$1
    url=$2
    commit=$3
    destination="$deps/$name"
    source=$url
    if [ -n "$local_source" ]; then
        source="$local_source/$name"
    fi

    if [ -d "$destination/.git" ]; then
        actual=$(git -C "$destination" rev-parse HEAD)
        status=
        if [ "$actual" = "$commit" ]; then
            if ! status=$(git -C "$destination" status --porcelain) && "$check_only"; then
                printf '%s: could not check checkout status at %s\n' "$name" "$destination" >&2
                exit 1
            fi
        fi
        if [ "$actual" != "$commit" ] || [ -n "$status" ]; then
            printf '%s: expected a clean checkout at %s\n' "$name" "$commit" >&2
            exit 1
        fi
    elif "$check_only"; then
        printf '%s: missing checkout at %s\n' "$name" "$destination" >&2
        exit 1
    else
        mkdir "$destination"
        trap 'rm -rf -- "$destination"' EXIT
        trap 'exit 1' HUP INT TERM
        git -C "$destination" init -q
        git -C "$destination" remote add origin "$url"
        git -C "$destination" fetch --quiet --depth=1 --no-tags "$source" "$commit"
        git -C "$destination" checkout --quiet --detach FETCH_HEAD
        [ "$(git -C "$destination" rev-parse HEAD)" = "$commit" ]
        trap - EXIT HUP INT TERM
    fi
    printf '%s %s\n' "$name" "$commit"
)

install_skill_repo addyosmani-agent-skills https://github.com/addyosmani/agent-skills.git e997ac5b9a74eab332d5e9793bb38a38c8cfdd74
install_skill_repo superpowers https://github.com/obra/superpowers.git 22f0b463e7a5e579904dd6211a520321035526f7
install_skill_repo mattpocock-skills https://github.com/mattpocock/skills.git fe3b143d813e0d9f0b22531e4e4c5f239745d643
install_skill_repo pstack-claude https://github.com/michael-denyer/pstack-claude.git 659af623a39f8265119e79eff784bf9338f39d58
