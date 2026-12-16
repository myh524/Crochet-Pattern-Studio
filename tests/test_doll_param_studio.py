"""Unit & API tests for the Parametric Anatomical Doll Studio (素体参数工坊)."""
from __future__ import annotations

import copy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.db import OrderRepository
from backend.app.engines import exporter, linter
from backend.app.engines.doll_param_studio import (
    DollParamValidationError,
    adapt_params_for_arm_style,
    build_custom_anatomical_request,
    get_preset_param_payload,
    list_studio_presets,
    recommended_arm_join_k,
)
from backend.app.engines.knowledge import KnowledgeBase
from backend.app.engines.llm_adapter import LLMAdapter
from backend.app.main import create_app


@pytest.fixture
def studio_client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "studio_test.db"
    orders_dir = tmp_path / "orders"
    orders_dir.mkdir(parents=True, exist_ok=True)
    app = create_app(
        repo=OrderRepository(db_path=db_path),
        kb=KnowledgeBase(),
        llm=LLMAdapter(),
        orders_dir=orders_dir,
    )
    return TestClient(app)


REQUIRED_PARAM_KEYS = {
    "base_preset_id",
    "title",
    "skin_color",
    "skin_hex",
    "target_height_cm",
    "auto_gauge",
    "rows_per_cm",
    "stitches_per_cm",
    "chain",
    "sole_aspect_ratio",
    "bridge",
    "shoulder",
    "style",
    "k",
    "joined_rounds",
    "auto_sync_body_r1",
    "leg",
    "body",
    "arm",
    "head",
}


def test_presets_endpoint_returns_all_presets_and_full_schema(studio_client: TestClient):
    resp = studio_client.get("/api/doll-param-studio/presets")
    assert resp.status_code == 200
    data = resp.json()

    presets = data["presets"]
    assert {p["id"] for p in presets} == {
        "q_chubby_16cm",
        "anime_slim_18cm",
        "bjd_realistic_25cm",
    }
    for pr in presets:
        assert REQUIRED_PARAM_KEYS.issubset(set(pr["params"].keys()))
        assert "tilt_deg" not in pr["params"]
        for part_key in ("leg", "body", "arm", "head"):
            stations = pr["params"][part_key]
            assert len(stations) >= 2
            assert stations[0][0] == 1

    schema_keys = {item["key"] for item in data["schema"]}
    assert REQUIRED_PARAM_KEYS.issubset(schema_keys)
    assert "tilt_deg" not in schema_keys
    for item in data["schema"]:
        assert item["label"]
        assert item["description"]


def test_generate_with_all_parameters_modified_and_verify_cro3d(studio_client: TestClient):
    params = get_preset_param_payload("anime_slim_18cm")
    params["title"] = "自定义 21cm 蜜桃精灵素体"
    params["skin_color"] = "蜜桃粉肤"
    params["skin_hex"] = "#F8D5C4"
    params["target_height_cm"] = 21.0
    params["auto_gauge"] = False
    params["rows_per_cm"] = 3.35
    params["stitches_per_cm"] = 3.05
    params["chain"] = 6
    params["sole_aspect_ratio"] = 1.8
    params["bridge"] = 2
    params["style"] = "flat_double"
    params["shoulder"] = 17
    params["k"] = 4
    params["tilt_deg"] = -60.0
    params["joined_rounds"] = False
    params["auto_sync_body_r1"] = True

    # Modify all 4 contour station tables
    params["leg"][-1][1] = 18  # thigh end 16 -> 18 (auto_sync should set body.R1 = 2*18 + 2*2 = 40)
    params["body"][1][1] = 42
    params["arm"][-1][1] = 10
    params["head"][2][1] = 50

    resp = studio_client.post("/api/doll-param-studio/generate", json=params)
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["created_new"] is True
    assert data["version"] == 1
    assert data["preview_ready"] is True
    assert data["lint_summary"]["passed"] is True
    assert data["lint_summary"]["error_count"] == 0
    assert data["effective_params"]["body"][0] == [1, 40]
    assert data["effective_params"]["rows_per_cm"] == 3.35
    assert data["effective_params"]["stitches_per_cm"] == 3.05
    assert data["effective_params"]["joined_rounds"] is False
    assert data["proportion_report"]["metrics"]["waist_to_hip_ratio"] > 0
    assert data["proportion_report"]["metrics"]["ankle_to_thigh_ratio"] > 0

    # Verify persisted spec passes linter directly
    order_id = data["order_id"]
    spec_obj = studio_client.app.state.pipeline.repo.get_spec(order_id)
    assert spec_obj is not None
    lint_report = linter.validate_pattern(spec_obj)
    assert lint_report.error_count == 0

    # Verify .cro3d export reflects all custom fields
    cro3d_resp = studio_client.get(f"/api/orders/{order_id}/export-cro3d?download=false")
    assert cro3d_resp.status_code == 200
    doc = cro3d_resp.json()
    parts_by_id = {p["id"]: p for p in doc["parts"]}
    assert parts_by_id["left_leg"]["ovalBase"]["chainCount"] == 6
    assert abs(parts_by_id["left_leg"]["ovalBase"]["aspectRatio"] - 1.8) < 1e-3
    assert parts_by_id["body"]["branchJoin"]["bridgeChains"] == 2
    assert parts_by_id["head"]["color"] == "#F8D5C4"
    assert parts_by_id["body"]["mode"] == "spiral"

    arm_attach = parts_by_id["left_arm"]["attachTo"]
    assert arm_attach["targetPart"] == "body"
    assert arm_attach["joinStyle"] == "flat_double"
    assert arm_attach["joinStitches"] == 4
    assert arm_attach["tiltDeg"] == -60.0


