# Live Spec: Lifecycle Log and Phase Reads — stamp, get_phase, probe_phase

<!-- Live Spec within the migration-engine charter.
     Parent Charter: .context-index/specs/features/migration-engine/charter.md -->

---
charter: migration-engine
kind: behavioral
status: validated
risk_level: medium
milestone: v1
revision: 3
charter-revision: 4
created: 2026-06-03
updated: 2026-06-03
source-manifest:
  sha: "1c630d1"
  files:
    - extensions/data-migration/engine/get_phase.py
    - extensions/data-migration/engine/lifecycle_errors.py
    - extensions/data-migration/engine/lifecycle_log.py
    - extensions/data-migration/engine/probe_phase.py
    - extensions/data-migration/engine/stamp.py
    - extensions/data-migration/engine/tests/test_get_phase.py
    - extensions/data-migration/engine/tests/test_lifecycle_fixture_target.py
    - extensions/data-migration/engine/tests/test_lifecycle_log.py
    - extensions/data-migration/engine/tests/test_probe_phase.py
    - extensions/data-migration/engine/tests/test_stamp.py
  computed-at: "2026-06-03T21:36:34.788Z"
drift_detected: true
---

## Behavioral Contract

This spec defines the **append-only per-entity lifecycle log** and the three operations over it that
are the engine's phase-state substrate: **`stamp`** (the single writer of a phase transition),
**`get_phase`** (the entity-filtered current-phase read), and **`probe_phase`** (run a phase's
declared source-of-truth probe to test reached/not-reached). Together they make "what phase is this
entity at?" and "advance it by one phase" answerable purely from disk, with no engine-private state.
`stamp` is the sole mutator; `get_phase` and `probe_phase` are read-only.

### Log format (normative)

One JSONL file per entity at `.context-index/lifecycle-state/<slug>.jsonl` (directory overridable;
screened by the path-safety guard). Each line is one event:

```json
{"ts":"<ISO-8601>","entity":"<entity_type>:<slug>","event_type":"phase_transition","from":"<PHASE|P_UNKNOWN>","to":"<PHASE>","evidence":{...}?,"blocker_reason":"<str>"?}
```

Append is **atomic** (single `O_APPEND` line write, or temp-then-rename) so a crash never leaves a
torn record. The file name derives from the entity **slug**; **reads filter by the exact `entity` id**
so co-mingled events from other entities/sub-phases written to the same file are never misattributed.
Two entity types sharing a slug (e.g. `ingestion_pipeline:orders` and `transformation_pipeline:orders`)
**intentionally share one `orders.jsonl`** — the exact-`entity` filter is the **sole integrity
boundary**, and the lifecycle log is trusted at the same level as the local filesystem (single-user
trust model). An `evidence` object, when present, is bounded (see `stamp` below).

## System Constitution Reference

- **Principle:** "Disk + backend are the only truth … single writer per derived state." — The lifecycle log IS the phase state; `stamp` is its only writer; `get_phase` recomputes from it every call.
- **Principle:** "Probe before dispatch … never run a phase whose source-of-truth probe already holds." — `probe_phase` is that probe, read-only and side-effect-free.
- **Principle:** "Fail visibly, never silently." — Every failure is a named code + non-zero exit.
- **Principle:** "Path safety." — All log paths pass the shared path-safety guard before any read/append.

## Actionable Task Map

| Task | Description | Estimated Complexity |
|------|-------------|---------------------|
| Log reader lib | Entity-filtered JSONL iteration + last-transition resolution | small |
| `stamp` writer | Atomic append of one validated `phase_transition` event | medium |
| `get_phase` | Resolve current phase (entity-filtered last `to`) or `P_UNKNOWN` | small |
| `probe_phase` | Execute a phase's contract `probe`; map `reached_when` → reached/not | medium |
| Tests | stamp→get_phase→probe round-trips; entity-filter isolation; **fixture-target** | medium |

## Visual Expectations

Not applicable — CLI/library capability, no UI.

## Acceptance Criteria

