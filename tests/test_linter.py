"""Unit tests for deterministic Crochet Linter & Assembly Topology Checker."""
from __future__ import annotations

import pytest

from backend.app.engines.linter import (
    STITCH_OP_MATH,
    auto_fix_safe_issues,
    compute_ops_totals,
    validate_assembly,
    validate_part_rounds,
    validate_pattern,
)
from backend.app.schemas.dsl import (
    AssemblyStep,
    ClearanceRule,
    ContourKeyframe,
    DesignBrief,
    DollFitSpec,
    GaugeConfig,
    HairStrandGroup,
    HairWigSpec,
    PartCategory,
    PartPattern,
    PartProfile,
    PatternSpec,
    PleatedSkirtSpec,
    RaglanTopSpec,
    RoundSpec,
    Severity,
    ShapePrimitive,
    StitchOperation,
)


def _make_sphere_rounds() -> list[RoundSpec]:
    """Build a mathematically valid 7-round amigurumi sphere (6 -> 12 -> 18 -> 24 -> 18 -> 12 -> 6)."""
    return [
        RoundSpec(
            round_num=1,
            operations=[StitchOperation(op="X", count=6)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=6,
            instruction_cn="环起 6X",
        ),
        RoundSpec(
            round_num=2,
            operations=[StitchOperation(op="V", count=6)],
            repeat_count=1,
            stitches_in_consumed=6,
            stitches_out=12,
            instruction_cn="6V",
        ),
        RoundSpec(
            round_num=3,
            operations=[StitchOperation(op="X", count=1), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=12,
            stitches_out=18,
            instruction_cn="(X, V)*6",
        ),
        RoundSpec(
            round_num=4,
            operations=[StitchOperation(op="X", count=2), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=18,
            stitches_out=24,
            instruction_cn="(2X, V)*6",
        ),
        RoundSpec(
            round_num=5,
            operations=[StitchOperation(op="X", count=2), StitchOperation(op="A", count=1)],
            repeat_count=6,
            stitches_in_consumed=24,
            stitches_out=18,
            instruction_cn="(2X, A)*6",
        ),
        RoundSpec(
            round_num=6,
            operations=[StitchOperation(op="X", count=1), StitchOperation(op="A", count=1)],
            repeat_count=6,
            stitches_in_consumed=18,
            stitches_out=12,
            instruction_cn="(X, A)*6",
        ),
        RoundSpec(
            round_num=7,
            operations=[StitchOperation(op="A", count=6)],
            repeat_count=1,
            stitches_in_consumed=12,
            stitches_out=6,
            instruction_cn="6A",
        ),
    ]


def _make_valid_pattern() -> PatternSpec:
    """Create a complete valid PatternSpec with head, body, paired ears, and removable beanie hat."""
    head = PartPattern(
        part_id="head",
        name="头部",
        category=PartCategory.HEAD,
        profile=PartProfile(
            shape=ShapePrimitive.SPHERE,
            target_height_cm=6.0,
            max_diameter_cm=6.0,
        ),
        rounds=_make_sphere_rounds(),
    )

    body_rounds = [
        RoundSpec(
            round_num=1,
            operations=[StitchOperation(op="X", count=6)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=6,
        ),
        RoundSpec(
            round_num=2,
            operations=[StitchOperation(op="V", count=6)],
            repeat_count=1,
            stitches_in_consumed=6,
            stitches_out=12,
        ),
        RoundSpec(
            round_num=3,
            operations=[StitchOperation(op="X", count=1), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=12,
            stitches_out=18,
        ),
        RoundSpec(
            round_num=4,
            loop_mode="BLO",
            operations=[StitchOperation(op="X", count=18, loop_mode="BLO")],
            repeat_count=1,
            stitches_in_consumed=18,
            stitches_out=18,
            exposes_unused_loops="FLO",
            note="留外半针用于装饰裙边",
        ),
        RoundSpec(
            round_num=5,
            operations=[StitchOperation(op="X", count=18)],
            repeat_count=1,
            stitches_in_consumed=18,
            stitches_out=18,
        ),
    ]
    body = PartPattern(
        part_id="body",
        name="身体",
        category=PartCategory.BODY,
        profile=PartProfile(
            shape=ShapePrimitive.PEAR,
            target_height_cm=7.0,
            max_diameter_cm=5.0,
            closed_end=False,
        ),
        rounds=body_rounds,
    )

    ear_rounds = [
        RoundSpec(
            round_num=1,
            operations=[StitchOperation(op="X", count=6)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=6,
        ),
        RoundSpec(
            round_num=2,
            operations=[StitchOperation(op="X", count=6)],
            repeat_count=1,
            stitches_in_consumed=6,
            stitches_out=6,
        ),
    ]
    ear_left = PartPattern(
        part_id="ear_left",
        name="左耳",
        category=PartCategory.EAR,
        symmetry_pair="ear_right",
        profile=PartProfile(shape=ShapePrimitive.CONE, target_height_cm=2.0, max_diameter_cm=1.5),
        rounds=[r.model_copy(deep=True) for r in ear_rounds],
    )
    ear_right = PartPattern(
        part_id="ear_right",
        name="右耳",
        category=PartCategory.EAR,
        symmetry_pair="ear_left",
        profile=PartProfile(shape=ShapePrimitive.CONE, target_height_cm=2.0, max_diameter_cm=1.5),
        rounds=[r.model_copy(deep=True) for r in ear_rounds],
    )

    # Hat with 24 stitches opening, stretch_allowance=1.18 -> stretched=11.8cm vs head 24st (10cm * 1.05 = 10.5cm)
    hat_rounds = [
        RoundSpec(
            round_num=1,
            operations=[StitchOperation(op="X", count=6)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=6,
        ),
        RoundSpec(
            round_num=2,
            operations=[StitchOperation(op="V", count=6)],
            repeat_count=1,
            stitches_in_consumed=6,
            stitches_out=12,
        ),
        RoundSpec(
            round_num=3,
            operations=[StitchOperation(op="X", count=1), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=12,
            stitches_out=18,
        ),
        RoundSpec(
            round_num=4,
            operations=[StitchOperation(op="X", count=2), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=18,
            stitches_out=24,
        ),
        RoundSpec(
            round_num=5,
            operations=[StitchOperation(op="X", count=24)],
            repeat_count=1,
            stitches_in_consumed=24,
            stitches_out=24,
        ),
    ]
    beanie_hat = PartPattern(
        part_id="beanie_hat",
        name="针织帽",
        category=PartCategory.ACCESSORY,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.SPHERE,
            target_height_cm=4.0,
            max_diameter_cm=6.2,
            closed_end=False,
            open_end_diameter_cm=6.2,
            stretch_allowance=1.18,
            keyframes=[
                ContourKeyframe(round_index=4, target_stitches=24),
                ContourKeyframe(round_index=5, target_stitches=24),
            ],
        ),
        rounds=hat_rounds,
    )

    assembly = [
        AssemblyStep(
            step_num=1,
            source_part_id="head",
            target_part_id="body",
            source_anchor="R7",
            target_anchor="R5",
            method="卷针缝合",
            instruction="将头部 R7 缝合到身体 R5 领口。",
        ),
        AssemblyStep(
            step_num=2,
            source_part_id="ear_left",
            target_part_id="head",
            source_anchor="R2",
            target_anchor="R3..R4",
            method="卷针缝合",
            depends_on_steps=[1],
            instruction="将左耳缝合在头部左侧 R3..R4。",
        ),
        AssemblyStep(
            step_num=3,
            source_part_id="ear_right",
            target_part_id="head",
            source_anchor="R2",
            target_anchor="R3..R4",
            method="卷针缝合",
            depends_on_steps=[1],
            instruction="将右耳缝合在头部右侧 R3..R4。",
        ),
        AssemblyStep(
            step_num=4,
            source_part_id="beanie_hat",
            target_part_id="head",
            source_anchor="R5",
            target_anchor="R2..R5",
            method="直接穿戴",
            removable_action="套入头顶",
            depends_on_steps=[2, 3],
            clearance_rule=ClearanceRule(
                opening_part_id="beanie_hat",
                opening_round=5,
                pass_through_part_id="head",
                min_stretch_ratio=1.05,
                has_opening_closure=False,
            ),
            instruction="将可拆卸针织帽套在头部上方。",
        ),
    ]

    return PatternSpec(
        order_id="ord_test_001",
        gauge=GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, calibration_factor=1.0),
        brief=DesignBrief(title="测试小熊", raw_description="戴针织帽的可爱小熊玩偶"),
        parts=[head, body, ear_left, ear_right, beanie_hat],
        assembly=assembly,
    )


def test_stitch_op_math_table_and_compute_ops_totals():
    assert STITCH_OP_MATH == {
        "FOLD": (2, 1),
        "X": (1, 1),
        "T": (1, 1),
        "F": (1, 1),
        "SL": (1, 1),
        "V": (1, 2),
        "TV": (1, 2),
        "FV": (1, 2),
        "A": (2, 1),
        "TA": (2, 1),
        "FA": (2, 1),
        "W": (1, 3),
        "M": (3, 1),
        "CH": (0, 1),
        "SKIP": (1, 0),
        "K": (1, 0),
        "TURN": (0, 0),
        "BO": (1, 1),
        "PC": (1, 1),
        "PUFF": (1, 1),
    }

    # Special case: R1 MR start where stitches_in_consumed == 0
    r1_mr = RoundSpec(
        round_num=1,
        operations=[StitchOperation(op="X", count=6)],
        repeat_count=1,
        stitches_in_consumed=0,
        stitches_out=6,
    )
    assert compute_ops_totals(r1_mr) == (0, 6)

    # Mixed complex operators on R2+: (W, M, CH, SKIP, TV, FA) * 2
    # unit_in = 1 + 3 + 0 + 1 + 1 + 2 = 8; unit_out = 3 + 1 + 1 + 0 + 2 + 1 = 8
    r_mix = RoundSpec(
        round_num=3,
        operations=[
            StitchOperation(op="W", count=1),
            StitchOperation(op="M", count=1),
            StitchOperation(op="CH", count=1),
            StitchOperation(op="SKIP", count=1),
            StitchOperation(op="TV", count=1),
            StitchOperation(op="FA", count=1),
        ],
        repeat_count=2,
        stitches_in_consumed=16,
        stitches_out=16,
    )
    assert compute_ops_totals(r_mix) == (16, 16)

    with pytest.raises(ValueError):
        compute_ops_totals(
            RoundSpec(
                round_num=2,
                operations=[StitchOperation(op="UNKNOWN_OP", count=1)],
                stitches_in_consumed=1,
                stitches_out=1,
            )
        )


def test_valid_pattern_passes_cleanly():
    spec = _make_valid_pattern()
    report = validate_pattern(spec)
    assert report.passed is True
    assert report.error_count == 0
    assert report.warning_count == 0
    assert report.issues == []


def test_empty_rounds_caught():
    part = PartPattern(
        part_id="empty_part",
        name="空部件",
        category=PartCategory.LIMB,
        profile=PartProfile(shape=ShapePrimitive.CYLINDER, target_height_cm=3.0, max_diameter_cm=1.5),
        rounds=[],
    )
    issues = validate_part_rounds(part)
    assert len(issues) == 1
    assert issues[0].code == "EMPTY_ROUNDS"
    assert issues[0].severity == Severity.ERROR


def test_stitch_count_mismatch_caught():
    spec = _make_valid_pattern()
    # Corrupt R3 of head so stitches_in_consumed doesn't match R2's stitches_out (12)
    head = spec.parts[0]
    head.rounds[2] = RoundSpec(
        round_num=3,
        operations=[StitchOperation(op="X", count=14)],
        repeat_count=1,
        stitches_in_consumed=14,
        stitches_out=14,
    )
    # Adjust R4 input so only R3 triggers STITCH_COUNT_MISMATCH
    head.rounds[3] = RoundSpec(
        round_num=4,
        operations=[StitchOperation(op="X", count=14)],
        repeat_count=1,
        stitches_in_consumed=14,
        stitches_out=14,
    )

    issues = validate_part_rounds(head)
    codes = [(i.code, i.round_num, i.severity) for i in issues]
    assert ("STITCH_COUNT_MISMATCH", 3, Severity.ERROR) in codes


def test_operation_math_mismatch_caught():
    spec = _make_valid_pattern()
    head = spec.parts[0]
    # R3 declares 12 -> 18, but operations only produce (X, V)*5 = 10 -> 15
    head.rounds[2].repeat_count = 5

    report = validate_pattern(spec)
    assert report.passed is False
    math_issues = [i for i in report.issues if i.code == "OPERATION_MATH_MISMATCH"]
    assert len(math_issues) == 1
    assert math_issues[0].severity == Severity.ERROR
    assert math_issues[0].part_id == "head"
    assert math_issues[0].round_num == 3


def test_curvature_ruffle_and_pucker_risks_caught():
    # Extreme ruffle on R3 (12 -> 36, out > in * 2 => ERROR)
    ruffle_error_part = PartPattern(
        part_id="ruffle_err",
        name="严重荷叶边",
        category=PartCategory.CLOTHES,
        profile=PartProfile(shape=ShapePrimitive.GARMENT_TUBE, target_height_cm=4.0, max_diameter_cm=5.0),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="X", count=6)], stitches_in_consumed=0, stitches_out=6),
            RoundSpec(round_num=2, operations=[StitchOperation(op="V", count=6)], stitches_in_consumed=6, stitches_out=12),
            RoundSpec(round_num=3, operations=[StitchOperation(op="W", count=12)], stitches_in_consumed=12, stitches_out=36),
        ],
    )
    err_issues = validate_part_rounds(ruffle_error_part)
    assert any(
        i.code == "CURVATURE_RUFFLE_RISK" and i.severity == Severity.ERROR and i.round_num == 3
        for i in err_issues
    )

    # Moderate ruffle on R4 (18 -> 36: out <= in * 2, but out - in = 18 > max(12, 10.8) => WARNING)
    ruffle_warn_part = PartPattern(
        part_id="ruffle_warn",
        name="轻微荷叶边",
        category=PartCategory.CLOTHES,
        profile=PartProfile(shape=ShapePrimitive.GARMENT_TUBE, target_height_cm=4.0, max_diameter_cm=5.0),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="X", count=6)], stitches_in_consumed=0, stitches_out=6),
            RoundSpec(round_num=2, operations=[StitchOperation(op="V", count=6)], stitches_in_consumed=6, stitches_out=12),
            RoundSpec(
                round_num=3,
                operations=[StitchOperation(op="X", count=1), StitchOperation(op="V", count=1)],
                repeat_count=6,
                stitches_in_consumed=12,
                stitches_out=18,
            ),
            RoundSpec(round_num=4, operations=[StitchOperation(op="V", count=18)], stitches_in_consumed=18, stitches_out=36),
        ],
    )
    warn_issues = validate_part_rounds(ruffle_warn_part)
    assert any(
        i.code == "CURVATURE_RUFFLE_RISK" and i.severity == Severity.WARNING and i.round_num == 4
        for i in warn_issues
    )

    # Extreme pucker on R4 (18 -> 6 via 6M: out < 18 * 0.45 = 8.1 and in >= 12 => ERROR)
    pucker_part = PartPattern(
        part_id="pucker_err",
        name="起皱部件",
        category=PartCategory.BODY,
        profile=PartProfile(shape=ShapePrimitive.SPHERE, target_height_cm=4.0, max_diameter_cm=4.0),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="X", count=6)], stitches_in_consumed=0, stitches_out=6),
            RoundSpec(round_num=2, operations=[StitchOperation(op="V", count=6)], stitches_in_consumed=6, stitches_out=12),
            RoundSpec(
                round_num=3,
                operations=[StitchOperation(op="X", count=1), StitchOperation(op="V", count=1)],
                repeat_count=6,
                stitches_in_consumed=12,
                stitches_out=18,
            ),
            RoundSpec(round_num=4, operations=[StitchOperation(op="M", count=6)], stitches_in_consumed=18, stitches_out=6),
        ],
    )
    pucker_issues = validate_part_rounds(pucker_part)
    assert any(
        i.code == "CURVATURE_PUCKER_RISK" and i.severity == Severity.ERROR and i.round_num == 4
        for i in pucker_issues
    )


