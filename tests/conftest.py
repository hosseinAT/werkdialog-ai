"""Never point the integration suite at an existing service database."""

import pytest
from sqlalchemy.engine import make_url

from werkdialog.db import database_url


@pytest.fixture(scope="session", autouse=True)
def isolation():
    if not (make_url(database_url()).database or "").endswith("_test"):
        pytest.fail("Use a separate PostgreSQL database ending in _test. See docs/development.md.")
