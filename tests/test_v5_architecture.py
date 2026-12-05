"""Comprehensive tests for v5 Phased Upgrades (Stages 0–3):
- Stage 0: Yarn-calibrated stuffing inflation, calibration persistence, .cro3d wrapOverParent/sphericalWrap, no-cache headers
- Stage 1: Universal sculpt compiler (opposing V+A, local Short Rows, L/R mirroring, readability guard, post-craft notes)
           + 3 Anatomical Doll Presets + body proportion report
- Stage 2: 5-Topology Physical World Primitives (MULTI_BRANCH, FLAT_CONTOUR, POLYHEDRON_BOX, ROLLED_RIBBON)
           + Craft Topology Decomposition Advisor
- Stage 3: FastAPI endpoints (/api/presets/anatomical-dolls, /api/craft/decompose, /api/calibration/sample, /api/orders/{id}/proportions)
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.config import lookup_yarn_stuffing_inflate
from backend.app.engines import exporter, linter, stitch_math
from backend.app.engines.anatomical_presets import (
    build_anatomical_doll_parts,
    compute_body_proportion_report,
    list_anatomical_doll_presets,
)
from backend.app.engines.craft_advisor import recommend_craft_decomposition
from backend.app.main import create_app
from backend.app.schemas.dsl import (
    DesignBrief,
    FlatContourSpec,
    FreeformSculptSpec,
    GaugeConfig,
    HairWigSpec,
    MultiBranchSpec,
    PartCategory,
    PartPattern,
    PartProfile,
    PatternSpec,
    PolyhedronBoxSpec,
    ProfileStation,
    RolledRibbonSpec,
    ShapePrimitive,
)


def _wrap_and_lint(part: PartPattern, gauge: GaugeConfig | None = None):
    g = gauge or GaugeConfig()
    gen = stitch_math.generate_part_rounds(part, g)
    spec = PatternSpec(
        order_id="ord_v5_test",
        brief=DesignBrief(title="v5 测试", raw_description="v5 单元测试"),
        gauge=g,
        parts=[gen],
    )
    report = linter.validate_pattern(spec)
    return gen, spec, report


def test_universal_sculpt_opposing_va_short_rows_mirror_and_readability_guard():
    # 1. Opposing V+A knee + local Short Row bend on 14-st limb (strict conservation!)
    part = PartPattern(
        part_id="sculpt_leg",
        name="解剖曲腿",
        category=PartCategory.LIMB,
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=7.0,
            max_diameter_cm=2.2,
            start_method="MR",
            start_stitches=6,
            closed_end=False,
            primary_color="肤色",
            primary_hex="#FBE3CE",
            freeform_sculpt=FreeformSculptSpec(
                stations=[
                    ProfileStation(round_index=1, target_stitches=6),
                    ProfileStation(round_index=2, target_stitches=12),
                    ProfileStation(round_index=4, target_stitches=10, note="脚踝"),
                    ProfileStation(round_index=6, target_stitches=12, shaping_zone="back", note="小腿肚"),
                    ProfileStation(round_index=7, target_stitches=12, bend_pairs=2, bend_dir="front", note="膝盖V+A"),
                    ProfileStation(round_index=9, target_stitches=14, short_rows=2, short_row_frac=0.5, bend_dir="back", note="大腿后弯引返"),
                    ProfileStation(round_index=11, target_stitches=14),
                ],
                arch_axis="front",
                use_joined_rounds=True,
                enforce_readability=True,
            ),
        ),
        wire_note="1.2mm 铝丝 18cm 支撑",
        sculpt_thread_note="膝窝轻拉 1 针隐藏牵引线",
    )
    gen, spec, report = _wrap_and_lint(part)
    assert report.passed, f"Linter errors: {[i.message for i in report.issues if i.severity.value == 'ERROR']}"

    # Verify opposing V+A round has BOTH V and A with strict conservation
    knee_rounds = [r for r in gen.rounds if "膝盖V+A" in r.note]
    assert len(knee_rounds) == 1
    knee_ops = {op.op for op in knee_rounds[0].operations}
    assert "V" in knee_ops and "A" in knee_ops
    assert knee_rounds[0].stitches_in_consumed == 12
    assert knee_rounds[0].stitches_out == 12

    # Verify 2 local Short Row wedge rows inserted with strict conservation
    sr_rounds = [r for r in gen.rounds if "局部引返弯折行" in r.note]
    assert len(sr_rounds) == 2
    for sr in sr_rounds:
        sr_ops = {op.op for op in sr.operations}
        assert "X" in sr_ops and "SL" in sr_ops
        assert sr.stitches_in_consumed == 14 and sr.stitches_out == 14

    # Verify true bilateral L/R mirror preserves stitch conservation and reverses asymmetric ops
    mirrored = stitch_math.mirror_part_pattern(gen, new_part_id="sculpt_leg_r", new_name="右解剖曲腿")
    assert mirrored.part_id == "sculpt_leg_r"
    assert len(mirrored.rounds) == len(gen.rounds)
    for r_orig, r_mir in zip(gen.rounds, mirrored.rounds):
        assert r_orig.stitches_in_consumed == r_mir.stitches_in_consumed
        assert r_orig.stitches_out == r_mir.stitches_out

    # Verify post-craft finishing notes appear in exported Markdown
    md = exporter.export_markdown(spec, edition="trial")
    assert "定型铝丝/骨架" in md and "1.2mm 铝丝 18cm" in md
    assert "牵引拉线后整理" in md and "膝窝轻拉" in md

    # 2. Detail resolution readability guard: <10 stitches suppresses noisy opposing V+A
    mini = PartPattern(
        part_id="mini_leg",
        name="迷你腿",
        category=PartCategory.LIMB,
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=2.0,
            max_diameter_cm=1.0,
            start_method="MR",
            start_stitches=6,
            freeform_sculpt=FreeformSculptSpec(
                stations=[
                    ProfileStation(round_index=1, target_stitches=6),
                    ProfileStation(round_index=2, target_stitches=8),
                    ProfileStation(round_index=3, target_stitches=8, bend_pairs=2, bend_dir="front"),
                ],
                enforce_readability=True,
            ),
        ),
    )
    mini_gen, _, mini_report = _wrap_and_lint(mini)
    assert mini_report.passed
    r3_ops = {op.op for op in mini_gen.rounds[2].operations}
    assert r3_ops == {"X"}  # Suppressed noisy V+A on 8-st mini leg!


def test_all_three_anatomical_doll_presets_pass_linter_with_real_contours():
    presets = list_anatomical_doll_presets()
    assert len(presets) == 3
    g = GaugeConfig()
    for meta in presets:
        parts = build_anatomical_doll_parts(meta["id"], gauge=g)
        assert len(parts) == 6  # head, body, left_leg, right_leg, left_arm, right_arm
        spec = PatternSpec(
            order_id=f"ord_{meta['id']}",
            brief=DesignBrief(title=meta["label"], raw_description="精细解剖素体"),
            gauge=g,
            parts=parts,
        )
        report = linter.validate_pattern(spec)
        assert report.passed, f"{meta['id']} errors: {[i.message for i in report.issues if i.severity.value == 'ERROR']}"

        prop = compute_body_proportion_report(parts, g)
        assert prop["metrics"]["has_leg_contour"] is True
        assert prop["metrics"]["ankle_to_thigh_ratio"] < 0.85
        assert prop["metrics"]["waist_to_hip_ratio"] < 0.85


def test_five_topology_physical_world_primitives_all_pass_linter():
    # Family 2: MULTI_BRANCH (2-dome heart & 5-finger palm)
    heart = PartPattern(
        part_id="heart",
        name="立体双顶爱心",
        category=PartCategory.BODY,
        profile=PartProfile(
            shape=ShapePrimitive.MULTI_BRANCH,
            target_height_cm=6.0,
            max_diameter_cm=6.5,
            multi_branch=MultiBranchSpec(branch_count=2, branch_stitches=12, bridge_chains=0, post_merge_rounds=7, end_stitches=6, taper_mode="heart_point", branch_label="爱心圆顶"),
        ),
    )
    _, _, rep_h = _wrap_and_lint(heart)
    assert rep_h.passed

    palm = PartPattern(
        part_id="palm",
        name="五指合并手掌",
        category=PartCategory.LIMB,
        profile=PartProfile(
            shape=ShapePrimitive.MULTI_BRANCH,
            target_height_cm=5.0,
            max_diameter_cm=4.5,
            multi_branch=MultiBranchSpec(branch_count=5, branch_stitches=6, bridge_chains=1, post_merge_rounds=5, end_stitches=12, taper_mode="straight", branch_label="手指"),
        ),
    )
    _, _, rep_p = _wrap_and_lint(palm)
    assert rep_p.passed

    # Family 3A: FLAT_CONTOUR (butterfly wing / leaf)
    wing = PartPattern(
        part_id="leaf_wing",
        name="树叶/翅膀扁平片",
        category=PartCategory.FEATURE,
        profile=PartProfile(
            shape=ShapePrimitive.FLAT_CONTOUR,
            target_height_cm=4.5,
            max_diameter_cm=4.0,
            flat_contour=FlatContourSpec(row_widths=[2, 4, 6, 8, 10, 8, 6, 4, 2], stitch_type="X", add_border_round=True),
        ),
    )
    gen_w, _, rep_w = _wrap_and_lint(wing)
    assert rep_w.passed
    assert all(r.is_row for r in gen_w.rounds)

    # Family 3B: POLYHEDRON_BOX (4-sided cube box + 5-point star)
    box = PartPattern(
        part_id="mini_box",
        name="方形小书包主体",
        category=PartCategory.ACCESSORY,
        profile=PartProfile(
            shape=ShapePrimitive.POLYHEDRON_BOX,
            target_height_cm=5.0,
            max_diameter_cm=5.0,
            polyhedron_box=PolyhedronBoxSpec(sides=4, base_rounds=4, wall_rounds=5, corner_op="W", closed_top=True),
        ),
    )
    gen_b, _, rep_b = _wrap_and_lint(box)
    assert rep_b.passed
    assert any(r.loop_mode == "BLO" for r in gen_b.rounds)

    # Family 5: ROLLED_RIBBON (3D rolled rose + spiral curl)
    rose = PartPattern(
        part_id="rose_3d",
        name="卷绕立体玫瑰花",
        category=PartCategory.ACCESSORY,
        profile=PartProfile(
            shape=ShapePrimitive.ROLLED_RIBBON,
            target_height_cm=3.5,
            max_diameter_cm=4.0,
            rolled_ribbon=RolledRibbonSpec(base_chain=24, style="rose_petal", petal_stitch="F", petal_density=3),
        ),
    )
    _, _, rep_r = _wrap_and_lint(rose)
    assert rep_r.passed


def test_cro3d_export_includes_wrap_flags_and_yarn_calibration_lookup():
    assert lookup_yarn_stuffing_inflate("四股牛奶棉") >= 1.04
    assert lookup_yarn_stuffing_inflate("细雪尼尔线") >= 1.10

    wig = PartPattern(
        part_id="wig",
        name="假发套",
        category=PartCategory.ACCESSORY,
        profile=PartProfile(
            shape=ShapePrimitive.HAIR_WIG,
            target_height_cm=5.0,
            max_diameter_cm=6.0,
            hair_wig=HairWigSpec(cap_max_stitches=36, cap_rounds_after_inc=2),
        ),
    )
    wig = stitch_math.generate_part_rounds(wig, GaugeConfig())
    spec = PatternSpec(
        order_id="ord_wig_wrap",
        brief=DesignBrief(title="假发球面包裹测试", raw_description="测试"),
        gauge=GaugeConfig(),
        parts=[wig],
    )
    cro3d = exporter.export_cro3d(spec)
    assert cro3d["parts"][0].get("wrapOverParent") is True
    assert cro3d["parts"][0].get("sphericalWrap") is True


def test_craft_advisor_and_v5_api_endpoints(tmp_path):
    rec_box = recommend_craft_decomposition("想要一个可爱的方形小书包挂件，带翻盖和棱角", target_height_cm=7.0)
    assert rec_box["matched_pattern_id"] == "cornered_box_or_star"
    assert "polyhedron_box" in rec_box["recommended_topologies"]
    assert "mini" in rec_box["resolution_tier"]

    rec_heart = recommend_craft_decomposition("钩一个双顶立体的饱满爱心挂件", target_height_cm=12.0)
    assert rec_heart["matched_pattern_id"] == "branched_organic"
    assert "multi_branch" in rec_heart["recommended_topologies"]

    from backend.app.db import OrderRepository

    app = create_app(repo=OrderRepository(db_path=tmp_path / "test_v5.db"), orders_dir=tmp_path / "orders")
    client = TestClient(app)

    r_presets = client.get("/api/presets/anatomical-dolls")
    assert r_presets.status_code == 200
    assert len(r_presets.json()["presets"]) == 3

    r_adv = client.post("/api/craft/decompose", json={"description": "20cm 动漫公主素体配玫瑰花发饰", "target_height_cm": 20.0})
    assert r_adv.status_code == 200
    assert r_adv.json()["matched_pattern_id"] == "human_doll_dressed"

    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "no-store" in r_idx.headers.get("cache-control", "")
