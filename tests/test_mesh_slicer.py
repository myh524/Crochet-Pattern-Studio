"""Unit and API tests for pure-Python .glb / .obj Mesh Parser & Axis-Slicing Auto-Fit-to-Crochet Engine."""
from __future__ import annotations

import json
import math
import struct

from fastapi.testclient import TestClient

from backend.app.db import OrderRepository
from backend.app.engines import mesh_slicer
from backend.app.main import create_app
from backend.app.schemas.dsl import CreateOrderRequest, GaugeConfig


def _build_lathe_obj(
    rings: list[tuple[float, float, float, float, float]],
    n_seg: int = 24,
) -> bytes:
    """Build a watertight closed lathe OBJ from [(y, r_x, r_z, cx, cz), ...]."""
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []

    # Bottom pole
    y0, _, _, cx0, cz0 = rings[0]
    verts.append((cx0, y0 - 0.05, cz0))
    bot_pole = 1

    ring_starts: list[int] = []
    for y, rx, rz, cx, cz in rings:
        ring_starts.append(len(verts) + 1)
        for k in range(n_seg):
            ang = (2.0 * math.pi * k) / n_seg
            verts.append((cx + math.cos(ang) * rx, y, cz + math.sin(ang) * rz))

    # Top pole
    yt, _, _, cxt, czt = rings[-1]
    verts.append((cxt, yt + 0.05, czt))
    top_pole = len(verts)

    # Bottom cap
    r0 = ring_starts[0]
    for k in range(n_seg):
        faces.append((bot_pole, r0 + ((k + 1) % n_seg), r0 + k))

    # Side quads split into triangles
    for i in range(len(rings) - 1):
        a = ring_starts[i]
        b = ring_starts[i + 1]
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            faces.append((a + k, a + kn, b + kn))
            faces.append((a + k, b + kn, b + k))

    # Top cap
    rt = ring_starts[-1]
    for k in range(n_seg):
        faces.append((top_pole, rt + k, rt + ((k + 1) % n_seg)))

    lines = [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in verts]
    lines.extend(f"f {a} {b} {c}" for a, b, c in faces)
    return ("\n".join(lines) + "\n").encode("utf-8")


def _build_minimal_glb_from_obj(obj_bytes: bytes, scale_xyz: tuple[float, float, float] = (1.0, 1.0, 1.0)) -> bytes:
    """Pack a ParsedMesh into a spec-compliant binary glTF 2.0 (.glb) with node TRS transform."""
    pm = mesh_slicer.parse_obj_bytes(obj_bytes)
    pos_buf = bytearray()
    xs, ys, zs = [], [], []
    for x, y, z in pm.vertices:
        pos_buf.extend(struct.pack("<fff", x, y, z))
        xs.append(x); ys.append(y); zs.append(z)
    idx_buf = bytearray()
    for a, b, c in pm.triangles:
        idx_buf.extend(struct.pack("<HHH", a, b, c))
    while len(pos_buf) % 4 != 0:
        pos_buf.append(0)
    while len(idx_buf) % 4 != 0:
        idx_buf.append(0)

    bin_data = bytes(pos_buf) + bytes(idx_buf)
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "translation": [0.5, 1.0, -0.2], "scale": list(scale_xyz)}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_buf)},
            {"buffer": 0, "byteOffset": len(pos_buf), "byteLength": len(idx_buf)},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(pm.vertices),
                "type": "VEC3",
                "min": [min(xs), min(ys), min(zs)],
                "max": [max(xs), max(ys), max(zs)],
            },
            {
                "bufferView": 1,
                "componentType": 5123,
                "count": len(pm.triangles) * 3,
                "type": "SCALAR",
            },
        ],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    chunk0 = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    chunk1 = struct.pack("<II", len(bin_data), 0x004E4942) + bin_data
    return header + chunk0 + chunk1


def test_slice_bent_anatomical_leg_obj_produces_non_cylinder_and_bends():
    # Sculpted curved leg: foot(r=1.1) -> slim ankle(r=0.72) -> calf(r=1.05, back shift) -> bent knee(front shift) -> thigh(r=1.35)
    rings = [
        (0.0, 1.05, 1.20, 0.0, 0.15),
        (1.0, 0.72, 0.72, 0.0, 0.00),
        (2.0, 0.76, 0.78, 0.0, -0.05),
        (3.5, 1.02, 1.08, 0.0, -0.18),
        (5.0, 0.96, 0.96, 0.0, 0.35),   # sharp knee shift forward (+Z)
        (6.2, 1.02, 1.02, 0.0, 0.55),
        (8.0, 1.32, 1.32, 0.0, 0.25),
        (9.5, 1.36, 1.36, 0.0, 0.10),
    ]
    obj_bytes = _build_lathe_obj(rings)
    res = mesh_slicer.slice_mesh_to_crochet_part(
        data=obj_bytes,
        filename="bent_leg.obj",
        gauge=GaugeConfig(),
        part_name="切片拟合曲腿",
        slice_axis="Y",
        target_height_cm=9.5,
        closed_start=True,
        closed_end=False,
    )
    assert res["lint_passed"] is True
    assert res["lint_errors"] == 0
    assert res["fit_report"]["fit_score_pct"] >= 80.0
    counts = [r.stitches_out for r in res["part"].rounds]
    # Must show real thickness variation (slim ankle vs fuller thigh), NOT a uniform cylinder!
    assert max(counts) - min(counts[2:-1]) >= 4
    # Must auto-detect at least one bend/eccentric feature!
    assert (
        res["fit_report"]["bend_va_rounds"]
        + res["fit_report"]["short_row_rounds"]
        + res["fit_report"]["eccentric_rounds"]
        >= 1
    )


