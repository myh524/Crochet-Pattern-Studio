"""Comprehensive unit tests for the deterministic Stitch Math & Gauge Engine."""
from __future__ import annotations

import math
import pytest

from backend.app.engines.linter import validate_part_rounds
from backend.app.engines.stitch_math import (
    SPIRAL_JOG_TIP,
    build_default_keyframes,
    calibrate_gauge_from_measurement,
    cm_to_rows,
    cm_to_stitches,
    compute_operations_io,
    compute_round_radii_cm,
    diameter_to_max_stitches,
    format_round_instruction,
    generate_part_rounds,
    op_in,
    op_out,
    parse_stitch_expression,
    scale_part_profile,
)
from backend.app.schemas.dsl import (
    AsymmetricDirective,
    ContourKeyframe,
    GaugeConfig,
    HairStrandGroup,
    HairWigSpec,
    JoinedTubesSpec,
    NotationSystem,
    PartCategory,
    PartPattern,
    PartProfile,
    PleatedSkirtSpec,
    RaglanTopSpec,
    RoundSpec,
    Severity,
    ShapePrimitive,
    ShoeBootSpec,
    StitchOperation,
)


def _assert_part_conservation(part: PartPattern) -> None:
    """Assert strict round-to-round and operation-level stitch conservation."""
    assert len(part.rounds) >= 1
    r1 = part.rounds[0]
    assert r1.round_num == 1
    assert r1.stitches_in_consumed == 0
    assert r1.stitches_out > 0
    assert sum(op.count for op in r1.operations) * r1.repeat_count == r1.stitches_out

    for idx in range(1, len(part.rounds)):
        prev_r = part.rounds[idx - 1]
        curr_r = part.rounds[idx]
        assert curr_r.round_num == idx + 1
        st_in, st_out = compute_operations_io(curr_r.operations, curr_r.repeat_count)
        assert st_in == curr_r.stitches_in_consumed
        assert st_out == curr_r.stitches_out
        assert curr_r.stitches_in_consumed == prev_r.stitches_out
        # Physical delta caps
        delta = curr_r.stitches_out - prev_r.stitches_out
        assert delta <= prev_r.stitches_out
        assert -delta <= prev_r.stitches_out // 2
        # Instructions populated
        assert curr_r.instruction_cn.endswith(f"({curr_r.stitches_out})")
        assert curr_r.instruction_us.endswith(f"({curr_r.stitches_out})")


def _make_part(
    shape: ShapePrimitive,
    height_cm: float = 6.0,
    diameter_cm: float = 5.0,
    start_method: str = "MR",
    start_stitches: int = 6,
    closed_end: bool = True,
    open_end_diameter_cm: float | None = None,
    joined_rounds: bool = False,
    keyframes: list[ContourKeyframe] | None = None,
    quantity: int = 1,
) -> PartPattern:
    return PartPattern(
        part_id=f"test_{shape.value}",
        name=f"测试-{shape.value}",
        category=PartCategory.BODY,
        quantity=quantity,
        profile=PartProfile(
            shape=shape,
            target_height_cm=height_cm,
            max_diameter_cm=diameter_cm,
            start_method=start_method,
            start_stitches=start_stitches,
            closed_end=closed_end,
            open_end_diameter_cm=open_end_diameter_cm,
            joined_rounds=joined_rounds,
            keyframes=keyframes or [],
        ),
    )


