"""Test package for the phase-contract core (loader, validator, path-safety guard).

Tests import the engine modules directly (``from phase_contract import ...`` /
``from path_safety import ...``), mirroring the shipped ``backends`` package whose
tests import ``from backends import ...``. Pytest inserts the engine root onto
``sys.path`` because ``engine/`` has no ``__init__.py``.
"""
