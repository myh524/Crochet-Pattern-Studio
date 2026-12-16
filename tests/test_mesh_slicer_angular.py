"""Regression tests: direction-aware stitch placement for symmetric vs genuinely asymmetric 3D meshes.

- Symmetric (lathe) shapes: V/A must be spread around the circle with cross-round phase rotation,
  never stacked on the round seam (θ=0) -> no fake one-sided bumps.
- Asymmetric shapes (one-sided snout/belly bulge): V/A must land at the real bulge azimuth and must
  NOT be smoothed away or misread as a joint bend.
- True bends (whole tube kinks) must still produce opposing V+A / short rows.
"""
from __future__ import annotations

import math

from backend.app.engines import mesh_slicer, stitch_math
from backend.app.schemas.dsl import GaugeConfig, StitchOperation


def _mesh_from_rings(rings: list[list[tuple[float, float, float]]], bot, top) -> bytes:
    verts: list[tuple[float, float, float]] = []
    idx_rings: list[list[int]] = []
    for ring in rings:
        ids = []
        for v in ring:
            verts.append(v)
            ids.append(len(verts))
        idx_rings.append(ids)
    verts.append(bot)
    b = len(verts)
    verts.append(top)
    t = len(verts)
    n = len(rings[0])
    faces = []
    for k in range(n):
        faces.append((b, idx_rings[0][(k + 1) % n], idx_rings[0][k]))
        faces.append((t, idx_rings[-1][k], idx_rings[-1][(k + 1) % n]))
    for j in range(len(rings) - 1):
        a, c = idx_rings[j], idx_rings[j + 1]
        for k in range(n):
            kn = (k + 1) % n
            faces.append((a[k], a[kn], c[kn]))
            faces.append((a[k], c[kn], c[k]))
    lines = [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in verts] + [f"f {p} {q} {r}" for p, q, r in faces]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _gourd_obj(n_seg: int = 48, n_ring: int = 44, h: float = 10.0) -> bytes:
    rings = []
    for j in range(n_ring):
        tt = (j + 0.5) / n_ring
        r = 0.25 + 2.4 * math.sin(math.pi * tt) ** 0.7 * (0.72 + 0.28 * math.cos(2 * math.pi * (tt - 0.30) * 1.6))
        rings.append([(math.cos(2 * math.pi * k / n_seg) * r, tt * h, math.sin(2 * math.pi * k / n_seg) * r) for k in range(n_seg)])
    return _mesh_from_rings(rings, (0, -0.05, 0), (0, h + 0.05, 0))


def _snout_obj(bump_frac: float = 0.25, n_seg: int = 48, n_ring: int = 40, h: float = 10.0) -> bytes:
    rings = []
    for j in range(n_ring):
        tt = (j + 0.5) / n_ring
        base = 2.6 * math.sin(math.pi * tt) ** 0.8
        bump = 1.8 * math.exp(-((tt - 0.62) / 0.13) ** 2)
        ring = []
        for k in range(n_seg):
            ang = 2 * math.pi * k / n_seg
            dang = math.atan2(math.sin(ang - 2 * math.pi * bump_frac), math.cos(ang - 2 * math.pi * bump_frac))
            r = base + bump * math.exp(-(dang / 0.7) ** 2)
            ring.append((math.cos(ang) * r, tt * h, math.sin(ang) * r))
        rings.append(ring)
    return _mesh_from_rings(rings, (0, -0.05, 0), (0, h + 0.05, 0))


def _bent_tube_obj(n_seg: int = 32, n_ring: int = 40, h: float = 10.0) -> bytes:
    rings = []
    for j in range(n_ring):
        tt = (j + 0.5) / n_ring
        cz = 2.2 / (1 + math.exp(-(tt - 0.5) / 0.06))
        r = 1.3 * min(1.0, math.sin(math.pi * tt) * 4) ** 0.5
        rings.append([(math.cos(2 * math.pi * k / n_seg) * r, tt * h, cz + math.sin(2 * math.pi * k / n_seg) * r) for k in range(n_seg)])
    return _mesh_from_rings(rings, (0, -0.05, 0), (0, h + 0.05, 2.2))


def _shaping_positions(rnd) -> list[float]:
    unrolled: list[str] = []
    for _ in range(rnd.repeat_count):
        for o in rnd.operations:
            unrolled += [o.op.upper()] * o.count
    tot = sum(stitch_math.op_in(o) for o in unrolled)
    acc = 0
    out = []
    for o in unrolled:
        c = stitch_math.op_in(o)
        if o.endswith("V") or o.endswith("A"):
            out.append(((acc + 0.5 * c) / max(1, tot)) % 1.0)
        acc += c
    return out


