#!/bin/bash
set -euo pipefail

usage() {
    echo "Usage: ./install.sh [both|codex|claude]"
}

if (( $# > 1 )); then
    usage >&2
    exit 2
fi

name=ios-icloud-sync
root=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)
skill="$root/skills/$name"
codex="$HOME/.agents/skills/$name"
legacy="${CODEX_HOME:-$HOME/.codex}/skills/$name"
claude="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/$name"

# Reuse an existing Codex location and check both if both are occupied.
codex_targets=("$codex")
if [[ -e "$legacy" || -L "$legacy" ]]; then
    codex_targets=("$legacy")
    if [[ -e "$codex" || -L "$codex" ]]; then
        codex_targets+=("$codex")
    fi
fi

case ${1-both} in
    both)    targets=("${codex_targets[@]}" "$claude") ;;
    codex)   targets=("${codex_targets[@]}") ;;
    claude)  targets=("$claude") ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
esac

if [[ ! -f "$skill/SKILL.md" ]]; then
    echo "Missing $skill/SKILL.md" >&2
    exit 1
fi

# Check all destinations before creating either link.
for target in "${targets[@]}"; do
    if [[ ( -e "$target" || -L "$target" ) && ! "$target" -ef "$skill" ]]; then
        echo "Already exists: $target. Move it outside the skills directory first." >&2
        exit 1
    fi
done

for target in "${targets[@]}"; do
    if [[ ! "$target" -ef "$skill" ]]; then
        mkdir -p "${target%/*}"
        ln -s "$skill" "$target"
    fi
    printf '%s -> %s\n' "$target" "$skill"
done
