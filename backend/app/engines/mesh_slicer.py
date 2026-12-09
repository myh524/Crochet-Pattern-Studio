"""Pure-Python .glb / .obj Mesh Parser & Axis-Slicing Auto-Fit-to-Crochet Engine.

Zero external geometry dependencies (stdlib only: struct, json, math).
Takes an external 3D reference mesh (.glb binary glTF 2.0 or ASCII .obj), normalizes it to
target physical height (matching Viewport3D.js 1:1), optionally crops a normalized sub-region
ROI (to isolate a single limb/head/tail/body), slices along Y/Z/X at true meridional crochet
row heights, extracts perimeter -> target_stitches, centroid drift -> opposing V+A / Short Rows,
and radial eccentricity -> shaping_zone, and compiles a strict-conservation FREEFORM_SCULPT
PartPattern with millimeter-level fit diagnostics.
"""
from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass
from typing import Any, Optional

from backend.app.config import lookup_yarn_stuffing_inflate
from backend.app.engines import linter, stitch_math
from backend.app.engines.mesh_boundaries import classify_boundaries, open_section_metrics
from backend.app.schemas.dsl import (
    DesignBrief,
    FreeformSculptSpec,
    GaugeConfig,
    PartCategory,
    PartPattern,
    PartProfile,
    PatternSpec,
    ProfileStation,
    ShapePrimitive,
)


@dataclass
class ParsedMesh:
    """Flat triangle soup: vertices = [(x, y, z), ...], triangles = [(i0, i1, i2), ...]."""
    vertices: list[tuple[float, float, float]]
    triangles: list[tuple[int, int, int]]
    mesh_count: int = 1


# ---------------------------------------------------------------------------
# 1. Pure-Python 4x4 Matrix & Quaternion Helpers (for glTF 2.0 node hierarchy)
# ---------------------------------------------------------------------------
def _mat4_identity() -> list[float]:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_mul(a: list[float], b: list[float]) -> list[float]:
    """Column-major 4x4 matrix multiply (matches glTF / Three.js convention)."""
    out = [0.0] * 16
    for col in range(4):
        b0 = b[col * 4 + 0]
        b1 = b[col * 4 + 1]
        b2 = b[col * 4 + 2]
        b3 = b[col * 4 + 3]
        for row in range(4):
            out[col * 4 + row] = (
                a[0 * 4 + row] * b0
                + a[1 * 4 + row] * b1
                + a[2 * 4 + row] * b2
                + a[3 * 4 + row] * b3
            )
    return out


def _mat4_from_trs(
    t: list[float],
    q: list[float],
    s: list[float],
) -> list[float]:
    tx, ty, tz = float(t[0]), float(t[1]), float(t[2])
    qx, qy, qz, qw = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    sx, sy, sz = float(s[0]), float(s[1]), float(s[2])

    x2, y2, z2 = qx + qx, qy + qy, qz + qz
    xx, xy, xz = qx * x2, qx * y2, qx * z2
    yy, yz, zz = qy * y2, qy * z2, qz * z2
    wx, wy, wz = qw * x2, qw * y2, qw * z2

    return [
        (1.0 - (yy + zz)) * sx, (xy + wz) * sx,         (xz - wy) * sx,         0.0,
        (xy - wz) * sy,         (1.0 - (xx + zz)) * sy, (yz + wx) * sy,         0.0,
        (xz + wy) * sz,         (yz - wx) * sz,         (1.0 - (xx + yy)) * sz, 0.0,
        tx,                     ty,                     tz,                     1.0,
    ]


def _apply_mat4(m: list[float], x: float, y: float, z: float) -> tuple[float, float, float]:
    nx = m[0] * x + m[4] * y + m[8] * z + m[12]
    ny = m[1] * x + m[5] * y + m[9] * z + m[13]
    nz = m[2] * x + m[6] * y + m[10] * z + m[14]
    return (nx, ny, nz)


# ---------------------------------------------------------------------------
# 2. Pure-Python .obj and binary .glb (glTF 2.0) Parsers
# ---------------------------------------------------------------------------
def parse_obj_bytes(data: bytes) -> ParsedMesh:
    text = data.decode("utf-8", errors="ignore")
    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("v "):
            parts = line.split()
            if len(parts) >= 4:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif line.startswith("f "):
            toks = line.split()[1:]
            if len(toks) < 3:
                continue
            v_total = len(vertices)
            idxs: list[int] = []
            for tok in toks:
                raw_idx = int(tok.split("/")[0])
                idx = v_total + raw_idx if raw_idx < 0 else raw_idx - 1
                if 0 <= idx < v_total:
                    idxs.append(idx)
            for k in range(1, len(idxs) - 1):
                triangles.append((idxs[0], idxs[k], idxs[k + 1]))

    if not vertices or not triangles:
        raise ValueError("OBJ 文件中未解析到有效的顶点与三角面")
    return ParsedMesh(vertices=vertices, triangles=triangles, mesh_count=1)


def parse_glb_bytes(data: bytes) -> ParsedMesh:
    if len(data) < 20:
        raise ValueError("GLB 文件过小，不是有效的 binary glTF 2.0 文件")
    magic, version, _total_len = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise ValueError("无效的 GLB 文件头（请确认导出为标准 binary .glb 或 .obj）")
    if version != 2:
        raise ValueError(f"暂仅支持 glTF 2.0（当前版本 {version}）")

    offset = 12
    json_chunk: Optional[dict[str, Any]] = None
    bin_chunk: Optional[bytes] = None
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk_payload = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == 0x4E4F534A:  # JSON
            json_chunk = json.loads(chunk_payload.decode("utf-8"))
        elif chunk_type == 0x004E4942:  # BIN
            bin_chunk = chunk_payload

    if not json_chunk or bin_chunk is None:
        raise ValueError("GLB 缺少 JSON 或内嵌 BIN 缓冲块（请导出单文件 binary .glb）")

    exts_req = json_chunk.get("extensionsRequired") or []
    if "KHR_draco_mesh_compression" in exts_req:
        raise ValueError(
            "该 GLB 使用了 Draco 几何压缩，请先在建模软件/平台导出时关闭 Draco 压缩或导出为 .obj 格式"
        )

    accessors = json_chunk.get("accessors") or []
    buffer_views = json_chunk.get("bufferViews") or []
    meshes = json_chunk.get("meshes") or []
    nodes = json_chunk.get("nodes") or []
    scenes = json_chunk.get("scenes") or []

    comp_fmt = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    type_cnt = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def _read_accessor(acc_idx: int) -> list[tuple[float, ...]]:
        acc = accessors[acc_idx]
        if "bufferView" not in acc:
            return []
        bv = buffer_views[acc["bufferView"]]
        byte_off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        c_code, c_size = comp_fmt.get(int(acc["componentType"]), ("f", 4))
        n_comp = type_cnt.get(str(acc["type"]), 1)
        stride = int(bv.get("byteStride", 0)) or (c_size * n_comp)
        count = int(acc["count"])
        pack_str = "<" + (c_code * n_comp)
        out: list[tuple[float, ...]] = []
        for i in range(count):
            pos = byte_off + i * stride
            out.append(struct.unpack_from(pack_str, bin_chunk, pos))
        return out

    # Compute node world matrices
    world_mats: dict[int, list[float]] = {}

    def _node_local(nd: dict[str, Any]) -> list[float]:
        mat = nd.get("matrix")
        if isinstance(mat, list) and len(mat) == 16:
            return [float(v) for v in mat]
        t = nd.get("translation") or [0.0, 0.0, 0.0]
        q = nd.get("rotation") or [0.0, 0.0, 0.0, 1.0]
        s = nd.get("scale") or [1.0, 1.0, 1.0]
        return _mat4_from_trs(t, q, s)

    def _visit(n_idx: int, parent_m: list[float]) -> None:
        if n_idx < 0 or n_idx >= len(nodes):
            return
        nd = nodes[n_idx]
        wm = _mat4_mul(parent_m, _node_local(nd))
        world_mats[n_idx] = wm
        for c_idx in nd.get("children") or []:
            _visit(int(c_idx), wm)

    default_scene = int(json_chunk.get("scene", 0))
    root_nodes = (
        scenes[default_scene].get("nodes", [])
        if 0 <= default_scene < len(scenes)
        else list(range(len(nodes)))
    )
    id_m = _mat4_identity()
    for r_idx in root_nodes:
        _visit(int(r_idx), id_m)

    all_verts: list[tuple[float, float, float]] = []
    all_tris: list[tuple[int, int, int]] = []
    prim_count = 0

    def _append_mesh(mesh_idx: int, wm: list[float]) -> None:
        nonlocal prim_count
        if mesh_idx < 0 or mesh_idx >= len(meshes):
            return
        for prim in meshes[mesh_idx].get("primitives") or []:
            if "KHR_draco_mesh_compression" in (prim.get("extensions") or {}):
                raise ValueError(
                    "该 GLB 网格块启用了 Draco 压缩，请导出未压缩 .glb 或 .obj 格式"
                )
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            raw_pos = _read_accessor(int(attrs["POSITION"]))
            if not raw_pos:
                continue
            base_v = len(all_verts)
            for p in raw_pos:
                all_verts.append(_apply_mat4(wm, float(p[0]), float(p[1]), float(p[2])))
            if "indices" in prim:
                raw_idx = _read_accessor(int(prim["indices"]))
                flat_idx = [int(x[0]) for x in raw_idx]
            else:
                flat_idx = list(range(len(raw_pos)))
            for k in range(0, len(flat_idx) - 2, 3):
                all_tris.append((base_v + flat_idx[k], base_v + flat_idx[k + 1], base_v + flat_idx[k + 2]))
            prim_count += 1

    if nodes:
        for i, nd in enumerate(nodes):
            if "mesh" in nd:
                _append_mesh(int(nd["mesh"]), world_mats.get(i, id_m))
    else:
        for i in range(len(meshes)):
            _append_mesh(i, id_m)

    if not all_verts or not all_tris:
        raise ValueError("GLB 文件中未解析到有效三角网格")
    return ParsedMesh(vertices=all_verts, triangles=all_tris, mesh_count=max(1, prim_count))