def _circ_dist(a: float, b: float) -> float:
    d = abs(a - b) % 1.0
    return min(d, 1.0 - d)


def test_rotate_round_ops_conserves_and_moves_shaping_off_seam():
    ops = [StitchOperation(op="X", count=9), StitchOperation(op="V", count=1)]
    rot, rep = stitch_math._rotate_round_ops(ops, 1, 0.5)
    assert rep == 1
    assert stitch_math.compute_operations_io(rot, rep) == stitch_math.compute_operations_io(ops, 1)
    # Original V sits at the very end (seam); after rotation it must be near the half-way point
    unrolled = [o.op for o in rot for _ in range(o.count)]
    assert unrolled.index("V") in (3, 4, 5)


def test_symmetric_gourd_spreads_shaping_without_seam_stacking():
    res = mesh_slicer.slice_mesh_to_crochet_part(_gourd_obj(), "gourd.obj", GaugeConfig(), target_height_cm=12.0)
    assert res["lint_errors"] == 0
    fr = res["fit_report"]
    assert fr["symmetric_staggered_rounds"] >= 10
    assert fr["asymmetric_rounds"] <= 2
    bins = [0] * 8
    seam_hits = 0
    total = 0
    for rnd in res["part"].rounds[1:]:
        ps = _shaping_positions(rnd)
        # Partial-shaping rounds (not every stitch shaped) are where seam stacking used to happen
        if 0 < len(ps) < rnd.stitches_in_consumed // 3:
            for p in ps:
                bins[int(p * 8) % 8] += 1
                total += 1
                if _circ_dist(p, 0.0) < 0.06:
                    seam_hits += 1
    assert total >= 20
    # Even angular coverage: no 45° sector gets more than 2.2x its fair share, none is starved
    fair = total / 8.0
    assert max(bins) <= 2.2 * fair, bins
    assert min(bins) >= 0.25 * fair, bins
    # Seam (θ≈0, ±22°) must not attract shaping beyond its fair 12% share by a wide margin
    assert seam_hits <= 0.25 * total, (seam_hits, total)


def test_asymmetric_snout_places_shaping_at_true_bulge_angle():
    for bump_frac in (0.25, 0.75):
        res = mesh_slicer.slice_mesh_to_crochet_part(
            _snout_obj(bump_frac), "snout.obj", GaugeConfig(), target_height_cm=12.0
        )
        assert res["lint_errors"] == 0
        assert res["fit_report"]["asymmetric_rounds"] >= 5
        # A one-sided bulge must not be misread as a joint bend needing short rows
        assert res["fit_report"]["short_row_rounds"] == 0
        stations = res["part"].profile.freeform_sculpt.stations
        angled = [s for s in stations if s.shaping_angle_frac is not None]
        assert len(angled) >= 5
        for s in angled:
            assert _circ_dist(s.shaping_angle_frac, bump_frac) < 0.06, (s.round_index, s.shaping_angle_frac)
        # And the compiled V/A of those rounds physically sit inside the bulge lobe
        rounds = {r.round_num: r for r in res["part"].rounds}
        for s in angled:
            rnd = rounds.get(s.round_index)
            if rnd is None:
                continue
            for p in _shaping_positions(rnd):
                assert _circ_dist(p, bump_frac) < 0.22, (s.round_index, p)


def test_true_bend_still_gets_opposing_va_or_short_rows():
    res = mesh_slicer.slice_mesh_to_crochet_part(_bent_tube_obj(), "bent.obj", GaugeConfig(), target_height_cm=12.0)
    assert res["lint_errors"] == 0
    fr = res["fit_report"]
    assert fr["bend_va_rounds"] + fr["short_row_rounds"] >= 3

def test_mesh_preserves_successive_unit_steps():
    res = mesh_slicer.slice_mesh_to_crochet_part(_gourd_obj(), "gourd.obj", GaugeConfig(), target_height_cm=8.0)
    assert res["fit_report"]["merged_micro_steps"] == 0
    counts = [s.target_stitches for s in res["part"].profile.freeform_sculpt.stations]
    assert any(b - a == c - b and abs(b - a) == 1 for a, b, c in zip(counts, counts[1:], counts[2:]))
