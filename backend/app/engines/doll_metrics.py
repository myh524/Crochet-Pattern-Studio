"""Deterministic BodyMetrics & AnchorMap extractor for anatomical doll bodies (Phase 0)."""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Optional, Sequence

from backend.app.config import lookup_yarn_stuffing_inflate
from backend.app.engines.anatomical_presets import ANATOMICAL_PRESET_META
from backend.app.engines.stitch_math import estimate_inflated_dimensions_cm
from backend.app.schemas.doll_metrics import (
    AnchorMap,
    AnchorPoint,
    BodyMetrics,
    EffectiveGaugeMetrics,
    MetricValue,
    StudioFitBundle,
)
from backend.app.schemas.dsl import (
    AssemblyStep,
    BlueprintImportRequest,
    GaugeConfig,
    PartCategory,
    PartPattern,
    PatternSpec,
    RoundSpec,
)

SCHEMA_VERSION = "1.0"
_ROUND_RE = re.compile(r"R(\d+)", re.IGNORECASE)


def _ramanujan_ellipse_perimeter(a: float, b: float) -> float:
    """Perimeter of an ellipse with semi-axes a, b via Ramanujan's second approximation."""
    if a <= 0.0 or b <= 0.0:
        return 0.0
    h = ((a - b) ** 2) / ((a + b) ** 2)
    return math.pi * (a + b) * (1.0 + (3.0 * h) / (10.0 + math.sqrt(4.0 - 3.0 * h)))


def _ellipse_axes_from_perimeter(perimeter: float, aspect_ratio: float) -> tuple[float, float]:
    """Return (major_diameter, minor_diameter) of an ellipse with given perimeter and a/b ratio."""
    r = max(1.0, float(aspect_ratio))
    denom = math.pi * (3.0 * (r + 1.0) - math.sqrt((3.0 * r + 1.0) * (r + 3.0)))
    minor_diam = (2.0 * perimeter) / max(denom, 1e-6)
    major_diam = minor_diam * r
    return major_diam, minor_diam