def test_generate_sleeve_wrap_and_auto_sync_disabled_notice(studio_client: TestClient):
    params = get_preset_param_payload("bjd_realistic_25cm")
    params["title"] = "25cm 绕臂袖笼手控首圈"
    params["auto_sync_body_r1"] = False
    params["bridge"] = 4  # theoretical body.R1 = 2*18 + 2*4 = 44, current is 42 -> diff -2
    params["style"] = "sleeve_wrap"
    params["k"] = 3

    resp = studio_client.post("/api/doll-param-studio/generate", json=params)
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["lint_summary"]["error_count"] == 0
    assert data["effective_params"]["body"][0][1] == 42
    assert any("合圈针数差异提示" in note for note in data["param_notices"])


def test_in_place_iteration_vs_save_as_new(studio_client: TestClient):
    params = get_preset_param_payload("q_chubby_16cm")
    params["title"] = "16cm 试调版本 A"

    # 1st generation -> creates new order
    r1 = studio_client.post("/api/doll-param-studio/generate", json=params)
    assert r1.status_code == 200
    d1 = r1.json()
    oid1 = d1["order_id"]
    assert d1["created_new"] is True
    assert d1["version"] == 1

    # 2nd generation with in_place=True -> updates same order_id in place
    params_v2 = copy.deepcopy(params)
    params_v2["title"] = "16cm 试调版本 B（原地更新）"
    params_v2["target_height_cm"] = 17.5
    params_v2["order_id"] = oid1
    params_v2["in_place"] = True
    r2 = studio_client.post("/api/doll-param-studio/generate", json=params_v2)
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["order_id"] == oid1
    assert d2["created_new"] is False
    assert d2["version"] == 2

    orders_after_inplace = studio_client.get("/api/orders").json()["orders"]
    assert len(orders_after_inplace) == 1

    # 3rd generation with in_place=False -> creates a separate new order
    params_v3 = copy.deepcopy(params_v2)
    params_v3["title"] = "16cm 另存新素体"
    params_v3["in_place"] = False
    r3 = studio_client.post("/api/doll-param-studio/generate", json=params_v3)
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["order_id"] != oid1
    assert d3["created_new"] is True
    assert d3["version"] == 1

    orders_after_new = studio_client.get("/api/orders").json()["orders"]
    assert len(orders_after_new) == 2


@pytest.mark.parametrize(
    "mutator,expected_substr",
    [
        (lambda p: p["leg"].__setitem__(2, [2, 16]), "严格递增"),
        (lambda p: p["head"].__setitem__(0, [2, 6]), "第 1 圈"),
        (lambda p: p["arm"].__setitem__(0, [1, 3]), "≥ 4"),
        (lambda p: p.__setitem__("shoulder", 24), "绕臂袖笼模式下"),
        (lambda p: p.__setitem__("shoulder", 99), "shoulder"),
        (lambda p: p.__setitem__("k", 10), "严格小于手臂末圈"),
        (lambda p: (p.__setitem__("style", "flat_double"), p.__setitem__("k", 6)), "一半"),
        (lambda p: p.__setitem__("skin_hex", "not-a-color"), "#RRGGBB"),
        (lambda p: (p.__setitem__("auto_gauge", False), p.__setitem__("rows_per_cm", None)), "纵向行密"),
        (lambda p: p.__setitem__("target_height_cm", 2.0), "目标身高"),
    ],
)
def test_invalid_parameters_return_422_with_chinese_detail(
    studio_client: TestClient, mutator, expected_substr: str
):
    params = get_preset_param_payload("anime_slim_18cm")
    mutator(params)
    resp = studio_client.post("/api/doll-param-studio/generate", json=params)
    assert resp.status_code in (400, 422), resp.text
    detail = resp.json().get("detail", "")
    assert expected_substr in detail