- [ ] `stamp` appends exactly one well-formed `phase_transition` line atomically and exits 0.
- [ ] `get_phase` returns the entity-filtered last `to`, or `P_UNKNOWN` when the entity has no events.
- [ ] Reads NEVER misattribute another entity's co-mingled events (entity-filter isolation test passes).
- [ ] `probe_phase` follows the engine-wide exit-code convention (charter Invariants): reached → exit 0; not-reached → exit 1; error → exit 2; **`not-probeable` (`probe.kind: none` or no probe) → exit 3** (undeterminable — never conflated with not-reached's exit 1).
- [ ] `stamp` rejects an unknown entity type or a phase not declared for that type in the contract (named error), but does NOT enforce phase adjacency (ordering is the orchestrator's gate).
- [ ] Each error case below emits its named code + non-zero exit, writing nothing.
- [ ] **Fixture-target (charter contract):** a stamp→get_phase→probe round-trip on a fixture entity (e.g. `transformation_pipeline:order_summary`) using the `adev-migrations-eval` reference contract + a scratch lifecycle log behaves per these behaviors.
- [ ] All quality gates pass (`pytest -q`, `ruff check .`); no constitutional violations.

## Preconditions

- The phase contract loads cleanly (delegated to phase-contract-core).
- The lifecycle-log directory resolves within the project root (path-safety guard).
- `get_phase` and `probe_phase` perform no writes.

## Behaviors

- **When** `stamp` is given `(entity, from, to[, evidence][, blocker_reason])` and `to` is a phase declared for the entity's type, **then** it appends one atomic `phase_transition` event with an ISO-8601 `ts` and exits 0.
- **When** `stamp` is given an `evidence` object exceeding 4 KiB serialized or containing non-printable/credential-shaped values, **then** it fails with `EVIDENCE_TOO_LARGE` / `INVALID_EVIDENCE` (exit 2) — evidence is bounded and printable-only, never a credential sink.
- **When** `stamp` is given a `to` (or `from`) phase not declared for the entity's type, **then** it fails with `UNKNOWN_PHASE:<entity_type>:<phase>` and exit 2, appending nothing.
- **When** `stamp` is given an entity whose `entity_type` is absent from the contract, **then** it fails with `UNKNOWN_ENTITY_TYPE:<entity_type>` and exit 2.
- **When** `get_phase` is given an entity with one or more events, **then** it returns the `to` of the last event whose `entity` exactly matches, ignoring all other entities' lines in the file.
- **When** `get_phase` is given an entity with no matching events, **then** it returns `P_UNKNOWN` and exit 0.
- **When** a read skips one or more malformed *historical* lines, **then** the command's structured output carries a counted, listed `skipped[]` (line numbers) and emits a warning — never a bare silent skip (charter "tolerated faults are counted and surfaced" invariant). The read still exits 0; the count makes the tolerated corruption visible.
- **When** `probe_phase` is given `(entity, phase)` whose contract `probe.kind` is `cli`, **then** it runs `probe.command` (tokens substituted positionally, executed **`shell=False`** per driver-resolution SEC-DR-1) under a default wall-clock timeout (30s, overridable via `--probe-timeout`) and reports reached per `reached_when` (`exit_zero` → child exit 0; `stdout_json_true` → child stdout parses to JSON `true` or `{"reached":true}`); reached → exit 0, not-reached → exit 1.
- **When** `probe_phase` targets a phase with `probe.kind: none` or no `probe`, **then** it reports `not-probeable` and **exit 3** (undeterminable; never "reached", and distinct from not-reached's exit 1 so a caller can tell a missing probe from a genuine not-reached).
- **When** the probe child process errors or times out, **then** `probe_phase` fails with `PROBE_EXEC_ERROR:<entity>:<phase>` and exit 2.
- **When** any log path resolves outside the project root or contains `..`/symlink escape, **then** the operation fails with `PATH_ESCAPE:<path>` and exit 2 before any read/append.
- **When** an append cannot be completed atomically, **then** `stamp` fails with `LOG_APPEND_ERROR` and exit 2, leaving the log unchanged.

## Postconditions

- After a successful `stamp`, the entity's last `phase_transition.to` equals the stamped `to`; no other entity's state changed.
- `get_phase`/`probe_phase` leave the filesystem unchanged.
- On any failure, exactly one named code is emitted and the log is byte-unchanged.

## Error Cases

| Condition | Expected Behavior | Error Code |
|-----------|-------------------|------------|
| `to`/`from` phase not in contract for type | Fail fast, no append | `UNKNOWN_PHASE` (exit 2) |
| Entity type absent from contract | Fail fast | `UNKNOWN_ENTITY_TYPE` (exit 2) |
| Probe child errors / times out | Fail fast | `PROBE_EXEC_ERROR` (exit 2) |
| Log path escapes project root | Reject before read/append | `PATH_ESCAPE` (exit 2) |
| Non-atomic append failure | Leave log unchanged | `LOG_APPEND_ERROR` (exit 2) |
| Malformed *historical* JSONL line | Skip, **count + list in `skipped[]`**, warn; continue read | (warning, exit 0) |
| Malformed line that would be the *resolved last* transition | Escalate — do not silently return a stale phase | `LOG_LAST_LINE_CORRUPT` (exit 2) |
| `evidence` over 4 KiB / non-printable | Reject the stamp | `EVIDENCE_TOO_LARGE` / `INVALID_EVIDENCE` (exit 2) |