class TestGaugeAndConversionMath:
    def test_cm_to_stitches_and_rows_with_calibration(self) -> None:
        gauge = GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, calibration_factor=1.0)
        assert cm_to_stitches(10.0, gauge) == 24
        assert cm_to_rows(10.0, gauge) == 26

        cal_gauge = gauge.model_copy(update={"calibration_factor": 0.8})
        assert cm_to_stitches(10.0, cal_gauge) == 19
        assert cm_to_rows(10.0, cal_gauge) == 21

        assert cm_to_stitches(0.0, gauge) == 0
        assert cm_to_rows(0.0, gauge) == 0

    def test_diameter_to_max_stitches_multiple_of_6(self) -> None:
        gauge = GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, calibration_factor=1.0)
        # pi * 6.0 * 2.4 = 45.24 -> 48
        st = diameter_to_max_stitches(6.0, gauge)
        assert st == 48
        assert st % 6 == 0

        # Tiny diameter clamps to min 6
        assert diameter_to_max_stitches(0.2, gauge) == 6

    def test_calibrate_gauge_from_measurement(self) -> None:
        gauge = GaugeConfig(calibration_factor=1.0)

        # Measured taller than target -> stitches are larger -> lower calibration_factor
        calibrated = calibrate_gauge_from_measurement(gauge, target_height_cm=18.0, measured_height_cm=20.0)
        assert calibrated.calibration_factor == pytest.approx(0.9, abs=1e-4)
        assert gauge.calibration_factor == 1.0  # Original immutable

        # Measured shorter than target -> higher calibration_factor
        calibrated_up = calibrate_gauge_from_measurement(gauge, target_height_cm=18.0, measured_height_cm=15.0)
        assert calibrated_up.calibration_factor == pytest.approx(1.2, abs=1e-4)

        # Clamping to [0.6, 1.6]
        clamped_low = calibrate_gauge_from_measurement(gauge, target_height_cm=10.0, measured_height_cm=30.0)
        assert clamped_low.calibration_factor == 0.6

        clamped_high = calibrate_gauge_from_measurement(gauge, target_height_cm=30.0, measured_height_cm=10.0)
        assert clamped_high.calibration_factor == 1.6

        with pytest.raises(ValueError):
            calibrate_gauge_from_measurement(gauge, target_height_cm=18.0, measured_height_cm=0.0)

    def test_scale_part_profile(self) -> None:
        part = _make_part(
            ShapePrimitive.GARMENT_TUBE,
            diameter_cm=6.0,
            open_end_diameter_cm=5.0,
            closed_end=False,
            keyframes=[
                ContourKeyframe(round_index=1, target_stitches=6),
                ContourKeyframe(round_index=5, target_stitches=36),
                ContourKeyframe(round_index=10, target_stitches=36),
            ],
        )
        scaled = scale_part_profile(part, 1.2)
        assert scaled.profile.max_diameter_cm == pytest.approx(7.2)
        assert scaled.profile.open_end_diameter_cm == pytest.approx(6.0)
        # R1 MR apex stays 6; body keyframes scale by 1.2 -> 43
        assert scaled.profile.keyframes[0].target_stitches == 6
        assert scaled.profile.keyframes[1].target_stitches == 43
        assert scaled.profile.keyframes[2].target_stitches == 43
        # Original untouched
        assert part.profile.max_diameter_cm == 6.0
        assert part.profile.keyframes[1].target_stitches == 36

    def test_op_io_table(self) -> None:
        for op in ("X", "T", "F", "SL"):
            assert (op_in(op), op_out(op)) == (1, 1)
        for op in ("V", "TV", "FV"):
            assert (op_in(op), op_out(op)) == (1, 2)
        for op in ("A", "TA", "FA"):
            assert (op_in(op), op_out(op)) == (2, 1)
        assert (op_in("W"), op_out("W")) == (1, 3)
        assert (op_in("M"), op_out("M")) == (3, 1)
        assert (op_in("CH"), op_out("CH")) == (0, 1)
        assert (op_in("SKIP"), op_out("SKIP")) == (1, 0)


class TestAllShapePrimitives:
    @pytest.mark.parametrize("shape", list(ShapePrimitive))
    def test_default_keyframes_and_generation_all_shapes_closed(self, shape: ShapePrimitive) -> None:
        gauge = GaugeConfig()
        part = _make_part(shape, height_cm=6.0, diameter_cm=4.5, closed_end=True)
        kfs = build_default_keyframes(part.profile, gauge)
        assert len(kfs) >= 2
        assert kfs[0].round_index == 1
        for i in range(1, len(kfs)):
            assert kfs[i].round_index > kfs[i - 1].round_index

        generated = generate_part_rounds(part, gauge)
        _assert_part_conservation(generated)
        assert generated.estimated_yarn_grams > 0

    @pytest.mark.parametrize("shape", list(ShapePrimitive))
    def test_default_keyframes_and_generation_all_shapes_open_and_ch(self, shape: ShapePrimitive) -> None:
        gauge = GaugeConfig()
        start_method = "CH" if shape in (
            ShapePrimitive.CYLINDER,
            ShapePrimitive.OVAL_FLAT,
            ShapePrimitive.TUBE_CURVED,
            ShapePrimitive.GARMENT_TUBE,
            ShapePrimitive.GARMENT_FLAT,
            ShapePrimitive.STRAP,
        ) else "MR"
        part = _make_part(
            shape,
            height_cm=5.0,
            diameter_cm=4.0,
            start_method=start_method,
            closed_end=False,
            open_end_diameter_cm=3.2,
        )
        generated = generate_part_rounds(part, gauge)
        _assert_part_conservation(generated)
        if start_method == "CH":
            assert generated.rounds[0].operations[0].op == "CH"
            assert generated.rounds[0].instruction_cn.startswith("起")
            assert generated.rounds[0].instruction_us.startswith("ch ")