def _midpoint_candidate(rounds: Sequence[RoundSpec], predicate) -> RoundSpec:
    matches = [r for r in rounds if predicate(r)]
    if not matches:
        return rounds[len(rounds) // 2]
    return matches[(len(matches) - 1) // 2]


def _y_ratio(round_num: int, total_rounds: int, top_down: bool = False) -> float:
    if total_rounds <= 1:
        return 1.0 if top_down else 0.0
    frac = (round_num - 1) / float(total_rounds - 1)
    ratio = (1.0 - frac) if top_down else frac
    return round(max(0.0, min(1.0, ratio)), 3)


def compute_effective_gauge(gauge: GaugeConfig) -> EffectiveGaugeMetrics:
    """Compute dual-regime (unstuffed & stuffed) effective gauge preserving C = N / eff_spc."""
    eff_unstuffed_spc = round(gauge.stitches_per_cm * gauge.calibration_factor, 4)
    eff_unstuffed_rpc = round(gauge.rows_per_cm * gauge.calibration_factor, 4)
    stuffing_inflate = float(lookup_yarn_stuffing_inflate(gauge.yarn_name))
    eff_stuffed_spc = round(eff_unstuffed_spc / stuffing_inflate, 4)
    eff_stuffed_rpc = round(eff_unstuffed_rpc / stuffing_inflate, 4)
    return EffectiveGaugeMetrics(
        yarn_name=gauge.yarn_name,
        hook_size_mm=gauge.hook_size_mm,
        stitches_per_cm=gauge.stitches_per_cm,
        rows_per_cm=gauge.rows_per_cm,
        calibration_factor=gauge.calibration_factor,
        stuffing_inflate_factor=round(stuffing_inflate, 4),
        effective_unstuffed_stitches_per_cm=eff_unstuffed_spc,
        effective_unstuffed_rows_per_cm=eff_unstuffed_rpc,
        effective_stuffed_stitches_per_cm=eff_stuffed_spc,
        effective_stuffed_rows_per_cm=eff_stuffed_rpc,
        stitch_width_cm=round(1.0 / max(eff_unstuffed_spc, 1e-6), 4),
        row_height_cm=round(1.0 / max(eff_unstuffed_rpc, 1e-6), 4),
    )


def infer_base_preset_id(
    spec_or_blueprint: PatternSpec | BlueprintImportRequest,
    preset_meta: Optional[dict[str, Any]] = None,
) -> Optional[str]:
    """Infer canonical anatomical preset ID from explicit field, metadata, or title."""
    if preset_meta and preset_meta.get("id"):
        return str(preset_meta["id"])
    explicit = getattr(spec_or_blueprint, "base_preset_id", None)
    if explicit:
        return str(explicit)
    brief = getattr(spec_or_blueprint, "brief", None)
    if brief:
        if brief.doll_fit and brief.doll_fit.doll_preset:
            return brief.doll_fit.doll_preset
        title = (brief.title or "").strip()
        for pid, meta in ANATOMICAL_PRESET_META.items():
            if title == meta["label"] or pid in title:
                return pid
    return None


def compute_body_hash(
    parts: Sequence[PartPattern],
    gauge: GaugeConfig,
    assembly: Sequence[AssemblyStep] = (),
    base_preset_id: Optional[str] = None,
) -> str:
    """Compute a deterministic 16-char SHA-256 short hash sensitive to preset, gauge, rounds & anchors."""
    payload = {
        "schema_version": SCHEMA_VERSION,
        "base_preset_id": base_preset_id,
        "gauge": {
            "yarn_name": gauge.yarn_name,
            "hook_size_mm": round(float(gauge.hook_size_mm), 4),
            "stitches_per_cm": round(float(gauge.stitches_per_cm), 4),
            "rows_per_cm": round(float(gauge.rows_per_cm), 4),
            "target_height_cm": round(float(gauge.target_height_cm), 4),
            "calibration_factor": round(float(gauge.calibration_factor), 4),
        },
        "parts": [
            {
                "part_id": p.part_id,
                "category": p.category.value,
                "quantity": p.quantity,
                "removable": p.removable,
                "profile": {
                    "shape": p.profile.shape.value,
                    "target_height_cm": round(float(p.profile.target_height_cm), 4),
                    "max_diameter_cm": round(float(p.profile.max_diameter_cm), 4),
                    "start_method": p.profile.start_method,
                    "start_stitches": p.profile.start_stitches,
                    "closed_end": p.profile.closed_end,
                    "joined_rounds": p.profile.joined_rounds,
                    "oval_base": p.profile.oval_base,
                    "oval_chain": p.profile.oval_chain,
                    "oval_aspect_ratio": round(float(p.profile.oval_aspect_ratio), 4),
                    "branch_join": p.profile.branch_join,
                },
                "rounds": [
                    [
                        r.round_num,
                        r.is_row,
                        r.loop_mode,
                        r.repeat_count,
                        r.stitches_in_consumed,
                        r.stitches_out,
                        [[op.op, op.count, op.loop_mode] for op in r.operations],
                    ]
                    for r in p.rounds
                ],
            }
            for p in parts
        ],
        "assembly": [
            [
                s.step_num,
                s.source_part_id,
                s.target_part_id,
                s.source_anchor,
                s.target_anchor,
                s.anchor_mode,
                s.join_style,
                s.target_round,
                s.join_stitches,
                s.semantic_zone,
                s.leg_slot,
            ]
            for s in sorted(assembly, key=lambda x: x.step_num)
        ],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _resolve_logical_part_aliases(parts: Sequence[PartPattern]) -> dict[str, list[str]]:
    by_id = {p.part_id: p for p in parts}
    aliases: dict[str, list[str]] = {p.part_id: [p.part_id] for p in parts}
    body = by_id.get("body") or next((p for p in parts if p.category == PartCategory.BODY), None)
    if body and body.profile.branch_join:
        branches = body.profile.branch_join.get("branches") or []
        for branch_id in branches:
            if branch_id in aliases and body.part_id not in aliases[branch_id]:
                aliases[branch_id].append(body.part_id)
    return aliases


def _find_part(parts: Sequence[PartPattern], exact_id: str, fallback_pred=None) -> Optional[PartPattern]:
    for p in parts:
        if p.part_id == exact_id:
            return p
    if fallback_pred is not None:
        for p in parts:
            if fallback_pred(p):
                return p
    return None


def _parse_round_from_step(step: Optional[AssemblyStep], total_rounds: int) -> Optional[int]:
    if not step:
        return None
    if step.target_round and 1 <= step.target_round <= total_rounds:
        return step.target_round
    m = _ROUND_RE.search(step.target_anchor or "")
    if m:
        r = int(m.group(1))
        if 1 <= r <= total_rounds:
            return r
    return None


def _unavailable_cm(reason: str) -> MetricValue:
    return MetricValue(value=None, unit="cm", method="unavailable", source_formula=reason)


def _estimated_cm(value: float, formula: str) -> MetricValue:
    return MetricValue(value=round(float(value), 2), unit="cm", method="estimated", source_formula=formula)


def has_doll_body_structure(parts: Sequence[PartPattern]) -> bool:
    """Return True if parts represent a doll body with at least a compiled torso."""
    body = _find_part(parts, "body", lambda p: p.category == PartCategory.BODY)
    return bool(body and body.rounds)


def extract_body_metrics_and_anchors(
    spec_or_blueprint: PatternSpec | BlueprintImportRequest,
    preset_meta: Optional[dict[str, Any]] = None,
) -> tuple[BodyMetrics, AnchorMap]:
    """Deterministically derive BodyMetrics and AnchorMap from compiled doll parts & assembly."""
    parts = list(spec_or_blueprint.parts)
    gauge = spec_or_blueprint.gauge
    assembly = list(spec_or_blueprint.assembly)
    base_preset_id = infer_base_preset_id(spec_or_blueprint, preset_meta=preset_meta)

    eff_gauge = compute_effective_gauge(gauge)
    eff_spc = eff_gauge.effective_stuffed_stitches_per_cm
    body_hash = compute_body_hash(parts, gauge, assembly=assembly, base_preset_id=base_preset_id)
    aliases = _resolve_logical_part_aliases(parts)

    head = _find_part(parts, "head", lambda p: p.category == PartCategory.HEAD)
    body = _find_part(parts, "body", lambda p: p.category == PartCategory.BODY)
    left_leg = _find_part(
        parts,
        "left_leg",
        lambda p: p.category == PartCategory.LIMB and ("leg" in p.part_id.lower() or "腿" in p.name),
    )
    right_leg = _find_part(
        parts,
        "right_leg",
        lambda p: p.part_id != (left_leg.part_id if left_leg else "")
        and p.category == PartCategory.LIMB
        and ("leg" in p.part_id.lower() or "腿" in p.name),
    )
    left_arm = _find_part(
        parts,
        "left_arm",
        lambda p: p.category == PartCategory.LIMB and ("arm" in p.part_id.lower() or "臂" in p.name),
    )
    right_arm = _find_part(
        parts,
        "right_arm",
        lambda p: p.part_id != (left_arm.part_id if left_arm else "")
        and p.category == PartCategory.LIMB
        and ("arm" in p.part_id.lower() or "臂" in p.name),
    )

    anchors: dict[str, AnchorPoint] = {}

    def _make_anchor(
        part: PartPattern,
        rnd: RoundSpec,
        top_down: bool = False,
        semantic_zone: Optional[str] = None,
        note: str = "",
    ) -> AnchorPoint:
        return AnchorPoint(
            logical_part_id=part.part_id,
            round_index=rnd.round_num,
            stitch_count=rnd.stitches_out,
            y_ratio_hint=_y_ratio(rnd.round_num, len(part.rounds), top_down=top_down),
            part_aliases=list(aliases.get(part.part_id, [part.part_id])),
            semantic_zone=semantic_zone,
            note=note,
        )

    # --- Head anchors: crown, hairline ---
    if head and head.rounds:
        anchors["crown"] = _make_anchor(
            head, head.rounds[0], top_down=True, note="头顶起针中心（MR/R1）"
        )
        upper_end = max(2, len(head.rounds) // 2 + 1)
        upper_rounds = head.rounds[:upper_end]
        upper_max = max(r.stitches_out for r in upper_rounds)
        hairline_threshold = math.ceil(upper_max * 0.85)
        hairline_rnd = next(
            (r for r in upper_rounds if r.stitches_out >= hairline_threshold),
            upper_rounds[-1],
        )
        anchors["hairline"] = _make_anchor(
            head,
            hairline_rnd,
            top_down=True,
            note=f"颅顶至额头过渡圈（上半部首次达到 ≥85% 上颅最大针数 {upper_max}）",
        )

    # --- Body anchors: crotch, hip_line, waist_line, chest_line, shoulder_left/right, neck_base ---
    shoulder_step_left = next(
        (
            s
            for s in assembly
            if s.semantic_zone == "shoulder_left"
            or (left_arm and s.source_part_id == left_arm.part_id)
        ),
        None,
    )
    shoulder_step_right = next(
        (
            s
            for s in assembly
            if s.semantic_zone == "shoulder_right"
            or (right_arm and s.source_part_id == right_arm.part_id)
        ),
        None,
    )

    if body and body.rounds:
        b_rounds = body.rounds
        n_body = len(b_rounds)
        anchors["crotch"] = _make_anchor(
            body, b_rounds[0], top_down=False, note="双腿连钩裆桥合圈起点"
        )
        anchors["neck_base"] = _make_anchor(
            body, b_rounds[-1], top_down=False, note="颈根顶圈（与头部下颌对接）"
        )

        lower_slice = b_rounds[: max(1, int(n_body * 0.45))] or b_rounds
        hip_max = max(r.stitches_out for r in lower_slice)
        hip_rnd = _midpoint_candidate(lower_slice, lambda r: r.stitches_out == hip_max)
        anchors["hip_line"] = _make_anchor(
            body, hip_rnd, top_down=False, note="下躯干最大围度中点（臀围线）"
        )

        mid_start = min(n_body - 1, max(0, int(n_body * 0.35)))
        mid_end = max(mid_start + 1, min(n_body, max(1, int(n_body * 0.72))))
        mid_slice = b_rounds[mid_start:mid_end] or b_rounds
        waist_min = min(r.stitches_out for r in mid_slice)
        waist_rnd = _midpoint_candidate(mid_slice, lambda r: r.stitches_out == waist_min)
        anchors["waist_line"] = _make_anchor(
            body, waist_rnd, top_down=False, note="中躯干最细收腰中点（腰围线）"
        )

        waist_pos = waist_rnd.round_num - 1
        upper_start = min(n_body - 1, waist_pos + 1)
        upper_end = max(upper_start + 1, min(n_body, n_body - 2))
        upper_slice = b_rounds[upper_start:upper_end] or b_rounds[upper_start:] or b_rounds
        chest_max = max(r.stitches_out for r in upper_slice)
        chest_rnd = _midpoint_candidate(upper_slice, lambda r: r.stitches_out == chest_max)
        anchors["chest_line"] = _make_anchor(
            body, chest_rnd, top_down=False, note="腰线上方最大围度中点（胸围线）"
        )

        fallback_shoulder_idx = next(
            (
                r.round_num
                for r in b_rounds[chest_rnd.round_num :]
                if r.stitches_out < chest_rnd.stitches_out
            ),
            max(1, min(n_body, round(n_body * 0.75))),
        )
        sh_left_num = _parse_round_from_step(shoulder_step_left, n_body) or fallback_shoulder_idx
        sh_right_num = _parse_round_from_step(shoulder_step_right, n_body) or sh_left_num
        sh_left_rnd = b_rounds[sh_left_num - 1]
        sh_right_rnd = b_rounds[sh_right_num - 1]
        anchors["shoulder_left"] = _make_anchor(
            body,
            sh_left_rnd,
            top_down=False,
            semantic_zone="shoulder_left",
            note="左肩织入/衔接位（直接派生自装配步或肩部收针圈）",
        )
        anchors["shoulder_right"] = _make_anchor(
            body,
            sh_right_rnd,
            top_down=False,
            semantic_zone="shoulder_right",
            note="右肩织入/衔接位（直接派生自装配步或肩部收针圈）",
        )

    # --- Leg anchors: sole_center_left/right, ankle_left/right ---
    for side, leg_part in (("left", left_leg), ("right", right_leg)):
        if leg_part and leg_part.rounds:
            l_rounds = leg_part.rounds
            n_leg = len(l_rounds)
            anchors[f"sole_center_{side}"] = _make_anchor(
                leg_part,
                l_rounds[0],
                top_down=False,
                note="椭圆足底起针中心（R1）",
            )
            blo_idx = next((i for i, r in enumerate(l_rounds) if r.loop_mode.upper() == "BLO"), None)
            if blo_idx is not None and blo_idx + 1 < n_leg:
                ankle_start = blo_idx + 1
            else:
                ankle_start = min(n_leg - 1, max(1, int(n_leg * 0.22))) if n_leg > 1 else 0
            ankle_end = min(n_leg, max(ankle_start + 1, int(math.ceil(n_leg * 0.50))))
            ankle_slice = l_rounds[ankle_start:ankle_end] or l_rounds
            ankle_min = min(r.stitches_out for r in ankle_slice)
            ankle_rnd = _midpoint_candidate(ankle_slice, lambda r: r.stitches_out == ankle_min)
            anchors[f"ankle_{side}"] = _make_anchor(
                leg_part,
                ankle_rnd,
                top_down=False,
                note="足底折角上方最细脚踝中点",
            )

    # --- BodyMetrics (12 core dimensions) ---
    def _circ_metric(stitches: int, label: str) -> MetricValue:
        return _estimated_cm(
            stitches / eff_spc,
            f"{label} ({stitches} sts) / effective_stuffed_spc ({eff_spc} sts/cm)",
        )

    # 1. total_height
    if head and head.rounds and body and body.rounds and left_leg and left_leg.rounds:
        leg_h = estimate_inflated_dimensions_cm(left_leg, gauge)["inflated_length_cm"]
        body_h = estimate_inflated_dimensions_cm(body, gauge)["inflated_length_cm"]
        head_h = estimate_inflated_dimensions_cm(head, gauge)["inflated_length_cm"]
        head_step = next((s for s in assembly if s.source_part_id == head.part_id), None)
        neck_embed = abs(float(head_step.offset_cm)) if (head_step and head_step.offset_cm is not None) else 0.35
        total_height = _estimated_cm(
            leg_h + body_h + head_h - neck_embed,
            f"inflated_length(left_leg={leg_h}) + inflated_length(body={body_h}) + inflated_length(head={head_h}) - neck_embed({neck_embed})",
        )
    else:
        total_height = _unavailable_cm("missing required parts (head/body/left_leg) for total_height")

    # 2. head_circ
    if head and head.rounds:
        head_max_st = max(r.stitches_out for r in head.rounds)
        head_circ = _circ_metric(head_max_st, "head_max_st")
    else:
        head_circ = _unavailable_cm("missing part: head")

    # 3-6. neck_circ, chest_circ, waist_circ, hip_circ
    neck_circ = (
        _circ_metric(anchors["neck_base"].stitch_count, "neck_base_st")
        if "neck_base" in anchors
        else _unavailable_cm("missing anchor: neck_base")
    )
    chest_circ = (
        _circ_metric(anchors["chest_line"].stitch_count, "chest_line_st")
        if "chest_line" in anchors
        else _unavailable_cm("missing anchor: chest_line")
    )
    waist_circ = (
        _circ_metric(anchors["waist_line"].stitch_count, "waist_line_st")
        if "waist_line" in anchors
        else _unavailable_cm("missing anchor: waist_line")
    )
    hip_circ = (
        _circ_metric(anchors["hip_line"].stitch_count, "hip_line_st")
        if "hip_line" in anchors
        else _unavailable_cm("missing anchor: hip_line")
    )

    # 7-8. arm_max_circ, wrist_circ
    arm_ref = left_arm or right_arm
    if arm_ref and arm_ref.rounds:
        arm_max_st = max(r.stitches_out for r in arm_ref.rounds)
        arm_max_circ = _circ_metric(arm_max_st, "arm_max_st")
        wrist_slice = arm_ref.rounds[min(2, len(arm_ref.rounds) - 1) : max(3, int(len(arm_ref.rounds) * 0.65))]
        wrist_st = min(r.stitches_out for r in wrist_slice) if wrist_slice else arm_ref.rounds[-1].stitches_out
        wrist_circ = _circ_metric(wrist_st, "wrist_min_st")
    else:
        arm_max_circ = _unavailable_cm("missing part: left_arm/right_arm")
        wrist_circ = _unavailable_cm("missing part: left_arm/right_arm")

    # 9. shoulder_span
    if "shoulder_left" in anchors and arm_max_circ.value is not None:
        sh_circ = anchors["shoulder_left"].stitch_count / eff_spc
        torso_sh_diam = sh_circ / math.pi
        arm_diam = arm_max_circ.value / math.pi
        join_style = shoulder_step_left.join_style if shoulder_step_left else "flat_double"
        arm_contrib_factor = 1.0 if join_style == "sleeve_wrap" else 0.75
        shoulder_span = _estimated_cm(
            torso_sh_diam + arm_contrib_factor * arm_diam,
            f"shoulder_diam({torso_sh_diam:.2f}) + {arm_contrib_factor}*arm_diam({arm_diam:.2f}) [join_style={join_style}]",
        )
    else:
        shoulder_span = _unavailable_cm("missing shoulder anchor or arm part for shoulder_span")

    # 10-12. foot_length, foot_width, heel_instep_diag_circ
    leg_ref = left_leg or right_leg
    if leg_ref and leg_ref.rounds:
        blo_rnd = next((r for r in leg_ref.rounds if r.loop_mode.upper() == "BLO"), None)
        sole_rnd = blo_rnd or max(leg_ref.rounds[: min(3, len(leg_ref.rounds))], key=lambda r: r.stitches_out)
        sole_circ = sole_rnd.stitches_out / eff_spc
        if leg_ref.profile.oval_base and leg_ref.profile.oval_base.get("aspectRatio"):
            aspect = float(leg_ref.profile.oval_base["aspectRatio"])
        else:
            aspect = float(leg_ref.profile.oval_aspect_ratio or 1.0)
        f_len, f_wid = _ellipse_axes_from_perimeter(sole_circ, aspect)
        foot_length = _estimated_cm(
            f_len,
            f"ellipse_major_axis(sole_R{sole_rnd.round_num}={sole_rnd.stitches_out}sts, circ={sole_circ:.2f}cm, aspect={aspect})",
        )
        foot_width = _estimated_cm(
            f_wid,
            f"ellipse_minor_axis(sole_R{sole_rnd.round_num}={sole_rnd.stitches_out}sts, circ={sole_circ:.2f}cm, aspect={aspect})",
        )
        ankle_anchor = anchors.get("ankle_left") or anchors.get("ankle_right")
        if ankle_anchor:
            ankle_circ = ankle_anchor.stitch_count / eff_spc
            ankle_diam = ankle_circ / math.pi
            a_diag = 0.5 * math.hypot(0.85 * f_len, ankle_diam)
            b_diag = 0.25 * (f_wid + ankle_diam)
            diag_circ = _ramanujan_ellipse_perimeter(a_diag, b_diag)
            heel_instep_diag_circ = _estimated_cm(
                diag_circ,
                f"ramanujan_ellipse(a=0.5*hypot(0.85*foot_len, ankle_diam={ankle_diam:.2f}), b=0.25*(foot_wid+ankle_diam))",
            )
        else:
            heel_instep_diag_circ = _unavailable_cm("missing ankle anchor for heel_instep_diag_circ")
    else:
        foot_length = _unavailable_cm("missing part: left_leg/right_leg")
        foot_width = _unavailable_cm("missing part: left_leg/right_leg")
        heel_instep_diag_circ = _unavailable_cm("missing part: left_leg/right_leg")

    body_metrics = BodyMetrics(
        schema_version=SCHEMA_VERSION,
        body_hash=body_hash,
        base_preset_id=base_preset_id,
        gauge=eff_gauge,
        total_height=total_height,
        head_circ=head_circ,
        neck_circ=neck_circ,
        shoulder_span=shoulder_span,
        chest_circ=chest_circ,
        waist_circ=waist_circ,
        hip_circ=hip_circ,
        arm_max_circ=arm_max_circ,
        wrist_circ=wrist_circ,
        foot_length=foot_length,
        foot_width=foot_width,
        heel_instep_diag_circ=heel_instep_diag_circ,
    )
    anchor_map = AnchorMap(
        schema_version=SCHEMA_VERSION,
        body_hash=body_hash,
        base_preset_id=base_preset_id,
        logical_part_aliases=aliases,
        anchors=anchors,
    )
    return body_metrics, anchor_map


def build_studio_fit_extension(
    spec_or_blueprint: PatternSpec | BlueprintImportRequest,
    preset_meta: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Build camelCase read-only extensions.studioFit payload for .cro3d v1.0.0 export."""
    if not has_doll_body_structure(spec_or_blueprint.parts):
        return None
    body_metrics, anchor_map = extract_body_metrics_and_anchors(
        spec_or_blueprint, preset_meta=preset_meta
    )
    bundle = StudioFitBundle(
        schema_version=SCHEMA_VERSION,
        body_hash=body_metrics.body_hash,
        base_preset_id=body_metrics.base_preset_id,
        body_metrics=body_metrics,
        anchor_map=anchor_map,
    )
    return {
        "schemaVersion": bundle.schema_version,
        "bodyHash": bundle.body_hash,
        "basePresetId": bundle.base_preset_id,
        "bodyMetrics": bundle.body_metrics.model_dump(),
        "anchorMap": bundle.anchor_map.model_dump(),
    }
