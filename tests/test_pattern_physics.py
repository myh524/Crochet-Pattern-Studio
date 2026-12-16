import math

import pytest

from backend.app.engines import stitch_math
from backend.app.engines.anatomical_examples import build_anatomical_example
from backend.app.engines.anatomical_presets import RECIPES
from backend.app.engines.exporter import export_cro3d
from backend.app.engines.linter import _shaping_centers, validate_pattern, validate_pattern_physics
from backend.app.schemas.dsl import (
    AssemblyStep, DesignBrief, FreeformSculptSpec, GaugeConfig, PartPattern, PartProfile,
    PatternSpec, ProfileStation, RoundSpec, StitchOperation,
)


def sculpt(part_id, counts, *, category="body", zone="even", start="MR", closed=False):
    stations = [
        ProfileStation(round_index=r, target_stitches=n, shaping_zone=zone if r > 1 else "even")
        for r, n in counts
    ]
    return PartPattern(part_id=part_id, name=part_id, category=category, profile=PartProfile(
        shape="freeform_sculpt", target_height_cm=4, max_diameter_cm=2, start_method=start,
        closed_end=closed, freeform_sculpt=FreeformSculptSpec(stations=stations),
    ))


def pattern(parts, assembly=()):
    return PatternSpec(order_id="physics", brief=DesignBrief(title="Physics", raw_description="Physics"),
                       parts=parts, assembly=list(assembly))


def physics_codes(spec):
    return {issue.code for issue in validate_pattern_physics(spec)}


@pytest.mark.parametrize("name,category", [("head", "head"), ("animal", "body"), ("hat", "accessory")])
def test_ring_start_and_close_follow_six_stitch_steps(name, category):
    part = sculpt(name, [(1, 6), (7, 42), (9, 42), (15, 6)], category=category, closed=True)
    part = stitch_math.generate_part_rounds(part, GaugeConfig())
    assert part.profile.joined_rounds
    assert [row.stitches_out for row in part.rounds] == [
        6, 12, 18, 24, 30, 36, 42, 42, 42, 36, 30, 24, 18, 12, 6,
    ]
    assert not physics_codes(pattern([part]))


def test_cap_lint_rejects_crowded_increases_and_honors_ruffle_flag():
    part = sculpt("animal", [(1, 6), (3, 15)])
    part.rounds = [
        RoundSpec(round_num=1, stitches_in_consumed=0, stitches_out=6,
                  operations=[StitchOperation(op="X", count=6)]),
        RoundSpec(round_num=2, stitches_in_consumed=6, stitches_out=8,
                  operations=[StitchOperation(op="X", count=2), StitchOperation(op="V")], repeat_count=2),
        RoundSpec(round_num=3, stitches_in_consumed=8, stitches_out=15,
                  operations=[StitchOperation(op="X"), StitchOperation(op="V", count=7)]),
    ]
    spec = pattern([part])
    assert validate_pattern(spec).error_count == 1
    part.profile.intentional_ruffle = True
    assert "PHYSICS_CAP_GROWTH" not in physics_codes(spec)


@pytest.mark.parametrize("kind", ["shoe", "bag"])
@pytest.mark.parametrize("zone,axis", [("front", 0.5), ("back", 0.0)])
def test_oval_mirror_keeps_the_declared_sagittal_axis(kind, zone, axis):
    left = sculpt(f"left_{kind}", [(1, 20), (2, 16)], start="CH", zone=zone)
    left.profile.oval_chain = 8
    left = stitch_math.generate_part_rounds(left, GaugeConfig())
    right = stitch_math.mirror_part_pattern(left, f"right_{kind}")
    right.symmetry_pair, left.symmetry_pair = left.part_id, right.part_id
    centers = _shaping_centers(left.rounds[1])
    assert _shaping_centers(right.rounds[1]) == pytest.approx(sorted(1 - f for f in centers))
    mean = math.atan2(sum(math.sin(math.tau * f) for f in centers),
                      sum(math.cos(math.tau * f) for f in centers)) / math.tau
    assert (mean - axis + 0.5) % 1 - 0.5 == pytest.approx(0)
    spec = pattern([left, right])
    assert not physics_codes(spec)
    right.rounds[1].operations = [StitchOperation(op="A", count=4),
                                  StitchOperation(op="X", count=12)]
    assert {"PHYSICS_SHAPING_AXIS", "PHYSICS_SAGITTAL_MIRROR"} <= physics_codes(spec)


