"""Unit tests for v3 Quality Iron Triangle:
1. Curved 3D arc-length & stuffing inflation dimension estimator + ASPECT_RATIO_DRIFT Linter
2. Semantic zone anchor compiler (horizontal & vertical bodies, auto-scaling with stitch count)
3. First-class BO / PC / PUFF bobble stitch support (math, linter, weighted yarn grams, .cro3d export)
"""
from __future__ import annotations

import math

from backend.app.engines import exporter, linter, stitch_math
from backend.app.schemas.dsl import (
    AssemblyStep,
    ColorSwatch,
    DesignBrief,
    GaugeConfig,
    PartCategory,
    PartPattern,
    PartProfile,
    PatternSpec,
    RoundSpec,
    ShapePrimitive,
    StitchOperation,
)


def _make_round(rnum: int, ops: list[tuple[str, int]], repeat: int, st_in: int, st_out: int) -> RoundSpec:
    return RoundSpec(
        round_num=rnum,
        operations=[StitchOperation(op=code, count=cnt) for code, cnt in ops],
        repeat_count=repeat,
        stitches_in_consumed=st_in,
        stitches_out=st_out,
    )


def test_arc_length_estimator_catches_squashed_bun_and_passes_elongated_body():
    gauge = GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, target_height_cm=8.8)

    # Plan exact rounds for an 8.8cm long x 5.0cm diameter body
    plan = stitch_math.plan_curved_barrel_rounds(8.8, 5.0, gauge, closed_end=True)
    assert plan["max_stitches"] == 36
    assert plan["middle_straight_rounds"] >= 10
    assert 8.3 <= plan["predicted_length_cm"] <= 9.3

    # Build a squashed 14-round bun targeting 8.8cm -> ASPECT_RATIO_DRIFT warning must fire!
    squashed_rounds = [
        _make_round(1, [("X", 6)], 1, 0, 6),
        _make_round(2, [("V", 6)], 1, 6, 12),
        _make_round(3, [("X", 1), ("V", 1)], 6, 12, 18),
        _make_round(4, [("X", 2), ("V", 1)], 6, 18, 24),
        _make_round(5, [("X", 3), ("V", 1)], 6, 24, 30),
        _make_round(6, [("X", 4), ("V", 1)], 6, 30, 36),
        _make_round(7, [("X", 5), ("V", 1)], 6, 36, 42),
        _make_round(8, [("X", 42)], 1, 42, 42),
        _make_round(9, [("X", 5), ("A", 1)], 6, 42, 36),
        _make_round(10, [("X", 4), ("A", 1)], 6, 36, 30),
        _make_round(11, [("X", 3), ("A", 1)], 6, 30, 24),
        _make_round(12, [("X", 2), ("A", 1)], 6, 24, 18),
        _make_round(13, [("X", 1), ("A", 1)], 6, 18, 12),
        _make_round(14, [("A", 6)], 1, 12, 6),
    ]
    bun = PartPattern(
        part_id="body",
        name="过短素体",
        category=PartCategory.BODY,
        profile=PartProfile(shape=ShapePrimitive.PEAR, target_height_cm=8.8, max_diameter_cm=5.5),
        rounds=squashed_rounds,
    )
    est = stitch_math.estimate_inflated_dimensions_cm(bun, gauge)
    assert est["inflated_length_cm"] < 5.5
    assert est["recommended_middle_round_delta"] >= 8

    spec = PatternSpec(
        order_id="ord_bun_test",
        gauge=gauge,
        brief=DesignBrief(title="测试", raw_description="测试短素体拦截"),
        parts=[bun],
    )
    report = linter.validate_pattern(spec)
    assert report.passed is True  # WARNING does not block hard math pass
    assert any(i.code == "ASPECT_RATIO_DRIFT" for i in report.issues)