@pytest.mark.parametrize(
    "preset_id,spike_round,spike_st",
    [
        ("anime_slim_18cm", 19, 38),
        ("bjd_realistic_25cm", 26, 44),
    ],
)
def test_switch_sleeve_wrap_preset_to_flat_double_removes_shoulder_spike(
    studio_client: TestClient, preset_id: str, spike_round: int, spike_st: int
):
    base = get_preset_param_payload(preset_id)
    assert [spike_round, spike_st] in base["body"]

    adapted, adapt_notes = adapt_params_for_arm_style(base, "flat_double")
    arm_end = adapted["arm"][-1][1]
    assert adapted["style"] == "flat_double"
    assert adapted["k"] == arm_end // 2
    assert "tilt_deg" not in adapted
    assert all(r != spike_round for r, _ in adapted["body"])
    assert any("残留绕臂" in n for n in adapt_notes)

    resp = studio_client.post("/api/doll-param-studio/generate", json=adapted)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["lint_summary"]["passed"] is True
    assert data["lint_summary"]["error_count"] == 0

    body_part = next(p for p in data["spec"]["parts"] if p["part_id"] == "body")
    shoulder = adapted["shoulder"]
    r_shoulder = next(r for r in body_part["rounds"] if r["round_num"] == shoulder)
    r_next = next(r for r in body_part["rounds"] if r["round_num"] == shoulder + 1)
    assert r_next["stitches_out"] <= r_shoulder["stitches_out"]


def test_flat_double_undersized_k_emits_warning_and_removes_spike_via_api(studio_client: TestClient):
    params = get_preset_param_payload("anime_slim_18cm")
    params["style"] = "flat_double"
    # Keep k=3 on arm_end=10 and keep residual (19, 38) to verify backend safeguard
    resp = studio_client.post("/api/doll-param-studio/generate", json=params)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["lint_summary"]["error_count"] == 0
    assert all(r != 19 for r, _ in data["effective_params"]["body"])
    assert any("偏小" in note and "k=5" in note for note in data["param_notices"])
    assert any("残留绕臂突增峰点" in note for note in data["param_notices"])


def test_switch_16cm_flat_double_to_sleeve_wrap_conserves_stitches(studio_client: TestClient):
    base = get_preset_param_payload("q_chubby_16cm")
    adapted, _ = adapt_params_for_arm_style(base, "sleeve_wrap")
    assert adapted["style"] == "sleeve_wrap"
    assert adapted["k"] == recommended_arm_join_k(base["arm"][-1][1], "sleeve_wrap") == 2
    # M=22, N=8, k=2 => R16 = 22 - 4 + 2*(8 - 2) = 30
    assert [16, 30] in adapted["body"]

    resp = studio_client.post("/api/doll-param-studio/generate", json=adapted)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["lint_summary"]["passed"] is True
    assert data["lint_summary"]["error_count"] == 0


@pytest.mark.parametrize(
    "preset_id,first_style,second_style",
    [
        ("anime_slim_18cm", "flat_double", "sleeve_wrap"),
        ("bjd_realistic_25cm", "flat_double", "sleeve_wrap"),
        ("q_chubby_16cm", "sleeve_wrap", "flat_double"),
    ],
)
def test_arm_style_round_trip_switch_is_idempotent_in_place(
    studio_client: TestClient, preset_id: str, first_style: str, second_style: str
):
    """Verify sleeve_wrap -> flat_double -> sleeve_wrap (and reverse) preserves all params & rounds."""
    orig = get_preset_param_payload(preset_id)
    r1 = studio_client.post("/api/doll-param-studio/generate", json=orig)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    oid = d1["order_id"]
    body_rounds_1 = [
        (r["round_num"], r["stitches_in_consumed"], r["stitches_out"])
        for r in next(p for p in d1["spec"]["parts"] if p["part_id"] == "body")["rounds"]
    ]

    # Step 1: switch to opposite style & generate in-place
    switched, _ = adapt_params_for_arm_style(d1["effective_params"], first_style)
    switched["order_id"] = oid
    switched["in_place"] = True
    r2 = studio_client.post("/api/doll-param-studio/generate", json=switched)
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["order_id"] == oid
    assert d2["lint_summary"]["error_count"] == 0
    assert "tilt_deg" not in d2["effective_params"]
    assert d2["effective_params"]["shoulder"] == orig["shoulder"]

    # Step 2: switch back to original style & generate in-place
    restored, _ = adapt_params_for_arm_style(d2["effective_params"], second_style)
    restored["order_id"] = oid
    restored["in_place"] = True
    r3 = studio_client.post("/api/doll-param-studio/generate", json=restored)
    assert r3.status_code == 200, r3.text
    d3 = r3.json()
    assert d3["order_id"] == oid
    assert d3["lint_summary"]["error_count"] == 0

    # Assert exact idempotency of parameters and compiled body rounds
    assert d3["effective_params"]["style"] == orig["style"]
    assert d3["effective_params"]["k"] == orig["k"]
    assert d3["effective_params"]["shoulder"] == orig["shoulder"]
    assert "tilt_deg" not in d3["effective_params"]
    assert d3["effective_params"]["body"] == orig["body"]

    cro3d = studio_client.get(f"/api/orders/{oid}/export-cro3d?download=false").json()
    arm = next(p for p in cro3d["parts"] if p["id"] == "left_arm")
    assert "tiltDeg" not in arm["attachTo"]

    body_rounds_3 = [
        (r["round_num"], r["stitches_in_consumed"], r["stitches_out"])
        for r in next(p for p in d3["spec"]["parts"] if p["part_id"] == "body")["rounds"]
    ]
    assert body_rounds_3 == body_rounds_1