def test_unused_exposed_loops_caught_and_resolved():
    spec = _make_valid_pattern()
    body = spec.parts[1]
    # Remove the decorative note on body R4 (which has exposes_unused_loops="FLO")
    body.rounds[3].note = ""

    report = validate_pattern(spec)
    assert report.passed is True  # WARNING does not fail passed
    unused_issues = [i for i in report.issues if i.code == "UNUSED_EXPOSED_LOOPS"]
    assert len(unused_issues) == 1
    assert unused_issues[0].severity == Severity.WARNING
    assert unused_issues[0].part_id == "body"
    assert unused_issues[0].round_num == 4

    # Referencing it in an assembly step resolves the warning
    spec.assembly[0].uses_exposed_loops = "body.R4.FLO"
    report_after = validate_pattern(spec)
    assert not any(i.code == "UNUSED_EXPOSED_LOOPS" for i in report_after.issues)


def test_invalid_anchor_missing_part_and_dependency_cycle_caught():
    spec = _make_valid_pattern()
    # Invalid anchor round (head only has 7 rounds)
    spec.assembly[1].target_anchor = "R3..R12"
    # Dependency cycle between step 2 and step 3
    spec.assembly[1].depends_on_steps = [1, 3]
    spec.assembly[2].depends_on_steps = [1, 2]
    # Missing dependency step and self-dependency on step 4
    spec.assembly[3].depends_on_steps = [2, 3, 4, 99]
    # Missing part step
    spec.assembly.append(
        AssemblyStep(
            step_num=5,
            source_part_id="ghost_tail",
            target_part_id="body",
            source_anchor="R1",
            target_anchor="R2",
            method="缝合",
            instruction="不存在的尾巴",
        )
    )

    issues = validate_assembly(spec)
    codes = {i.code for i in issues}
    assert "ASSEMBLY_INVALID_ANCHOR" in codes
    assert "ASSEMBLY_CYCLE" in codes
    assert "ASSEMBLY_INVALID_DEPENDENCY" in codes
    assert "ASSEMBLY_MISSING_PART" in codes