def test_slice_binary_glb_pear_gourd_preserves_waist_pinch():
    # Two-lobe hourglass / gourd pear: wide lower belly -> narrow waist -> upper dome
    rings = [
        (0.0, 0.8, 0.8, 0.0, 0.0),
        (1.5, 2.5, 2.5, 0.0, 0.0),
        (3.0, 2.8, 2.8, 0.0, 0.0),
        (4.8, 1.5, 1.5, 0.0, 0.0),  # clear waist pinch
        (6.5, 2.3, 2.3, 0.0, 0.0),
        (8.0, 2.0, 2.0, 0.0, 0.0),
        (9.2, 0.7, 0.7, 0.0, 0.0),
    ]
    glb_bytes = _build_minimal_glb_from_obj(_build_lathe_obj(rings), scale_xyz=(2.0, 2.0, 2.0))
    res = mesh_slicer.slice_mesh_to_crochet_part(
        data=glb_bytes,
        filename="gourd_doll.glb",
        gauge=GaugeConfig(),
        slice_axis="Y",
        target_height_cm=10.0,
    )
    assert res["lint_passed"] is True
    assert res["fit_report"]["fit_score_pct"] >= 82.0
    counts = [r.stitches_out for r in res["part"].rounds]
    n = len(counts)
    lower_max = max(counts[: n // 2])
    waist_min = min(counts[n // 3 : (2 * n) // 3])
    upper_max = max(counts[n // 2 :])
    assert lower_max > waist_min + 4
    assert upper_max > waist_min + 2


def test_slice_horizontal_z_axis_and_api_fit_into_order(tmp_path):
    # Horizontal animal body rotated so length lies along Z
    rings_y = [
        (0.0, 0.7, 0.7, 0.0, 0.0),
        (1.5, 1.6, 1.5, 0.0, 0.0),
        (4.0, 2.3, 2.1, 0.0, 0.2),
        (6.5, 2.1, 1.9, 0.0, 0.1),
        (8.0, 0.8, 0.8, 0.0, 0.0),
    ]
    # Build OBJ with Y and Z swapped so long axis is Z!
    base_pm = mesh_slicer.parse_obj_bytes(_build_lathe_obj(rings_y))
    lines = [f"v {x:.5f} {z:.5f} {y:.5f}" for x, y, z in base_pm.vertices]
    lines.extend(f"f {a + 1} {b + 1} {c + 1}" for a, b, c in base_pm.triangles)
    horiz_obj = ("\n".join(lines) + "\n").encode("utf-8")

    # 1. Direct Z-axis slice
    res_z = mesh_slicer.slice_mesh_to_crochet_part(
        data=horiz_obj,
        filename="animal_body.obj",
        gauge=GaugeConfig(),
        slice_axis="Z",
        target_height_cm=9.0,
    )
    assert res_z["lint_passed"] is True
    assert abs(res_z["part"].profile.rotation_3d[0] + math.pi * 0.5) < 0.01

    # 2. FastAPI /api/mesh/slice-fit and /api/orders/{id}/fit-mesh round-trip
    app = create_app(repo=OrderRepository(db_path=tmp_path / "mesh_api.db"), orders_dir=tmp_path / "orders")
    client = TestClient(app)

    r_prev = client.post(
        "/api/mesh/slice-fit",
        files={"file": ("animal_body.obj", horiz_obj, "text/plain")},
        data={"slice_axis": "Z", "target_height_cm": "9.0"},
    )
    assert r_prev.status_code == 200
    assert r_prev.json()["lint_passed"] is True
    assert r_prev.json()["fit_report"]["fit_score_pct"] >= 80.0

    # Create order then fit mesh into it
    r_ord = client.post(
        "/api/orders",
        json=CreateOrderRequest(title="3D切片测试单", raw_description="测试用3D参考壳拟合小动物").model_dump(),
    )
    assert r_ord.status_code == 200
    oid = r_ord.json()["order_id"]

    r_fit = client.post(
        f"/api/orders/{oid}/fit-mesh",
        files={"file": ("animal_body.obj", horiz_obj, "text/plain")},
        data={"target_part_id": "__new__", "slice_axis": "Z", "target_height_cm": "9.0", "part_name": "切片拟合动物体"},
    )
    assert r_fit.status_code == 200
    body = r_fit.json()
    assert body["fitted_part_id"] == "mesh_fit_1"
    assert any(p["part_id"] == "mesh_fit_1" for p in body["spec"]["parts"])
    assert any(p["part_id"] == "mesh_fit_1" for p in body["preview_3d"]["parts"])
