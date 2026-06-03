"""Runs the reusable adapter-conformance suite against the FakeBackend.

The adev-native and beads specs reuse the same suite by passing their own
``make_adapter`` factory. Nothing here is fake-specific (the fake's call_log is
NOT asserted by the conformance suite — that is a fake-only concern tested in
test_fake.py).
"""

from backends import conformance
from backends.fake import FakeBackend


def _make_adapter():
    return FakeBackend()


def test_fake_passes_adapter_conformance_suite():
    # run_conformance raises AssertionError on the first contract violation.
    conformance.run_conformance(_make_adapter)