def parse_mesh_bytes(data: bytes, filename: str) -> ParsedMesh:
    lower = (filename or "").strip().lower()
    if lower.endswith(".obj"):
        return parse_obj_bytes(data)
    if lower.endswith(".glb"):
        return parse_glb_bytes(data)
    # Fallback sniff magic bytes
    if len(data) >= 4 and data[:4] == b"glTF":
        return parse_glb_bytes(data)
    return parse_obj_bytes(data)


# ---------------------------------------------------------------------------
# 3. Normalization, ROI Cropping & Exact Cross-Section Plane Slicing
# ---------------------------------------------------------------------------
def normalize_mesh_cm(
    mesh: ParsedMesh,
    target_height_cm: float = 16.0,
    rot_y_deg: float = 0.0,
) -> tuple[ParsedMesh, dict[str, float]]:
    """Normalize mesh identically to Viewport3D.loadReferenceModelBuffer (centered X/Z, resting Y=0)."""
    xs = [v[0] for v in mesh.vertices]
    ys = [v[1] for v in mesh.vertices]
    zs = [v[2] for v in mesh.vertices]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    sx = max_x - min_x
    sy = max_y - min_y
    sz = max_z - min_z
    cx = (min_x + max_x) * 0.5
    cz = (min_z + max_z) * 0.5
    raw_max = max(sy, sx, sz, 1e-4)
    scale = max(2.0, float(target_height_cm)) / raw_max

    rad = math.radians(rot_y_deg or 0.0)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)

    norm_verts: list[tuple[float, float, float]] = []
    n_min_x = n_min_y = n_min_z = float("inf")
    n_max_x = n_max_y = n_max_z = float("-inf")
    for vx, vy, vz in mesh.vertices:
        rx0 = (vx - cx) * scale
        ry0 = (vy - min_y) * scale
        rz0 = (vz - cz) * scale
        if abs(rad) > 1e-5:
            rx = rx0 * cos_r + rz0 * sin_r
            rz = -rx0 * sin_r + rz0 * cos_r
        else:
            rx, rz = rx0, rz0
        norm_verts.append((rx, ry0, rz))
        if rx < n_min_x: n_min_x = rx
        if rx > n_max_x: n_max_x = rx
        if ry0 < n_min_y: n_min_y = ry0
        if ry0 > n_max_y: n_max_y = ry0
        if rz < n_min_z: n_min_z = rz
        if rz > n_max_z: n_max_z = rz

    bounds = {
        "min_x": n_min_x, "max_x": n_max_x, "size_x": n_max_x - n_min_x,
        "min_y": n_min_y, "max_y": n_max_y, "size_y": n_max_y - n_min_y,
        "min_z": n_min_z, "max_z": n_max_z, "size_z": n_max_z - n_min_z,
    }
    return ParsedMesh(vertices=norm_verts, triangles=mesh.triangles, mesh_count=mesh.mesh_count), bounds


