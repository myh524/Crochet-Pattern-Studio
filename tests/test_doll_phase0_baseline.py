"""Phase 0 regression tests: BodyMetrics, AnchorMap, Golden Baselines, .cro3d extensions.studioFit."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.db import OrderRepository
from backend.app.engines import exporter, linter
from backend.app.engines.anatomical_examples import build_anatomical_example
from backend.app.engines.anatomical_presets import ANATOMICAL_PRESET_META
from backend.app.engines.doll_metrics import (
    build_studio_fit_extension,
    extract_body_metrics_and_anchors,
)
from backend.app.main import create_app
from backend.app.schemas.doll_metrics import (
    REQUIRED_ANCHOR_NAMES,
    AnchorMap,
    BodyMetrics,
    MetricValue,
)
from backend.app.schemas.dsl import PatternSpec

GOLDEN_PATH = Path(__file__).parent / "fixtures" / "doll_phase0_golden.json"
PRESET_IDS = ("q_chubby_16cm", "anime_slim_18cm", "bjd_realistic_25cm")
METRIC_FIELDS = (
    "total_height",
    "head_circ",
    "neck_circ",
    "shoulder_span",
    "chest_circ",
    "waist_circ",
    "hip_circ",
    "arm_max_circ",
    "wrist_circ",
    "foot_length",
    "foot_width",
    "heel_instep_diag_circ",
)


def _load_golden() -> dict:
    assert GOLDEN_PATH.is_file(), f"Missing golden baseline file: {GOLDEN_PATH}"
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


def test_metric_value_three_state_validation():
    mv_est = MetricValue(value=12.34, unit="cm", method="estimated", source_formula="N / eff_spc")
    assert mv_est.value == 12.34

    mv_3d = MetricValue(value=12.1, unit="cm", method="measured_3d")
    assert mv_3d.method == "measured_3d"

    mv_unavail = MetricValue(value=None, unit="cm", method="unavailable", source_formula="missing part")
    assert mv_unavail.value is None

    with pytest.raises(ValueError):
        MetricValue(value=5.0, unit="cm", method="unavailable")

    with pytest.raises(ValueError):
        MetricValue(value=None, unit="cm", method="estimated")


@pytest.mark.parametrize("preset_id", PRESET_IDS)
def test_benchmark_dolls_match_golden_baseline_and_conservation(preset_id: str):
    golden = _load_golden()
    assert golden["sdk_commit"] == "3200225"
    expected = golden["presets"][preset_id]

    bp = build_anatomical_example(preset_id)
    bm, am = extract_body_metrics_and_anchors(bp, preset_meta=ANATOMICAL_PRESET_META[preset_id])

    # 1. Exact golden match for body_hash, part totals, BodyMetrics, and AnchorMap
    assert bm.schema_version == "1.0"
    assert bm.base_preset_id == preset_id
    assert bm.body_hash == am.body_hash == expected["body_hash"]
    assert bm.model_dump() == expected["body_metrics"]
    assert am.model_dump() == expected["anchor_map"]

    for part in bp.parts:
        part_exp = expected["parts"][part.part_id]
        assert len(part.rounds) == part_exp["total_rounds"]
        assert sum(r.stitches_out for r in part.rounds) == part_exp["total_stitches"]

    # 2. All 12 core metrics have valid unit & estimated provenance (never disguised as measured_3d)
    for field in METRIC_FIELDS:
        mv: MetricValue = getattr(bm, field)
        assert mv.unit == "cm"
        assert mv.method == "estimated"
        assert mv.value is not None and mv.value > 0
        assert mv.source_formula

    # 3. Dimensional consistency: circ_cm == round(stitches / eff_stuffed_spc, 2)
    eff_spc = bm.gauge.effective_stuffed_stitches_per_cm
    assert bm.neck_circ.value == round(am.anchors["neck_base"].stitch_count / eff_spc, 2)
    assert bm.chest_circ.value == round(am.anchors["chest_line"].stitch_count / eff_spc, 2)
    assert bm.waist_circ.value == round(am.anchors["waist_line"].stitch_count / eff_spc, 2)
    assert bm.hip_circ.value == round(am.anchors["hip_line"].stitch_count / eff_spc, 2)

    # 4. All 13 required semantic anchors exist and match compiled RoundSpec 100%
    parts_by_id = {p.part_id: p for p in bp.parts}
    for anchor_name in REQUIRED_ANCHOR_NAMES:
        assert anchor_name in am.anchors, f"Missing anchor {anchor_name} in {preset_id}"
        ap = am.anchors[anchor_name]
        assert ap.logical_part_id in parts_by_id
        part = parts_by_id[ap.logical_part_id]
        assert 1 <= ap.round_index <= len(part.rounds)
        compiled_round = part.rounds[ap.round_index - 1]
        assert compiled_round.round_num == ap.round_index
        assert compiled_round.stitches_out == ap.stitch_count
        assert 0.0 <= ap.y_ratio_hint <= 1.0

    # 5. branchJoin logical aliases shield leg-merge topology differences
    assert "body" in am.logical_part_aliases["left_leg"]
    assert "body" in am.logical_part_aliases["right_leg"]
    assert "body" in am.anchors["ankle_left"].part_aliases

    # 6. Golden 3D measured snapshot is explicitly tagged measured_3d
    snap_3d = expected["measured_3d_snapshot"]
    assert snap_3d["total_height"]["method"] == "measured_3d"
    assert snap_3d["total_height"]["unit"] == "cm"
    assert snap_3d["total_height"]["value"] > 0


def test_body_hash_changes_on_param_or_stitch_edit():
    bp_orig = build_anatomical_example("anime_slim_18cm")
    bm_orig, _ = extract_body_metrics_and_anchors(bp_orig)

    # A. Gauge parameter edit -> body_hash MUST change
    bp_gauge = bp_orig.model_copy(deep=True)
    bp_gauge.gauge.calibration_factor = 1.05
    bm_gauge, _ = extract_body_metrics_and_anchors(bp_gauge)
    assert bm_gauge.body_hash != bm_orig.body_hash

    # B. Target height edit -> body_hash MUST change
    bp_height = bp_orig.model_copy(deep=True)
    bp_height.gauge.target_height_cm = 19.0
    bm_height, _ = extract_body_metrics_and_anchors(bp_height)
    assert bm_height.body_hash != bm_orig.body_hash

    # C. Single round stitch edit -> body_hash MUST change
    bp_stitch = bp_orig.model_copy(deep=True)
    body_part = next(p for p in bp_stitch.parts if p.part_id == "body")
    body_part.rounds[11].stitches_out += 2
    bm_stitch, _ = extract_body_metrics_and_anchors(bp_stitch)
    assert bm_stitch.body_hash != bm_orig.body_hash

    # D. Preset ID edit -> body_hash MUST change
    bp_preset = bp_orig.model_copy(deep=True)
    bp_preset.base_preset_id = "custom_variant"
    bm_preset, _ = extract_body_metrics_and_anchors(bp_preset)
    assert bm_preset.body_hash != bm_orig.body_hash


def test_missing_parts_produce_unavailable_metrics():
    bp = build_anatomical_example("q_chubby_16cm")
    bp_no_limbs = bp.model_copy(deep=True)
    bp_no_limbs.parts = [p for p in bp_no_limbs.parts if p.part_id in ("head", "body")]
    bm, am = extract_body_metrics_and_anchors(bp_no_limbs)

    assert bm.head_circ.method == "estimated"
    assert bm.waist_circ.method == "estimated"
    for missing_field in (
        "total_height",
        "shoulder_span",
        "arm_max_circ",
        "wrist_circ",
        "foot_length",
        "foot_width",
        "heel_instep_diag_circ",
    ):
        mv = getattr(bm, missing_field)
        assert mv.method == "unavailable"
        assert mv.value is None
        assert mv.source_formula
    assert "ankle_left" not in am.anchors


def test_phase0_api_cro3d_extension_and_zero_lint(tmp_path):
    golden = _load_golden()
    client = TestClient(
        create_app(
            repo=OrderRepository(db_path=tmp_path / "phase0.db"),
            orders_dir=tmp_path / "orders",
        )
    )

    # 1. GET /api/examples/anatomical-dolls exposes body_hash, body_metrics, anchor_map
    resp = client.get("/api/examples/anatomical-dolls")
    assert resp.status_code == 200
    examples = resp.json()["examples"]
    assert len(examples) == 3

    for ex in examples:
        pid = ex["id"]
        exp_hash = golden["presets"][pid]["body_hash"]
        assert ex["body_hash"] == exp_hash
        BodyMetrics.model_validate(ex["body_metrics"])
        AnchorMap.model_validate(ex["anchor_map"])

        # 2. Load preset -> 0 Error / 0 Warning Linter + attached body_metrics/anchor_map
        loaded = client.post(f"/api/examples/anatomical-dolls/{pid}/load")
        assert loaded.status_code == 200
        spec_dict = loaded.json()
        spec = PatternSpec.model_validate(spec_dict)
        assert spec.base_preset_id == pid
        assert spec.body_metrics is not None and spec.body_metrics.body_hash == exp_hash
        assert spec.anchor_map is not None and spec.anchor_map.body_hash == exp_hash

        lint_report = linter.validate_pattern(spec)
        assert lint_report.passed is True
        assert lint_report.error_count == 0
        assert lint_report.warning_count == 0

        # 3. .cro3d export retains v1.0.0 compatibility + includes extensions.studioFit
        cro_resp = client.get(f"/api/orders/{spec.order_id}/export-cro3d", params={"download": "false"})
        assert cro_resp.status_code == 200
        cro_doc = cro_resp.json()
        assert cro_doc["$format"] == "crochet3d"
        assert cro_doc["version"] == "1.0.0"
        assert "extensions" in cro_doc and "studioFit" in cro_doc["extensions"]
        sf = cro_doc["extensions"]["studioFit"]
        assert sf["schemaVersion"] == "1.0"
        assert sf["bodyHash"] == exp_hash
        assert sf["basePresetId"] == pid
        assert BodyMetrics.model_validate(sf["bodyMetrics"]).body_hash == exp_hash
        assert AnchorMap.model_validate(sf["anchorMap"]).body_hash == exp_hash

        # 4. preview3d payload includes studio_fit without breaking existing keys
        prev_resp = client.get(f"/api/orders/{spec.order_id}/preview3d")
        assert prev_resp.status_code == 200
        prev = prev_resp.json()
        assert prev["studio_fit"]["bodyHash"] == exp_hash
        assert len(prev["parts"]) == 6

        # 5. Direct exporter.export_cro3d matches API output studioFit
        direct_doc = exporter.export_cro3d(spec)
        assert direct_doc["extensions"]["studioFit"] == build_studio_fit_extension(spec)
