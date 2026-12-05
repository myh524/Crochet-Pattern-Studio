"""Comprehensive tests for LLMAdapter (mock + live) and Delivery/Trial Exporter."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.engines.exporter import (
    SHAPE_LABEL_MAP,
    export_html,
    export_markdown,
    render_face_landmarks_svg,
    write_exports,
)
from backend.app.engines.llm_adapter import LLMAdapter, LLMConfigurationError
from backend.app.schemas.dsl import (
    CreateOrderRequest,
    DollFitSpec,
    FaceLandmarkSpec,
    GaugeConfig,
    NotationSystem,
    PartCategory,
    PartPattern,
    PartProfile,
    PatternSpec,
    RoundSpec,
    Severity,
    ShapePrimitive,
    StitchOperation,
    ValidationIssue,
    ValidationReport,
    WorkflowStage,
)


def _make_flagship_request() -> CreateOrderRequest:
    return CreateOrderRequest(
        title="18cm 戴可拆卸毛线帽和背带裤的垂耳小兔",
        raw_description=(
            "定制一只18cm高的软萌奶白色垂耳小兔玩偶，配一顶燕麦色可拆卸罗纹毛线帽和一条牛仔蓝可拆卸背带裤，"
            "后背预留兔尾孔，希望表情治愈软糯，帽子和背带裤穿脱顺滑不卡耳。"
        ),
        target_height_cm=18.0,
        yarn_preset="4ply_milk_cotton",
        removable_parts=["可拆卸毛线帽", "可拆卸背带裤"],
        notation=NotationSystem.CN_LETTER,
    )


def _populate_dummy_rounds(parts: list[PartPattern], gauge: GaugeConfig) -> None:
    """Populate mathematically realistic stub rounds for testing assembly & export without stitch_math."""
    for idx, part in enumerate(parts):
        round_count = max(5, min(20, int(round(part.profile.target_height_cm * gauge.rows_per_cm * 0.7))))
        max_st = max(12, int(round(3.14 * part.profile.max_diameter_cm * gauge.stitches_per_cm / 6.0)) * 6)
        rounds: list[RoundSpec] = []
        for r in range(1, round_count + 1):
            st_out = min(max_st, 6 * r) if r <= 4 else max_st
            if r == round_count and part.profile.closed_end:
                st_out = 6
            loop_mode = "BLO" if any(kf.round_index == r and kf.loop_mode == "BLO" for kf in part.profile.keyframes) else "BOTH"
            rounds.append(
                RoundSpec(
                    round_num=r,
                    loop_mode=loop_mode,
                    color=part.profile.primary_color,
                    operations=[StitchOperation(op="X", count=st_out, loop_mode=loop_mode)],
                    stitches_in_consumed=st_out,
                    stitches_out=st_out,
                    instruction_cn=f"{st_out}X ({st_out})" if r > 1 else f"MR {st_out}X ({st_out})",
                    instruction_us=f"{st_out} sc ({st_out})" if r > 1 else f"MR {st_out} sc ({st_out})",
                    exposes_unused_loops="FLO" if loop_mode == "BLO" else None,
                    note="折边定型圈" if loop_mode == "BLO" else "",
                )
            )
        part.rounds = rounds
        total_st = sum(r.stitches_out for r in rounds)
        part.estimated_yarn_grams = round(total_st / 100.0 * gauge.grams_per_100_stitches, 1)


def _build_full_spec_via_mock(verified: bool = False) -> PatternSpec:
    adapter = LLMAdapter(mode="mock")
    req = _make_flagship_request()
    gauge = GaugeConfig(target_height_cm=req.target_height_cm, notation=req.notation)

    async def _run() -> PatternSpec:
        brief = await adapter.understand_brief(req)
        parts, decisions = await adapter.plan_parts_and_decisions(brief, gauge)

        sample_kb = [
            {
                "primitive_id": "prim_amigurumi_sphere_head",
                "title": "经典错位加针圆球头部",
                "source_ref": "knowledge_base/primitives/sphere_head.yaml",
                "score": 0.86,
                "applicable_conditions": "适用于四股牛奶棉 Q 版玩偶圆头",
                "notes": ["使用错位加针避免六角棱角"],
            },
            {
                "primitive_id": "prim_generic_tube",
                "title": "基础圆筒针织原语",
                "source_ref": "knowledge_base/primitives/generic_tube.yaml",
                "score": 0.42,
                "applicable_conditions": "通用直筒结构",
            },
        ]

        for part in parts:
            cands = sample_kb if part.part_id == "head" else [sample_kb[1]]
            refs, asms = await adapter.evaluate_craft_references(part, cands)
            part.craft_references = refs
            part.assumptions = asms
            part.profile = await adapter.design_part_contour(part, gauge, refs)

        _populate_dummy_rounds(parts, gauge)
        assembly = await adapter.plan_assembly(parts, brief, gauge)

        spec = PatternSpec(
            order_id="ord_bunny_18cm",
            version=2 if verified else 1,
            stage=WorkflowStage.VERIFIED if verified else WorkflowStage.CHECKED_AWAITING_GATE2,
            gauge=gauge,
            brief=brief,
            decisions=decisions,
            parts=parts,
            assembly=assembly,
            verified_at="2026-11-27T12:00:00+00:00" if verified else None,
        )
        notes, _ = await adapter.review_and_suggest_fixes(spec, [])
        spec.validation = ValidationReport(
            passed=True,
            error_count=0,
            warning_count=0,
            issues=[],
            ai_review_notes=notes,
        )
        return spec

    return asyncio.run(_run())


# ======================================================================
# LLMAdapter Tests (Mock Mode)
# ======================================================================

def test_mock_understand_brief_flagship_bunny() -> None:
    adapter = LLMAdapter(mode="mock")
    req = _make_flagship_request()
    brief = asyncio.run(adapter.understand_brief(req))

    assert brief.title == req.title
    assert "垂耳" in brief.appearance_summary
    assert "安全眼" in brief.expression_details
    assert len(brief.clothing_items) >= 2
    assert any("毛线帽" in r for r in brief.removable_parts)
    assert any("背带裤" in r for r in brief.removable_parts)
    assert len(brief.color_palette) >= 4
    assert all(sw.hex.startswith("#") and sw.yarn_code for sw in brief.color_palette)
    assert 6 <= len(brief.checklist) <= 8
    assert all(item.id.startswith("chk_") and not item.verified for item in brief.checklist)


def test_mock_plan_parts_and_decisions_flagship_bunny() -> None:
    adapter = LLMAdapter(mode="mock")
    req = _make_flagship_request()
    gauge = GaugeConfig(target_height_cm=18.0)

    async def _run():
        brief = await adapter.understand_brief(req)
        return await adapter.plan_parts_and_decisions(brief, gauge)

    parts, decisions = asyncio.run(_run())
    part_map = {p.part_id: p for p in parts}

    expected_ids = {
        "head",
        "body",
        "left_ear",
        "right_ear",
        "left_arm",
        "right_arm",
        "left_leg",
        "right_leg",
        "tail",
        "beanie_hat",
        "overalls",
    }
    assert expected_ids.issubset(part_map.keys())
    assert part_map["beanie_hat"].removable is True
    assert part_map["overalls"].removable is True
    assert part_map["head"].removable is False

    # Verify 3D spatial sanity (Y-up: beanie > head > body > legs; symmetric left/right)
    assert part_map["beanie_hat"].profile.position_3d[1] > part_map["head"].profile.position_3d[1]
    assert part_map["head"].profile.position_3d[1] > part_map["body"].profile.position_3d[1]
    assert part_map["body"].profile.position_3d[1] > part_map["left_leg"].profile.position_3d[1]
    assert part_map["left_ear"].profile.position_3d[0] == -part_map["right_ear"].profile.position_3d[0]
    assert part_map["left_arm"].profile.position_3d[0] == -part_map["right_arm"].profile.position_3d[0]
    assert part_map["left_leg"].profile.position_3d[0] == -part_map["right_leg"].profile.position_3d[0]
    assert part_map["beanie_hat"].profile.open_end_diameter_cm > part_map["head"].profile.max_diameter_cm

    # Verify decisions
    assert 2 <= len(decisions) <= 3
    for dec in decisions:
        assert len(dec.options) >= 2
        assert any(o.recommended for o in dec.options)
        assert dec.selected_option_id in {o.option_id for o in dec.options}


def test_mock_plan_parts_respects_selected_options_and_revision_notes() -> None:
    adapter = LLMAdapter(mode="mock")
    req = _make_flagship_request()
    gauge = GaugeConfig(target_height_cm=18.0)

    async def _run():
        brief = await adapter.understand_brief(req)
        return await adapter.plan_parts_and_decisions(
            brief,
            gauge,
            revision_notes="客户希望改成全闭环弹性套穿不要纽扣，垂耳内置包塑铝线定型，帽子加宽一点",
            selected_options={"头身连接方式": "opt_seamless_neck"},
        )

    parts, decisions = asyncio.run(_run())
    dec_map = {d.topic: d for d in decisions}
    part_map = {p.part_id: p for p in parts}

    assert dec_map["头身连接方式"].selected_option_id == "opt_seamless_neck"
    assert dec_map["背带裤穿脱结构"].selected_option_id == "opt_elastic_pullon"
    assert dec_map["垂耳定型与缝合位置"].selected_option_id == "opt_wire_armature"
    assert "铝线" in part_map["left_ear"].stuffing_note
    assert "全闭环" in part_map["overalls"].description
    assert part_map["head"].profile.closed_end is False


def test_mock_generic_cat_and_bear_adaptation() -> None:
    adapter = LLMAdapter(mode="mock")
    cat_req = CreateOrderRequest(
        title="15cm 戴围巾的橘猫",
        raw_description="想要一只15cm软萌奶油橘小猫，配一条可拆卸针织小围巾，三角立耳和长尾巴。",
        target_height_cm=15.0,
        removable_parts=["可拆卸围巾"],
    )
    bear_req = CreateOrderRequest(
        title="24cm 复古小熊连衣裙",
        raw_description="24cm 奶茶色泰迪小熊穿可拆卸连衣裙",
        target_height_cm=24.0,
        removable_parts=["可拆卸连衣裙"],
    )

    async def _run():
        cat_brief = await adapter.understand_brief(cat_req)
        cat_parts, _ = await adapter.plan_parts_and_decisions(cat_brief, GaugeConfig(target_height_cm=15.0))
        bear_brief = await adapter.understand_brief(bear_req)
        bear_parts, _ = await adapter.plan_parts_and_decisions(bear_brief, GaugeConfig(target_height_cm=24.0))
        return cat_brief, cat_parts, bear_brief, bear_parts

    cat_brief, cat_parts, bear_brief, bear_parts = asyncio.run(_run())
    cat_ids = {p.part_id for p in cat_parts}
    bear_ids = {p.part_id for p in bear_parts}

    assert "猫" in cat_brief.appearance_summary
    assert "scarf" in cat_ids
    assert "beanie_hat" not in cat_ids
    assert "熊" in bear_brief.appearance_summary
    assert "dress" in bear_ids
    # 24cm bear head should be larger than 15cm cat head
    cat_head = next(p for p in cat_parts if p.part_id == "head")
    bear_head = next(p for p in bear_parts if p.part_id == "head")
    assert bear_head.profile.target_height_cm > cat_head.profile.target_height_cm


def test_mock_evaluate_craft_references_and_assumptions() -> None:
    adapter = LLMAdapter(mode="mock")
    req = _make_flagship_request()
    gauge = GaugeConfig(target_height_cm=18.0)

    async def _run():
        brief = await adapter.understand_brief(req)
        parts, _ = await adapter.plan_parts_and_decisions(brief, gauge)
        part_map = {p.part_id: p for p in parts}

        high_refs, head_asms = await adapter.evaluate_craft_references(
            part_map["head"],
            [
                {
                    "id": "sphere_head_v1",
                    "title": "标准圆球头部",
                    "source": "kb/sphere_head.yaml",
                    "score": 0.91,
                    "applicable_conditions": "Q版玩偶头部",
                }
            ],
        )
        low_refs, hat_asms = await adapter.evaluate_craft_references(
            part_map["beanie_hat"],
            [
                {
                    "id": "generic_cap",
                    "title": "基础圆帽",
                    "source": "kb/cap.yaml",
                    "score": 0.38,
                }
            ],
        )
        return high_refs, head_asms, low_refs, hat_asms

    high_refs, head_asms, low_refs, hat_asms = asyncio.run(_run())

    assert len(high_refs) == 1
    assert high_refs[0].match_score == 0.91
    # High KB match on head should NOT raise kb_gap, but SHOULD raise expression assumption
    assert not any("kb_gap" in a.id for a in head_asms)
    assert any("expression" in a.id for a in head_asms)

    # Low KB match (<0.55) on removable beanie_hat raises BOTH kb_gap and clearance assumptions
    assert low_refs[0].match_score == 0.38
    assert any("kb_gap" in a.id for a in hat_asms)
    assert any("clearance" in a.id for a in hat_asms)


def test_mock_design_part_contour_and_feedback() -> None:
    adapter = LLMAdapter(mode="mock")
    req = _make_flagship_request()
    gauge = GaugeConfig(target_height_cm=18.0)

    async def _run():
        brief = await adapter.understand_brief(req)
        parts, _ = await adapter.plan_parts_and_decisions(brief, gauge)
        part_map = {p.part_id: p for p in parts}
        hat = part_map["beanie_hat"]
        overalls = part_map["overalls"]

        hat_profile = await adapter.design_part_contour(hat, gauge, [])
        hat_wider = await adapter.design_part_contour(hat, gauge, [], feedback_note="帽口偏紧，希望宽松加宽一点")
        overalls_profile = await adapter.design_part_contour(overalls, gauge, [])
        return hat, hat_profile, hat_wider, overalls_profile

    hat, hat_profile, hat_wider, overalls_profile = asyncio.run(_run())

    # Does not populate raw rounds directly
    assert hat.rounds == []
    assert hat_profile.joined_rounds is True
    assert hat_profile.closed_end is False
    assert any(kf.loop_mode == "BLO" for kf in hat_profile.keyframes)
    assert hat_wider.open_end_diameter_cm > hat_profile.open_end_diameter_cm
    assert overalls_profile.start_method == "CH"
    assert any(kf.loop_mode == "BLO" for kf in overalls_profile.keyframes)


def test_mock_plan_assembly_bounds_and_clearance() -> None:
    spec = _build_full_spec_via_mock(verified=False)
    part_map = {p.part_id: p for p in spec.parts}
    anchor_re = re.compile(r"^([a-zA-Z0-9_\-]+)\.R(\d+)$")

    assert len(spec.assembly) >= 9
    step_nums = [s.step_num for s in spec.assembly]
    assert step_nums == list(range(1, len(spec.assembly) + 1))

    for step in spec.assembly:
        for anchor in (step.source_anchor, step.target_anchor):
            m = anchor_re.match(anchor)
            assert m is not None, f"Invalid anchor format: {anchor}"
            pid, r_num = m.group(1), int(m.group(2))
            assert pid in part_map
            assert 1 <= r_num <= len(part_map[pid].rounds)
        for dep in step.depends_on_steps:
            assert 1 <= dep < step.step_num

    hat_step = next(s for s in spec.assembly if s.source_part_id == "beanie_hat")
    assert hat_step.clearance_rule is not None
    assert hat_step.clearance_rule.pass_through_part_id == "head"
    assert hat_step.clearance_rule.has_opening_closure is False
    assert 1 <= hat_step.clearance_rule.opening_round <= len(part_map["beanie_hat"].rounds)
    assert hat_step.removable_action

    overalls_step = next(s for s in spec.assembly if s.source_part_id == "overalls")
    assert overalls_step.clearance_rule is not None
    assert overalls_step.clearance_rule.pass_through_part_id == "body"
    assert overalls_step.clearance_rule.has_opening_closure is True
    assert overalls_step.removable_action


def test_mock_review_and_suggest_fixes_with_errors() -> None:
    adapter = LLMAdapter(mode="mock")
    spec = _build_full_spec_via_mock(verified=False)

    clean_notes, clean_overrides = asyncio.run(adapter.review_and_suggest_fixes(spec, []))
    assert len(clean_notes) >= 4
    assert clean_overrides == {}

    err_issues = [
        ValidationIssue(
            code="CLEARANCE_TOO_TIGHT",
            severity=Severity.ERROR,
            part_id="beanie_hat",
            message="beanie_hat 帽口周长不足以套过 head 最大头围",
            suggestion="加大帽口直径",
        )
    ]
    err_notes, err_overrides = asyncio.run(adapter.review_and_suggest_fixes(spec, err_issues))
    assert any("阻断级" in n for n in err_notes)
    assert "beanie_hat" in err_overrides
    hat = next(p for p in spec.parts if p.part_id == "beanie_hat")
    assert err_overrides["beanie_hat"]["open_end_diameter_cm"] > hat.profile.open_end_diameter_cm


# ======================================================================
# LLMAdapter Tests (Live Mode Fallback & HTTP Payload)
# ======================================================================

def test_live_mode_missing_api_key_graceful_fallback_and_strict_error() -> None:
    req = _make_flagship_request()

    # Graceful fallback when strict_live=False (default)
    adapter = LLMAdapter(mode="live", api_key="", base_url="https://api.example.com/v1")
    brief = asyncio.run(adapter.understand_brief(req))
    assert brief.title == req.title
    assert adapter.last_error is not None
    assert "LLM_API_KEY" in adapter.last_error

    # Strict mode raises LLMConfigurationError
    strict_adapter = LLMAdapter(mode="live", api_key="your-api-key-here", strict_live=True)
    with pytest.raises(LLMConfigurationError):
        asyncio.run(strict_adapter.understand_brief(req))


def test_live_mode_base64_image_encoding_and_json_call(tmp_path: Path) -> None:
    img_path = tmp_path / "ref_bunny.png"
    img_path.write_bytes(b"\x89PNG\r\n\x1a\nfakeimagebytes")

    adapter = LLMAdapter(
        mode="live",
        api_key="sk-test-valid-key",
        base_url="https://api.openai.com/v1",
        model="gpt-4o",
        strict_live=True,
    )

    blocks = adapter._build_image_blocks([str(img_path), "https://cdn.example.com/bunny.jpg"])
    assert len(blocks) == 2
    assert blocks[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert blocks[1]["image_url"]["url"] == "https://cdn.example.com/bunny.jpg"

    mock_brief_payload = {
        "title": "18cm 垂耳小兔",
        "raw_description": "测试实时接口",
        "reference_images": [str(img_path)],
        "appearance_summary": "Live 模型生成的垂耳小兔外观",
        "expression_details": "10mm 黑眼",
        "clothing_items": ["毛线帽"],
        "accessory_items": ["安全眼"],
        "removable_parts": ["毛线帽"],
        "color_palette": [{"name": "奶白色", "hex": "#F7F1E3", "yarn_code": "#01", "usage": "主体"}],
        "checklist": [
            {"id": "chk_1", "category": "尺寸", "requirement": "18cm", "verified": False, "notes": ""}
        ],
    }

    fake_response = MagicMock()
    fake_response.raise_for_status = MagicMock()
    fake_response.json.return_value = {
        "choices": [{"message": {"content": json.dumps(mock_brief_payload, ensure_ascii=False)}}]
    }

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=fake_response)
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = False

    req = _make_flagship_request()
    req.reference_images = [str(img_path)]

    with patch("backend.app.engines.llm_adapter.httpx.AsyncClient", return_value=mock_cm):
        brief = asyncio.run(adapter.understand_brief(req))

    assert brief.appearance_summary == "Live 模型生成的垂耳小兔外观"
    call_args = mock_client.post.call_args
    assert call_args.args[0] == "https://api.openai.com/v1/chat/completions"
    sent_json = call_args.kwargs["json"]
    assert sent_json["response_format"] == {"type": "json_object"}
    user_msg_content = sent_json["messages"][1]["content"]
    assert isinstance(user_msg_content, list)
    assert user_msg_content[1]["image_url"]["url"].startswith("data:image/png;base64,")


# ======================================================================
# Exporter Tests (Markdown + Printable HTML + File Writing)
# ======================================================================

def test_export_markdown_trial_and_delivery_editions() -> None:
    spec_unverified = _build_full_spec_via_mock(verified=False)
    spec_verified = _build_full_spec_via_mock(verified=True)

    trial_md = export_markdown(spec_unverified, edition="trial")
    assert "试钩校验版" in trial_md
    assert "设计假设清单" in trial_md
    assert "试钩实测尺寸填写表" in trial_md
    assert "实测高度 (cm)" in trial_md
    assert "逐针装配与穿脱说明" in trial_md
    assert "beanie_hat" in trial_md

    delivery_pending_md = export_markdown(spec_unverified, edition="delivery")
    assert "待实钩验证" in delivery_pending_md
    assert "毛线色号与估算用量汇总" in delivery_pending_md
    assert "中 / 美式针法符号说明" in delivery_pending_md
    assert "雪妃尔萌娃娃" in delivery_pending_md
    assert "穿脱方法" in delivery_pending_md
    assert "养护建议与防翻车提示" in delivery_pending_md

    delivery_verified_md = export_markdown(spec_verified, edition="delivery")
    assert "已实钩验证" in delivery_verified_md
    assert "2026-11-27T12:00:00+00:00" in delivery_verified_md

    # US notation mode puts US column first
    spec_verified.gauge.notation = NotationSystem.US_TERM
    us_md = export_markdown(spec_verified, edition="delivery")
    assert "| 圈数 | 配色 | 美式图解 (US) | 中文对照 (CN) |" in us_md


def test_export_html_trial_delivery_print_and_escaping() -> None:
    spec_verified = _build_full_spec_via_mock(verified=True)
    spec_verified.brief.appearance_summary = '测试 <script>alert("xss")</script> 软萌小兔'

    trial_html = export_html(spec_verified, edition="trial")
    assert "<!DOCTYPE html>" in trial_html
    assert "@media print" in trial_html
    assert "size: A4" in trial_html
    assert "内部试钩校验版" in trial_html
    assert "设计假设清单" in trial_html
    assert "试钩实测尺寸填写表" in trial_html
    assert "<script>alert" not in trial_html
    assert "&lt;script&gt;" in trial_html

    delivery_html = export_html(spec_verified, edition="delivery")
    assert "已实钩验证" in delivery_html
    assert "swatch-dot" in delivery_html
    assert "#F7F1E3" in delivery_html
    assert "中 / 美式针法符号说明" in delivery_html
    assert "穿脱指引" in delivery_html


def test_write_exports_and_invalid_edition(tmp_path: Path) -> None:
    spec = _build_full_spec_via_mock(verified=True)

    trial_paths = write_exports(spec, tmp_path / "trial_out", edition="trial")
    delivery_paths = write_exports(spec, tmp_path / "delivery_out", edition="delivery")

    assert len(trial_paths) == 2
    assert len(delivery_paths) == 2

    for path_list in (trial_paths, delivery_paths):
        md_file, html_file = Path(path_list[0]), Path(path_list[1])
        assert md_file.suffix == ".md" and md_file.is_file()
        assert html_file.suffix == ".html" and html_file.is_file()
        assert len(md_file.read_text(encoding="utf-8")) > 500
        assert "<!DOCTYPE html>" in html_file.read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        export_markdown(spec, edition="invalid")
    with pytest.raises(ValueError):
        export_html(spec, edition="invalid")


def test_export_face_landmarks_svg_and_markdown_table() -> None:
    spec = _build_full_spec_via_mock(verified=True)
    face = FaceLandmarkSpec(
        eye_round_range="R10–R11",
        eye_spacing_stitches=8,
        eye_size_mm=9.5,
        eye_style="星空蓝动漫刺绣眼",
        blush_position="眼下外侧 1 针（R12–R13）",
        nose_mouth_position="R12 中央小猫嘴 2 针",
        eyebrow_position="眼上方 2 圈（R9）微翘弯眉",
        skin_hex="#FCE5D4",
        eye_hex="#1D3557",
        blush_hex="#F7A8B8",
    )
    spec.brief.face_landmarks = face

    svg = render_face_landmarks_svg(face)
    assert "<svg" in svg and "</svg>" in svg
    assert "#FCE5D4" in svg
    assert "#1D3557" in svg
    assert "#F7A8B8" in svg
    assert "R9 眉位" in svg
    assert "R10–R11 眼位" in svg
    assert "R12–R13 腮红/嘴" in svg
    assert "间距 8 针 (9.5mm)" in svg
    assert "星空蓝动漫刺绣眼" in svg
    assert "眼下外侧 1 针（R12–R13）" in svg
    assert "R12 中央小猫嘴 2 针" in svg
    assert "眼上方 2 圈（R9）微翘弯眉" in svg

    html_doc = export_html(spec, edition="delivery")
    assert "<svg" in html_doc
    assert "正面五官定位示意图" in html_doc
    assert "间距 8 针 (9.5mm)" in html_doc
    assert "R10–R11 眼位" in html_doc

    md_doc = export_markdown(spec, edition="delivery")
    assert "正面五官定位表" in md_doc
    assert "R10–R11" in md_doc
    assert "间距 **8 针**（9.5mm）" in md_doc
    assert "星空蓝动漫刺绣眼" in md_doc
    assert "眼上方 2 圈（R9）微翘弯眉" in md_doc


def test_export_doll_fit_size_card_html_and_markdown() -> None:
    spec = _build_full_spec_via_mock(verified=True)
    spec.brief.doll_fit = DollFitSpec(
        doll_preset="cotton_20cm_normal",
        doll_label="20cm 正常体棉花娃娃",
        head_circ_cm=32.0,
        neck_circ_cm=11.5,
        chest_circ_cm=17.5,
        waist_circ_cm=16.5,
        hip_circ_cm=18.5,
        fit_notes="领口后开襟配两粒暗扣，胖胖体建议每圈多加 2 针。",
    )

    html_doc = export_html(spec, edition="delivery")
    assert "娃衣适配尺码卡" in html_doc
    assert "20cm 正常体棉花娃娃" in html_doc
    assert "32.0 cm" in html_doc
    assert "11.5 cm" in html_doc
    assert "17.5 cm" in html_doc
    assert "16.5 cm" in html_doc
    assert "18.5 cm" in html_doc
    assert "领口后开襟配两粒暗扣" in html_doc

    md_doc = export_markdown(spec, edition="delivery")
    assert "娃衣适配尺码卡" in md_doc
    assert "20cm 正常体棉花娃娃" in md_doc
    assert "| **20cm 正常体棉花娃娃** | 32.0 | 11.5 | 17.5 | 16.5 | 18.5 |" in md_doc
    assert "领口后开襟配两粒暗扣" in md_doc


def test_export_v2_shape_badges_and_backward_compatibility() -> None:
    # 1) Backward compatibility when face_landmarks & doll_fit are None
    base_spec = _build_full_spec_via_mock(verified=False)
    assert base_spec.brief.face_landmarks is None
    assert base_spec.brief.doll_fit is None
    base_html = export_html(base_spec, edition="delivery")
    base_md = export_markdown(base_spec, edition="delivery")
    assert "<svg" not in base_html
    assert "娃衣适配尺码卡" not in base_html
    assert "正面五官定位表" not in base_md
    assert "娃衣适配尺码卡" not in base_md

    # 2) All 5 v2 ShapePrimitives map to exact Chinese labels and render in HTML & Markdown
    expected_v2 = {
        ShapePrimitive.HAIR_WIG: "动漫假发帽底+发片",
        ShapePrimitive.JOINED_TUBES: "双腿锁针连体",
        ShapePrimitive.RAGLAN_TOP: "插肩袖上衣",
        ShapePrimitive.PLEATED_SKIRT: "放量百褶裙",
        ShapePrimitive.SHOE_BOOT: "鞋靴(椭圆底+BLO立边)",
    }
    for shape_enum, label in expected_v2.items():
        assert SHAPE_LABEL_MAP[shape_enum.value] == label

    for shape_enum in expected_v2:
        base_spec.parts.append(
            PartPattern(
                part_id=f"v2_{shape_enum.value}",
                name=f"测试_{shape_enum.value}",
                category=PartCategory.CLOTHES,
                profile=PartProfile(
                    shape=shape_enum,
                    target_height_cm=6.0,
                    max_diameter_cm=5.0,
                ),
            )
        )

    v2_html = export_html(base_spec, edition="trial")
    v2_md = export_markdown(base_spec, edition="trial")
    for label in expected_v2.values():
        assert label in v2_html
        assert label in v2_md
