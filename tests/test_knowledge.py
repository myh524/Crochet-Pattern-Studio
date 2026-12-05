"""Unit tests for the Crochet Craft Primitive Knowledge Base & Hybrid Retriever."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.config import PRIMITIVES_DIR
from backend.app.engines.knowledge import CraftPrimitive, KnowledgeBase, SearchResult
from backend.app.schemas.dsl import (
    DesignAssumption,
    PartCategory,
    PartPattern,
    PartProfile,
    RoundSpec,
    ShapePrimitive,
)


def test_seed_primitives_load_and_validate():
    kb = KnowledgeBase()
    primitives = kb.list_primitives()

    assert len(primitives) >= 28, f"Expected at least 28 seed primitives, got {len(primitives)}"

    expected_ids = {
        "head_standard_sphere",
        "head_oval_chubby_cheeks",
        "body_pear_standing",
        "body_joined_legs_seated",
        "limb_curved_arm_short_rows",
        "limb_flat_sole_blo",
        "ear_lop_bunny_droopy",
        "ear_upright_cat_triangle",
        "tail_pom_sphere",
        "clothes_beanie_removable",
        "clothes_overalls_removable",
        "clothes_cardigan_open_back",
        "clothes_pullover_clearance",
        "technique_jogless_color_change",
        "technique_eye_embroidery_anchor",
        "technique_wire_armature_stability",
        # v2 anime chibi & 10/15/20cm cotton doll primitives
        "doll_size_10_15_20cm_guide",
        "chibi_anime_body_proportion",
        "chibi_cheek_asymmetric_head",
        "hair_wig_cap_bangs_strands",
        "hair_twin_tails_ahoge",
        "clothes_raglan_top_open_back",
        "clothes_pleated_lolita_skirt",
        "clothes_sailor_peterpan_collar",
        "clothes_cape_cloak_removable",
        "shoe_maryjane_boots_blo",
        "accessory_beret_cat_ear_hat",
        "accessory_mini_bag_bow_ribbon",
    }
    loaded_ids = {p.primitive_id for p in primitives}
    assert expected_ids.issubset(loaded_ids)

    for prim in primitives:
        assert isinstance(prim, CraftPrimitive)
        assert prim.title
        assert prim.source_ref
        assert prim.applicable_conditions
        assert prim.craft_notes
        assert len(prim.tags) >= 3
        assert len(prim.pitfalls) >= 2
        assert prim.verified_count >= 1
        assert isinstance(prim.recommended_params, dict) and len(prim.recommended_params) > 0
        # Ensure get_primitive round-trips cleanly
        assert kb.get_primitive(prim.primitive_id) == prim


def test_list_primitives_filter_by_category():
    kb = KnowledgeBase()
    clothes = kb.list_primitives(category="clothes")
    assert len(clothes) >= 4
    assert all(p.category == "clothes" for p in clothes)

    techniques = kb.list_primitives(category="technique")
    assert len(techniques) >= 3
    assert all(p.category == "technique" for p in techniques)


def test_search_lop_bunny_ears_top1():
    kb = KnowledgeBase()
    results = kb.search("垂耳兔长耳朵", top_k=3)

    assert len(results) >= 1
    assert isinstance(results[0], SearchResult)
    assert results[0].primitive.primitive_id == "ear_lop_bunny_droopy"
    assert 0.0 < results[0].score <= 1.0
    assert results[0].match_reasons


def test_search_removable_beanie_top1():
    kb = KnowledgeBase()
    results = kb.search("可拆卸毛线帽", top_k=3)

    assert len(results) >= 1
    assert results[0].primitive.primitive_id == "clothes_beanie_removable"
    assert results[0].primitive.removable_applicable is True
    assert 0.0 < results[0].score <= 1.0


def test_search_removable_overalls_top1():
    kb = KnowledgeBase()
    results = kb.search("可拆卸背带裤", top_k=3)

    assert len(results) >= 1
    assert results[0].primitive.primitive_id == "clothes_overalls_removable"
    assert results[0].primitive.removable_applicable is True
    assert 0.0 < results[0].score <= 1.0


@pytest.mark.parametrize(
    ("query", "category", "shape", "removable", "expected_top1"),
    [
        ("错开加针 防六边形 球形头", "head", "sphere", False, "head_standard_sphere"),
        ("平底鞋 内半针 BLO 折角立边", "limb", "oval_flat", None, "limb_flat_sole_blo"),
        ("螺旋钩织 无缝换色 防错位斜线", "technique", None, None, "technique_jogless_color_change"),
        ("大头玩偶 颈部加固 防低头 骨架铁丝", "technique", None, None, "technique_wire_armature_stability"),
        ("安全眼 刺绣表情 眼窝内陷", None, None, None, "technique_eye_embroidery_anchor"),
        ("后开襟 开衫 防卡头", "clothes", "garment_flat", True, "clothes_cardigan_open_back"),
        ("套头毛衣 领口拉伸 通过性", "clothes", "garment_tube", True, "clothes_pullover_clearance"),
    ],
)
def test_search_additional_craft_queries(
    query: str,
    category: str | None,
    shape: str | None,
    removable: bool | None,
    expected_top1: str,
):
    kb = KnowledgeBase()
    results = kb.search(
        query=query,
        category=category,
        shape=shape,
        removable=removable,
        top_k=3,
    )
    assert results
    assert results[0].primitive.primitive_id == expected_top1
    for r in results:
        assert 0.0 <= r.score <= 1.0


@pytest.mark.parametrize(
    ("query", "expected_top1"),
    [
        ("动漫假发刘海发片", "hair_wig_cap_bangs_strands"),
        ("插肩袖后开襟娃衣", "clothes_raglan_top_open_back"),
        ("棉花娃娃百褶裙", "clothes_pleated_lolita_skirt"),
        ("玛丽珍鞋靴", "shoe_maryjane_boots_blo"),
    ],
)
def test_search_v2_anime_and_doll_primitives_top1(query: str, expected_top1: str):
    kb = KnowledgeBase()
    results = kb.search(query=query, top_k=3)

    assert len(results) >= 1
    assert isinstance(results[0], SearchResult)
    assert results[0].primitive.primitive_id == expected_top1
    assert 0.0 < results[0].score <= 1.0
    assert results[0].match_reasons


@pytest.mark.parametrize(
    ("query", "category", "shape", "removable", "expected_top1"),
    [
        ("10cm 20cm 棉花娃娃 胖胖体 三围 穿脱松量", "technique", None, True, "doll_size_10_15_20cm_guide"),
        ("动漫Q版 头身比 连体素体 防歪头", "body", "joined_tubes", False, "chibi_anime_body_proportion"),
        ("动漫Q版 婴儿肥脸颊 偏心加针", "head", "ellipsoid", False, "chibi_cheek_asymmetric_head"),
        ("双马尾 丸子头 细铁丝定型呆毛", "feature", "hair_wig", False, "hair_twin_tails_ahoge"),
        ("水手领 彼得潘娃娃领 独立起针", "accessory", "garment_flat", True, "clothes_sailor_peterpan_collar"),
        ("可拆卸 小披风 魔法斗篷 扇形加针", "clothes", "garment_flat", True, "clothes_cape_cloak_removable"),
        ("娃用贝雷帽 猫耳针织帽 耳洞预留", "accessory", "garment_tube", True, "accessory_beret_cat_ear_hat"),
        ("斜挎小包 立体蝴蝶结 发饰 领结", "accessory", "strap", True, "accessory_mini_bag_bow_ribbon"),
    ],
)
def test_search_v2_additional_anime_doll_queries(
    query: str,
    category: str | None,
    shape: str | None,
    removable: bool | None,
    expected_top1: str,
):
    kb = KnowledgeBase()
    results = kb.search(
        query=query,
        category=category,
        shape=shape,
        removable=removable,
        top_k=3,
    )
    assert results
    assert results[0].primitive.primitive_id == expected_top1
    for r in results:
        assert 0.0 <= r.score <= 1.0


def test_save_verified_part_as_primitive_persists_and_is_searchable(tmp_path: Path):
    kb = KnowledgeBase(primitives_dir=tmp_path)
    assert kb.list_primitives() == []

    part = PartPattern(
        part_id="strawberry_beret",
        name="草莓贝雷帽",
        category=PartCategory.CLOTHES,
        quantity=1,
        removable=True,
        description="可拆卸红色草莓叶瓣贝雷帽，帽口内半针罗纹弹性收边。",
        profile=PartProfile(
            shape=ShapePrimitive.GARMENT_TUBE,
            target_height_cm=4.5,
            max_diameter_cm=9.2,
            start_method="MR",
            start_stitches=6,
            closed_end=False,
            open_end_diameter_cm=7.8,
            joined_rounds=False,
            primary_color="草莓红",
            primary_hex="#D64550",
            stretch_allowance=1.22,
        ),
        assumptions=[
            DesignAssumption(
                id="asm_beret_1",
                part_id="strawberry_beret",
                description="帽口需顺滑套过头部最宽处且不易滑落",
                risk_level="medium",
                verification_hint="试戴检查帽口回弹性",
                resolved=True,
            )
        ],
        rounds=[
            RoundSpec(
                round_num=1,
                stitches_in_consumed=0,
                stitches_out=6,
                instruction_cn="R1: 环起6X (6)",
            ),
            RoundSpec(
                round_num=2,
                stitches_in_consumed=6,
                stitches_out=12,
                instruction_cn="R2: 6V (12)",
            ),
        ],
        estimated_yarn_grams=8.5,
        finish_off="断线藏线",
        stuffing_note="无需塞棉",
    )

    saved = kb.save_verified_part_as_primitive(
        part=part,
        order_id="ord_2026_001",
        notes="四股牛奶棉 2.5mm 钩针实测穿脱顺滑，帽檐贴合不掉。",
    )

    expected_file = tmp_path / "verified_ord_2026_001_strawberry_beret.json"
    assert expected_file.exists()

    persisted_raw = json.loads(expected_file.read_text(encoding="utf-8"))
    assert persisted_raw["primitive_id"] == "verified_ord_2026_001_strawberry_beret"
    assert persisted_raw["category"] == "clothes"
    assert persisted_raw["removable_applicable"] is True
    assert persisted_raw["recommended_params"]["max_stitches_per_round"] == 12
    assert saved.verified_count == 1

    # Immediately searchable in memory without manual reload
    hits = kb.search("可拆卸 草莓贝雷帽", category="clothes", removable=True, top_k=3)
    assert len(hits) == 1
    assert hits[0].primitive.primitive_id == saved.primitive_id
    assert hits[0].score > 0.5

    # Saving again increments verified_count
    saved_again = kb.save_verified_part_as_primitive(
        part=part,
        order_id="ord_2026_001",
        notes="二次复刻验证通过。",
    )
    assert saved_again.verified_count == 2

    # CraftReference helper produces valid DSL model
    ref = kb.to_craft_reference(hits[0])
    assert ref.primitive_id == saved.primitive_id
    assert 0.0 <= ref.match_score <= 1.0


def test_craft_primitive_rejects_invalid_category_or_shape():
    with pytest.raises(ValidationError):
        CraftPrimitive(
            primitive_id="bad_cat",
            title="无效类别测试",
            category="invalid_category",
            shapes=["sphere"],
        )

    with pytest.raises(ValidationError):
        CraftPrimitive(
            primitive_id="bad_shape",
            title="无效几何测试",
            category="head",
            shapes=["dodecahedron"],
        )


def test_all_json_files_in_primitives_dir_are_valid():
    json_files = sorted(PRIMITIVES_DIR.glob("*.json"))
    assert len(json_files) >= 28
    for path in json_files:
        raw = json.loads(path.read_text(encoding="utf-8"))
        prim = CraftPrimitive.model_validate(raw)
        assert path.stem == prim.primitive_id
