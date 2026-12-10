import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURES = ROOT / "tests" / "fixtures"
SQL_FIXTURES = sorted(FIXTURES.glob("*.sql"))


def load(name: str) -> str:
    from sqlanon import decode_sql_bytes

    return decode_sql_bytes((FIXTURES / name).read_bytes()).text


@pytest.fixture(params=SQL_FIXTURES, ids=lambda p: p.name)
def fixture_sql(request) -> str:
    from sqlanon import decode_sql_bytes

    return decode_sql_bytes(request.param.read_bytes()).text
