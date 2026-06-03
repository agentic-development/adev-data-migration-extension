"""Test package for the shipped ``data-migration`` domain profile.

The deliverables under ``extensions/data-migration/domain/`` are static config artifacts
(markdown templates + YAML config), so these tests are schema/shape validation rather than unit
logic: every file is parsed and validated against adev's domain-config schema and recognized-
filenames set, ``reviewers.yaml`` is checked for valid severity stamping, the templates are
checked for vendor-neutrality, and the charter-level fixture-target installs the profile into a
scratch project and asserts a clean ``adev domain resolve``.
"""