class TestStaggeredRoundsAndFormatting:
    def test_staggered_increases_and_decreases(self) -> None:
        gauge = GaugeConfig()
        part = _make_part(
            ShapePrimitive.SPHERE,
            keyframes=[
                ContourKeyframe(round_index=1, target_stitches=6),
                ContourKeyframe(round_index=2, target_stitches=12),
                ContourKeyframe(round_index=3, target_stitches=18),
                ContourKeyframe(round_index=4, target_stitches=24),  # (2X, V)*6 -> staggered!
                ContourKeyframe(round_index=5, target_stitches=30),  # (3X, V)*6 -> unstaggered
                ContourKeyframe(round_index=6, target_stitches=36),  # (4X, V)*6 -> staggered!
                ContourKeyframe(round_index=7, target_stitches=36),  # even
                ContourKeyframe(round_index=8, target_stitches=30),  # (4X, A)*6 -> staggered!
                ContourKeyframe(round_index=9, target_stitches=24),  # (3X, A)*6 -> unstaggered
                ContourKeyframe(round_index=10, target_stitches=18),  # (2X, A)*6 -> staggered!
                ContourKeyframe(round_index=11, target_stitches=12),  # (X, A)*6 -> unstaggered
                ContourKeyframe(round_index=12, target_stitches=6),   # 6A
            ],
        )
        gen = generate_part_rounds(part, gauge)
        _assert_part_conservation(gen)

        r1, r2, r3, r4, r5, r6, r7, r8, r9, r10, r11, r12 = gen.rounds
        assert r1.instruction_cn == "环起6X (6)"
        assert r1.instruction_us == "MR, 6 sc (6)"

        assert r2.instruction_cn == "6V (12)"
        assert r2.instruction_us == "6 inc (12)"
        assert not r2.staggered

        assert r3.instruction_cn == "(X, V)*6 (18)"
        assert r3.instruction_us == "(sc, inc) x6 (18)"
        assert not r3.staggered

        assert r4.staggered is True
        assert r4.instruction_cn == "X, V, (2X, V)*5, X (24)"
        assert r4.instruction_us == "sc, inc, (2 sc, inc) x5, sc (24)"

        assert r5.staggered is False
        assert r5.instruction_cn == "(3X, V)*6 (30)"
        assert r5.instruction_us == "(3 sc, inc) x6 (30)"

        assert r6.staggered is True
        assert r6.instruction_cn == "2X, V, (4X, V)*5, 2X (36)"
        assert r6.instruction_us == "2 sc, inc, (4 sc, inc) x5, 2 sc (36)"

        assert r7.instruction_cn == "36X (36)"
        assert r7.instruction_us == "36 sc (36)"

        assert r8.staggered is True
        assert r8.instruction_cn == "2X, A, (4X, A)*5, 2X (30)"
        assert r8.instruction_us == "2 sc, dec, (4 sc, dec) x5, 2 sc (30)"

        assert r9.staggered is False
        assert r9.instruction_cn == "(3X, A)*6 (24)"
        assert r9.instruction_us == "(3 sc, dec) x6 (24)"

        assert r10.staggered is True
        assert r10.instruction_cn == "X, A, (2X, A)*5, X (18)"
        assert r10.instruction_us == "sc, dec, (2 sc, dec) x5, sc (18)"

        assert r11.staggered is False
        assert r11.instruction_cn == "(X, A)*6 (12)"
        assert r11.instruction_us == "(sc, dec) x6 (12)"

        assert r12.instruction_cn == "6A (6)"
        assert r12.instruction_us == "6 dec (6)"

    def test_irregular_stitch_counts_conserved(self) -> None:
        gauge = GaugeConfig()
        part = _make_part(
            ShapePrimitive.CYLINDER,
            closed_end=False,
            keyframes=[
                ContourKeyframe(round_index=1, target_stitches=7),
                ContourKeyframe(round_index=2, target_stitches=12),
                ContourKeyframe(round_index=3, target_stitches=17),
                ContourKeyframe(round_index=4, target_stitches=20),
                ContourKeyframe(round_index=5, target_stitches=15),
                ContourKeyframe(round_index=6, target_stitches=11),
            ],
        )
        gen = generate_part_rounds(part, gauge)
        _assert_part_conservation(gen)
        assert [r.stitches_out for r in gen.rounds] == [7, 12, 17, 20, 15, 11]

    def test_hdc_and_dc_stitch_types(self) -> None:
        gauge = GaugeConfig()
        part = _make_part(
            ShapePrimitive.GARMENT_TUBE,
            closed_end=False,
            keyframes=[
                ContourKeyframe(round_index=1, target_stitches=6, stitch_type="X"),
                ContourKeyframe(round_index=2, target_stitches=12, stitch_type="T"),
                ContourKeyframe(round_index=3, target_stitches=18, stitch_type="F"),
                ContourKeyframe(round_index=4, target_stitches=12, stitch_type="F"),
            ],
        )
        gen = generate_part_rounds(part, gauge)
        _assert_part_conservation(gen)
        assert gen.rounds[1].instruction_cn == "6TV (12)"
        assert gen.rounds[1].instruction_us == "6 hdc inc (12)"
        assert gen.rounds[2].instruction_cn == "(F, FV)*6 (18)"
        assert gen.rounds[2].instruction_us == "(dc, dc inc) x6 (18)"
        assert gen.rounds[3].instruction_cn == "(F, FA)*6 (12)"
        assert gen.rounds[3].instruction_us == "(dc, dc dec) x6 (12)"

    def test_transition_rounds_added_for_steep_jump(self) -> None:
        gauge = GaugeConfig()
        # Physically impossible jump in 1 round: 6 -> 30 and 30 -> 6
        part = _make_part(
            ShapePrimitive.SPHERE,
            keyframes=[
                ContourKeyframe(round_index=1, target_stitches=6),
                ContourKeyframe(round_index=2, target_stitches=30),
                ContourKeyframe(round_index=3, target_stitches=6),
            ],
        )
        gen = generate_part_rounds(part, gauge)
        _assert_part_conservation(gen)
        # Transition rounds must have been inserted
        assert len(gen.rounds) > 3
        assert gen.rounds[0].stitches_out == 6
        assert max(r.stitches_out for r in gen.rounds) == 30
        assert gen.rounds[-1].stitches_out == 6