def _slice_plane_metrics(
    mesh: ParsedMesh,
    tri_spans: list[tuple[float, float, int]],
    axis_idx: int,
    u_idx: int,
    v_idx: int,
    s_val: float,
    roi_bounds: Optional[tuple[float, float, float, float, float, float]] = None,
    n_sectors: int = 48,
) -> Optional[dict[str, float]]:
    """Intersect triangles with plane `coord[axis_idx] == s_val` and compute outer-envelope perimeter & centroid."""
    pts_2d: list[tuple[float, float]] = []
    segments_2d = []
    verts = mesh.vertices
    tris = mesh.triangles

    for t_min, t_max, t_idx in tri_spans:
        if s_val < t_min or s_val > t_max:
            continue
        i0, i1, i2 = tris[t_idx]
        p = (verts[i0], verts[i1], verts[i2])
        if roi_bounds is not None:
            rx0, rx1, ry0, ry1, rz0, rz1 = roi_bounds
            tx = (p[0][0] + p[1][0] + p[2][0]) / 3.0
            ty = (p[0][1] + p[1][1] + p[2][1]) / 3.0
            tz = (p[0][2] + p[1][2] + p[2][2]) / 3.0
            if tx < rx0 or tx > rx1 or ty < ry0 or ty > ry1 or tz < rz0 or tz > rz1:
                continue

        d = (p[0][axis_idx] - s_val, p[1][axis_idx] - s_val, p[2][axis_idx] - s_val)
        hit_pts: list[tuple[float, float]] = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            da, db = d[a], d[b]
            if (da <= 0.0 and db > 0.0) or (db <= 0.0 and da > 0.0) or (da == 0.0 and db == 0.0):
                if abs(db - da) < 1e-9:
                    hit_pts.append((p[a][u_idx], p[a][v_idx]))
                else:
                    t = -da / (db - da)
                    u = p[a][u_idx] + t * (p[b][u_idx] - p[a][u_idx])
                    v = p[a][v_idx] + t * (p[b][v_idx] - p[a][v_idx])
                    hit_pts.append((u, v))
        if len(hit_pts) >= 2:
            segments_2d.append((hit_pts[0],hit_pts[1]))
            pts_2d.append(hit_pts[0])
            pts_2d.append(hit_pts[1])
            # Also midpoint for denser angular sampling on large triangles
            pts_2d.append(((hit_pts[0][0] + hit_pts[1][0]) * 0.5, (hit_pts[0][1] + hit_pts[1][1]) * 0.5))

    if len(pts_2d) < 6:
        return None

    # Robust bounding-box center first, then refine with outer angular envelope
    us = [q[0] for q in pts_2d]
    vs = [q[1] for q in pts_2d]
    min_u, max_u = min(us), max(us)
    min_v, max_v = min(vs), max(vs)
    cu = (min_u + max_u) * 0.5
    cv = (min_v + max_v) * 0.5

    sector_r = [0.0] * n_sectors
    sector_hit = [False] * n_sectors
    two_pi = 2.0 * math.pi
    for u, v in pts_2d:
        du = u - cu
        dv = v - cv
        r = math.hypot(du, dv)
        ang = math.atan2(dv, du)
        if ang < 0.0:
            ang += two_pi
        b = int((ang / two_pi) * n_sectors) % n_sectors
        if r > sector_r[b]:
            sector_r[b] = r
            sector_hit[b] = True

    hit_indices = [i for i, ok in enumerate(sector_hit) if ok]
    if len(hit_indices) < 4:
        return None

    # Fill sparse sectors cleanly via circular linear interpolation
    for i in range(n_sectors):
        if sector_hit[i]:
            continue
        prev_i = next((j for step in range(1, n_sectors) for j in [(i - step) % n_sectors] if sector_hit[j]), i)
        next_i = next((j for step in range(1, n_sectors) for j in [(i + step) % n_sectors] if sector_hit[j]), i)
        d_prev = (i - prev_i) % n_sectors
        d_next = (next_i - i) % n_sectors
        denom = max(1, d_prev + d_next)
        sector_r[i] = sector_r[prev_i] * (d_next / denom) + sector_r[next_i] * (d_prev / denom)

    # Compute exact polygon perimeter of the 48-sector outer wrap loop + refined centroid
    loop_pts: list[tuple[float, float]] = []
    for i in range(n_sectors):
        ang = ((i + 0.5) / n_sectors) * two_pi
        loop_pts.append((cu + math.cos(ang) * sector_r[i], cv + math.sin(ang) * sector_r[i]))

    perim = 0.0
    sum_u = 0.0
    sum_v = 0.0
    for i in range(n_sectors):
        x0, y0 = loop_pts[i]
        x1, y1 = loop_pts[(i + 1) % n_sectors]
        perim += math.hypot(x1 - x0, y1 - y0)
        sum_u += x0
        sum_v += y0

    avg_r = sum(sector_r) / n_sectors
    open_metrics = open_section_metrics(segments_2d)
    if open_metrics:
        perim = open_metrics['perimeter_cm']
    # Directional radii (+u right, -u left, +v front/top, -v back/belly)
    r_pos_u = max(sector_r[0], sector_r[n_sectors - 1])
    r_neg_u = sector_r[n_sectors // 2]
    r_pos_v = sector_r[n_sectors // 4]
    r_neg_v = sector_r[(3 * n_sectors) // 4]

    return {
        "open_arc_span_rad": open_metrics['open_arc_span_rad'] if open_metrics else None,
        "s": s_val,
        "perimeter_cm": perim,
        "avg_radius_cm": avg_r,
        "width_u_cm": max_u - min_u,
        "depth_v_cm": max_v - min_v,
        "cu": sum_u / n_sectors,
        "cv": sum_v / n_sectors,
        "r_pos_u": r_pos_u,
        "r_neg_u": r_neg_u,
        "r_pos_v": r_pos_v,
        "r_neg_v": r_neg_v,
        "bcu": cu,
        "bcv": cv,
        "sector_r": list(sector_r),
    }


def _angular_surface_delta(prev_sl: dict[str, Any], sl: dict[str, Any]) -> list[float]:
    """Outward surface movement Δr(θ) (cm) per sector between two consecutive slices, in a common frame.

    Each slice's sector radii are measured from its own bbox centre, so the centre drift is projected
    back onto every direction: Δr_k = r_k(curr) + (c_curr - c_prev)·dir_k - r_k(prev).
    Lightly smoothed (circular 5-tap) to suppress triangle-level mesh noise.
    """
    sr_c = sl["sector_r"]
    sr_p = prev_sl["sector_r"]
    n = len(sr_c)
    dcu = sl["bcu"] - prev_sl["bcu"]
    dcv = sl["bcv"] - prev_sl["bcv"]
    raw: list[float] = []
    for k in range(n):
        ang = ((k + 0.5) / n) * 2.0 * math.pi
        raw.append(sr_c[k] + dcu * math.cos(ang) + dcv * math.sin(ang) - sr_p[k])
    return [
        (raw[(k - 2) % n] + 2.0 * raw[(k - 1) % n] + 3.0 * raw[k] + 2.0 * raw[(k + 1) % n] + raw[(k + 2) % n]) / 9.0
        for k in range(n)
    ]


def _analyze_round_asymmetry(
    ds: list[float],
    row_h: float,
) -> dict[str, float]:
    """Classify one round's angular growth profile as uniform (symmetric) vs directional (asymmetric).

    Returns mean growth, deviation amplitude, asymmetric flag, and the circular-mean azimuth (0..1)
    plus lobe width of where the surface grew (`grow_*`) and shrank (`shrink_*`) the most.
    """
    n = len(ds)
    mean = sum(ds) / n
    dev = [d - mean for d in ds]
    amp = max(dev) - min(dev)
    # Directional if the angular spread of growth is both physically noticeable (vs row height / mesh noise)
    # and large compared with the uniform part of the growth.
    abs_thresh = max(0.10, 0.22 * row_h)
    is_asym = amp >= abs_thresh and amp >= 0.9 * abs(mean)

    def _lobe(sign: float) -> tuple[float, float]:
        w = [max(0.0, sign * d) for d in dev]
        sw = sum(w)
        if sw <= 1e-9:
            return 0.25, 0.35
        sx = sum(w[k] * math.cos(((k + 0.5) / n) * 2.0 * math.pi) for k in range(n))
        sy = sum(w[k] * math.sin(((k + 0.5) / n) * 2.0 * math.pi) for k in range(n))
        frac = (math.atan2(sy, sx) / (2.0 * math.pi)) % 1.0
        peak = max(w)
        width = sum(1 for x in w if x >= 0.5 * peak) / n
        return frac, max(0.15, min(0.70, width))

    g_frac, g_spread = _lobe(1.0)
    s_frac, s_spread = _lobe(-1.0)
    return {
        "mean": mean,
        "amp": amp,
        "min_ds": min(ds),
        "max_ds": max(ds),
        "asym": 1.0 if is_asym else 0.0,
        "grow_frac": g_frac,
        "grow_spread": g_spread,
        "shrink_frac": s_frac,
        "shrink_spread": s_spread,
    }


def _angle_label(frac: float, axis: str) -> str:
    """Human-readable direction name for a circular fraction (0=right, 0.25=front/top, 0.5=left, 0.75=back/belly)."""
    names_y = ["右侧", "右前", "正前", "左前", "左侧", "左后", "正后", "右后"]
    names_z = ["右侧", "右上", "顶部", "左上", "左侧", "左下", "腹部", "右下"]
    names = names_y if axis == "Y" else names_z
    return f"{names[int(round(frac * 8.0)) % 8]}({frac * 360.0:.0f}°)"


def preflight_mesh(data: bytes, filename: str, gauge: Optional[GaugeConfig] = None,
                   *, target_height_cm: float = 16.0, slice_axis: str = 'Y') -> dict[str, Any]:
    """Conservative geometric screening, not a fabric mechanics simulation.

    Edge incidence is evaluated after coordinate welding (OBJ seams are common).
    Physical metrics exclude terminal 10% reserved for foundation/closure.
    """
    if slice_axis not in ('X', 'Y', 'Z'):
        raise ValueError('slice_axis must be X, Y or Z')
    if not math.isfinite(target_height_cm) or not 0.5 < target_height_cm <= 90:
        raise ValueError('target_height_cm must be >0.5 and <=90')
    g = gauge or GaugeConfig()
    mesh, bounds = normalize_mesh_cm(parse_mesh_bytes(data, filename), target_height_cm=target_height_cm)
    if not all(math.isfinite(v) for p in mesh.vertices for v in p):
        raise ValueError('Mesh contains non-finite coordinates')
    axis = 'XYZ'.index(slice_axis)
    boundary = classify_boundaries(mesh,axis)
    u,v = ((1,2),(0,2),(0,1))[axis]
    welded = [tuple(round(x,6) for x in p) for p in mesh.vertices]
    edges = {}
    graph = {}
    degenerate = 0
    normals = []
    for face in mesh.triangles:
        points = [welded[i] for i in face]
        a,b,c = points
        ab = [b[k]-a[k] for k in range(3)]; ac = [c[k]-a[k] for k in range(3)]
        normal = (ab[1]*ac[2]-ab[2]*ac[1], ab[2]*ac[0]-ab[0]*ac[2], ab[0]*ac[1]-ab[1]*ac[0])
        length = math.sqrt(sum(x*x for x in normal))
        degenerate += length < 1e-10
        normals.append(tuple(x/max(length,1e-20) for x in normal))
        for a,b in zip(points, points[1:]+points[:1]):
            key = tuple(sorted((a,b)))
            edges.setdefault(key,[]).append((a,b,len(normals)-1))
            graph.setdefault(a,set()).add(b); graph.setdefault(b,set()).add(a)
    remaining=set(graph); components=0
    while remaining:
        components+=1; stack=[remaining.pop()]
        while stack:
            for point in graph[stack.pop()]:
                if point in remaining:
                    remaining.remove(point); stack.append(point)
    bad_edges=sum(len(e)!=2 for e in edges.values())
    inconsistent=sum(len(e)==2 and e[0][:2]==e[1][:2] for e in edges.values())
    sharp_edges = [e for e in edges.values() if len(e)==2 and sum(a*b for a,b in zip(normals[e[0][2]],normals[e[1][2]])) < math.cos(math.radians(70))]
    sharp=len(sharp_edges)/max(1,len(edges))
    lo=min(p[axis] for p in mesh.vertices); hi=max(p[axis] for p in mesh.vertices)
    spans=[(min(mesh.vertices[j][axis] for j in f),max(mesh.vertices[j][axis] for j in f),i) for i,f in enumerate(mesh.triangles)]
    samples=[_slice_plane_metrics(mesh,spans,axis,u,v,lo+(hi-lo)*(k+.5)/36,None) for k in range(36)]
    samples=[s for s in samples if s]
    if len(samples)<4:
        raise ValueError('Insufficient non-degenerate cross sections')
    mid=samples[4:-4] or samples
    inflate=1.0 if boundary['kind'] in ('cup','open_bottom','tube','open_arc') else lookup_yarn_stuffing_inflate(g.yarn_name)
    w=inflate/(g.stitches_per_cm*g.calibration_factor)
    h=inflate/(g.rows_per_cm*g.calibration_factor)
    minimum=min(s['perimeter_cm']/w for s in mid)
    flat=min(min(s['width_u_cm'],s['depth_v_cm'])/max(s['width_u_cm'],s['depth_v_cm'],1e-9) for s in mid)
    rates=[]; bends=[]; slopes=[]
    for a,b in zip(mid,mid[1:]):
        dy=max(1e-9,b['s']-a['s'])
        rates.append(abs(b['perimeter_cm']-a['perimeter_cm'])/a['perimeter_cm']*h/dy)
        bends.append(math.hypot(b['bcu']-a['bcu'],b['bcv']-a['bcv'])/dy)
        slopes.append(abs(b['avg_radius_cm']-a['avg_radius_cm'])/dy)
    checks=[]
    def add(name,weight,status,value,suggestion):
        checks.append(dict(name=name,weight=weight,status=status,value=value,suggestion=suggestion if status!='PASS' else ''))
    add('topology',25,'FAIL' if boundary['kind']=='broken' or inconsistent or components!=1 or degenerate else 'WARN' if boundary['kind']=='open_arc' else 'PASS',dict(boundary_or_nonmanifold_edges=bad_edges,boundary_class=boundary['kind'],boundary_loops=boundary['boundary_loops'],closed_start=boundary['closed_start'],closed_end=boundary['closed_end'],inconsistent_edges=inconsistent,components=components,degenerate_faces=degenerate),'侧壁随机破洞、断裂或非法边界需补面/拆件；规范纵向开襟须往返钩织并保留开口。')
    add('scale',20,'FAIL' if minimum<6 else 'WARN' if minimum<10 else 'PASS',round(minimum,3),'放大模型或换细线，使中段最细周长至少为 6w，推荐 10w。')
    rate=max(rates,default=0); slope=max(slopes,default=0)
    add('slope',20,'FAIL' if rate>.6 or slope>math.tan(math.radians(75)) else 'WARN' if rate>.3 or slope>1 else 'PASS',dict(max_rate=rate,max_overhang_deg=math.degrees(math.atan(slope))),'延长收放过渡至数行；悬挑超过 75° 应拆件，45°以上建议试钩。')
    horizontal_folds = sharp_edges and all(abs(e[0][0][axis]-e[0][1][axis]) < 1e-6 for e in sharp_edges)
    add('curvature',15,'FAIL' if sharp>.2 and not horizontal_folds else 'WARN' if sharp>.05 else 'PASS',round(sharp,4),'倒圆锐边至至少 1.5w；水平折角使用 BLO 并加内衬。')
    add('flatness',10,'FAIL' if flat<.25 else 'WARN' if flat<.45 else 'PASS',round(flat,4),'薄片改用 FLAT_CONTOUR 片钩；立体截面短长轴比至少 0.25。')
    bend=max(bends,default=0)
    add('bend',10,'FAIL' if bend>1 else 'WARN' if bend>.26 else 'PASS',round(bend,4),'展开急弯姿态后切片；缓弯可用同圈 V+A 或引返行，深凹需拉线。')
    status='FAIL' if any(c['status']=='FAIL' for c in checks) else 'WARN' if any(c['status']=='WARN' for c in checks) else 'PASS'
    score=sum(c['weight']*(1 if c['status']=='PASS' else .5 if c['status']=='WARN' else 0) for c in checks)
    return dict(status=status,score=score,checks=checks,stitch_width_cm=w,row_height_cm=h,sample_count=len(samples),limitations='几何筛查不验证自交、织物张力、塞棉平衡或实际成品偏移；必须试钩。')


def slice_mesh_to_crochet_part(
    data: bytes,
    filename: str,
    gauge: Optional[GaugeConfig] = None,
    *,
    part_id: str = "fitted_part",
    part_name: str = "3D参考壳拟合部件",
    category: PartCategory = PartCategory.BODY,
    slice_axis: str = "Y",
    target_height_cm: float = 16.0,
    rot_y_deg: float = 0.0,
    roi_x: tuple[float, float] = (0.0, 1.0),
    roi_y: tuple[float, float] = (0.0, 1.0),
    roi_z: tuple[float, float] = (0.0, 1.0),
    primary_color: str = "奶白色",
    primary_hex: str = "#F5EFE6",
    closed_start: Optional[bool] = None,
    closed_end: Optional[bool] = None,
    enforce_readability: bool = True,
) -> dict[str, Any]:
    """Slice a .glb/.obj mesh along Y/Z/X and compile an exact FREEFORM_SCULPT PartPattern + fit report."""
    g = gauge or GaugeConfig(target_height_cm=target_height_cm)
    raw_mesh = parse_mesh_bytes(data, filename)
    norm_mesh, bounds = normalize_mesh_cm(raw_mesh, target_height_cm=target_height_cm, rot_y_deg=rot_y_deg)

    axis = (slice_axis or "Y").strip().upper()
    if axis not in ("X", "Y", "Z"):
        axis = "Y"
    boundary = classify_boundaries(norm_mesh,'XYZ'.index(axis))
    closed_start = boundary['closed_start'] if closed_start is None else closed_start
    closed_end = boundary['closed_end'] if closed_end is None else closed_end
    # Map (axis_idx, u_idx, v_idx) matching Crochet3D topology conventions:
    # Y (upright doll/limb): u = X (right/left), v = Z (front/back)
    # Z (horizontal animal): u = X (right/left), v = Y (top spine / bottom belly)
    # X (lateral):           u = Z,              v = Y
    if axis == "Y":
        axis_idx, u_idx, v_idx = 1, 0, 2
        arch_axis = "front"
        rot_3d = (0.0, 0.0, 0.0)
    elif axis == "Z":
        axis_idx, u_idx, v_idx = 2, 0, 1
        arch_axis = "top"
        rot_3d = (-math.pi * 0.5, 0.0, 0.0)
    else:
        axis_idx, u_idx, v_idx = 0, 2, 1
        arch_axis = "top"
        rot_3d = (0.0, 0.0, -math.pi * 0.5)

    # Convert normalized [0..1] ROI fractions into world cm crop bounds
    def _lerp_pair(lo: float, hi: float, frac_pair: tuple[float, float]) -> tuple[float, float]:
        f0 = max(0.0, min(0.98, float(frac_pair[0])))
        f1 = max(f0 + 0.02, min(1.0, float(frac_pair[1])))
        span = hi - lo
        return (lo + f0 * span, lo + f1 * span)

    rx0, rx1 = _lerp_pair(bounds["min_x"], bounds["max_x"], roi_x)
    ry0, ry1 = _lerp_pair(bounds["min_y"], bounds["max_y"], roi_y)
    rz0, rz1 = _lerp_pair(bounds["min_z"], bounds["max_z"], roi_z)
    use_roi = any(abs(a) > 1e-4 or abs(b - 1.0) > 1e-4 for a, b in (roi_x, roi_y, roi_z))
    roi_bounds = (rx0, rx1, ry0, ry1, rz0, rz1) if use_roi else None

    s_lo = (rx0, ry0, rz0)[axis_idx]
    s_hi = (rx1, ry1, rz1)[axis_idx]
    axial_len_cm = max(0.8, s_hi - s_lo)

    # Pre-index triangle intervals along slice axis for fast plane slicing
    verts = norm_mesh.vertices
    tri_spans: list[tuple[float, float, int]] = []
    for t_idx, (i0, i1, i2) in enumerate(norm_mesh.triangles):
        a0 = verts[i0][axis_idx]
        a1 = verts[i1][axis_idx]
        a2 = verts[i2][axis_idx]
        t_min = min(a0, a1, a2)
        t_max = max(a0, a1, a2)
        if t_max >= s_lo - 0.05 and t_min <= s_hi + 0.05:
            tri_spans.append((t_min, t_max, t_idx))

    if not tri_spans:
        raise ValueError("所选裁剪区域内没有三角面，请放宽 ROI 区域范围")

    # Stage A: Coarse 36-level scan to measure true meridional arc length along the curved surface
    coarse_n = 36
    coarse_slices: list[dict[str, float]] = []
    for k in range(coarse_n):
        low_margin = .5/coarse_n if closed_start else 1e-5
        high_margin = 1-.5/coarse_n if closed_end else 1-1e-5
        frac = low_margin + (high_margin-low_margin)*k/(coarse_n-1)
        s_val = s_lo + frac * axial_len_cm
        m = _slice_plane_metrics(norm_mesh, tri_spans, axis_idx, u_idx, v_idx, s_val, roi_bounds)
        if m is not None:
            coarse_slices.append(m)

    if len(coarse_slices) < 3:
        raise ValueError("无法沿指定轴提取足够的有效横截面，请检查模型是否为封闭网格或调整切片轴向")
    open_span = None
    if boundary['kind']=='open_arc':
        spans=[s['open_arc_span_rad'] for s in coarse_slices if s['open_arc_span_rad']]
        if spans:
            open_span=max(math.pi*.9,min(math.pi*1.85,sum(spans)/len(spans)))

    # Compute cumulative meridional arc-length along the mesh surface!
    eff_spc = g.stitches_per_cm * g.calibration_factor
    eff_rpc = g.rows_per_cm * g.calibration_factor
    stuffing_inflate = 1.0 if boundary['kind'] in ('cup','open_bottom','tube','open_arc') else lookup_yarn_stuffing_inflate(g.yarn_name)
    row_h = (1.0 / eff_rpc) * stuffing_inflate

    arc_cum: list[float] = [0.0]
    for k in range(1, len(coarse_slices)):
        ds = coarse_slices[k]["s"] - coarse_slices[k - 1]["s"]
        # A drifting/elliptical section has different meridians on its near and
        # far sides. Mean radius alone underestimates the fabric needed for a toe.
        angular_dr = _angular_surface_delta(coarse_slices[k-1], coarse_slices[k])
        arc_cum.append(arc_cum[-1] + sum(math.hypot(ds,dr) for dr in angular_dr)/len(angular_dr))

    total_meridional_cm = max(row_h * 4.0, arc_cum[-1])
    target_rounds = max(5, min(64, int(round(total_meridional_cm / row_h)) + 1))
    # Transporting a long oval around a curved centreline uses more fabric on
    # the long-axis meridians than the angular mean. Reserve actual rows for
    # this anisotropy; a straight oval and any circular section get zero reserve.
    coarse_base = coarse_slices[:3]
    coarse_aspect = sum(max(s['width_u_cm'],s['depth_v_cm'])/max(1e-6,min(s['width_u_cm'],s['depth_v_cm'])) for s in coarse_base)/len(coarse_base)
    center_path = sum(math.hypot(b['bcu']-a['bcu'],b['bcv']-a['bcv']) for a,b in zip(coarse_slices,coarse_slices[1:]))
    transport_reserve = min(6, math.ceil(center_path*(coarse_aspect-1)/row_h)) if coarse_aspect>1.35 and center_path>.1 and closed_start else 0
    target_rounds = min(64,target_rounds+transport_reserve)

    # Stage B: Sample exact crochet round slices at equal meridional intervals!
    sampled: list[dict[str, float]] = []
    for r_i in range(target_rounds):
        target_arc = (r_i / max(1, target_rounds - 1)) * arc_cum[-1]
        # Avoid exact degenerate pole tips (keep slight inset 2%..98%)
        if r_i == 0:
            s_val = s_lo + axial_len_cm * (0.025 if closed_start else 1e-5)
        elif r_i == target_rounds - 1:
            s_val = s_hi - axial_len_cm * (0.025 if closed_end else 1e-5)
        else:
            # Interpolate s from arc_cum
            seg_idx = 0
            while seg_idx + 1 < len(arc_cum) and arc_cum[seg_idx + 1] < target_arc:
                seg_idx += 1
            if seg_idx + 1 < len(arc_cum):
                a0, a1 = arc_cum[seg_idx], arc_cum[seg_idx + 1]
                t = (target_arc - a0) / max(1e-6, a1 - a0)
                s_val = coarse_slices[seg_idx]["s"] + t * (coarse_slices[seg_idx + 1]["s"] - coarse_slices[seg_idx]["s"])
            else:
                s_val = coarse_slices[-1]["s"]

        m = _slice_plane_metrics(norm_mesh, tri_spans, axis_idx, u_idx, v_idx, s_val, roi_bounds)
        if m is not None:
            sampled.append(m)

    if len(sampled) < 4:
        sampled = coarse_slices

    # A broad planar cap requires concentric surface rounds before the wall,
    # rather than forcing its full perimeter straight into MR 6 / a 6-stitch tip.
    def cap_contours(sl: dict[str, Any], at_start: bool) -> list[dict[str, Any]]:
        minor = min(sl['width_u_cm'], sl['depth_v_cm']) / 2
        major = max(sl['width_u_cm'], sl['depth_v_cm']) / 2
        straight = major - minor if at_start and major / minor > 1.35 else 0.0
        count = oval_plan['round_count'] if at_start and oval_plan else max(1, math.ceil(minor / row_h))
        contours = []
        for k in range(1, count):
            b = minor * k / count
            a = b + straight
            perimeter = math.pi * (3*(a+b)-math.sqrt((3*a+b)*(a+3*b)))
            factor = perimeter / sl['perimeter_cm']
            contour = dict(sl)
            if at_start and oval_plan:
                # Fixed chain: A_r-B_r is constant, NOT homothetic shrinkage.
                u, v = (a,b) if sl['width_u_cm'] >= sl['depth_v_cm'] else (b,a)
                contour.update(width_u_cm=2*u, depth_v_cm=2*v,
                               sector_r=[1/math.sqrt((math.cos(j*2*math.pi/len(sl['sector_r']))/u)**2+(math.sin(j*2*math.pi/len(sl['sector_r']))/v)**2) for j in range(len(sl['sector_r']))])
            else:
                contour.update(width_u_cm=sl['width_u_cm']*factor, depth_v_cm=sl['depth_v_cm']*factor,
                               sector_r=[r*factor for r in sl['sector_r']])
            contour.update(perimeter_cm=perimeter, avg_radius_cm=perimeter/(2*math.pi))
            contours.append(contour)
        return contours

    wall_samples = sampled
    max_width = max(min(s['width_u_cm'],s['depth_v_cm']) for s in sampled)
    flat_bottom = min(sampled[0]['width_u_cm'],sampled[0]['depth_v_cm']) > .65 * max_width
    flat_top = min(sampled[-1]['width_u_cm'],sampled[-1]['depth_v_cm']) > .65 * max_width
    base = coarse_slices[:3]
    base_aspect = sum(max(s['width_u_cm'],s['depth_v_cm']) / max(1e-6,min(s['width_u_cm'],s['depth_v_cm'])) for s in base)/len(base)
    oval_plan = stitch_math.plan_oval_foundation(
        max(sampled[0]['width_u_cm'],sampled[0]['depth_v_cm'])/2,
        min(sampled[0]['width_u_cm'],sampled[0]['depth_v_cm'])/2,
        stuffing_inflate/eff_spc, row_h,
    ) if closed_start and flat_bottom and base_aspect>1.35 else None
    bottom_caps = cap_contours(sampled[0], True) if closed_start and flat_bottom else []
    top_caps = list(reversed(cap_contours(sampled[-1], False))) if closed_end and flat_top else []
    sampled = bottom_caps + sampled + top_caps
    wall_start = len(bottom_caps)

    # Convert perimeters -> raw stitch counts + gentle 3-tap median/average smoothing to remove mesh jitter
    raw_st: list[int] = []
    for sl in sampled:
        st = int(round((sl["perimeter_cm"] / stuffing_inflate) * eff_spc))
        raw_st.append(max(6, min(140, st)))

    smooth_st: list[int] = list(raw_st)
    for i in range(1, len(raw_st) - 1):
        smooth_st[i] = max(6, int(round(0.25 * raw_st[i - 1] + 0.50 * raw_st[i] + 0.25 * raw_st[i + 1])))

    if closed_start:
        smooth_st[0] = 6
    # Foundation classification must not change when the final row budget changes.
    base = coarse_slices[:3]
    base_aspect = sum(max(s['width_u_cm'], s['depth_v_cm']) / max(1e-6, min(s['width_u_cm'], s['depth_v_cm'])) for s in base) / len(base)
    oval_chain = None
    oval_start_geometry = None
    if closed_start and base_aspect > 1.35:
        # Stadium approximation: straight length = major diameter - minor diameter.
        base_reference = max(base,key=lambda s:abs(s['width_u_cm']-s['depth_v_cm']))
        straight = abs(base_reference['width_u_cm']-base_reference['depth_v_cm'])
        oval_chain = oval_plan['chain_count'] if oval_plan else max(2, min(59, round(straight * eff_spc / stuffing_inflate) + 1))
        oval_start_geometry = dict(
            major_semiaxis_cm=oval_plan['major_semiaxis_cm'] if oval_plan else max(base_reference['width_u_cm'],base_reference['depth_v_cm'])/2,
            minor_semiaxis_cm=oval_plan['minor_semiaxis_cm'] if oval_plan else min(base_reference['width_u_cm'],base_reference['depth_v_cm'])/2,
            stitch_width_cm=stuffing_inflate/eff_spc, row_height_cm=row_h, planar=bool(oval_plan),
        )
        smooth_st[0] = 2 * oval_chain + 2
        if oval_plan:
            # Do not let generic three-tap wall smoothing change the foundation.
            smooth_st[:oval_plan['round_count']] = oval_plan['stitches']
            base_aspect = oval_plan['major_semiaxis_cm']/oval_plan['minor_semiaxis_cm']
        else:
            # Rounded toes retain their measured meridian (not a fabricated
            # planar sole), but a shorter corrected CH must not jump +8 at R2.
            # Spend growth over existing samples instead of inserting height.
            end_count = min(len(smooth_st), max(2, round(oval_start_geometry['minor_semiaxis_cm']/row_h)))
            flat_step = max(1, round(2*math.pi*row_h/(stuffing_inflate/eff_spc)))
            for i in range(1,end_count):
                smooth_st[i] = min(smooth_st[i],smooth_st[i-1]+flat_step)
    oval_turn = bool(oval_chain and base[0]['depth_v_cm'] > base[0]['width_u_cm'])
    if oval_turn and axis == 'Y':
        # SDK ovalBase major axis is local X. Positive rotation maps it to -Z.
        rot_3d = (0.0, math.pi / 2, 0.0)
    if closed_end:
        smooth_st[-1] = 6

    # The SDK's fabric has finite bending thickness: even a radial cap row has
    # a minimum axial rise. Reserve that rise inside the side-wall row budget,
    # rather than adding cap contours on top of a full-height wall schedule.
    # This changes real stitches/rows, never vertex coordinates or display scale.
    axial_budget_removed = 0
    if bottom_caps or top_caps:
        fabric_h = 1.0 / eff_rpc
        radius = smooth_st[0] / eff_spc / (2 * math.pi)
        predicted_rise = 0.0
        for count in smooth_st[1:]:
            dr = max(-fabric_h*.92, min(fabric_h*.92, count/eff_spc/(2*math.pi)-radius))
            predicted_rise += math.sqrt(fabric_h**2-min(dr*dr, fabric_h**2*.78))
            radius += dr
        # 3% reserve for pressure relaxation; not an empirical per-model scale.
        pressure_reserve = 1.0 if boundary['kind'] in ('cup','open_bottom','tube','open_arc') else .97
        excess = max(0, round((predicted_rise-axial_len_cm*pressure_reserve)/fabric_h))
        axial_budget_removed = min(excess, max(0, len(wall_samples)-5))
        if axial_budget_removed:
            count = len(wall_samples)-axial_budget_removed
            keep_wall = [round(k*(len(wall_samples)-1)/(count-1)) for k in range(count)]
            keep = list(range(wall_start)) + [wall_start+k for k in keep_wall] + list(range(wall_start+len(wall_samples), len(sampled)))
            sampled = [sampled[k] for k in keep]
            smooth_st = [smooth_st[k] for k in keep]
            wall_samples = [wall_samples[k] for k in keep_wall]

    # ---- Per-round 48-sector angular analysis: is this round's growth uniform or directional? ----
    n_sl = len(sampled)
    round_info: list[Optional[dict[str, float]]] = [None]
    for i in range(1, n_sl):
        ds = _angular_surface_delta(sampled[i - 1], sampled[i])
        round_info.append(_analyze_round_asymmetry(ds, row_h))
        if oval_plan and i<oval_plan['round_count']:
            round_info[-1] = {'asym':0.0}

    # ---- Symmetric-span step quantization: merge consecutive ±1 rounding steps into clean ±2 steps
    # (and drop +1/-1 jitter) ONLY on rounds whose real growth is uniform. Asymmetric rounds keep exact counts.
    quant_st: list[int] = [smooth_st[0]]
    merged_steps = 0
    for i in range(1, n_sl):
        t = smooth_st[i]
        p = quant_st[-1]
        info = round_info[i]
        if 0 < i < n_sl - 1 and not (oval_plan and i<oval_plan['round_count']) and info is not None and info["asym"] < 0.5 and abs(t - p) == 1:
            nxt = smooth_st[i + 1]
            if (nxt - t) * (t - p) > 0 or nxt == p:
                quant_st.append(p)
                merged_steps += 1
                continue
        quant_st.append(t)

    # Build ProfileStation list with direction-aware placement + automatic bend (V+A / Short Rows)
    stations: list[ProfileStation] = []
    bend_count = 0
    short_row_count = 0
    eccentric_count = 0
    symmetric_shaping_count = 0
    drift_compensated_count = 0
    residual_u = residual_v = 0.0
    fold_indices = {wall_start + 1} if flat_bottom and closed_start else set()
    for i in range(2, n_sl - 1):
        def tangent(a: dict[str, Any], b: dict[str, Any]) -> float:
            return math.atan2(b['avg_radius_cm'] - a['avg_radius_cm'], b['s'] - a['s'])
        if abs(tangent(sampled[i - 1], sampled[i]) - tangent(sampled[i - 2], sampled[i - 1])) > math.radians(45):
            fold_indices.add(i)

    for i, sl in enumerate(sampled):
        r_num = i + 1
        st_target = quant_st[i]
        zone = "even"
        angle_frac: Optional[float] = None
        spread = 0.35
        bend_angle: Optional[float] = None
        bend_pairs = 0
        bend_dir = "front" if axis == "Y" else "top"
        sr_cnt = 0
        note_parts: list[str] = []

        if i > 0:
            prev_sl = sampled[i - 1]
            info = round_info[i] or {}
            du = sl["bcu"] - prev_sl["bcu"]
            dv = sl["bcv"] - prev_sl["bcv"]
            shift = math.hypot(du, dv)
            ds_step = max(0.15, abs(sl["s"] - prev_sl["s"]))
            bend_ratio = shift / max(ds_step, row_h * 0.7)

            # Dominant bend direction label from centre drift (exact angle kept separately)
            if abs(dv) >= abs(du):
                if axis == "Y":
                    bend_dir = "front" if dv > 0 else "back"
                else:
                    bend_dir = "top" if dv > 0 else "belly"
            else:
                bend_dir = "right" if du > 0 else "left"
            drift_frac = (math.atan2(dv, du) / (2.0 * math.pi)) % 1.0 if shift > 1e-6 else None

            st_delta = st_target - quant_st[i - 1]
            is_asym = info.get("asym", 0.0) >= 0.5

            if st_delta != 0 and is_asym:
                # Asymmetric round: put every V on the side that really grew / every A where it really shrank
                if st_delta > 0:
                    angle_frac, spread = info["grow_frac"], info["grow_spread"]
                    verb = "加针"
                else:
                    angle_frac, spread = info["shrink_frac"], info["shrink_spread"]
                    verb = "减针"
                zone = "angle"
                eccentric_count += 1
                note_parts.append(
                    f"非对称{'鼓出' if st_delta > 0 else '内收'}：{verb}集中在{_angle_label(angle_frac, axis)}"
                    f"（扇区宽 {spread * 360:.0f}°）"
                )
            elif st_delta != 0:
                symmetric_shaping_count += 1

            # Bend with steady stitch count -> opposing V+A / short rows at the exact drift azimuth.
            # A true bend moves the whole tube: the far side must recede while the near side advances.
            # A one-sided bulge (snout/belly) also drags the centre but leaves the far side in place,
            # so it is handled purely by the direction-aware placement above, never as a fake bend.
            bend_tol = max(0.5 * shift, 0.08)
            is_true_bend = info.get("min_ds", 0.0) <= -bend_tol and info.get("max_ds", 0.0) >= bend_tol
            if is_true_bend and bend_ratio >= 0.55 and st_target >= 12 and abs(st_delta) <= 1:
                sr_cnt = 1
                bend_angle = drift_frac
                short_row_count += 1
                note_parts.append(f"检测到急弯({bend_dir}偏移 {shift:.2f}cm)，自动插入局部引返行")
            elif is_true_bend and bend_ratio >= 0.26 and st_target >= 10 and st_delta == 0:
                bend_pairs = 2 if (bend_ratio >= 0.42 and st_target >= 14) else 1
                bend_angle = drift_frac
                bend_count += 1
                note_parts.append(f"检测到弯曲/关节({bend_dir}偏移 {shift:.2f}cm)，自动排同圈 V+A")

            # Perimeter alone cannot encode centroid translation. Accumulate the
            # part of measured drift not accounted for by unilateral radius growth,
            # then spend a discrete, zero-net V/A pair without adding an axial row.
            # This is centroid transport, not a short-row joint or forced mesh shift.
            if is_asym and shift > .025 and st_target >= 12 and not is_true_bend:
                radial_change = abs(sl['perimeter_cm']-prev_sl['perimeter_cm'])/(2*math.pi)
                fraction = max(0.0, shift-.6*radial_change)/shift
                residual_u += du*fraction
                residual_v += dv*fraction
                residual = math.hypot(residual_u,residual_v)
                # Oval shape memory resists lobe expansion; a circular body
                # transports its centre more per pair and needs fewer pairs.
                quantum = stuffing_inflate/eff_spc*(.15 if oval_chain else .4)
                if residual >= quantum and drift_frac is not None:
                    bend_pairs = 1
                    bend_angle = math.atan2(residual_v,residual_u)/(2*math.pi)%1
                    # Paired transport uses bend_angle, not a single shaping lobe.
                    angle_frac = None
                    residual_u *= (residual-quantum)/residual
                    residual_v *= (residual-quantum)/residual
                    drift_compensated_count += 1
                    note_parts.append('按中心漂移残差加入同圈守恒 V+A，不增加引返行')

        if i == 0:
            note_parts.append(f"切片拟合起针(原始周长 {sl['perimeter_cm']:.1f}cm)")
        elif i == len(sampled) - 1:
            note_parts.append(f"切片拟合收尾(原始周长 {sl['perimeter_cm']:.1f}cm)")

        if oval_plan and 0<i<oval_plan['round_count']:
            # Two symmetric end caps in the SDK's local X plane, not a rotating
            # six-point spiral or a single asymmetric lobe on one end.
            zone, angle_frac, bend_pairs, sr_cnt = 'sides', None, 0, 0
            note_parts.append('椭圆平底：保持中心链，两端对称加针展开')

        stations.append(
            ProfileStation(
                round_index=r_num,
                target_stitches=st_target,
                loop_mode='BLO' if i in fold_indices else 'BOTH',
                arch_bias=0.0,
                shaping_zone=zone,
                shaping_angle_frac=(round(angle_frac + (.25 if oval_turn and axis == 'Y' else 0), 4) % 1.0) if angle_frac is not None else None,
                shaping_spread=spread,
                bend_pairs=bend_pairs,
                bend_dir=bend_dir,
                bend_angle_frac=(round(bend_angle + (.25 if oval_turn and axis == 'Y' else 0), 4) % 1.0) if bend_angle is not None else None,
                short_rows=sr_cnt,
                short_row_frac=0.50,
                note="；".join(note_parts),
            )
        )

    max_diam_cm = round(max((sl["avg_radius_cm"] * 2.0 for sl in sampled), default=4.0), 2)
    part_raw = PartPattern(
        part_id=part_id,
        name=part_name,
        category=category,
        quantity=1,
        description=(
            f"由 3D 参考模型「{filename}」沿 {axis} 轴自动切片拟合生成（共采样 {len(sampled)} 层截面，"
            f"轴向长度 {axial_len_cm:.1f}cm × 最大径 {max_diam_cm:.1f}cm）"
        ),
        stuffing_note=("不塞棉；空心容器可用底垫/边缘定型，衣壳穿在素体上支撑，保留设计开口。" if boundary['kind'] in ('cup','open_bottom','tube','open_arc') else "按 3D 参考壳饱满度均匀塞棉；局部收细处略减 10% 棉花以突出轮廓曲线。"),
        finish_off=("保留后开襟与上下口，往返钩织后收线藏头。" if open_span else "留长线头封口/缝合。" if closed_end else "保留设计顶口，收线藏头；仅按装配需要缝合。"),
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=round(axial_len_cm, 2),
            max_diameter_cm=max(0.8, max_diam_cm),
            start_method="CH" if oval_chain or not closed_start else "MR",
            closed_start=closed_start,
            mesh_shell_mode=boundary['kind'],
            open_arc_span_rad=open_span,
            oval_chain=oval_chain,
            oval_aspect_ratio=min(10.0, base_aspect) if oval_chain else 1.0,
            start_stitches=stations[0].target_stitches,
            closed_end=closed_end,
            joined_rounds=True,
            primary_color=primary_color,
            primary_hex=primary_hex,
            rotation_3d=rot_3d,
            freeform_sculpt=FreeformSculptSpec(
                stations=stations,
                arch_axis=arch_axis,
                use_joined_rounds=True,
                mirror_lr=False,
                enforce_readability=enforce_readability,
            ),
        ),
    )

    fitted_part = stitch_math.generate_part_rounds(part_raw, g)

    # Validate strict stitch math conservation with Linter
    tmp_spec = PatternSpec(
        order_id="ord_mesh_fit",
        brief=DesignBrief(title=part_name, raw_description="3D 网格切片拟合"),
        gauge=g,
        parts=[fitted_part],
    )
    lint_report = linter.validate_pattern(tmp_spec)

    # Compute millimeter-level radial fit error between compiled rounds and sampled mesh slices
    radius_errors_mm: list[float] = []
    n_comp = len(fitted_part.rounds)
    for idx, rnd in enumerate(fitted_part.rounds):
        sl_idx = min(len(sampled) - 1, int(round((idx / max(1, n_comp - 1)) * (len(sampled) - 1))))
        target_r_cm = sampled[sl_idx]["perimeter_cm"] / (2.0 * math.pi)
        actual_r_cm = ((rnd.stitches_out / eff_spc) * stuffing_inflate) / (2.0 * math.pi)
        radius_errors_mm.append(abs(actual_r_cm - target_r_cm) * 10.0)

    mean_err_mm = round(sum(radius_errors_mm) / max(1, len(radius_errors_mm)), 2)
    max_err_mm = round(max(radius_errors_mm, default=0.0), 2)
    mean_target_r_mm = max(5.0, (sum(s["avg_radius_cm"] for s in sampled) / len(sampled)) * 10.0)
    fit_score_pct = round(max(0.0, min(100.0, (1.0 - mean_err_mm / mean_target_r_mm) * 100.0)), 1)

    max_st_round = max(fitted_part.rounds, key=lambda r: r.stitches_out)
    min_mid_rounds = fitted_part.rounds[1:-1] if len(fitted_part.rounds) > 3 else fitted_part.rounds
    min_st_round = min(min_mid_rounds, key=lambda r: r.stitches_out)

    detected_features = [
        f"沿 {axis} 轴提取 {len(sampled)} 层截面 → 编译为 {len(fitted_part.rounds)} 圈（估算用线 {fitted_part.estimated_yarn_grams:.1f}g）",
        f"最宽 R{max_st_round.round_num} ({max_st_round.stitches_out} 针)，中段最细 R{min_st_round.round_num} ({min_st_round.stitches_out} 针)",
        f"平均半径拟合误差 ±{mean_err_mm:.1f} mm（贴合度 {fit_score_pct:.1f}%）",
    ]
    if bend_count > 0:
        detected_features.append(f"自动识别 {bend_count} 处关节/弯折，已排入同圈对冲 V+A 塑形")
    if short_row_count > 0:
        detected_features.append(f"自动识别 {short_row_count} 处大角度急弯，已插入局部引返行")
    if eccentric_count > 0:
        detected_features.append(f"自动识别 {eccentric_count} 圈非对称鼓出/内收，加减针已按 48 扇区实测方位精准落针")
    if symmetric_shaping_count > 0:
        detected_features.append(
            f"{symmetric_shaping_count} 圈为均匀涨缩，已按黄金角跨圈错位分布加减针"
            + (f"（并合并 {merged_steps} 处 ±1 微小毛刺）" if merged_steps else "")
        )

    return {
        "part": fitted_part,
        "lint_passed": lint_report.passed,
        "lint_errors": lint_report.error_count,
        "lint_warnings": lint_report.warning_count,
        "mesh_stats": {
            "filename": filename,
            "vertex_count": len(norm_mesh.vertices),
            "triangle_count": len(norm_mesh.triangles),
            "mesh_count": norm_mesh.mesh_count,
            "normalized_bounds_cm": {k: round(v, 2) for k, v in bounds.items()},
            "slice_axis": axis,
            "axial_length_cm": round(axial_len_cm, 2),
            "max_diameter_cm": max_diam_cm,
        },
        "fit_report": {
            "boundary": boundary,
            "oval_foundation": oval_plan,
            "oval_start_geometry": oval_start_geometry,
            "effective_stuffing_inflate": stuffing_inflate,
            "axial_budget_removed_rows": axial_budget_removed,
            "centroid_transport_rounds": drift_compensated_count,
            "meridional_surface_length_cm": total_meridional_cm,
            "anisotropic_transport_reserve_rows": transport_reserve,
            "reference_center_drift_x_cm": max(s['bcu'] for s in wall_samples)-min(s['bcu'] for s in wall_samples),
            "reference_center_drift_z_cm": max(s['bcv'] for s in wall_samples)-min(s['bcv'] for s in wall_samples),
            "slice_count": len(sampled),
            "compiled_rounds": len(fitted_part.rounds),
            "mean_radius_error_mm": mean_err_mm,
            "max_radius_error_mm": max_err_mm,
            "fit_score_pct": fit_score_pct,
            "bend_va_rounds": bend_count,
            "short_row_rounds": short_row_count,
            "eccentric_rounds": eccentric_count,
            "asymmetric_rounds": eccentric_count,
            "symmetric_staggered_rounds": symmetric_shaping_count,
            "merged_micro_steps": merged_steps,
            "detected_features": detected_features,
        },
    }
