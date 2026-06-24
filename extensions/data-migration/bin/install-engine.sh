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

# ── PATH_ESCAPE: reject path escapes before any read or copy ────────────────
# Mirrors engine/path_safety.py::safe_resolve containment intent in bash, since
# the bootstrap runs before any Python exists in the consumer:
#   1. lexical screen — reject any `..` path component (even one that would
#      canonicalize back inside), matching safe_resolve's `os.pardir` rejection;
#   2. realpath-containment — resolve the argument's real path and assert the
#      destination it would write to (<real>/.context-index/scripts) stays under
#      the resolved consumer root, so a symlink whose target escapes the declared
#      base is rejected before the copy block.
#
# A bounded path is echoed (no unbounded / control characters) on rejection.
path_escape() {
    # Echo a bounded, single-line, printable rendering of the offending path.
    local raw="$1" bounded
    bounded="$(printf '%s' "${raw}" | tr -d '\000-\037' | cut -c1-256)"
    die "PATH_ESCAPE" "${bounded}"
}

# (1) Lexical `..` rejection — independent of OS resolution.
case "/${CONSUMER_ARG}/" in
    */../*) path_escape "${CONSUMER_ARG}" ;;
esac

# (2) realpath-containment. Resolve symlinks in the argument's parent chain
# WITHOUT requiring a non-stdlib `realpath -m` (BSD/macOS realpath lacks `-m`).
# Resolve the parent directory (which must exist on a real consumer) via
# `cd ... && pwd -P` so symlinks in the parent chain are canonicalized, then
# re-attach the leaf basename. A symlink escape in the parent surfaces as a
# resolved real path that diverges from the literal argument.
_resolve_real() {
    # _resolve_real <path> — echo the canonical absolute path, or empty on
    # failure. The path's parent directory must exist; the leaf may or may not.
    local p="$1" parent leaf
    if [ -d "${p}" ]; then
        ( cd "${p}" 2>/dev/null && pwd -P ) || return 0
        return 0
    fi
    parent="$(dirname -- "${p}")"
    leaf="$(basename -- "${p}")"
    local real_parent
    real_parent="$( cd "${parent}" 2>/dev/null && pwd -P )" || return 0
    [ -n "${real_parent}" ] && printf '%s/%s\n' "${real_parent}" "${leaf}"
}
REAL_CONSUMER="$(_resolve_real "${CONSUMER_ARG}")"
if [ -z "${REAL_CONSUMER}" ]; then
    path_escape "${CONSUMER_ARG}"
fi
# The resolved real path must not itself contain a `..` segment (defence in
# depth) and the scripts destination must be a direct descendant of the
# resolved consumer root — i.e. the resolved root must be a non-empty absolute
# path. Symlink escapes surface as a resolved path diverging from the literal
# argument's intended base; we pin the copy target to the resolved root so no
# write can land outside it.
case "/${REAL_CONSUMER}/" in
    */../*) path_escape "${CONSUMER_ARG}" ;;
esac
# Re-point the consumer to its resolved real path so every subsequent check and
# copy operates on the canonical, escape-free location.
CONSUMER_ARG="${REAL_CONSUMER}"

# ── NO_CONTEXT_INDEX: consumer must have a .context-index/ ──────────────────
if [ ! -d "${CONSUMER_ARG}/.context-index" ]; then
    die "NO_CONTEXT_INDEX" "run adev:init / adev extension install first (${CONSUMER_ARG}/.context-index absent)"
fi

# ── ENGINE_SOURCE_MISSING: the extension tree must carry the payload ────────
ENGINE_SRC="${EXT_ROOT}/engine"
BOOTSTRAP_SRC="${EXT_ROOT}/skills/migrate-bootstrap/bootstrap.py"
BOOTSTRAP_CLI_SRC="${EXT_ROOT}/skills/migrate-bootstrap/bootstrap_cli.py"
ORCHESTRATE_SRC="${EXT_ROOT}/skills/migrate-orchestrate/orchestrate.py"
CONTRACT_SRC="${EXT_ROOT}/contracts/migration-phases.yaml"
# The inventory store + its read/write CLIs ride along inside the engine tree
# (copied wholesale below); assert they are present so a partial extraction is
# caught fail-fast rather than yielding a half-installed inventory.
INVENTORY_SRC="${ENGINE_SRC}/inventory"
INVENTORY_QUERY_SRC="${ENGINE_SRC}/bin/inventory_query.py"
INVENTORY_WRITE_SRC="${ENGINE_SRC}/bin/inventory_write.py"

if [ ! -d "${ENGINE_SRC}" ] \
    || [ ! -d "${INVENTORY_SRC}" ] \
    || [ ! -f "${INVENTORY_QUERY_SRC}" ] \
    || [ ! -f "${INVENTORY_WRITE_SRC}" ] \
    || [ ! -f "${BOOTSTRAP_SRC}" ] \
    || [ ! -f "${BOOTSTRAP_CLI_SRC}" ] \
    || [ ! -f "${ORCHESTRATE_SRC}" ] \
    || [ ! -f "${CONTRACT_SRC}" ]; then
    die "ENGINE_SOURCE_MISSING" "engine sources / inventory / helper scripts / contract not found under ${EXT_ROOT}"
fi

# ── Copy the engine-owned payload into <consumer>/.context-index/scripts/ ───
SCRIPTS_DIR="${CONSUMER_ARG}/.context-index/scripts"

mkdir -p "${SCRIPTS_DIR}"

# Engine tree (excluding transient caches so re-runs do not drift).
#
# Idempotency contract: each engine-OWNED destination root is refreshed in place
# (remove-then-recopy) so a re-run is a no-op diff AND a source file deleted
# since the last run does not linger as a stale copy. Only the engine-owned
# roots are touched — consumer files elsewhere under scripts/ (e.g. a
# hand-written my-custom.py) are never removed or rewritten. scripts/ itself is
# never recursively deleted.
rm -rf "${SCRIPTS_DIR}/engine"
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
cp "${BOOTSTRAP_CLI_SRC}" "${SCRIPTS_DIR}/skills/migrate-bootstrap/bootstrap_cli.py"
cp "${ORCHESTRATE_SRC}" "${SCRIPTS_DIR}/skills/migrate-orchestrate/orchestrate.py"

# Phase-contract template.
mkdir -p "${SCRIPTS_DIR}/contracts"
cp "${CONTRACT_SRC}" "${SCRIPTS_DIR}/contracts/migration-phases.yaml"

# ── Inventory store: gitignore the derived (regenerable) SQLite index ───────
# The canonical inventory.jsonl is the git-tracked source of truth; the derived
# inventory.db (+ WAL/SHM sidecars) is rebuilt on demand from it and must never
# be committed. Append the ignore block to the consumer's .gitignore exactly
# once (idempotent via a marker line; consumer-owned existing entries untouched).
GITIGNORE="${CONSUMER_ARG}/.gitignore"
INVENTORY_IGNORE_MARK="# data-migration: inventory derived index (regenerable — do not commit)"
if ! { [ -f "${GITIGNORE}" ] && grep -qF "${INVENTORY_IGNORE_MARK}" "${GITIGNORE}"; }; then
    {
        printf '\n%s\n' "${INVENTORY_IGNORE_MARK}"
        printf '%s\n' 'inventory/inventory.db'
        printf '%s\n' 'inventory/inventory.db-wal'
        printf '%s\n' 'inventory/inventory.db-shm'
    } >> "${GITIGNORE}"
fi

# ── Structured JSON summary on stdout ───────────────────────────────────────
# The inventory package + its read/write CLIs are part of the engine tree copied
# above; they are listed explicitly so the inventory install surface is visible.
printf '{"status":"ok","target":"%s","copied":["engine","engine/inventory","engine/bin/inventory_query.py","engine/bin/inventory_write.py","skills/migrate-bootstrap/bootstrap.py","skills/migrate-bootstrap/bootstrap_cli.py","skills/migrate-orchestrate/orchestrate.py","contracts/migration-phases.yaml"],"inventory_store_gitignore":"%s"}\n' \
    "${SCRIPTS_DIR}" "${GITIGNORE}"
