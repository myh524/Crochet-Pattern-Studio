"""End-to-end integration tests for the 7-step CrochetPipeline and FastAPI endpoints."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import PRIMITIVES_DIR
from backend.app.db import OrderRepository
from backend.app.engines.knowledge import KnowledgeBase
from backend.app.engines.llm_adapter import LLMAdapter
from backend.app.main import create_app


@pytest.fixture()
def studio_client(tmp_path: Path):
    kb_dir = tmp_path / "primitives"
    shutil.copytree(PRIMITIVES_DIR, kb_dir)
    repo = OrderRepository(db_path=tmp_path / "test_studio.db")
    kb = KnowledgeBase(primitives_dir=kb_dir)
    llm = LLMAdapter(mode="mock")
    orders_dir = tmp_path / "orders"
    app = create_app(repo=repo, kb=kb, llm=llm, orders_dir=orders_dir)
    with TestClient(app) as client:
        yield client, kb_dir, orders_dir


def test_health_and_knowledge_endpoints(studio_client):
    client, _, _ = studio_client
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["llm_mode"] == "mock"
    assert data["knowledge_primitives_count"] >= 16

    kb_resp = client.get("/api/knowledge", params={"q": "垂耳兔长耳朵"})
    assert kb_resp.status_code == 200
    kb_data = kb_resp.json()
    assert kb_data["total"] >= 1
    assert kb_data["items"][0]["primitive"]["primitive_id"] == "ear_lop_bunny_droopy"


def test_full_7_step_custom_order_workflow_and_feedback_loop(studio_client):
    client, kb_dir, orders_dir = studio_client

    # Step 1 & Step 2: Create custom order -> pauses at Gate 1
    create_resp = client.post(
        "/api/orders",
        json={
            "title": "18cm 戴可拆卸毛线帽和背带裤的垂耳小兔",
            "raw_description": "奶白色软萌垂耳小兔，身高18cm，温柔豆豆眼带粉色腮红，戴姜黄色可拆卸毛线帽，穿雾霾蓝可拆卸背带裤。",
            "target_height_cm": 18.0,
            "yarn_preset": "4ply_milk_cotton",
            "removable_parts": ["毛线帽", "背带裤"],
        },
    )
    assert create_resp.status_code == 200
    order = create_resp.json()
    order_id = order["order_id"]
    assert order["stage"] == "planned_awaiting_gate1"
    assert len(order["parts"]) >= 8
    assert len(order["decisions"]) >= 2

    # Gate 1 reject & revise once to verify human-in-the-loop replanning
    reject_resp = client.post(
        f"/api/orders/{order_id}/gate1",
        json={"approved": False, "revision_notes": "请确认背带裤方便穿脱，耳朵垂落到肩膀位置"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["stage"] == "planned_awaiting_gate1"
    assert reject_resp.json()["version"] == 2

    # Gate 1 approve -> runs parallel Step 3, parallel Step 4, Step 5, Step 6 auto-check loop -> pauses at Gate 2
    approve1_resp = client.post(f"/api/orders/{order_id}/gate1", json={"approved": True})
    assert approve1_resp.status_code == 200
    spec_g2 = approve1_resp.json()
    assert spec_g2["stage"] == "checked_awaiting_gate2"
    assert spec_g2["validation"]["passed"] is True
    assert spec_g2["validation"]["error_count"] == 0
    assert all(len(p["rounds"]) > 0 for p in spec_g2["parts"])
    assert len(spec_g2["assembly"]) >= 4
    assert any(len(p["craft_references"]) > 0 for p in spec_g2["parts"])

    # Check 3D preview geometry endpoint
    p3d_resp = client.get(f"/api/orders/{order_id}/preview3d")
    assert p3d_resp.status_code == 200
    p3d = p3d_resp.json()
    assert len(p3d["parts"]) == len(spec_g2["parts"])
    assert all(len(p["rings"]) > 0 for p in p3d["parts"])

    # Gate 2 approve -> exports trial pattern
    approve2_resp = client.post(f"/api/orders/{order_id}/gate2", json={"approved": True})
    assert approve2_resp.status_code == 200
    spec_trial = approve2_resp.json()
    assert len(spec_trial["exported_files"]) >= 2

    # Step 7: Submit physical test crochet feedback (measured 19.5cm -> 1.5cm too tall, hat slightly tight)
    hat_before = next(p for p in spec_trial["parts"] if "帽" in p["name"] or "hat" in p["part_id"])
    hat_diam_before = hat_before["profile"]["max_diameter_cm"]

    fb_resp = client.post(
        f"/api/orders/{order_id}/feedback",
        json={
            "tester_name": "小雅试钩师",
            "actual_yarn": "四股牛奶棉",
            "actual_hook_mm": 2.0,
            "measured_height_cm": 19.5,
            "fit_and_wear_notes": "毛线帽帽口略紧，需要放宽一圈方便套过兔头；背带裤穿脱顺畅",
            "stability_notes": "脖子处建议加入定型铁丝或棉签棒防低头",
            "appearance_notes": "垂耳弧度很好看",
            "requested_adjustments": ["整体缩减至18cm", "放宽帽围"],
        },
    )
    assert fb_resp.status_code == 200
    spec_fb = fb_resp.json()
    assert spec_fb["stage"] == "test_feedback_received"
    assert spec_fb["gauge"]["calibration_factor"] < 1.0
    assert spec_fb["validation"]["passed"] is True
    hat_after = next(p for p in spec_fb["parts"] if p["part_id"] == hat_before["part_id"])
    assert hat_after["profile"]["max_diameter_cm"] > hat_diam_before

    # Verify snapshots & diff endpoint
    snaps = client.get(f"/api/orders/{order_id}/snapshots").json()["snapshots"]
    assert len(snaps) >= 5
    diff_resp = client.get(
        f"/api/orders/{order_id}/diff",
        params={"from_id": snaps[2]["id"], "to_id": snaps[-1]["id"]},
    )
    assert diff_resp.status_code == 200
    diff_data = diff_resp.json()
    assert diff_data["gauge_changed"] is True

    # Final Verification + Delivery Export + Knowledge Base promotion
    verify_resp = client.post(
        f"/api/orders/{order_id}/verify",
        json={"save_to_kb_part_ids": [hat_before["part_id"]]},
    )
    assert verify_resp.status_code == 200
    spec_verified = verify_resp.json()
    assert spec_verified["stage"] == "verified"
    assert spec_verified["verified_at"] is not None

    # Confirm promoted primitive is saved in KB directory
    promoted_files = list(kb_dir.glob(f"verified_{order_id}_*.json"))
    assert len(promoted_files) == 1

    # Check Markdown & HTML delivery export endpoints
    md_resp = client.get(f"/api/orders/{order_id}/export", params={"edition": "delivery", "fmt": "md"})
    assert md_resp.status_code == 200
    assert "已实钩验证" in md_resp.text

    html_resp = client.get(f"/api/orders/{order_id}/export", params={"edition": "delivery", "fmt": "html"})
    assert html_resp.status_code == 200
    assert "<html" in html_resp.text.lower()


def test_v2_agent_blueprint_import_anime_chibi_and_live_round_edit(studio_client):
    client, _, _ = studio_client

    # Verify health includes doll_size_presets and >= 28 primitives
    health = client.get("/api/health").json()
    assert "cotton_20cm_normal" in health["doll_size_presets"]
    assert health["knowledge_primitives_count"] >= 28

    blueprint_payload = {
        "gauge": {
            "yarn_name": "四股牛奶棉",
            "hook_size_mm": 2.0,
            "stitches_per_cm": 2.4,
            "rows_per_cm": 2.6,
            "target_height_cm": 16.0,
            "notation": "CN_LETTER",
        },
        "brief": {
            "title": "16cm 动漫 Q 版水手服少女（含可拆卸娃衣与玛丽珍鞋）",
            "raw_description": "16cm Q 版动漫人物，婴儿肥圆脸、分组刘海假发、双腿锁针连体素体，配可拆卸后开襟水手插肩袖上衣、藏青百褶裙与玛丽珍鞋。",
            "removable_parts": ["水手服上衣", "百褶裙", "玛丽珍鞋"],
            "clothing_items": ["水手服上衣", "藏青百褶裙"],
            "accessory_items": ["玛丽珍鞋"],
            "face_landmarks": {
                "eye_round_range": "R11–R12",
                "eye_spacing_stitches": 7,
                "eye_size_mm": 8.0,
                "eye_style": "8mm 深蓝动漫刺绣眼",
                "blush_position": "眼下外侧 1 针（R12–R13）",
                "nose_mouth_position": "R12 中央微笑小嘴 2 针",
                "eyebrow_position": "R9 上方斜绣 2 针",
            },
            "doll_fit": {
                "doll_preset": "chibi_16cm_anime",
                "doll_label": "16cm 动漫 Q 版人物（1:1.4 头身比）",
                "head_circ_cm": 24.0,
                "neck_circ_cm": 7.0,
                "chest_circ_cm": 11.0,
                "waist_circ_cm": 10.0,
                "hip_circ_cm": 12.0,
                "fit_notes": "上衣与百褶裙均采用后开襟暗扣结构，穿脱完全不卡头",
            },
        },
        "parts": [
            {
                "part_id": "head",
                "name": "Q版婴儿肥头部",
                "category": "head",
                "quantity": 1,
                "removable": False,
                "profile": {
                    "shape": "sphere",
                    "target_height_cm": 6.8,
                    "max_diameter_cm": 6.4,
                    "primary_color": "浅肤色",
                    "primary_hex": "#FDE8D7",
                    "position_3d": [0.0, 9.2, 0.0],
                    "asymmetric_directives": [
                        {
                            "round_num": 10,
                            "zone": "left_right",
                            "shaping_op": "V",
                            "cluster_count": 3,
                            "note": "左右双侧脸颊偏心加针，塑造 Q 版婴儿肥轮廓",
                        }
                    ],
                },
            },
            {
                "part_id": "hair_wig",
                "name": "樱花粉分层假发",
                "category": "feature",
                "quantity": 1,
                "removable": False,
                "profile": {
                    "shape": "hair_wig",
                    "target_height_cm": 6.6,
                    "max_diameter_cm": 6.8,
                    "primary_color": "樱花粉",
                    "primary_hex": "#F2C6CE",
                    "position_3d": [0.0, 9.4, 0.0],
                    "hair_wig": {
                        "cap_max_stitches": 48,
                        "cap_rounds_after_inc": 2,
                        "strand_groups": [
                            {"group_name": "前刘海", "strand_count": 10, "chain_length": 9, "stitch_pattern": "X_T", "base_stitches_per_strand": 1},
                            {"group_name": "左右鬓角", "strand_count": 6, "chain_length": 15, "stitch_pattern": "X_T_F", "base_stitches_per_strand": 1},
                            {"group_name": "后发披发", "strand_count": 16, "chain_length": 18, "stitch_pattern": "X_T_F", "base_stitches_per_strand": 2},
                        ],
                    },
                },
            },
            {
                "part_id": "body",
                "name": "双腿锁针连体素体",
                "category": "body",
                "quantity": 1,
                "removable": False,
                "profile": {
                    "shape": "joined_tubes",
                    "target_height_cm": 6.2,
                    "max_diameter_cm": 3.8,
                    "primary_color": "浅肤色",
                    "primary_hex": "#FDE8D7",
                    "position_3d": [0.0, 3.0, 0.0],
                    "joined_tubes": {
                        "leg_end_stitches": 12,
                        "bridge_chains": 3,
                        "upper_rounds": 10,
                        "waist_taper_stitches": 18,
                    },
                },
            },
            {
                "part_id": "sailor_top",
                "name": "可拆卸后开襟水手插肩袖上衣",
                "category": "clothes",
                "quantity": 1,
                "removable": True,
                "profile": {
                    "shape": "raglan_top",
                    "target_height_cm": 4.2,
                    "max_diameter_cm": 4.4,
                    "primary_color": "奶白色",
                    "primary_hex": "#FAF7F2",
                    "position_3d": [0.0, 5.2, 0.0],
                    "raglan_top": {
                        "neck_stitches": 20,
                        "open_back": True,
                        "yoke_increase_rounds": 4,
                        "sleeve_split_chains": 3,
                        "body_rounds": 5,
                        "sleeve_rounds": 4,
                    },
                },
            },
            {
                "part_id": "pleated_skirt",
                "name": "可拆卸藏青百褶裙",
                "category": "clothes",
                "quantity": 1,
                "removable": True,
                "profile": {
                    "shape": "pleated_skirt",
                    "target_height_cm": 3.5,
                    "max_diameter_cm": 5.8,
                    "primary_color": "藏青",
                    "primary_hex": "#34495E",
                    "position_3d": [0.0, 2.5, 0.0],
                    "pleated_skirt": {
                        "waist_stitches": 26,
                        "open_back": True,
                        "pleat_multiplier": 2.0,
                        "skirt_rounds": 5,
                        "hem_stitch": "F",
                        "add_ruffle_edge": True,
                    },
                },
            },
            {
                "part_id": "maryjane_shoes",
                "name": "可拆卸玛丽珍鞋",
                "category": "accessory",
                "quantity": 2,
                "removable": True,
                "profile": {
                    "shape": "shoe_boot",
                    "target_height_cm": 2.2,
                    "max_diameter_cm": 2.4,
                    "primary_color": "焦糖棕",
                    "primary_hex": "#A46B48",
                    "position_3d": [0.0, 0.2, 0.0],
                    "shoe_boot": {
                        "sole_chain": 6,
                        "sole_rounds": 3,
                        "toe_decrease_rounds": 2,
                        "cuff_rounds": 2,
                        "strap_note": "横跨脚背锁针 6CH 搭扣绊带",
                    },
                },
            },
        ],
        "assembly": [
            {
                "step_num": 1,
                "source_part_id": "head",
                "target_part_id": "body",
                "source_anchor": "head.R1",
                "target_anchor": "body.R10",
                "method": "对针缝合+颈部包胶铁丝加固",
                "instruction": "将头部收口与连体素体颈部对针缝合，内置定型铁丝防低头。",
            },
            {
                "step_num": 2,
                "source_part_id": "hair_wig",
                "target_part_id": "head",
                "source_anchor": "hair_wig.R1",
                "target_anchor": "head.R1",
                "method": "定位珠针固定后缝合/胶粘",
                "depends_on_steps": [1],
                "instruction": "假发帽底中心对齐头顶，理顺前刘海与鬓角弧度后固定。",
            },
            {
                "step_num": 3,
                "source_part_id": "sailor_top",
                "target_part_id": "body",
                "source_anchor": "sailor_top.R1",
                "target_anchor": "body.R8",
                "method": "后开襟纽扣穿脱",
                "removable_action": "从背后展开套入双臂并扣好后背暗扣",
                "depends_on_steps": [1],
                "instruction": "穿好水手插肩袖上衣并扣合后背迷你四合扣。",
            },
            {
                "step_num": 4,
                "source_part_id": "pleated_skirt",
                "target_part_id": "body",
                "source_anchor": "pleated_skirt.R1",
                "target_anchor": "body.R5",
                "method": "后开襟暗扣穿脱",
                "removable_action": "绕腰围合后扣紧暗扣，整理百褶裙摆",
                "depends_on_steps": [3],
                "instruction": "在腰线处穿好藏青百褶裙并压住上衣下摆。",
            },
            {
                "step_num": 5,
                "source_part_id": "maryjane_shoes",
                "target_part_id": "body",
                "source_anchor": "maryjane_shoes.R1",
                "target_anchor": "body.R1",
                "method": "套穿",
                "removable_action": "直接套入双脚并扣好脚背绊带",
                "depends_on_steps": [1],
                "instruction": "套上玛丽珍鞋并调整立边贴合脚背。",
            },
        ],
    }

    imp_resp = client.post("/api/orders/import-blueprint", json=blueprint_payload)
    assert imp_resp.status_code == 200
    spec = imp_resp.json()
    oid = spec["order_id"]
    assert spec["validation"]["passed"] is True
    assert spec["validation"]["error_count"] == 0
    assert len(spec["parts"]) == 6
    assert all(len(p["rounds"]) > 0 for p in spec["parts"])
    # Auto KB enrichment populated references
    assert any(len(p["craft_references"]) > 0 for p in spec["parts"])

    # Export HTML verifies SVG Face Landmarks & Doll Fit Card!
    html_resp = client.get(f"/api/orders/{oid}/export", params={"edition": "delivery", "fmt": "html"})
    assert html_resp.status_code == 200
    assert "<svg" in html_resp.text.lower()
    assert "R11–R12" in html_resp.text
    assert "16cm 动漫 Q 版人物" in html_resp.text

    # Export Blueprint JSON endpoint works
    bp_get = client.get(f"/api/orders/{oid}/blueprint")
    assert bp_get.status_code == 200
    assert bp_get.json()["order_id"] == oid

    # Export standard Crochet3D v1.0.0 (.cro3d) endpoint works and conforms to FORMAT_CRO3D.md
    cro3d_resp = client.get(f"/api/orders/{oid}/export-cro3d")
    assert cro3d_resp.status_code == 200
    assert ".cro3d" in cro3d_resp.headers.get("content-disposition", "")
    cro3d = cro3d_resp.json()
    assert cro3d["$format"] == "crochet3d"
    assert cro3d["version"] == "1.0.0"
    assert cro3d["meta"]["id"] == oid
    assert cro3d["viewport"]["renderMode"] == "yarn3d"
    assert len(cro3d["yarnPalette"]) >= 1
    assert len(cro3d["parts"]) >= 6
    assert any("crotchJoin" in p for p in cro3d["parts"])
    assert any("garmentConfig" in p for p in cro3d["parts"])
    assert cro3d["stats"]["totalStitches"] > 0

    # Live Single-Round Inline Edit: first edit with valid stitch-conserved expression
    body_part = next(p for p in spec["parts"] if p["part_id"] == "body")
    r2_in = body_part["rounds"][1]["stitches_in_consumed"]
    edit_ok = client.patch(
        f"/api/orders/{oid}/parts/body/rounds/2",
        json={"expression": f"{r2_in}X", "color": "浅肤色", "note": "人工精修腰腹平针"},
    )
    assert edit_ok.status_code == 200
    edited_spec = edit_ok.json()
    assert edited_spec["version"] == spec["version"] + 1
    assert edited_spec["validation"]["passed"] is True

    # Live Single-Round Inline Edit: intentional stitch mismatch triggers Linter ERROR immediately!
    edit_bad = client.patch(
        f"/api/orders/{oid}/parts/body/rounds/2",
        json={"expression": "6X", "note": "故意输错针数测试实时拦截"},
    )
    assert edit_bad.status_code == 200
    bad_spec = edit_bad.json()
    assert bad_spec["validation"]["passed"] is False
    assert bad_spec["validation"]["error_count"] >= 1