def test_bobble_stitch_math_linter_weighted_yarn_and_cro3d():
    gauge = GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, grams_per_100_stitches=1.35)
    assert stitch_math.op_in("BO") == 1 and stitch_math.op_out("BO") == 1
    assert stitch_math.op_in("PC") == 1 and stitch_math.op_out("PUFF") == 1

    bobble_part = PartPattern(
        part_id="quill_shell",
        name="枣形针刺壳",
        category=PartCategory.FEATURE,
        profile=PartProfile(
            shape=ShapePrimitive.ELLIPSOID,
            target_height_cm=4.0,
            max_diameter_cm=4.0,
            primary_color="深咖啡棕",
            primary_hex="#4E3A2F",
        ),
        rounds=[
            _make_round(1, [("X", 6)], 1, 0, 6),
            _make_round(2, [("V", 6)], 1, 6, 12),
            _make_round(3, [("BO", 1), ("X", 1)], 6, 12, 12),
            _make_round(4, [("X", 12)], 1, 12, 12),
        ],
    )
    plain_part = bobble_part.model_copy(deep=True)
    plain_part.rounds[2] = _make_round(3, [("X", 12)], 1, 12, 12)

    assert stitch_math.estimate_weighted_yarn_grams(bobble_part, gauge) > stitch_math.estimate_weighted_yarn_grams(plain_part, gauge)

    spec = PatternSpec(
        order_id="ord_bo_test",
        gauge=gauge,
        brief=DesignBrief(title="枣形针测试", raw_description="测试 BO 枣形针"),
        parts=[bobble_part],
    )
    rep = linter.validate_pattern(spec)
    assert rep.passed is True
    assert rep.error_count == 0

    cro3d = exporter.export_cro3d(spec)
    assert "BO" in cro3d["parts"][0]["pattern"]


def test_semantic_zone_anchors_scale_cleanly_for_horizontal_and_vertical_bodies():
    horiz_body_36 = PartPattern(
        part_id="body",
        name="横向素体36",
        category=PartCategory.BODY,
        profile=PartProfile(
            shape=ShapePrimitive.PEAR,
            target_height_cm=8.8,
            max_diameter_cm=5.0,
            rotation_3d=(-round(math.pi / 2, 4), 0.0, 0.0),
        ),
        rounds=[_make_round(1, [("X", 36)], 1, 0, 36)],
    )
    horiz_body_48 = horiz_body_36.model_copy(deep=True)
    horiz_body_48.rounds = [_make_round(1, [("X", 48)], 1, 0, 48)]

    left_36 = exporter.resolve_semantic_zone("belly_left", horiz_body_36, 1)
    right_36 = exporter.resolve_semantic_zone("belly_right", horiz_body_36, 1)
    assert left_36 is not None and right_36 is not None
    assert left_36[0] < right_36[0]

    # Auto-scales proportionally when body expands from 36 to 48 stitches
    left_48 = exporter.resolve_semantic_zone("belly_left", horiz_body_48, 1)
    assert left_48 is not None and left_48[0] > left_36[0]

    # End-to-end semantic anchor resolution inside export_cro3d
    ear = PartPattern(
        part_id="left_ear",
        name="左耳",
        category=PartCategory.EAR,
        profile=PartProfile(shape=ShapePrimitive.OVAL_FLAT, target_height_cm=1.2, max_diameter_cm=1.8),
        rounds=[_make_round(1, [("X", 6)], 1, 0, 6)],
    )
    spec = PatternSpec(
        order_id="ord_sem_test",
        brief=DesignBrief(title="语义锚点测试", raw_description="测试语义方位自动编译"),
        parts=[horiz_body_36, ear],
        assembly=[
            AssemblyStep(
                step_num=1,
                source_part_id="left_ear",
                target_part_id="body",
                source_anchor="left_ear.R1",
                target_anchor="body.R1[top_left]",
                method="贴缝",
                instruction="缝合在左上方",
            )
        ],
    )
    cro3d = exporter.export_cro3d(spec)
    ear_c3d = next(p for p in cro3d["parts"] if p["id"] == "left_ear")
    assert ear_c3d["attachTo"]["anchorMode"] == "ring_to_surface"
    assert ear_c3d["attachTo"]["stitchRange"][0] >= 10


