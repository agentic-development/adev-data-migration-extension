# Architecture Review: beads-adapter

> **Date:** 2026-06-03 · **Verdict:** PASS_WITH_NOTES
> **last-reviewed-revision:** 2
> **file-sha:** a7e0649f7c21cd1cfb3b9d24435890f4e9670b59a7797c14c0d18996f6ba8f0d

Suite review. structural PASS_WITH_NOTES, security PASS_WITH_NOTES, consistency PASS. Implements the three roles over `br` via an injectable `shell=False` invoker; passes the shared conformance suite; credentials by name; no raw `br` output in errors.

**Notes folded into rev 2:** require id/label validation BEFORE argv construction (blocks flag-injection like a leading `--`, even under `shell=False`); 128-char bound on the error suffix.

**PASS_WITH_NOTES.** Ready for `/adev:build`.