def test_orphan_part_and_symmetry_pair_missing_warnings():
    spec = _make_valid_pattern()
    # Add an unreferenced tail part
    tail = PartPattern(
        part_id="tail",
        name="尾巴",
        category=PartCategory.TAIL,
        profile=PartProfile(shape=ShapePrimitive.CONE, target_height_cm=2.0, max_diameter_cm=1.0),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="X", count=6)], stitches_in_consumed=0, stitches_out=6)
        ],
    )
    spec.parts.append(tail)
    # Mismatch round count between ear_left and ear_right
    ear_right = next(p for p in spec.parts if p.part_id == "ear_right")
    ear_right.rounds.append(
        RoundSpec(round_num=3, operations=[StitchOperation(op="X", count=6)], stitches_in_consumed=6, stitches_out=6)
    )

    issues = validate_assembly(spec)
    assert any(i.code == "ORPHAN_PART" and i.part_id == "tail" and i.severity == Severity.WARNING for i in issues)
    assert any(
        i.code == "SYMMETRY_PAIR_MISSING" and i.part_id == "ear_left" and i.severity == Severity.WARNING
        for i in issues
    )


def test_removable_clearance_fail_and_pass_conditions():
    spec = _make_valid_pattern()
    # Shrink beanie_hat opening to 18 stitches (stretched: 18/2.4*1.18 = 8.85cm < 24/2.4*1.05 = 10.50cm)
    hat = next(p for p in spec.parts if p.part_id == "beanie_hat")
    hat.rounds = [
        RoundSpec(round_num=1, operations=[StitchOperation(op="X", count=6)], stitches_in_consumed=0, stitches_out=6),
        RoundSpec(round_num=2, operations=[StitchOperation(op="V", count=6)], stitches_in_consumed=6, stitches_out=12),
        RoundSpec(
            round_num=3,
            operations=[StitchOperation(op="X", count=1), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=12,
            stitches_out=18,
        ),
        RoundSpec(round_num=4, operations=[StitchOperation(op="X", count=18)], stitches_in_consumed=18, stitches_out=18),
        RoundSpec(round_num=5, operations=[StitchOperation(op="X", count=18)], stitches_in_consumed=18, stitches_out=18),
    ]
    hat.profile.max_diameter_cm = 2.4
    hat.profile.open_end_diameter_cm = 2.4
    hat.profile.keyframes = [ContourKeyframe(round_index=5, target_stitches=18)]

    report_fail = validate_pattern(spec)
    assert report_fail.passed is False
    clearance_issues = [i for i in report_fail.issues if i.code == "REMOVABLE_CLEARANCE_FAIL"]
    assert len(clearance_issues) == 1
    assert clearance_issues[0].severity == Severity.ERROR
    # Verify message includes cm values and minimum required stitches (ceil(24 * 1.05 / 1.18) = 22)
    assert "8.85cm" in clearance_issues[0].message
    assert "10.50cm" in clearance_issues[0].message
    assert "22" in clearance_issues[0].message

    # Passing when has_opening_closure=True
    spec_closure = spec.model_copy(deep=True)
    spec_closure.assembly[3].clearance_rule.has_opening_closure = True
    report_closure = validate_pattern(spec_closure)
    assert report_closure.passed is True
    assert not any(i.code == "REMOVABLE_CLEARANCE_FAIL" for i in report_closure.issues)


def test_auto_fix_safe_issues_hat_widening_and_invalid_deps():
    spec = _make_valid_pattern()
    # Tight hat opening (18st vs 24st head, ratio ~ 22/18 = 1.22 <= 1.35 -> widen)
    hat = next(p for p in spec.parts if p.part_id == "beanie_hat")
    hat.rounds[3] = RoundSpec(round_num=4, operations=[StitchOperation(op="X", count=18)], stitches_in_consumed=18, stitches_out=18)
    hat.rounds[4] = RoundSpec(round_num=5, operations=[StitchOperation(op="X", count=18)], stitches_in_consumed=18, stitches_out=18)
    hat.profile.max_diameter_cm = 2.4
    hat.profile.open_end_diameter_cm = 2.4
    hat.profile.keyframes = [ContourKeyframe(round_index=5, target_stitches=18)]

    # Invalid self-dependency and missing dependency
    spec.assembly[3].depends_on_steps = [2, 3, 4, 88]

    fixed, changes = auto_fix_safe_issues(spec)
    assert len(changes) == 2
    # Invalid dependencies removed
    assert fixed.assembly[3].depends_on_steps == [2, 3]
    # Hat profile diameter & keyframe widened
    fixed_hat = next(p for p in fixed.parts if p.part_id == "beanie_hat")
    assert fixed_hat.profile.max_diameter_cm > 2.4
    assert fixed_hat.profile.open_end_diameter_cm is not None
    assert fixed_hat.profile.open_end_diameter_cm > 2.4
    assert fixed_hat.profile.keyframes[0].target_stitches >= 22


def test_auto_fix_safe_issues_extreme_sweater_collar_adds_closure():
    spec = _make_valid_pattern()
    # Add a tight removable sweater collar (12st) that must pass over 24st head (ratio 22/12 = 1.83 > 1.35)
    sweater = PartPattern(
        part_id="sweater",
        name="毛衣",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.GARMENT_TUBE,
            target_height_cm=5.0,
            max_diameter_cm=4.0,
            open_end_diameter_cm=2.0,
            closed_end=False,
            stretch_allowance=1.18,
        ),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=12)], stitches_in_consumed=0, stitches_out=12),
            RoundSpec(round_num=2, operations=[StitchOperation(op="X", count=12)], stitches_in_consumed=12, stitches_out=12),
        ],
    )
    spec.parts.append(sweater)
    spec.assembly.append(
        AssemblyStep(
            step_num=5,
            source_part_id="sweater",
            target_part_id="body",
            source_anchor="R1",
            target_anchor="R4..R5",
            method="套头穿戴",
            depends_on_steps=[1],
            clearance_rule=ClearanceRule(
                opening_part_id="sweater",
                opening_round=1,
                pass_through_part_id="head",
                min_stretch_ratio=1.05,
                has_opening_closure=False,
            ),
            instruction="从头顶套入毛衣。",
        )
    )

    assert validate_pattern(spec).passed is False
    fixed, changes = auto_fix_safe_issues(spec)
    assert any("has_opening_closure=True" in c for c in changes)
    sweater_step = next(s for s in fixed.assembly if s.step_num == 5)
    assert sweater_step.clearance_rule is not None
    assert sweater_step.clearance_rule.has_opening_closure is True
    # Re-lint passes cleanly now!
    assert validate_pattern(fixed).passed is True


