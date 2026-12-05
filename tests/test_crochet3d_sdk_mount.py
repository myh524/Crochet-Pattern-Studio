"""Regression tests verifying single-source-of-truth mounting of crochet-3d-preview/src at /crochet3d-sdk/."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.config import FRONTEND_DIR
from backend.app.db import OrderRepository
from backend.app.main import create_app


def test_single_source_crochet3d_sdk_mount(tmp_path):
    # Ensure duplicate vendor copy is permanently removed
    assert not (FRONTEND_DIR / "vendor" / "crochet3d").exists()
    assert (FRONTEND_DIR / "js" / "studioAdapter.js").is_file()

    app = create_app(
        repo=OrderRepository(db_path=tmp_path / "sdk_test.db"),
        orders_dir=tmp_path / "orders",
    )
    client = TestClient(app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    payload = r_health.json()
    assert payload["crochet3d_sdk_connected"] is True
    assert "crochet-3d-preview" in payload["crochet3d_sdk_dir"].replace("\\", "/")

    for rel in (
        "viewport/Viewport3D.js",
        "viewport/yarnTiles.js",
        "engine/simWorker.js",
        "engine/topology.js",
        "engine/xpbdSolver.js",
        "engine/projectFile.js",
        "engine/branchMerger.js",
    ):
        r = client.get(f"/crochet3d-sdk/{rel}")
        assert r.status_code == 200, rel
        assert "no-store" in r.headers.get("cache-control", "")