@pytest.mark.parametrize("n,step", [(10, 1), (13, 1), (16, 1), (36, 2), (31, 3), (42, 4)])
def test_uniform_shaping_preserves_counts_and_mirrors(n, step):
    counts = [n, n + step, n + 2 * step, n + step, n]
    part = sculpt("tube", list(enumerate(counts, 1)), start="CH")
    part = stitch_math.generate_part_rounds(part, GaugeConfig())
    assert [r.stitches_out for r in part.rounds] == counts
    report = validate_pattern(pattern([part]))
    assert (report.error_count, report.warning_count) == (0, 0)
    for row in part.rounds[1:]:
        centers = _shaping_centers(row)
        assert len(centers) == step
        for i in range(step // 2):
            assert centers[i] + centers[-1-i] == pytest.approx(1)
        if step % 2:
            assert centers[step // 2] == pytest.approx(0.5, abs=0.5 / row.stitches_in_consumed + 1e-9)
    if step > 1:
        assert _shaping_centers(part.rounds[1])[0] < _shaping_centers(part.rounds[2])[0]
    part.rounds[1].operations = [StitchOperation(op="X", count=n//4),
                                 StitchOperation(op="V", count=step),
                                 StitchOperation(op="X", count=n-step-n//4)]
    assert "PHYSICS_SHAPING_AXIS" in physics_codes(pattern([part]))


def test_melinda_uses_authored_gauge_and_assembly():
    from backend.app.engines.melinda_repro import build_melinda_repro

    bp = build_melinda_repro()
    spec = PatternSpec(order_id="melinda", brief=bp.brief, gauge=bp.gauge, parts=bp.parts, assembly=bp.assembly)
    report = validate_pattern(spec)
    assert (report.error_count, report.warning_count) == (0, 0)


def test_open_rim_to_parent_defaults_to_flip_and_respects_open_vessel_declaration():
    child = stitch_math.generate_part_rounds(sculpt("dome", [(1, 6), (3, 18)]), GaugeConfig())
    parent = stitch_math.generate_part_rounds(sculpt("stem", [(1, 18), (3, 18)], start="CH"), GaugeConfig())
    step = AssemblyStep(step_num=1, source_part_id="dome", target_part_id="stem",
                        source_anchor="dome.R3", target_anchor="stem.R3", method="sew", instruction="Join rims")
    spec = pattern([child, parent], [step])
    assert not physics_codes(spec)
    attach = next(p["attachTo"] for p in export_cro3d(spec)["parts"] if p["id"] == "dome")
    assert (attach["anchorMode"], attach["attachRound"], attach["targetRound"], attach["flipChild"]) == (
        "ring_to_ring", 3, 3, True,
    )
    step.anchor_mode = "top_to_bottom"
    step.source_anchor = "dome.R1"
    assert "PHYSICS_INVERTED_RIM" in physics_codes(spec)
    child.profile.open_vessel = True
    assert "PHYSICS_INVERTED_RIM" not in physics_codes(spec)
    child.profile.open_vessel = False
    child.profile.closed_start = False
    assert "PHYSICS_INVERTED_RIM" not in physics_codes(spec)


@pytest.mark.parametrize("preset", list(RECIPES))
def test_benchmark_uses_the_same_physics_gate(preset):
    bp = build_anatomical_example(preset)
    spec = pattern(bp.parts, bp.assembly)
    report = validate_pattern(spec)
    assert (report.error_count, report.warning_count) == (0, 0)
    parts = {p.part_id: p for p in spec.parts}
    assert [r.stitches_out for r in parts["head"].rounds[:7]] == [6, 12, 18, 24, 30, 36, 42]
    for left, right in zip(parts["left_leg"].rounds, parts["right_leg"].rounds):
        if left.shaping_zone == "front":
            centers = _shaping_centers(left)
            half_stitch = 0.5 / left.stitches_in_consumed
            assert sum(centers) / len(centers) == pytest.approx(0.5, abs=half_stitch + 1e-12)
            assert _shaping_centers(right) == pytest.approx(sorted(1 - f for f in centers))
    head = next(p["attachTo"] for p in export_cro3d(spec)["parts"] if p["id"] == "head")
    assert (head["anchorMode"], head["flipChild"]) == ("ring_to_ring", True)


def test_sleeve_wrap_checks_ratio_and_shoulder_conservation():
    bp = build_anatomical_example("anime_slim_18cm")
    spec = pattern(bp.parts, bp.assembly)
    body = next(p for p in bp.parts if p.part_id == "body")
    count = body.rounds[17].stitches_out
    wrap = body.rounds[18]
    assert wrap.stitches_in_consumed == wrap.stitches_out == count - 2 * 3 + 2 * (10 - 3)
    assert not physics_codes(spec)
    wrap.stitches_in_consumed -= 1
    assert "PHYSICS_SLEEVE_CONSERVATION" in physics_codes(spec)
    next(step for step in spec.assembly if step.join_style == "sleeve_wrap").join_stitches = 5
    assert "PHYSICS_SLEEVE_RATIO" in physics_codes(spec)

@pytest.mark.parametrize("n", [10, 36])
def test_relative_growth_limit_is_independent_of_size(n):
    part = sculpt("tube", [(1, n), (2, n), (3, 2*n)], start="CH")
    part = stitch_math.generate_part_rounds(part, GaugeConfig())
    assert part.rounds[-1].stitches_out == 2*n
    assert all(abs(r.stitches_out - r.stitches_in_consumed) / r.stitches_in_consumed <= 0.5
               for r in part.rounds[1:])
    assert not validate_pattern(pattern([part])).issues


def test_symmetric_slots_are_disjoint_even_at_full_density():
    for n in range(6, 81):
        for width in (1, 2):
            for count in range(1, n // width + 1):
                for phase in (-1, 1):
                    starts = stitch_math._symmetric_starts(n, count, width, phase)
                    assert len(starts) == count
                    assert starts[0] >= 0 and starts[-1] + width <= n
                    assert all(b - a >= width for a, b in zip(starts, starts[1:]))
                    assert all(starts[i] + starts[-1-i] + width == n for i in range(count // 2))


@pytest.mark.parametrize("shape", ["tube_curved", "cylinder", "garment_tube"])
def test_explicit_chain_count_is_not_a_default_sentinel(shape):
    profile = PartProfile(shape=shape, start_method="CH", start_stitches=6,
                          max_diameter_cm=6, target_height_cm=6, closed_end=False)
    assert stitch_math.build_default_keyframes(profile, GaugeConfig())[0].target_stitches == 6


@pytest.mark.parametrize("n", [10, 26, 52])
def test_toe_decreases_scale_with_active_arc(n):
    decs = [stitch_math._compute_shoe_toe_decs(n, i, 4) for i in range(4)]
    assert decs == sorted(decs, reverse=True)
    assert decs[0] == pytest.approx(n / 4, abs=0.5)
    assert decs[-1] == pytest.approx(n / 5, abs=0.5)


@pytest.mark.parametrize("n", [10, 11, 17, 36])
def test_chain_rim_uses_gauge_without_cap_quantization(n):
    gauge = GaugeConfig()
    diameter = n / (math.pi * gauge.stitches_per_cm)
    profile = PartProfile(shape="cylinder", start_method="CH", target_height_cm=4,
                          max_diameter_cm=diameter, open_end_diameter_cm=diameter, closed_end=False)
    assert {row.target_stitches for row in stitch_math.build_default_keyframes(profile, gauge)} == {n}


def test_joined_tubes_use_integer_leg_rims_and_both_bridge_edges():
    gauge = GaugeConfig()
    profile = PartProfile(shape="joined_tubes", target_height_cm=5, max_diameter_cm=5)
    join = stitch_math._resolve_joined_tubes_spec(profile, gauge)
    count = 2 * (join.leg_end_stitches + join.bridge_chains)
    assert abs(count - math.pi * profile.max_diameter_cm * gauge.stitches_per_cm) <= 1


@pytest.mark.parametrize("start,end", [(6, 8), (10, 16)])
def test_mating_rim_depends_on_growth_not_fixed_rim_sizes(start, end):
    child = stitch_math.generate_part_rounds(sculpt("dome", [(1, start), (2, end)]), GaugeConfig())
    assert stitch_math.has_open_mating_rim(child)
    child.profile.open_vessel = True
    assert not stitch_math.has_open_mating_rim(child)


def test_free_spiral_and_explicit_angle_are_preserved():
    tube = sculpt("free", [(1, 16), (2, 17)], start="CH")
    spec = tube.profile.freeform_sculpt
    spec.use_joined_rounds = False
    spec.stations[-1].shaping_angle_frac = 0.25
    tube = stitch_math.generate_part_rounds(tube, GaugeConfig())
    assert not tube.profile.joined_rounds
    assert _shaping_centers(tube.rounds[-1])[0] == pytest.approx(0.25, abs=1/16)
    assert not physics_codes(pattern([tube]))