def _make_wig_cap_rounds(cap_rim: int = 24) -> list[RoundSpec]:
    """Build valid wig cap rounds ending at 24 stitches."""
    rounds = [
        RoundSpec(
            round_num=1,
            operations=[StitchOperation(op="X", count=6)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=6,
        ),
        RoundSpec(
            round_num=2,
            operations=[StitchOperation(op="V", count=6)],
            repeat_count=1,
            stitches_in_consumed=6,
            stitches_out=12,
        ),
        RoundSpec(
            round_num=3,
            operations=[StitchOperation(op="X", count=1), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=12,
            stitches_out=18,
        ),
        RoundSpec(
            round_num=4,
            operations=[StitchOperation(op="X", count=2), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=18,
            stitches_out=24,
        ),
        RoundSpec(
            round_num=5,
            operations=[StitchOperation(op="X", count=24)],
            repeat_count=1,
            stitches_in_consumed=24,
            stitches_out=24,
        ),
    ]
    if cap_rim == 30:
        rounds[4] = RoundSpec(
            round_num=5,
            operations=[StitchOperation(op="X", count=3), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=24,
            stitches_out=30,
        )
        rounds.append(
            RoundSpec(
                round_num=6,
                operations=[StitchOperation(op="X", count=30)],
                repeat_count=1,
                stitches_in_consumed=30,
                stitches_out=30,
            )
        )
    return rounds


def test_hair_wig_base_mismatch_caught_and_passes_when_matched():
    # Mismatch: required_base = 4*1 + 2*2 + 10*2 = 28 != cap_max_stitches (24)
    wig_bad = PartPattern(
        part_id="anime_wig",
        name="动漫假发",
        category=PartCategory.ACCESSORY,
        profile=PartProfile(
            shape=ShapePrimitive.HAIR_WIG,
            target_height_cm=6.0,
            max_diameter_cm=6.5,
            closed_end=False,
            hair_wig=HairWigSpec(
                cap_max_stitches=24,
                cap_rounds_after_inc=1,
                strand_groups=[
                    HairStrandGroup(group_name="刘海", strand_count=4, chain_length=10, base_stitches_per_strand=1),
                    HairStrandGroup(group_name="鬓角", strand_count=2, chain_length=14, base_stitches_per_strand=2),
                    HairStrandGroup(group_name="后发", strand_count=10, chain_length=18, base_stitches_per_strand=2),
                ],
            ),
        ),
        rounds=_make_wig_cap_rounds(24),
    )
    bad_issues = validate_part_rounds(wig_bad)
    wig_errors = [i for i in bad_issues if i.code == "HAIR_WIG_BASE_MISMATCH"]
    assert len(wig_errors) == 1
    assert wig_errors[0].severity == Severity.ERROR
    assert wig_errors[0].part_id == "anime_wig"
    assert "28" in wig_errors[0].message
    assert "24" in wig_errors[0].message
    assert "4" in wig_errors[0].suggestion

    # Also catches mismatch when cap_max_stitches is None (falls back to cap rim round)
    wig_fallback_bad = wig_bad.model_copy(deep=True)
    wig_fallback_bad.profile.hair_wig.cap_max_stitches = None
    fallback_issues = validate_part_rounds(wig_fallback_bad)
    assert any(
        i.code == "HAIR_WIG_BASE_MISMATCH" and i.severity == Severity.ERROR
        for i in fallback_issues
    )

    # Matched: required_base = 4*1 + 2*2 + 8*2 = 24 == cap_max_stitches (24)
    wig_ok = wig_bad.model_copy(deep=True)
    wig_ok.profile.hair_wig.strand_groups[2].strand_count = 8
    ok_issues = validate_part_rounds(wig_ok)
    assert ok_issues == []


def test_raglan_top_sleeve_split_passes_without_false_pucker_error():
    # Yoke grows 24 -> 32 -> 40 -> 56, then R5 splits sleeves:
    # 5X + SKIP 18 (left sleeve) + 2CH + 10X + SKIP 18 (right sleeve) + 2CH + 5X
    # => in=56, out=24 (< 56 * 0.45 = 25.2!), which must NOT trigger CURVATURE_PUCKER_RISK
    raglan = PartPattern(
        part_id="raglan_shirt",
        name="插肩袖上衣",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.RAGLAN_TOP,
            target_height_cm=6.0,
            max_diameter_cm=5.0,
            start_method="CH",
            start_stitches=24,
            closed_end=False,
            raglan_top=RaglanTopSpec(
                neck_stitches=24,
                open_back=True,
                yoke_increase_rounds=4,
                sleeve_split_chains=2,
                body_rounds=2,
            ),
        ),
        rounds=[
            RoundSpec(
                round_num=1,
                operations=[StitchOperation(op="CH", count=24)],
                stitches_in_consumed=0,
                stitches_out=24,
            ),
            RoundSpec(
                round_num=2,
                operations=[StitchOperation(op="X", count=2), StitchOperation(op="V", count=1)],
                repeat_count=8,
                stitches_in_consumed=24,
                stitches_out=32,
            ),
            RoundSpec(
                round_num=3,
                operations=[StitchOperation(op="X", count=3), StitchOperation(op="V", count=1)],
                repeat_count=8,
                stitches_in_consumed=32,
                stitches_out=40,
            ),
            RoundSpec(
                round_num=4,
                operations=[
                    StitchOperation(op="X", count=24),
                    StitchOperation(op="V", count=16),
                ],
                repeat_count=1,
                stitches_in_consumed=40,
                stitches_out=56,
            ),
            RoundSpec(
                round_num=5,
                operations=[
                    StitchOperation(op="X", count=5),
                    StitchOperation(op="SKIP", count=18),
                    StitchOperation(op="CH", count=2),
                    StitchOperation(op="X", count=10),
                    StitchOperation(op="SKIP", count=18),
                    StitchOperation(op="CH", count=2),
                    StitchOperation(op="X", count=5),
                ],
                repeat_count=1,
                stitches_in_consumed=56,
                stitches_out=24,
                note="分袖：跳过两侧各18针袖洞，腋下各起2锁针",
            ),
            RoundSpec(
                round_num=6,
                operations=[StitchOperation(op="X", count=24)],
                repeat_count=1,
                stitches_in_consumed=24,
                stitches_out=24,
            ),
        ],
    )

    issues = validate_part_rounds(raglan)
    assert not any(i.code == "CURVATURE_PUCKER_RISK" for i in issues)
    assert not any(i.severity == Severity.ERROR for i in issues)

    # Without SKIP (e.g. genuine over-decrease via M), RAGLAN_TOP still catches CURVATURE_PUCKER_RISK
    bad_raglan = raglan.model_copy(deep=True)
    bad_raglan.rounds = bad_raglan.rounds[:4]
    bad_raglan.rounds[3] = RoundSpec(
        round_num=4,
        operations=[StitchOperation(op="X", count=2), StitchOperation(op="M", count=6), StitchOperation(op="X", count=20)],
        repeat_count=1,
        stitches_in_consumed=40,
        stitches_out=28,
    )
    bad_raglan.rounds.append(
        RoundSpec(
            round_num=5,
            operations=[StitchOperation(op="M", count=9), StitchOperation(op="X", count=1)],
            repeat_count=1,
            stitches_in_consumed=28,
            stitches_out=10,
        )
    )
    bad_issues = validate_part_rounds(bad_raglan)
    assert any(
        i.code == "CURVATURE_PUCKER_RISK" and i.severity == Severity.ERROR and i.round_num == 5
        for i in bad_issues
    )


def test_pleated_skirt_expansion_up_to_2_5x_passes_cleanly():
    # 2x pleat expansion on R4: 24 -> 48 via 24FV
    skirt_2x = PartPattern(
        part_id="pleated_skirt",
        name="百褶裙",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.PLEATED_SKIRT,
            target_height_cm=5.0,
            max_diameter_cm=6.0,
            start_method="CH",
            start_stitches=24,
            closed_end=False,
            pleated_skirt=PleatedSkirtSpec(waist_stitches=24, open_back=True, pleat_multiplier=2.0),
        ),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=24)], stitches_in_consumed=0, stitches_out=24),
            RoundSpec(round_num=2, operations=[StitchOperation(op="X", count=24)], stitches_in_consumed=24, stitches_out=24),
            RoundSpec(round_num=3, operations=[StitchOperation(op="X", count=24)], stitches_in_consumed=24, stitches_out=24),
            RoundSpec(round_num=4, operations=[StitchOperation(op="FV", count=24)], stitches_in_consumed=24, stitches_out=48),
            RoundSpec(round_num=5, operations=[StitchOperation(op="F", count=48)], stitches_in_consumed=48, stitches_out=48),
        ],
    )
    issues_2x = validate_part_rounds(skirt_2x)
    assert not any(i.severity in {Severity.ERROR, Severity.WARNING} for i in issues_2x)

    # 2.5x pleat expansion on R4: 24 -> 60 via 12FV + 12W -> INFO only (no ERROR/WARNING)
    skirt_25x = skirt_2x.model_copy(deep=True)
    skirt_25x.rounds[3] = RoundSpec(
        round_num=4,
        operations=[StitchOperation(op="FV", count=12), StitchOperation(op="W", count=12)],
        stitches_in_consumed=24,
        stitches_out=60,
    )
    skirt_25x.rounds[4] = RoundSpec(
        round_num=5,
        operations=[StitchOperation(op="F", count=60)],
        stitches_in_consumed=60,
        stitches_out=60,
    )
    issues_25x = validate_part_rounds(skirt_25x)
    assert not any(i.severity in {Severity.ERROR, Severity.WARNING} for i in issues_25x)
    assert any(
        i.code == "CURVATURE_RUFFLE_RISK" and i.severity == Severity.INFO and i.round_num == 4
        for i in issues_25x
    )

    # 3.0x excessive expansion on R4: 24 -> 72 via 24W -> still ERROR
    skirt_3x = skirt_2x.model_copy(deep=True)
    skirt_3x.rounds[3] = RoundSpec(
        round_num=4,
        operations=[StitchOperation(op="W", count=24)],
        stitches_in_consumed=24,
        stitches_out=72,
    )
    skirt_3x.rounds[4] = RoundSpec(
        round_num=5,
        operations=[StitchOperation(op="F", count=72)],
        stitches_in_consumed=72,
        stitches_out=72,
    )
    issues_3x = validate_part_rounds(skirt_3x)
    assert any(
        i.code == "CURVATURE_RUFFLE_RISK" and i.severity == Severity.ERROR and i.round_num == 4
        for i in issues_3x
    )


