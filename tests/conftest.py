import pytest

from generate_data import build_database
from queries import connect_readonly


@pytest.fixture(scope="session")
def db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "fund_reporting.db"
    build_database(path)
    return path


@pytest.fixture(scope="session")
def clean_db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("clean") / "fund_reporting_clean.db"
    build_database(path, inject_errors=False)
    return path


@pytest.fixture
def conn(db_path):
    c = connect_readonly(db_path)
    yield c
    c.close()
