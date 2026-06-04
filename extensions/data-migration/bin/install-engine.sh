#!/usr/bin/env bash
#
# install-engine.sh — out-of-band bootstrap for the data-migration extension.
#
# Copies the Python state-machine engine, the skills' helper scripts
# (migrate-bootstrap/bootstrap.py, migrate-orchestrate/orchestrate.py), and the
# contracts/migration-phases.yaml template into a consumer's
# .context-index/scripts/ — the half of the two-step install contract that
# `adev extension install` has no channel for (its provides.* channels carry
# only SKILL.md, recognized domain files, governance entries, and samples).
#
# Contract:
#   Usage:   bash install-engine.sh <consumer-root>
#   Idempotent: a re-run refreshes engine-owned files in place and never alters
#               consumer-owned files outside the engine destinations.
#   Path-safe:  rejects `..` components, absolute escapes, and symlink escapes
#               before any copy (mirrors engine/path_safety.py containment).
#   Credentials by name only: this script references no credentials at all.
#
# Error codes (all exit non-zero, message to stderr):
#   MISSING_ARG          — consumer-root argument missing or empty
#   PATH_ESCAPE          — target escapes the consumer root (.. / symlink / abs)
#   NO_CONTEXT_INDEX     — <consumer-root>/.context-index absent
#   ENGINE_SOURCE_MISSING— engine / helper scripts / contract missing in the
#                          extension source tree
#
# On success a structured JSON summary is printed to stdout (constitution CLI
# convention).

set -euo pipefail

# ── Resolve the extension root from the script's own location ───────────────
# bin/install-engine.sh lives at <EXT_ROOT>/bin/install-engine.sh, so EXT_ROOT
# is the parent of the script's directory. Resolving from BASH_SOURCE makes the
# engine sources discoverable regardless of the caller's cwd.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

die() {
    # die <CODE> <message>
    printf '%s: %s\n' "$1" "$2" >&2
    exit 1
}

# ── MISSING_ARG: consumer root required, before any path resolution ─────────
if [ "$#" -lt 1 ] || [ -z "${1:-}" ]; then
    die "MISSING_ARG" "consumer-root required (usage: install-engine.sh <consumer-root>)"
fi

CONSUMER_ARG="$1"

# Path-safety guard is layered in by Task 2 (PATH_ESCAPE). Task 1 establishes
# the copy + the remaining validations.

# ── NO_CONTEXT_INDEX: consumer must have a .context-index/ ──────────────────
if [ ! -d "${CONSUMER_ARG}/.context-index" ]; then
    die "NO_CONTEXT_INDEX" "run adev:init / adev extension install first (${CONSUMER_ARG}/.context-index absent)"
fi

# ── ENGINE_SOURCE_MISSING: the extension tree must carry the payload ────────
ENGINE_SRC="${EXT_ROOT}/engine"
BOOTSTRAP_SRC="${EXT_ROOT}/skills/migrate-bootstrap/bootstrap.py"
ORCHESTRATE_SRC="${EXT_ROOT}/skills/migrate-orchestrate/orchestrate.py"
CONTRACT_SRC="${EXT_ROOT}/contracts/migration-phases.yaml"

if [ ! -d "${ENGINE_SRC}" ] \
    || [ ! -f "${BOOTSTRAP_SRC}" ] \
    || [ ! -f "${ORCHESTRATE_SRC}" ] \
    || [ ! -f "${CONTRACT_SRC}" ]; then
    die "ENGINE_SOURCE_MISSING" "engine sources / helper scripts / contract not found under ${EXT_ROOT}"
fi

# ── Copy the engine-owned payload into <consumer>/.context-index/scripts/ ───
SCRIPTS_DIR="${CONSUMER_ARG}/.context-index/scripts"

mkdir -p "${SCRIPTS_DIR}"

# Engine tree (excluding transient caches so re-runs do not drift).
mkdir -p "${SCRIPTS_DIR}/engine"
copy_tree() {
    # copy_tree <src-dir> <dest-dir> — copy contents excluding cache dirs.
    local src="$1" dest="$2"
    ( cd "${src}" && find . \
        -type d \( -name '__pycache__' -o -name '.pytest_cache' -o -name '.ruff_cache' \) -prune -o \
        -type f ! -name '*.pyc' -print ) \
        | while IFS= read -r rel; do
            rel="${rel#./}"
            mkdir -p "${dest}/$(dirname "${rel}")"
            cp "${src}/${rel}" "${dest}/${rel}"
        done
}
copy_tree "${ENGINE_SRC}" "${SCRIPTS_DIR}/engine"

# Skills' helper scripts.
mkdir -p "${SCRIPTS_DIR}/skills/migrate-bootstrap" "${SCRIPTS_DIR}/skills/migrate-orchestrate"
cp "${BOOTSTRAP_SRC}" "${SCRIPTS_DIR}/skills/migrate-bootstrap/bootstrap.py"
cp "${ORCHESTRATE_SRC}" "${SCRIPTS_DIR}/skills/migrate-orchestrate/orchestrate.py"

# Phase-contract template.
mkdir -p "${SCRIPTS_DIR}/contracts"
cp "${CONTRACT_SRC}" "${SCRIPTS_DIR}/contracts/migration-phases.yaml"

# ── Structured JSON summary on stdout ───────────────────────────────────────
printf '{"status":"ok","target":"%s","copied":["engine","skills/migrate-bootstrap/bootstrap.py","skills/migrate-orchestrate/orchestrate.py","contracts/migration-phases.yaml"]}\n' \
    "${SCRIPTS_DIR}"