def test_freeform_sculpt_generates_arched_non_cylindrical_rounds_with_zero_linter_errors():
    from backend.app.schemas.dsl import FreeformSculptSpec, ProfileStation

    gauge = GaugeConfig(stitches_per_cm=2.4, rows_per_cm=2.6, target_height_cm=9.0)
    sculpt = FreeformSculptSpec(
        arch_axis="top",
        use_joined_rounds=True,
        stations=[
            ProfileStation(round_index=1, target_stitches=6, arch_bias=0.0, shaping_zone="even"),
            ProfileStation(round_index=4, target_stitches=18, arch_bias=-0.45, shaping_zone="top"),
            ProfileStation(round_index=9, target_stitches=36, arch_bias=0.45, shaping_zone="top"),
            ProfileStation(round_index=12, target_stitches=42, arch_bias=0.70, shaping_zone="even"),
            ProfileStation(round_index=16, target_stitches=30, arch_bias=0.35, shaping_zone="belly"),
            ProfileStation(round_index=19, target_stitches=6, arch_bias=0.0, shaping_zone="even"),
        ],
    )
    part = PartPattern(
        part_id="sculpt_body",
        name="拱背水滴素体",
        category=PartCategory.BODY,
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=7.2,
            max_diameter_cm=5.6,
            start_stitches=6,
            closed_end=True,
            rotation_3d=(-1.5708, 0.0, 0.0),
            freeform_sculpt=sculpt,
        ),
    )
    generated = stitch_math.generate_part_rounds(part, gauge)
    assert generated.profile.joined_rounds is True
    assert len(generated.rounds) >= 19
    # Verify multi-height arching ops (T on spine, SL on flat belly) appear in peak dome round
    peak_ops = [op.op.upper() for r in generated.rounds for op in r.operations]
    assert "T" in peak_ops
    assert "SL" in peak_ops
    # Verify exact stitch conservation across every round
    for i in range(1, len(generated.rounds)):
        assert generated.rounds[i].stitches_in_consumed == generated.rounds[i - 1].stitches_out

    spec = PatternSpec(
        order_id="ord_sculpt_test",
        brief=DesignBrief(title="拱背自由雕塑测试", raw_description="测试自由截面雕塑与 Linter 校验"),
        gauge=gauge,
        parts=[generated],
    )
    report = linter.validate_pattern(spec)
    assert report.passed is True
    assert report.error_count == 0


