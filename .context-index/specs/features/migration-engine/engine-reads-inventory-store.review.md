---
last-reviewed-revision: 2
file-sha: 23d817239ec4d9b3a56037a58ee26971f851afd207ef2f6a5b476145d97d0539
---

# Architecture Review: engine-reads-inventory-store

> **Date:** 2026-06-23
> **Verdict:** PASS_WITH_NOTES

## Summary

Combined structural+security+consistency review. No blockers. Warnings addressed in rev 2:
(1) backend_projection splits into desired_source (inventory store) + current_source (task backend)
so the idempotency diff compares store-truth vs backend-present (critical correctness); (2) InventoryStoreSource
routes via the InventoryStore API so the access-surface guard stays green with no allowlist change (and an
acceptance asserts it is NOT allowlisted); (3) store read faults surface as ENTITY_SOURCE_UNAVAILABLE via
load_entities' existing wrapper; (4) noted read() may refresh inventory.db (import-if-stale); (5) explicit
--store-dir flag (default inventory/). Design is sound against the real EntitySource/InventoryStore APIs;
core algorithms unchanged. Constitution-aligned (P2/P3/P6). Ready for /adev:plan.
