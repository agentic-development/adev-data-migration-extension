#!/usr/bin/env node
/**
 * adev board bridge — the thin Node<->Python seam for the adev-native backend.
 *
 * The Python adapter (`adev_native.py`) drives the adev issue board through this
 * script: it spawns `node adev_board_bridge.mjs <op>` (argv only, never a
 * shell string), writes a single JSON payload to stdin, and reads exactly one
 * JSON line from stdout. The bridge performs ONE board operation per invocation
 * and exits 0 on success or non-zero on error.
 *
 * Stdin payload shape:
 *   { "project_root": "<abs path>", "args": { ... op-specific ... } }
 *
 * Supported ops: create, update, list, get, create-epic, list-epics,
 *                update-epic, add-dependency, walk-tree.
 *
 * Error contract (constitution Principle 6 — fail visibly, one named code):
 *   - The issue manager cannot be resolved (missing manifest / unresolvable
 *     `tasks.backend` / INVALID_PROJECT_ROOT):
 *         stdout -> {"error":"STATUS_SINK_UNAVAILABLE"}   exit 2
 *   - Any runtime board-call failure:
 *         stdout -> {"error":"BACKEND_PROJECTION_ERROR","detail":"<=128 chars>"}
 *         exit 2
 * The bridge never prints a raw stack trace, exception object, or any
 * token/cookie/bearer value (Principle 4 — credentials/paths by name only).
 *
 * The adev issue-board library is located by NAME via the `ADEV_ROOT` env var
 * (set by the `adev` shell function and adev skills), never an inlined path.
 *
 * Node >= 18, stdlib + adev-lib only.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const EXIT_FAIL = 2;
const DETAIL_LIMIT = 128;

/** Print one JSON line then exit. */
function emit(obj, code = 0) {
  process.stdout.write(JSON.stringify(obj) + "\n");
  process.exit(code);
}

/** Fail with STATUS_SINK_UNAVAILABLE (manager unresolvable). No stack leak. */
function failUnavailable() {
  emit({ error: "STATUS_SINK_UNAVAILABLE" }, EXIT_FAIL);
}

/** Fail with BACKEND_PROJECTION_ERROR, sanitizing the detail suffix. */
function failProjection(rawDetail) {
  let detail = typeof rawDetail === "string" ? rawDetail : "";
  // Strip newlines so a stack trace can never bleed into the detail, then bound.
  detail = detail.replace(/\s+/g, " ").trim().slice(0, DETAIL_LIMIT);
  emit({ error: "BACKEND_PROJECTION_ERROR", detail }, EXIT_FAIL);
}

/** Read all of stdin and parse it as JSON. */
async function readPayload() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const raw = Buffer.concat(chunks).toString("utf8").trim();
  if (!raw) return {};
  return JSON.parse(raw);
}

/** Resolve the adev issue-board getIssueManager + loadManifest by ADEV_ROOT name. */
async function loadAdevLib() {
  const adevRoot = process.env.ADEV_ROOT;
  if (!adevRoot) return null;
  try {
    const registryUrl = pathToFileURL(
      join(adevRoot, "lib", "issues", "registry.mjs"),
    ).href;
    const manifestUrl = pathToFileURL(
      join(adevRoot, "lib", "manifest.mjs"),
    ).href;
    const [registry, manifestMod] = await Promise.all([
      import(registryUrl),
      import(manifestUrl),
    ]);
    return {
      getIssueManager: registry.getIssueManager,
      loadManifest: manifestMod.loadManifest,
    };
  } catch {
    return null;
  }
}

/**
 * Resolve a live issue manager for `projectRoot`, or null if it cannot be
 * instantiated (missing manifest / unresolvable backend).
 */
async function resolveManager(projectRoot, lib) {
  if (!lib || !projectRoot) return null;
  // Confirm the manifest exists/parses before constructing the adapter so a
  // missing manifest surfaces as "unavailable" rather than a runtime throw.
  try {
    readFileSync(join(projectRoot, ".context-index", "manifest.yaml"), "utf8");
  } catch {
    return null;
  }
  try {
    const manifest = lib.loadManifest(projectRoot);
    return lib.getIssueManager(manifest, projectRoot);
  } catch {
    return null;
  }
}

async function dispatch(op, mgr, args) {
  switch (op) {
    case "create":
      return mgr.create(args);
    case "update":
      return mgr.update(args.id, args.changes || {});
    case "list":
      return mgr.list(args.filters || {});
    case "get":
      return mgr.get(args.id);
    case "create-epic":
      return mgr.createEpic(args);
    case "list-epics":
      return mgr.listEpics(args.filters || {});
    case "update-epic":
      return mgr.updateEpic(args.id, args.changes || {});
    case "add-dependency":
      await mgr.addDependency(args.issue_id, args.depends_on_id);
      return { ok: true };
    case "walk-tree":
      return mgr.walkTree(args.parent_id);
    default: {
      const err = new Error(`unknown op: ${op}`);
      err.__unknownOp = true;
      throw err;
    }
  }
}

async function main() {
  const op = process.argv[2];
  if (!op) failProjection("missing op");

  let payload;
  try {
    payload = await readPayload();
  } catch {
    return failProjection("invalid stdin payload");
  }

  const lib = await loadAdevLib();
  const mgr = await resolveManager(payload.project_root, lib);
  if (!mgr) return failUnavailable();

  let result;
  try {
    result = await dispatch(op, mgr, payload.args || {});
  } catch (err) {
    // Map a board-call failure to the projection code; never leak the stack.
    return failProjection(err && err.code ? String(err.code) : "board call failed");
  }

  emit(result === undefined ? null : result);
}

main().catch(() => failProjection("bridge failure"));