def test_pure_physics_defaults_in_cro3d_and_adapter(studio_client: TestClient):
    """Verify no artificial pose/inflation/offset/conform overrides are injected by default."""
    from backend.app.schemas.dsl import (
        AssemblyStep,
        DesignBrief,
        GaugeConfig,
        HairWigSpec,
        PartCategory,
        PartPattern,
        PartProfile,
        PatternSpec,
        RoundSpec,
        ShapePrimitive,
        StitchOperation,
    )
    from backend.app.engines.stitch_math import generate_part_rounds

    # 1. Built-in anatomical examples omit tiltDeg and match SDK simulation defaults
    loaded = studio_client.post("/api/examples/anatomical-dolls/anime_slim_18cm/load")
    assert loaded.status_code == 200
    oid = loaded.json()["order_id"]
    doc = studio_client.get(f"/api/orders/{oid}/export-cro3d?download=false").json()
    assert doc["simulation"] == {
        "spiralMode": True,
        "spiralShift": 0.5,
        "globalInflation": 1.0,
        "bendingStiffness": 0.38,
        "iterations": 160,
    }
    assert abs(doc["gauge"]["stretchFactor"] - 1.18) < 1e-6
    for pid in ("left_arm", "right_arm"):
        attach = next(p for p in doc["parts"] if p["id"] == pid)["attachTo"]
        assert "tiltDeg" not in attach
        assert "offsetCm" not in attach
        assert "conformStrength" not in attach

    # 2. Unstuffed parts, garments, shoes, hair_wig default stuffing == 0.0;
    #    surface/ring/head attachments omit default tiltDeg/offsetCm/conformStrength/alignWorldDown/wearOffsetY
    body = PartPattern(
        part_id="body",
        name="躯干",
        category=PartCategory.BODY,
        profile=PartProfile(shape=ShapePrimitive.CYLINDER, target_height_cm=6.0, max_diameter_cm=4.0, rotation_3d=(1.57, 0.0, 0.0)),
        rounds=[RoundSpec(round_num=i, operations=[StitchOperation(op="X", count=24)], stitches_in_consumed=0 if i == 1 else 24, stitches_out=24) for i in range(1, 7)],
    )
    head = PartPattern(
        part_id="head",
        name="头部",
        category=PartCategory.HEAD,
        profile=PartProfile(shape=ShapePrimitive.SPHERE, target_height_cm=5.0, max_diameter_cm=5.0),
        rounds=[RoundSpec(round_num=i, operations=[StitchOperation(op="X", count=24)], stitches_in_consumed=0 if i == 1 else 24, stitches_out=24) for i in range(1, 5)],
    )
    wig = generate_part_rounds(
        PartPattern(
            part_id="wig",
            name="假发",
            category=PartCategory.ACCESSORY,
            profile=PartProfile(shape=ShapePrimitive.HAIR_WIG, target_height_cm=4.0, max_diameter_cm=5.0, hair_wig=HairWigSpec(cap_max_stitches=24, cap_rounds_after_inc=1)),
        ),
        GaugeConfig(),
    )
    hat = PartPattern(
        part_id="hat",
        name="毛线帽",
        category=PartCategory.CLOTHES,
        removable=True,
        profile=PartProfile(shape=ShapePrimitive.GARMENT_TUBE, target_height_cm=3.0, max_diameter_cm=5.2),
        stuffing_note="不塞棉",
        rounds=[RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=24)], stitches_in_consumed=0, stitches_out=24)],
    )
    shoe = PartPattern(
        part_id="left_shoe",
        name="左鞋",
        category=PartCategory.ACCESSORY,
        profile=PartProfile(shape=ShapePrimitive.SHOE_BOOT, target_height_cm=2.0, max_diameter_cm=2.0),
        rounds=[RoundSpec(round_num=1, operations=[StitchOperation(op="CH", count=12)], stitches_in_consumed=0, stitches_out=12)],
    )
    ear = PartPattern(
        part_id="left_ear",
        name="左垂耳",
        category=PartCategory.EAR,
        profile=PartProfile(shape=ShapePrimitive.CONE, target_height_cm=3.0, max_diameter_cm=1.5),
        stuffing_note="完全不塞棉，自然垂坠",
        rounds=[RoundSpec(round_num=i, operations=[StitchOperation(op="X", count=8)], stitches_in_consumed=0 if i == 1 else 8, stitches_out=8) for i in range(1, 4)],
    )
    arm_partial = PartPattern(
        part_id="left_arm",
        name="左臂",
        category=PartCategory.LIMB,
        profile=PartProfile(shape=ShapePrimitive.CYLINDER, target_height_cm=4.0, max_diameter_cm=1.5),
        stuffing_note="下端手掌处填充 70% 饱满，上部 1/3 不塞棉便于自然垂贴身体。",
        rounds=[RoundSpec(round_num=i, operations=[StitchOperation(op="X", count=8)], stitches_in_consumed=0 if i == 1 else 8, stitches_out=8) for i in range(1, 5)],
    )
    leg = PartPattern(
        part_id="left_leg",
        name="左腿",
        category=PartCategory.LIMB,
        profile=PartProfile(shape=ShapePrimitive.CYLINDER, target_height_cm=3.0, max_diameter_cm=1.5),
        rounds=[RoundSpec(round_num=i, operations=[StitchOperation(op="X", count=8)], stitches_in_consumed=0 if i == 1 else 8, stitches_out=8) for i in range(1, 4)],
    )
    spec = PatternSpec(
        order_id="pure_phys",
        brief=DesignBrief(title="pure", raw_description="pure"),
        parts=[body, head, wig, hat, shoe, ear, arm_partial, leg],
        assembly=[
            AssemblyStep(step_num=1, source_part_id="head", target_part_id="body", source_anchor="head.R1", target_anchor="body.R6", method="缝合", instruction="缝合头颈"),
            AssemblyStep(step_num=2, source_part_id="left_ear", target_part_id="head", source_anchor="left_ear.R3", target_anchor="head.R3", method="缝合", instruction="缝合左耳"),
            AssemblyStep(step_num=3, source_part_id="left_leg", target_part_id="body", source_anchor="left_leg.R3", target_anchor="body.R2[belly_left]", method="缝合", instruction="缝合左腿"),
        ],
    )
    cro = exporter.export_cro3d(spec)
    by_id = {p["id"]: p for p in cro["parts"]}
    assert by_id["wig"]["stuffing"] == 0.0
    assert by_id["hat"]["stuffing"] == 0.0
    assert by_id["left_shoe"]["stuffing"] == 0.0
    assert by_id["left_ear"]["stuffing"] == 0.0
    assert by_id["left_arm"]["stuffing"] == 0.50
    assert "wearOffsetY" not in by_id["hat"]["garmentConfig"]
    assert "offsetCm" not in by_id["head"]["attachTo"]
    assert "offsetCm" not in by_id["wig"]["attachTo"]
    assert "conformStrength" not in by_id["wig"]["attachTo"]
    assert "tiltDeg" not in by_id["left_ear"]["attachTo"]
    assert "offsetCm" not in by_id["left_ear"]["attachTo"]
    assert "alignWorldDown" not in by_id["left_leg"]["attachTo"]
    assert "tiltDeg" not in by_id["left_leg"]["attachTo"]

    # 3. Frontend studioAdapter.js and dollParamStudio.js symmetry sanity
    adapter_text = Path("frontend/js/studioAdapter.js").read_text(encoding="utf-8")
    assert "entry.stuffing = 0.52" not in adapter_text
    assert "bendingStiffness: 0.38" in adapter_text
    assert "iterations: 160" in adapter_text
    assert "spiralShift: 0.5" in adapter_text
    assert "Math.max(0.5, Math.min(10.0" in adapter_text
    dps_text = Path("frontend/js/dollParamStudio.js").read_text(encoding="utf-8")
    assert "dps-tilt" not in dps_text