class TestLoopExposureColorNotesAndYarn:
    def test_blo_flo_exposure_and_formatting(self) -> None:
        gauge = GaugeConfig()
        part = _make_part(
            ShapePrimitive.CYLINDER,
            closed_end=False,
            keyframes=[
                ContourKeyframe(round_index=1, target_stitches=6),
                ContourKeyframe(round_index=2, target_stitches=12),
                ContourKeyframe(round_index=3, target_stitches=18, loop_mode="BLO"),
                ContourKeyframe(round_index=4, target_stitches=18, loop_mode="FLO"),
                ContourKeyframe(round_index=5, target_stitches=18, loop_mode="BOTH"),
            ],
        )
        gen = generate_part_rounds(part, gauge)
        _assert_part_conservation(gen)

        assert gen.rounds[2].loop_mode == "BLO"
        assert gen.rounds[2].exposes_unused_loops == "FLO"
        assert "BLO" in gen.rounds[2].instruction_cn
        assert "BLO" in gen.rounds[2].instruction_us

        assert gen.rounds[3].loop_mode == "FLO"
        assert gen.rounds[3].exposes_unused_loops == "BLO"
        assert "FLO" in gen.rounds[3].instruction_cn
        assert "FLO" in gen.rounds[3].instruction_us

        assert gen.rounds[4].loop_mode == "BOTH"
        assert gen.rounds[4].exposes_unused_loops is None

    def test_spiral_color_change_jog_tip(self) -> None:
        gauge = GaugeConfig()
        kfs = [
            ContourKeyframe(round_index=1, target_stitches=6, color="奶白色"),
            ContourKeyframe(round_index=2, target_stitches=12, color="焦糖棕"),
            ContourKeyframe(round_index=3, target_stitches=12),
        ]
        spiral_part = _make_part(ShapePrimitive.CYLINDER, joined_rounds=False, keyframes=kfs)
        gen_spiral = generate_part_rounds(spiral_part, gauge)
        assert SPIRAL_JOG_TIP in gen_spiral.rounds[1].note
        assert gen_spiral.rounds[2].color == "焦糖棕"
        assert SPIRAL_JOG_TIP not in gen_spiral.rounds[2].note

        joined_part = _make_part(ShapePrimitive.CYLINDER, joined_rounds=True, keyframes=kfs)
        gen_joined = generate_part_rounds(joined_part, gauge)
        assert SPIRAL_JOG_TIP not in gen_joined.rounds[1].note

    def test_yarn_estimation_scales_with_quantity(self) -> None:
        gauge = GaugeConfig(grams_per_100_stitches=1.5)
        kfs = [
            ContourKeyframe(round_index=1, target_stitches=6),
            ContourKeyframe(round_index=2, target_stitches=12),
            ContourKeyframe(round_index=3, target_stitches=12),
        ]
        # Total stitches = 6 + 12 + 12 = 30
        p1 = generate_part_rounds(_make_part(ShapePrimitive.CYLINDER, quantity=1, keyframes=kfs), gauge)
        p2 = generate_part_rounds(_make_part(ShapePrimitive.CYLINDER, quantity=2, keyframes=kfs), gauge)
        assert p1.estimated_yarn_grams == pytest.approx(30 * 1 * 1.5 / 100.0, abs=1e-2)
        assert p2.estimated_yarn_grams == pytest.approx(30 * 2 * 1.5 / 100.0, abs=1e-2)


class TestRadii3DAndDirectFormatting:
    def test_compute_round_radii_cm(self) -> None:
        gauge = GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, calibration_factor=1.0)
        part = generate_part_rounds(
            _make_part(
                ShapePrimitive.SPHERE,
                height_cm=6.0,
                diameter_cm=6.0,
                keyframes=[
                    ContourKeyframe(round_index=1, target_stitches=6, color="奶白色"),
                    ContourKeyframe(round_index=8, target_stitches=48, loop_mode="BLO", color="天蓝色"),
                    ContourKeyframe(round_index=15, target_stitches=6),
                ],
            ),
            gauge,
        )
        radii = compute_round_radii_cm(part, gauge)
        assert len(radii) == len(part.rounds)
        for item in radii:
            assert set(item.keys()) == {"round_num", "radius_cm", "y_cm", "stitches", "color", "loop_mode"}
            assert item["radius_cm"] > 0
        # y_cm strictly increases from 0.0
        assert radii[0]["y_cm"] == 0.0
        for i in range(1, len(radii)):
            assert radii[i]["y_cm"] > radii[i - 1]["y_cm"]
        # Peak radius at 48 stitches: 48 / (2 * pi * 2.4) ~= 3.183 cm
        peak = max(radii, key=lambda d: d["stitches"])
        assert peak["stitches"] == 48
        assert peak["radius_cm"] == pytest.approx(48 / (2 * math.pi * 2.4), abs=1e-2)
        assert peak["loop_mode"] == "BLO"
        assert peak["color"] == "天蓝色"

    def test_format_round_instruction_standalone(self) -> None:
        rs = RoundSpec(
            round_num=4,
            operations=[StitchOperation(op="X", count=2), StitchOperation(op="V", count=1)],
            repeat_count=6,
            stitches_in_consumed=18,
            stitches_out=24,
        )
        assert format_round_instruction(rs, NotationSystem.CN_LETTER) == "(2X, V)*6 (24)"
        assert format_round_instruction(rs, NotationSystem.US_TERM) == "(2 sc, inc) x6 (24)"