def test_preview3d_payload_includes_reference_images(tmp_path):
    from backend.app.db import OrderRepository
    from backend.app.engines.knowledge import KnowledgeBase
    from backend.app.engines.llm_adapter import LLMAdapter
    from backend.app.workflow.pipeline import CrochetPipeline

    db_path = tmp_path / "test.db"
    orders_dir = tmp_path / "orders"
    img_dir = orders_dir / "ord_ref_test" / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    (img_dir / "side_view.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    repo = OrderRepository(db_path=db_path)
    pipeline = CrochetPipeline(repo=repo, kb=KnowledgeBase(), llm=LLMAdapter(), orders_dir=orders_dir)
    spec = PatternSpec(
        order_id="ord_ref_test",
        brief=DesignBrief(
            title="参考图叠底测试",
            raw_description="测试",
            reference_images=[str(img_dir / "side_view.jpg")],
        ),
        gauge=GaugeConfig(),
        parts=[],
    )
    repo.save_spec(spec, actor="test", summary="init")
    payload = pipeline.get_preview_3d_data("ord_ref_test")
    assert "reference_images" in payload
    assert len(payload["reference_images"]) == 1
    assert payload["reference_images"][0]["name"] == "side_view.jpg"
    assert payload["reference_images"][0]["url"] == "/workspace/orders/ord_ref_test/images/side_view.jpg"


def test_pleated_skirt_progressive_a_line_flares_gradually_without_shelf():
    from backend.app.schemas.dsl import PleatedSkirtSpec

    gauge = GaugeConfig()
    skirt = PartPattern(
        part_id="a_line_skirt",
        name="A字公主蓬蓬裙",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(
            shape=ShapePrimitive.PLEATED_SKIRT,
            target_height_cm=4.6,
            max_diameter_cm=7.8,
            start_method="CH",
            start_stitches=26,
            closed_end=False,
            pleated_skirt=PleatedSkirtSpec(
                waist_stitches=26,
                open_back=True,
                pleat_multiplier=2.2,
                skirt_rounds=6,
                hem_stitch="T",
                add_ruffle_edge=True,
                progressive_a_line=True,
            ),
        ),
    )
    gen = stitch_math.generate_part_rounds(skirt, gauge)
    # R1..R2 = 26 st waist, R3..R8 gradually flare from 26 -> 57 without a 90-degree 2x shelf jump in R3
    counts = [r.stitches_out for r in gen.rounds]
    assert counts[0] == 26 and counts[1] == 26
    assert counts[2] < 40  # Gradual flare, NOT 52 in a single row!
    assert counts[-1] == 57
    assert all(counts[i] >= counts[i - 1] for i in range(1, len(counts)))
    for i in range(1, len(gen.rounds)):
        assert gen.rounds[i].stitches_in_consumed == gen.rounds[i - 1].stitches_out


def test_cro3d_export_resets_color_after_inline_bobble_round_and_marks_open_arc():
    spec = PatternSpec(
        order_id="ord_color_reset",
        brief=DesignBrief(
            title="双色背刺壳测试",
            raw_description="测试",
            color_palette=[
                ColorSwatch(name="深咖啡棕", hex="#4E3A2F"),
                ColorSwatch(name="奶白色", hex="#F7F1E5"),
            ],
        ),
        gauge=GaugeConfig(),
        parts=[
            PartPattern(
                part_id="shell",
                name="背刺壳",
                category=PartCategory.FEATURE,
                profile=PartProfile(
                    shape=ShapePrimitive.ELLIPSOID,
                    target_height_cm=5.0,
                    max_diameter_cm=5.0,
                    primary_color="深咖啡棕",
                    primary_hex="#4E3A2F",
                ),
                rounds=[
                    RoundSpec(round_num=1, color="深咖啡棕", operations=[StitchOperation(op="X", count=6)], stitches_in_consumed=0, stitches_out=6),
                    RoundSpec(round_num=2, color="深咖啡棕", operations=[StitchOperation(op="BO", count=1, color="深咖啡棕"), StitchOperation(op="V", count=1, color="奶白色")], repeat_count=6, stitches_in_consumed=6, stitches_out=12),
                    RoundSpec(round_num=3, color="深咖啡棕", operations=[StitchOperation(op="X", count=12)], stitches_in_consumed=12, stitches_out=12),
                    RoundSpec(round_num=4, is_row=True, color="深咖啡棕", operations=[StitchOperation(op="X", count=8), StitchOperation(op="SKIP", count=4)], stitches_in_consumed=12, stitches_out=8),
                ],
            )
        ],
    )
    cro3d = exporter.export_cro3d(spec)
    shell = cro3d["parts"][0]
    # R3 MUST explicitly reset back to [#4E3A2F] because R2 ended on inline cream color!
    r3_line = [ln for ln in shell["pattern"].splitlines() if ln.startswith("R3:")][0]
    assert "[#4E3A2F]" in r3_line
    # Open-arc horseshoe row at index 3 (R4) must be detected!
    assert shell["openArcStartRound"] == 3
    assert 3.0 < shell["openArcSpanRad"] < 5.5