def test_doll_fit_tight_warn_for_closed_garments_and_open_back_exemption():
    spec = _make_valid_pattern()
    # Configure 20cm cotton doll fit measurements
    spec.brief.doll_fit = DollFitSpec(
        doll_preset="cotton_20cm",
        doll_label="20cm 棉花娃娃",
        head_circ_cm=22.0,
        chest_circ_cm=14.0,
        waist_circ_cm=13.5,
    )

    # 1. Closed garment tube sweater: 24st -> 24/2.4 * 1.18 = 11.80cm < 14.00cm chest -> DOLL_FIT_TIGHT_WARN
    tight_sweater = PartPattern(
        part_id="tight_sweater",
        name="套头毛衣",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.GARMENT_TUBE,
            target_height_cm=5.0,
            max_diameter_cm=3.2,
            start_method="CH",
            start_stitches=24,
            closed_end=False,
            stretch_allowance=1.18,
        ),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=24)], stitches_in_consumed=0, stitches_out=24),
            RoundSpec(round_num=2, operations=[StitchOperation(op="X", count=24)], stitches_in_consumed=24, stitches_out=24),
        ],
    )

    # 2. Closed pleated skirt (open_back=False): waist 22st -> 22/2.4*1.18 = 10.82cm < 13.50cm waist -> DOLL_FIT_TIGHT_WARN
    tight_skirt = PartPattern(
        part_id="tight_skirt",
        name="套筒百褶裙",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.PLEATED_SKIRT,
            target_height_cm=4.5,
            max_diameter_cm=5.0,
            start_method="CH",
            start_stitches=22,
            closed_end=False,
            stretch_allowance=1.18,
            pleated_skirt=PleatedSkirtSpec(waist_stitches=22, open_back=False, pleat_multiplier=2.0),
        ),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=22)], stitches_in_consumed=0, stitches_out=22),
            RoundSpec(round_num=2, operations=[StitchOperation(op="X", count=22)], stitches_in_consumed=22, stitches_out=22),
            RoundSpec(round_num=3, operations=[StitchOperation(op="FV", count=22)], stitches_in_consumed=22, stitches_out=44),
        ],
    )

    # 3. Open-back raglan top (open_back=True): exempt from closed-tube DOLL_FIT_TIGHT_WARN
    open_cardigan = PartPattern(
        part_id="open_cardigan",
        name="后开襟开衫",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.RAGLAN_TOP,
            target_height_cm=5.0,
            max_diameter_cm=3.2,
            start_method="CH",
            start_stitches=20,
            closed_end=False,
            stretch_allowance=1.18,
            raglan_top=RaglanTopSpec(neck_stitches=20, open_back=True),
        ),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=20)], stitches_in_consumed=0, stitches_out=20),
            RoundSpec(round_num=2, operations=[StitchOperation(op="X", count=20)], stitches_in_consumed=20, stitches_out=20),
        ],
    )

    # 4. Properly sized closed sweater: 30st -> 30/2.4*1.18 = 14.75cm >= 14.00cm -> no warning
    roomy_sweater = PartPattern(
        part_id="roomy_sweater",
        name="宽松卫衣",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.GARMENT_TUBE,
            target_height_cm=5.0,
            max_diameter_cm=4.5,
            start_method="CH",
            start_stitches=30,
            closed_end=False,
            stretch_allowance=1.18,
        ),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=30)], stitches_in_consumed=0, stitches_out=30),
            RoundSpec(round_num=2, operations=[StitchOperation(op="X", count=30)], stitches_in_consumed=30, stitches_out=30),
        ],
    )

    # 5. Closed raglan top (open_back=False) with wide yoke (40st) but tight body (24st -> 11.80cm < 14.00cm)
    closed_raglan = PartPattern(
        part_id="closed_raglan",
        name="套头插肩上衣",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.RAGLAN_TOP,
            target_height_cm=5.0,
            max_diameter_cm=4.0,
            start_method="CH",
            start_stitches=24,
            closed_end=False,
            stretch_allowance=1.18,
            raglan_top=RaglanTopSpec(neck_stitches=24, open_back=False),
        ),
        rounds=[
            RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=24)], stitches_in_consumed=0, stitches_out=24),
            RoundSpec(
                round_num=2,
                operations=[StitchOperation(op="X", count=8), StitchOperation(op="V", count=16)],
                stitches_in_consumed=24,
                stitches_out=40,
            ),
            RoundSpec(
                round_num=3,
                operations=[
                    StitchOperation(op="X", count=5),
                    StitchOperation(op="SKIP", count=10),
                    StitchOperation(op="CH", count=2),
                    StitchOperation(op="X", count=10),
                    StitchOperation(op="SKIP", count=10),
                    StitchOperation(op="CH", count=2),
                    StitchOperation(op="X", count=5),
                ],
                stitches_in_consumed=40,
                stitches_out=24,
            ),
            RoundSpec(round_num=4, operations=[StitchOperation(op="X", count=24)], stitches_in_consumed=24, stitches_out=24),
        ],
    )

    spec.parts.extend([tight_sweater, tight_skirt, open_cardigan, roomy_sweater, closed_raglan])
    spec.assembly.extend(
        [
            AssemblyStep(
                step_num=5,
                source_part_id="tight_sweater",
                target_part_id="body",
                source_anchor="R1",
                target_anchor="R4..R5",
                method="套头穿戴",
                depends_on_steps=[1],
                instruction="穿戴套头毛衣",
            ),
            AssemblyStep(
                step_num=6,
                source_part_id="tight_skirt",
                target_part_id="body",
                source_anchor="R1",
                target_anchor="R3",
                method="直接穿戴",
                depends_on_steps=[1],
                instruction="穿戴套筒百褶裙",
            ),
            AssemblyStep(
                step_num=7,
                source_part_id="open_cardigan",
                target_part_id="body",
                source_anchor="R1",
                target_anchor="R4..R5",
                method="后背系带穿戴",
                depends_on_steps=[1],
                instruction="穿戴后开襟开衫",
            ),
            AssemblyStep(
                step_num=8,
                source_part_id="roomy_sweater",
                target_part_id="body",
                source_anchor="R1",
                target_anchor="R4..R5",
                method="套头穿戴",
                depends_on_steps=[1],
                instruction="穿戴宽松卫衣",
            ),
            AssemblyStep(
                step_num=9,
                source_part_id="closed_raglan",
                target_part_id="body",
                source_anchor="R1",
                target_anchor="R4..R5",
                method="套头穿戴",
                depends_on_steps=[1],
                instruction="穿戴套头插肩上衣",
            ),
        ]
    )

    report = validate_pattern(spec)
    assert report.passed is True  # DOLL_FIT_TIGHT_WARN is WARNING, not ERROR
    fit_warns = [i for i in report.issues if i.code == "DOLL_FIT_TIGHT_WARN"]
    warned_part_ids = {i.part_id for i in fit_warns}

    assert "tight_sweater" in warned_part_ids
    assert "tight_skirt" in warned_part_ids
    assert "closed_raglan" in warned_part_ids
    assert "beanie_hat" in warned_part_ids  # 24st -> 11.80cm < 22.00cm head_circ_cm
    assert "open_cardigan" not in warned_part_ids
    assert "roomy_sweater" not in warned_part_ids

    sweater_warn = next(i for i in fit_warns if i.part_id == "tight_sweater")
    assert sweater_warn.severity == Severity.WARNING
    assert "11.80cm" in sweater_warn.message
    assert "14.00cm" in sweater_warn.message
    assert "29" in sweater_warn.message  # ceil(14.0 * 2.4 / 1.18) == 29

    skirt_warn = next(i for i in fit_warns if i.part_id == "tight_skirt")
    assert skirt_warn.severity == Severity.WARNING
    assert "10.82cm" in skirt_warn.message
    assert "13.50cm" in skirt_warn.message