class TestV2AnimeAndDollShapes:
    def test_hair_wig_custom_strands_and_default_strands(self) -> None:
        gauge = GaugeConfig()
        custom_part = PartPattern(
            part_id="wig_custom",
            name="动漫假发",
            category=PartCategory.ACCESSORY,
            profile=PartProfile(
                shape=ShapePrimitive.HAIR_WIG,
                target_height_cm=7.0,
                max_diameter_cm=5.0,
                primary_color="樱花粉",
                hair_wig=HairWigSpec(
                    cap_max_stitches=36,
                    cap_rounds_after_inc=2,
                    strand_groups=[
                        HairStrandGroup(
                            group_name="前刘海",
                            strand_count=8,
                            chain_length=9,
                            stitch_pattern="X_T_F",
                            base_stitches_per_strand=1,
                        ),
                        HairStrandGroup(
                            group_name="双侧卷发",
                            strand_count=4,
                            chain_length=12,
                            stitch_pattern="CURL_V",
                            base_stitches_per_strand=1,
                        ),
                        HairStrandGroup(
                            group_name="后发片",
                            strand_count=24,
                            chain_length=16,
                            stitch_pattern="X_T",
                            base_stitches_per_strand=1,
                        ),
                    ],
                ),
            ),
        )
        gen = generate_part_rounds(custom_part, gauge)
        _assert_part_conservation(gen)
        assert not [i for i in validate_part_rounds(gen) if i.severity == Severity.ERROR]

        # R1(6) -> R6(36), + 2 even rounds -> R8(36), + R9 rim SL(36)
        assert len(gen.rounds) == 9
        assert gen.rounds[0].stitches_out == 6
        assert gen.rounds[5].stitches_out == 36
        assert gen.rounds[7].stitches_out == 36
        rim = gen.rounds[-1]
        assert rim.operations == [StitchOperation(op="SL", count=36, loop_mode="BOTH")]
        assert rim.stitches_in_consumed == 36
        assert rim.stitches_out == 36
        assert "[前刘海×8片: 起9CH, 倒2回钩1X,1T,6F, 底边引拔1针]" in rim.instruction_cn
        assert "[双侧卷发×4片: 起12CH, 倒2回钩11V(卷发), 底边引拔1针]" in rim.instruction_cn
        assert "[后发片×24片: 起16CH, 倒2回钩1X,14T, 底边引拔1针]" in rim.instruction_cn
        assert "1 sc, 1 hdc, 6 dc" in rim.instruction_us

        # Empty strand_groups auto-generates bangs + sideburns + back summing to cap_rim
        default_wig = PartPattern(
            part_id="wig_default",
            name="默认假发",
            category=PartCategory.ACCESSORY,
            profile=PartProfile(
                shape=ShapePrimitive.HAIR_WIG,
                target_height_cm=6.5,
                max_diameter_cm=4.8,
                hair_wig=HairWigSpec(cap_max_stitches=36, cap_rounds_after_inc=1, strand_groups=[]),
            ),
        )
        gen_def = generate_part_rounds(default_wig, gauge)
        _assert_part_conservation(gen_def)
        rim_def = gen_def.rounds[-1]
        assert "前刘海" in rim_def.instruction_cn
        assert "两侧鬓角" in rim_def.instruction_cn
        assert "后发片" in rim_def.instruction_cn
        assert "共 36 片分组发片" in rim_def.note

    def test_joined_tubes_cylindrical_and_tapered(self) -> None:
        gauge = GaugeConfig()
        part = PartPattern(
            part_id="overalls_body",
            name="连体躯干",
            category=PartCategory.BODY,
            profile=PartProfile(
                shape=ShapePrimitive.JOINED_TUBES,
                target_height_cm=6.0,
                max_diameter_cm=4.5,
                joined_tubes=JoinedTubesSpec(
                    leg_end_stitches=12,
                    bridge_chains=3,
                    upper_rounds=8,
                    waist_taper_stitches=24,
                ),
            ),
        )
        gen = generate_part_rounds(part, gauge)
        _assert_part_conservation(gen)
        assert not [i for i in validate_part_rounds(gen) if i.severity == Severity.ERROR]

        r1 = gen.rounds[0]
        assert r1.stitches_in_consumed == 0
        assert r1.stitches_out == 30  # 2*12 + 2*3
        assert r1.operations == [StitchOperation(op="X", count=30, loop_mode="BOTH")]
        assert "左腿12X" in r1.instruction_cn
        assert "3CH" in r1.instruction_cn
        assert "left leg" in r1.instruction_us
        assert gen.rounds[-1].stitches_out == 24
        assert len(gen.rounds) == 9

    def test_raglan_top_open_back_and_closed_round(self) -> None:
        gauge = GaugeConfig()
        open_top = PartPattern(
            part_id="raglan_cardigan",
            name="插肩开衫",
            category=PartCategory.CLOTHES,
            profile=PartProfile(
                shape=ShapePrimitive.RAGLAN_TOP,
                target_height_cm=5.5,
                max_diameter_cm=5.0,
                raglan_top=RaglanTopSpec(
                    neck_stitches=24,
                    open_back=True,
                    yoke_increase_rounds=4,
                    sleeve_split_chains=3,
                    body_rounds=5,
                    sleeve_rounds=4,
                ),
            ),
        )
        gen = generate_part_rounds(open_top, gauge)
        _assert_part_conservation(gen)
        assert not [i for i in validate_part_rounds(gen) if i.severity == Severity.ERROR]

        # R1(CH 24) + 4 yoke (+8 each: 32,40,48,56) + R6 split + 5 body = 11 rows
        assert len(gen.rounds) == 11
        assert all(r.is_row is True for r in gen.rounds)
        assert gen.rounds[0].operations == [StitchOperation(op="CH", count=24, loop_mode="BOTH")]
        for k in range(4):
            yoke_r = gen.rounds[1 + k]
            assert sum(op.count for op in yoke_r.operations if op.op == "W") == 4
            assert yoke_r.stitches_out - yoke_r.stitches_in_consumed == 8

        split_r = gen.rounds[5]
        skip_ops = [op for op in split_r.operations if op.op == "SKIP"]
        ch_ops = [op for op in split_r.operations if op.op == "CH"]
        assert len(skip_ops) == 2
        assert len(ch_ops) == 2
        assert all(op.count == 3 for op in ch_ops)
        assert split_r.stitches_in_consumed == 56
        assert split_r.stitches_out == 38
        assert "暗扣" in gen.rounds[-1].note
        assert "挑" in gen.rounds[-1].note and "4圈" in gen.rounds[-1].note

        # Closed round pullover variant
        pullover = PartPattern(
            part_id="raglan_pullover",
            name="套头毛衣",
            category=PartCategory.CLOTHES,
            profile=PartProfile(
                shape=ShapePrimitive.RAGLAN_TOP,
                target_height_cm=5.0,
                max_diameter_cm=4.5,
                raglan_top=RaglanTopSpec(
                    neck_stitches=12,
                    open_back=False,
                    yoke_increase_rounds=2,
                    sleeve_split_chains=2,
                    body_rounds=3,
                    sleeve_rounds=0,
                ),
            ),
        )
        gen_pull = generate_part_rounds(pullover, gauge)
        _assert_part_conservation(gen_pull)
        assert all(r.is_row is False for r in gen_pull.rounds)

    def test_pleated_skirt_multipliers_and_ruffle(self) -> None:
        gauge = GaugeConfig()
        # 2.0x double crochet
        skirt_2x = PartPattern(
            part_id="skirt_2x",
            name="百褶裙2x",
            category=PartCategory.CLOTHES,
            profile=PartProfile(
                shape=ShapePrimitive.PLEATED_SKIRT,
                target_height_cm=4.5,
                max_diameter_cm=5.5,
                pleated_skirt=PleatedSkirtSpec(
                    waist_stitches=24,
                    open_back=True,
                    pleat_multiplier=2.0,
                    skirt_rounds=4,
                    hem_stitch="F",
                    add_ruffle_edge=True,
                ),
            ),
        )
        gen_2x = generate_part_rounds(skirt_2x, gauge)
        _assert_part_conservation(gen_2x)
        assert not [i for i in validate_part_rounds(gen_2x) if i.severity == Severity.ERROR]
        assert gen_2x.rounds[0].operations == [StitchOperation(op="CH", count=24, loop_mode="BOTH")]
        assert gen_2x.rounds[1].operations == [StitchOperation(op="X", count=24, loop_mode="BOTH")]
        assert gen_2x.rounds[2].instruction_cn == "24FV (48)"
        assert gen_2x.rounds[-1].operations == [StitchOperation(op="F", count=48, loop_mode="BOTH")]
        assert "花边" in gen_2x.rounds[-1].note

        # 1.5x alternating (F, FV)
        skirt_15x = PartPattern(
            part_id="skirt_15x",
            name="百褶裙1.5x",
            category=PartCategory.CLOTHES,
            profile=PartProfile(
                shape=ShapePrimitive.PLEATED_SKIRT,
                target_height_cm=4.5,
                max_diameter_cm=5.0,
                pleated_skirt=PleatedSkirtSpec(
                    waist_stitches=24,
                    open_back=False,
                    pleat_multiplier=1.5,
                    skirt_rounds=3,
                    hem_stitch="F",
                ),
            ),
        )
        gen_15x = generate_part_rounds(skirt_15x, gauge)
        _assert_part_conservation(gen_15x)
        assert gen_15x.rounds[2].stitches_out == 36
        assert "(F, FV)*12 (36)" == gen_15x.rounds[2].instruction_cn

        # 3.0x splits across R3 (2.0x) and R4 (remaining) so every round stays <= 2.0x
        skirt_3x = PartPattern(
            part_id="skirt_3x",
            name="洛丽塔大裙摆",
            category=PartCategory.CLOTHES,
            profile=PartProfile(
                shape=ShapePrimitive.PLEATED_SKIRT,
                target_height_cm=5.0,
                max_diameter_cm=6.5,
                pleated_skirt=PleatedSkirtSpec(
                    waist_stitches=20,
                    open_back=True,
                    pleat_multiplier=3.0,
                    skirt_rounds=3,
                    hem_stitch="T",
                ),
            ),
        )
        gen_3x = generate_part_rounds(skirt_3x, gauge)
        _assert_part_conservation(gen_3x)
        assert not [i for i in validate_part_rounds(gen_3x) if i.severity == Severity.ERROR]
        assert gen_3x.rounds[2].stitches_out == 40  # R3: 2.0x
        assert gen_3x.rounds[3].stitches_out == 60  # R4: 3.0x total (1.5x of R3)
        assert len(gen_3x.rounds) == 7  # R1, R2, R3, R4 + 3 skirt_rounds

    def test_shoe_boot_oval_blo_toe_dec_and_cuff(self) -> None:
        gauge = GaugeConfig()
        shoe = PartPattern(
            part_id="mary_jane_shoe",
            name="玛丽珍娃鞋",
            category=PartCategory.ACCESSORY,
            quantity=2,
            profile=PartProfile(
                shape=ShapePrimitive.SHOE_BOOT,
                target_height_cm=3.0,
                max_diameter_cm=3.5,
                shoe_boot=ShoeBootSpec(
                    sole_chain=6,
                    sole_rounds=3,
                    toe_decrease_rounds=2,
                    cuff_rounds=3,
                    strap_note="鞋口加钩10CH绊带并缝迷你扣",
                ),
            ),
        )
        gen = generate_part_rounds(shoe, gauge)
        _assert_part_conservation(gen)
        assert not [i for i in validate_part_rounds(gen) if i.severity == Severity.ERROR]

        # R1(14), R2(20), R3(26), R4(BLO 26), R5(20, 6A toe), R6(16, 4A toe), R7..R9(16)
        assert [r.stitches_out for r in gen.rounds] == [14, 20, 26, 26, 20, 16, 16, 16, 16]
        blo_r = gen.rounds[3]
        assert blo_r.loop_mode == "BLO"
        assert blo_r.exposes_unused_loops == "FLO"
        assert "折角立边" in blo_r.note

        toe_r1 = gen.rounds[4]
        assert toe_r1.instruction_cn == "7X, 6A, 7X (20)"
        toe_r2 = gen.rounds[5]
        assert toe_r2.instruction_cn == "6X, 4A, 6X (16)"
        assert "10CH绊带" in gen.rounds[-1].note


