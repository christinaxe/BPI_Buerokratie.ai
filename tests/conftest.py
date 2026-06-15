"""Session-wide test setup.

Generates synthetic PDF fixtures on session start so the extractor and
pipeline tests have something to read. Cheap (< a few hundred ms total)
and means we never commit binary PDFs to the repo.
"""
from __future__ import annotations

import pytest

from tests.fixtures.generate_fixtures import generate_all


@pytest.fixture(scope="session", autouse=True)
def _build_synthetic_fixtures():
    generate_all()
    yield
