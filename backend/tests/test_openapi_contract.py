"""The frontend's types are generated from frontend/openapi.json: it must match the live API."""

import json
from pathlib import Path

import pytest

from app.cli import main

SNAPSHOT = Path(__file__).resolve().parents[2] / "frontend" / "openapi.json"


@pytest.mark.skipif(not SNAPSHOT.exists(), reason="frontend/ not present (e.g. backend-only image)")
def test_frontend_openapi_snapshot_is_current(tmp_path):
    out = tmp_path / "openapi.json"
    main(["openapi", "--out", str(out)])
    assert json.loads(out.read_text()) == json.loads(SNAPSHOT.read_text()), (
        "frontend/openapi.json is stale. Run, from frontend/: npm run gen:openapi && npm run gen:api"
    )