class TestAsymmetricShapingAndExpressionParser:
    def test_asymmetric_cheek_shaping_on_chibi_head(self) -> None:
        gauge = GaugeConfig()
        head = PartPattern(
            part_id="chibi_head",
            name="Q版鼓腮头像",
            category=PartCategory.HEAD,
            profile=PartProfile(
                shape=ShapePrimitive.SPHERE,
                target_height_cm=7.0,
                max_diameter_cm=5.0,
                keyframes=[
                    ContourKeyframe(round_index=1, target_stitches=6),
                    ContourKeyframe(round_index=6, target_stitches=36),
                    ContourKeyframe(round_index=14, target_stitches=36),
                    ContourKeyframe(round_index=19, target_stitches=6),
                ],
                asymmetric_directives=[
                    AsymmetricDirective(
                        round_num=11,
                        zone="left_right",
                        shaping_op="V",
                        cluster_count=3,
                        note="两侧脸颊鼓包加针",
                    ),
                    AsymmetricDirective(
                        round_num=14,
                        zone="left_right",
                        shaping_op="A",
                        cluster_count=3,
                        note="两侧脸颊下缘收针",
                    ),
                ],
            ),
        )
        gen = generate_part_rounds(head, gauge)
        _assert_part_conservation(gen)
        assert not [i for i in validate_part_rounds(gen) if i.severity == Severity.ERROR]

        r11 = gen.rounds[10]
        assert r11.round_num == 11
        assert r11.stitches_in_consumed == 36
        assert r11.stitches_out == 42
        assert r11.instruction_cn == "10X, 3V, 20X, 3V (42)"
        assert "脸颊鼓包" in r11.note

        # Subsequent rounds hold cheek fullness until R14 tuck
        assert gen.rounds[11].stitches_out == 42
        assert gen.rounds[12].stitches_out == 42

        r14 = gen.rounds[13]
        assert r14.stitches_in_consumed == 42
        assert r14.stitches_out == 36
        assert r14.instruction_cn == "10X, 3A, 20X, 3A (36)"
        assert gen.rounds[-1].stitches_out == 6

    def test_asymmetric_single_bulge_still_closes_cleanly(self) -> None:
        gauge = GaugeConfig()
        pear_body = PartPattern(
            part_id="butt_body",
            name="翘臀躯干",
            category=PartCategory.BODY,
            profile=PartProfile(
                shape=ShapePrimitive.SPHERE,
                target_height_cm=6.0,
                max_diameter_cm=4.0,
                closed_end=True,
                keyframes=[
                    ContourKeyframe(round_index=1, target_stitches=6),
                    ContourKeyframe(round_index=4, target_stitches=24),
                    ContourKeyframe(round_index=7, target_stitches=24),
                    ContourKeyframe(round_index=10, target_stitches=6),
                ],
                asymmetric_directives=[
                    AsymmetricDirective(
                        round_num=5,
                        zone="back",
                        shaping_op="TV",
                        cluster_count=4,
                        note="后臀中长针加针塑形",
                    ),
                ],
            ),
        )
        gen = generate_part_rounds(pear_body, gauge)
        _assert_part_conservation(gen)
        assert gen.rounds[4].stitches_out == 28
        assert any(op.op == "TV" for op in gen.rounds[4].operations)
        assert gen.rounds[-1].stitches_out == 6

    def test_parse_stitch_expression_valid_cases(self) -> None:
        r1 = parse_stitch_expression("(2X, V)*6", prev_stitches=18)
        assert r1["repeat_count"] == 6
        assert r1["stitches_in_consumed"] == 18
        assert r1["stitches_out"] == 24
        assert r1["loop_mode"] == "BOTH"
        assert r1["exposes_unused_loops"] is None
        assert r1["instruction_cn"] == "(2X, V)*6 (24)"
        assert r1["instruction_us"] == "(2 sc, inc) x6 (24)"

        r2 = parse_stitch_expression("6X, 3V, 6X", prev_stitches=15)
        assert r2["repeat_count"] == 1
        assert r2["stitches_in_consumed"] == 15
        assert r2["stitches_out"] == 18
        assert r2["instruction_cn"] == "6X, 3V, 6X (18)"
        assert r2["instruction_us"] == "6 sc, 3 inc, 6 sc (18)"

        r3 = parse_stitch_expression("18X", prev_stitches=18)
        assert r3["stitches_in_consumed"] == 18
        assert r3["stitches_out"] == 18
        assert r3["instruction_cn"] == "18X (18)"

        r4 = parse_stitch_expression("BLO 24X", prev_stitches=24)
        assert r4["loop_mode"] == "BLO"
        assert r4["exposes_unused_loops"] == "FLO"
        assert r4["stitches_in_consumed"] == 24
        assert r4["stitches_out"] == 24
        assert r4["instruction_cn"] == "BLO 24X (24)"
        assert r4["instruction_us"] == "BLO 24 sc (24)"

        r5 = parse_stitch_expression("FLO (X, A)*6", prev_stitches=18)
        assert r5["loop_mode"] == "FLO"
        assert r5["exposes_unused_loops"] == "BLO"
        assert r5["repeat_count"] == 6
        assert r5["stitches_in_consumed"] == 18
        assert r5["stitches_out"] == 12
        assert r5["instruction_cn"] == "FLO (X, A)*6 (12)"
        assert r5["instruction_us"] == "FLO (sc, dec) x6 (12)"

        # Staggered mixed expression + trailing count stripped cleanly
        r6 = parse_stitch_expression("X, V, (2X, V)*5, X (24)", prev_stitches=18)
        assert r6["stitches_in_consumed"] == 18
        assert r6["stitches_out"] == 24
        assert r6["instruction_cn"] == "X, V, (2X, V)*5, X (24)"

        # Round 1 chain / magic ring
        r_mr = parse_stitch_expression("6X", prev_stitches=0)
        assert r_mr["stitches_in_consumed"] == 0
        assert r_mr["stitches_out"] == 6
        assert r_mr["instruction_cn"] == "环起6X (6)"

        r_ch = parse_stitch_expression("起24CH", prev_stitches=0)
        assert r_ch["stitches_in_consumed"] == 0
        assert r_ch["stitches_out"] == 24
        assert r_ch["instruction_cn"] == "起24CH (24)"

    @pytest.mark.parametrize(
        "bad_expr",
        [
            "",
            "   ",
            "2Z",
            "0X",
            "(2X, V)*0",
            "(2X, V)*-3",
            "(2X, V",
            "2X, V)",
            "((2X, V)*2)*3",
            "2X, , V",
            "()",
            "2X*6",
        ],
    )
    def test_parse_stitch_expression_invalid_cases(self, bad_expr: str) -> None:
        with pytest.raises(ValueError):
            parse_stitch_expression(bad_expr, prev_stitches=18)

    def test_parse_stitch_expression_invalid_args(self) -> None:
        with pytest.raises(ValueError):
            parse_stitch_expression("18X", prev_stitches=-1)
        with pytest.raises(ValueError):
            parse_stitch_expression("18X", prev_stitches=18, default_loop_mode="INVALID")

    @pytest.mark.parametrize(
        "shape",
        [
            ShapePrimitive.HAIR_WIG,
            ShapePrimitive.JOINED_TUBES,
            ShapePrimitive.RAGLAN_TOP,
            ShapePrimitive.PLEATED_SKIRT,
            ShapePrimitive.SHOE_BOOT,
        ],
    )
    def test_compute_round_radii_cm_v2_shapes(self, shape: ShapePrimitive) -> None:
        gauge = GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, calibration_factor=1.0)
        part = generate_part_rounds(_make_part(shape, height_cm=6.0, diameter_cm=4.5), gauge)
        radii = compute_round_radii_cm(part, gauge)
        assert len(radii) == len(part.rounds)
        assert radii[0]["y_cm"] == 0.0
        for idx, item in enumerate(radii):
            assert set(item.keys()) == {"round_num", "radius_cm", "y_cm", "stitches", "color", "loop_mode"}
            assert item["radius_cm"] > 0
            if idx > 0:
                assert item["y_cm"] > radii[idx - 1]["y_cm"]

        if shape == ShapePrimitive.RAGLAN_TOP:
            # Open-back raglan wraps around torso (circumference / 2pi), NOT flat width / 2
            r1_expected = (part.rounds[0].stitches_out / 2.4) / (2.0 * math.pi)
            assert radii[0]["radius_cm"] == pytest.approx(r1_expected, abs=1e-2)
        if shape == ShapePrimitive.PLEATED_SKIRT:
            # Skirt flares wider than waist
            assert radii[-1]["radius_cm"] > radii[0]["radius_cm"]
        if shape == ShapePrimitive.SHOE_BOOT:
            # Flat sole rounds rise gently compared to vertical cuff rounds
            sole_step = radii[1]["y_cm"] - radii[0]["y_cm"]
            cuff_step = radii[-1]["y_cm"] - radii[-2]["y_cm"]
            assert cuff_step > sole_step * 2.0
