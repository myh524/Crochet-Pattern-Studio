"""Deterministic Stitch Math & Gauge Engine for Crochet Pattern Studio.

Provides pure, deterministic crochet geometry, gauge calibration, contour keyframe
generation, round-by-round stitch decomposition with staggered increases/decreases,
CN/US notation formatting, and 3D radius/elevation profile computation.
No LLM calls are made anywhere in this module.
"""
from __future__ import annotations

import math
import re
from typing import Optional

from backend.app.config import lookup_yarn_stuffing_inflate
from backend.app.schemas.dsl import (
    AsymmetricDirective,
    ContourKeyframe,
    FlatContourSpec,
    FreeformSculptSpec,
    GaugeConfig,
    HairStrandGroup,
    HairWigSpec,
    JoinedTubesSpec,
    MultiBranchSpec,
    NotationSystem,
    PartCategory,
    PartPattern,
    PartProfile,
    PleatedSkirtSpec,
    PolyhedronBoxSpec,
    ProfileStation,
    RaglanTopSpec,
    RolledRibbonSpec,
    RoundSpec,
    ShapePrimitive,
    ShoeBootSpec,
    StitchOperation,
)

# Exact stitch input/output consumption table: op -> (stitches_in_consumed, stitches_out)
STITCH_IO: dict[str, tuple[int, int]] = {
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
    # v3 立体花样针法（枣形针 / 爆米花针 / 泡芙针：1 进 1 出，饱满外凸）
    "BO": (1, 1),
    "PC": (1, 1),
    "PUFF": (1, 1),
}

# 各针法相对短针(X=1.0)的实际毛线消耗倍率（用于精确估算枣形针/长针用线克数）
STITCH_YARN_WEIGHT: dict[str, float] = {
    "X": 1.0,
    "V": 1.9,
    "A": 1.15,
    "W": 2.75,
    "M": 1.35,
    "T": 1.45,
    "TV": 2.7,
    "TA": 1.65,
    "F": 1.9,
    "FV": 3.5,
    "FA": 2.1,
    "SL": 0.55,
    "CH": 0.7,
    "SKIP": 0.0,
    "BO": 2.65,
    "PC": 2.85,
    "PUFF": 2.65,
}

BASE_STITCH_FAMILIES: dict[str, tuple[str, str, str]] = {
    "X": ("X", "V", "A"),
    "T": ("T", "TV", "TA"),
    "F": ("F", "FV", "FA"),
}

BASE_STITCH_OPS: frozenset[str] = frozenset({"X", "T", "F"})
SHAPING_STITCH_OPS: frozenset[str] = frozenset({"V", "A", "TV", "TA", "FV", "FA", "W", "M"})

CN_OP_LABELS: dict[str, str] = {
    "X": "X",
    "V": "V",
    "A": "A",
    "T": "T",
    "TV": "TV",
    "TA": "TA",
    "F": "F",
    "FV": "FV",
    "FA": "FA",
    "W": "W",
    "M": "M",
    "CH": "CH",
    "SL": "SL",
    "SKIP": "空",
    "BO": "BO(枣形针)",
    "PC": "PC(爆米花针)",
    "PUFF": "PUFF(泡芙针)",
}

US_OP_LABELS: dict[str, str] = {
    "X": "sc",
    "V": "inc",
    "A": "dec",
    "T": "hdc",
    "TV": "hdc inc",
    "TA": "hdc dec",
    "F": "dc",
    "FV": "dc inc",
    "FA": "dc dec",
    "W": "3-sc inc",
    "M": "sc3tog",
    "CH": "ch",
    "SL": "sl st",
    "SKIP": "sk",
    "BO": "bobble",
    "PC": "popcorn",
    "PUFF": "puff",
}

FLAT_SHAPES: frozenset[ShapePrimitive] = frozenset(
    {ShapePrimitive.GARMENT_FLAT, ShapePrimitive.STRAP}
)

SPIRAL_JOG_TIP = (
    "螺旋换色提示：在上一圈最后1针未完成时换新色，并在新色第1针使用隐形换色或引拔过渡，以减轻螺旋错层(jog)"
)


def op_in(op: str) -> int:
    """Return input stitches consumed by one occurrence of stitch operation `op`."""
    key = op.upper()
    if key not in STITCH_IO:
        raise ValueError(f"Unsupported stitch operation: {op}")
    return STITCH_IO[key][0]


def op_out(op: str) -> int:
    """Return output stitches produced by one occurrence of stitch operation `op`."""
    key = op.upper()
    if key not in STITCH_IO:
        raise ValueError(f"Unsupported stitch operation: {op}")
    return STITCH_IO[key][1]


def compute_operations_io(
    operations: list[StitchOperation], repeat_count: int = 1
) -> tuple[int, int]:
    """Return exact `(stitches_in_consumed, stitches_out)` for a round's operations."""
    total_in = sum(op_in(item.op) * item.count for item in operations) * repeat_count
    total_out = sum(op_out(item.op) * item.count for item in operations) * repeat_count
    return total_in, total_out


def cm_to_stitches(cm: float, gauge: GaugeConfig) -> int:
    """Convert horizontal length/width in cm to stitch count using calibrated gauge."""
    if cm <= 0:
        return 0
    effective_spc = gauge.stitches_per_cm * gauge.calibration_factor
    return max(1, int(round(cm * effective_spc)))


def cm_to_rows(cm: float, gauge: GaugeConfig) -> int:
    """Convert vertical height in cm to row/round count using calibrated gauge."""
    if cm <= 0:
        return 0
    effective_rpc = gauge.rows_per_cm * gauge.calibration_factor
    return max(1, int(round(cm * effective_rpc)))


def _round_to_multiple_of_6(value: float, min_stitches: int = 6) -> int:
    return max(min_stitches, int(round(value / 6.0)) * 6)


def _rim_stitches(diameter_cm: float, gauge: GaugeConfig) -> int:
    """An open rim can end between complete six-increase disk rounds."""
    return max(6, cm_to_stitches(math.pi * diameter_cm, gauge))


def diameter_to_max_stitches(diameter_cm: float, gauge: GaugeConfig) -> int:
    """Convert circular diameter (cm) to max stitch count (multiple of 6, min 6)."""
    if diameter_cm <= 0:
        return 6
    circumference_cm = math.pi * diameter_cm
    raw_stitches = circumference_cm * gauge.stitches_per_cm * gauge.calibration_factor
    return _round_to_multiple_of_6(raw_stitches, min_stitches=6)


def calibrate_gauge_from_measurement(
    gauge: GaugeConfig,
    target_height_cm: float,
    measured_height_cm: float,
) -> GaugeConfig:
    """Update gauge calibration_factor from a real test-crochet height measurement.

    If `measured_height_cm > target_height_cm`, actual stitches/rows are larger than
    assumed, so effective density (stitches_per_cm / rows_per_cm) is lower ->
    `calibration_factor` scales by `target_height_cm / measured_height_cm` and is
    clamped to [0.6, 1.6].
    """
    if target_height_cm <= 0 or measured_height_cm <= 0:
        raise ValueError("target_height_cm and measured_height_cm must be positive.")
    ratio = target_height_cm / measured_height_cm
    updated_factor = max(0.6, min(1.6, round(gauge.calibration_factor * ratio, 4)))
    return gauge.model_copy(update={"calibration_factor": updated_factor})


def scale_part_profile(part: PartPattern, scale_factor: float) -> PartPattern:
    """Return a deep copy of `part` with diameter and keyframe stitch targets scaled."""
    if scale_factor <= 0:
        raise ValueError("scale_factor must be positive.")

    profile = part.profile
    new_max_diam = max(0.5, round(profile.max_diameter_cm * scale_factor, 2))
    new_open_diam: Optional[float] = None
    if profile.open_end_diameter_cm is not None:
        new_open_diam = max(0.4, round(profile.open_end_diameter_cm * scale_factor, 2))

    new_keyframes: list[ContourKeyframe] = []
    for kf in profile.keyframes:
        is_mr_apex = (
            kf.round_index == 1
            and profile.start_method.upper() == "MR"
            and profile.shape not in FLAT_SHAPES
            and kf.target_stitches == profile.start_stitches
            and kf.target_stitches <= 8
        )
        if is_mr_apex:
            scaled_st = kf.target_stitches
        else:
            min_st = 3 if profile.shape in FLAT_SHAPES else 6
            scaled_st = max(min_st, int(round(kf.target_stitches * scale_factor)))
        new_keyframes.append(kf.model_copy(update={"target_stitches": scaled_st}))

    new_start_st = profile.start_stitches
    if profile.start_method.upper() == "CH" or profile.shape in FLAT_SHAPES:
        new_start_st = max(4, min(120, int(round(profile.start_stitches * scale_factor))))

    updated_profile = profile.model_copy(
        deep=True,
        update={
            "max_diameter_cm": new_max_diam,
            "open_end_diameter_cm": new_open_diam,
            "start_stitches": new_start_st,
            "keyframes": new_keyframes,
        },
    )
    return part.model_copy(deep=True, update={"profile": updated_profile})


def _finalize_keyframes(
    raw_points: list[tuple[int, int, str]],
    primary_color: str,
) -> list[ContourKeyframe]:
    """Deduplicate and enforce strictly increasing round indices on default keyframes."""
    dedup: dict[int, tuple[int, str]] = {}
    for round_idx, target_st, note in raw_points:
        r = max(1, int(round_idx))
        st = max(3, int(target_st))
        dedup[r] = (st, note)

    sorted_rounds = sorted(dedup.keys())
    keyframes: list[ContourKeyframe] = []
    for idx, r in enumerate(sorted_rounds):
        st, note = dedup[r]
        keyframes.append(
            ContourKeyframe(
                round_index=r,
                target_stitches=st,
                stitch_type="X",
                loop_mode="BOTH",
                color=primary_color if idx == 0 else None,
                note=note,
            )
        )
    return keyframes


def build_default_keyframes(
    profile: PartProfile,
    gauge: GaugeConfig,
) -> list[ContourKeyframe]:
    """Generate deterministic default contour keyframes for any ShapePrimitive."""
    shape = profile.shape
    color = profile.primary_color
    start_st = profile.start_stitches
    is_ch = profile.start_method.upper() == "CH" or shape in FLAT_SHAPES

    base_rows = max(3, cm_to_rows(profile.target_height_cm, gauge))
    max_st = (_rim_stitches if is_ch else diameter_to_max_stitches)(profile.max_diameter_cm, gauge)
    open_st: Optional[int] = (
        _rim_stitches(profile.open_end_diameter_cm, gauge)
        if profile.open_end_diameter_cm is not None
        else None
    )

    if shape == ShapePrimitive.SPHERE:
        inc_steps = max(0, (max_st - start_st) // 6)
        end_st = 6 if profile.closed_end else (open_st or _round_to_multiple_of_6(max_st * 0.5))
        dec_steps = max(0, (max_st - end_st) // 6)
        total_r = max(base_rows, 1 + inc_steps + dec_steps + 1)
        r_peak_start = min(total_r - dec_steps, max(1, 1 + inc_steps))
        r_peak_end = max(r_peak_start, total_r - dec_steps)
        points = [(1, start_st, "球体起针")]
        if r_peak_start > 1:
            points.append((r_peak_start, max_st, "达到最大周长"))
        if r_peak_end > r_peak_start:
            points.append((r_peak_end, max_st, "等针过渡段结束"))
        points.append((total_r, end_st, "收口结束" if profile.closed_end else "开口结束"))
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.ELLIPSOID:
        inc_steps = max(0, (max_st - start_st) // 6)
        end_st = 6 if profile.closed_end else (open_st or _round_to_multiple_of_6(max_st * 0.5))
        dec_steps = max(0, (max_st - end_st) // 6)
        total_r = max(base_rows, 1 + inc_steps + dec_steps + 2)
        r_inc = max(1 + inc_steps, int(round(total_r * 0.30)))
        r_dec_start = min(total_r - dec_steps, max(r_inc + 1, int(round(total_r * 0.70))))
        r_inc = min(r_inc, r_dec_start)
        points = [(1, start_st, "椭球起针")]
        if r_inc > 1:
            points.append((r_inc, max_st, "椭球腰身开始"))
        if r_dec_start > r_inc:
            points.append((r_dec_start, max_st, "椭球腰身结束"))
        points.append((total_r, end_st, "椭球收尾"))
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.PEAR:
        inc_steps = max(0, (max_st - start_st) // 6)
        upper_st = _round_to_multiple_of_6(max_st * 0.72, min_stitches=6)
        end_st = 6 if profile.closed_end else (open_st or _round_to_multiple_of_6(max_st * 0.5))
        dec_to_end = max(0, (max_st - end_st) // 6)
        total_r = max(base_rows, 1 + inc_steps + dec_to_end + 3)
        r_belly_start = max(2, min(1 + inc_steps, int(round(total_r * 0.28))))
        r_belly_end = max(r_belly_start + 1, int(round(total_r * 0.48)))
        r_shoulder = max(r_belly_end + 1, int(round(total_r * 0.78)))
        r_shoulder = min(r_shoulder, total_r - 1)
        r_belly_end = min(r_belly_end, r_shoulder - 1) if r_shoulder > r_belly_start + 1 else r_belly_start
        points = [
            (1, start_st, "梨形底部起针"),
            (r_belly_start, max_st, "梨形饱满下腹开始"),
            (r_belly_end, max_st, "开始向上收腰"),
            (r_shoulder, max(end_st, upper_st), "肩颈过渡"),
            (total_r, end_st, "梨形顶部结束"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.CYLINDER:
        if is_ch:
            c_start = start_st if "start_stitches" in profile.model_fields_set else max_st
            end_st = 6 if profile.closed_end else (open_st or c_start)
            dec_steps = max(0, (c_start - end_st) // 6)
            total_r = max(base_rows, 2 + dec_steps)
            points = [(1, c_start, "圆柱锁针起针")]
            if profile.closed_end and total_r - dec_steps > 1:
                points.append((total_r - dec_steps, c_start, "圆柱直筒段结束"))
            points.append((total_r, end_st, "圆柱收尾"))
            return _finalize_keyframes(points, color)
        inc_steps = max(0, (max_st - start_st) // 6)
        end_st = 6 if profile.closed_end else (open_st or max_st)
        dec_steps = max(0, (max_st - end_st) // 6)
        total_r = max(base_rows, 1 + inc_steps + dec_steps + 2)
        r_base = max(1, 1 + inc_steps)
        r_top_start = max(r_base, total_r - dec_steps)
        points = [(1, start_st, "圆柱底面起针")]
        if r_base > 1:
            points.append((r_base, max_st, "底面完成转入筒身"))
        if r_top_start > r_base:
            points.append((r_top_start, max_st, "直筒段结束"))
        points.append((total_r, end_st, "圆柱结束"))
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.CONE:
        base_end = open_st or max_st
        if profile.closed_end:
            inc_steps = max(1, (max_st - start_st) // 6)
            dec_steps = max(1, (max_st - 6) // 6)
            total_r = max(base_rows, 1 + inc_steps + dec_steps + 1)
            r_wide = max(1 + inc_steps, total_r - dec_steps)
            r_mid = max(2, (1 + r_wide) // 2)
            mid_st = _round_to_multiple_of_6((start_st + max_st) / 2.0)
            points = [
                (1, start_st, "圆锥尖端起针"),
                (r_mid, mid_st, "圆锥渐宽中段"),
                (r_wide, max_st, "圆锥最宽处"),
                (total_r, 6, "圆锥底端收口"),
            ]
        else:
            inc_steps = max(1, (base_end - start_st) // 6)
            total_r = max(base_rows, 1 + inc_steps)
            r_mid = max(2, (1 + total_r) // 2)
            mid_st = _round_to_multiple_of_6((start_st + base_end) / 2.0)
            points = [
                (1, start_st, "圆锥尖端起针"),
                (r_mid, mid_st, "圆锥渐宽中段"),
                (total_r, base_end, "圆锥底口"),
            ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.OVAL_FLAT:
        if is_ch:
            ch_st = (
                start_st
                if start_st > 6
                else max(4, min(max_st, cm_to_stitches(profile.target_height_cm * 0.45, gauge)))
            )
            r2_st = min(max(ch_st * 2, ch_st), max(max_st, ch_st * 2))
            end_st = max(r2_st, max_st)
            inc_after = max(0, (end_st - r2_st) // 6)
            total_r = max(3, min(base_rows, 2 + inc_after + 2) if base_rows > 2 + inc_after + 2 else max(base_rows, 2 + inc_after))
            points = [
                (1, ch_st, "椭圆起针锁针链"),
                (2, r2_st, "沿锁针双侧绕钩成椭圆"),
                (total_r, end_st, "椭圆片外缘完成"),
            ]
            return _finalize_keyframes(points, color)
        inc_steps = max(1, (max_st - start_st) // 6)
        total_r = max(3, max(base_rows, 1 + inc_steps))
        points = [
            (1, start_st, "扁圆片起针"),
            (total_r, max_st, "扁圆片完成"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.TUBE_CURVED:
        if is_ch:
            c_start = start_st if "start_stitches" in profile.model_fields_set else max_st
            end_st = 6 if profile.closed_end else (open_st or c_start)
            total_r = max(base_rows, 5)
            r_bend = max(2, total_r // 2)
            points = [
                (1, c_start, "弯曲管起针"),
                (r_bend, c_start, "弯曲转折段，可配合引拔或定型条塑造弧度"),
                (total_r, end_st, "弯曲管结束"),
            ]
            return _finalize_keyframes(points, color)
        inc_steps = max(0, (max_st - start_st) // 6)
        end_st = 6 if profile.closed_end else (open_st or max_st)
        dec_steps = max(0, (max_st - end_st) // 6)
        total_r = max(base_rows, 1 + inc_steps + dec_steps + 3)
        r_body_start = max(1, 1 + inc_steps)
        r_bend = max(r_body_start + 1, (r_body_start + total_r - dec_steps) // 2)
        r_bend = min(r_bend, max(r_body_start + 1, total_r - dec_steps))
        points = [(1, start_st, "弯曲管起针")]
        if r_body_start > 1:
            points.append((r_body_start, max_st, "进入管身"))
        points.append((r_bend, max_st, "弯曲转折段，可配合引拔或定型条塑造弧度"))
        if total_r - dec_steps > r_bend:
            points.append((total_r - dec_steps, max_st, "弯管直段结束"))
        points.append((total_r, end_st, "弯曲管收尾"))
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.GARMENT_TUBE:
        if is_ch:
            top_st = (
                open_st
                if open_st is not None
                else (start_st if "start_stitches" in profile.model_fields_set else max_st)
            )
            hem_st = max_st
            total_r = max(base_rows, 4)
            r_mid = max(2, total_r // 2)
            mid_st = round((top_st + hem_st) / 2.0)
            points = [
                (1, top_st, "衣物领口/腰口起针"),
                (r_mid, mid_st, "衣身中段"),
                (total_r, hem_st, "衣物下摆结束"),
            ]
            return _finalize_keyframes(points, color)
        inc_steps = max(0, (max_st - start_st) // 6)
        hem_st = 6 if profile.closed_end else (open_st or max_st)
        dec_steps = max(0, (max_st - hem_st) // 6)
        total_r = max(base_rows, 1 + inc_steps + dec_steps + 2)
        r_crown = max(1, 1 + inc_steps)
        r_hem_start = max(r_crown, total_r - dec_steps)
        points = [(1, start_st, "帽顶/衣物起针")]
        if r_crown > 1:
            points.append((r_crown, max_st, "帽顶/胸围加针完成"))
        if r_hem_start > r_crown:
            points.append((r_hem_start, max_st, "直筒衣身/帽身"))
        points.append((total_r, hem_st, "衣物边缘结束"))
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.GARMENT_FLAT:
        width_st = max(4, cm_to_stitches(profile.max_diameter_cm, gauge))
        end_st = (
            max(4, cm_to_stitches(profile.open_end_diameter_cm, gauge))
            if profile.open_end_diameter_cm is not None
            else width_st
        )
        total_r = max(base_rows, 3)
        points = [
            (1, width_st, "片钩衣物起针锁针行"),
            (total_r, end_st, "片钩衣物收尾行"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.STRAP:
        width_st = max(3, cm_to_stitches(profile.max_diameter_cm, gauge))
        total_r = max(base_rows, 3)
        points = [
            (1, width_st, "织带起针锁针行"),
            (total_r, width_st, "织带结束行"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.HAIR_WIG:
        spec, cap_max = _resolve_hair_wig_spec(profile, gauge)
        inc_rounds = max(1, math.ceil((cap_max - 6) / 6.0))
        r_cap_inc = 1 + inc_rounds
        r_cap_end = r_cap_inc + spec.cap_rounds_after_inc
        r_rim = r_cap_end + 1
        points = [
            (1, 6, "假发帽顶环起"),
            (r_cap_inc, cap_max, "假发帽顶加针完成"),
        ]
        if spec.cap_rounds_after_inc > 0:
            points.append((r_cap_end, cap_max, "假发帽身平钩完成"))
        points.append((r_rim, cap_max, "沿帽底边分片钩织发片"))
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.JOINED_TUBES:
        spec = _resolve_joined_tubes_spec(profile, gauge)
        joined_total = 2 * spec.leg_end_stitches + 2 * spec.bridge_chains
        end_st = (
            spec.waist_taper_stitches
            if spec.waist_taper_stitches is not None
            else (open_st if open_st is not None else joined_total)
        )
        total_r = 1 + spec.upper_rounds
        points = [
            (1, joined_total, "双腿锁针桥接合并首圈"),
            (total_r, end_st, "连体躯干/背带裤完成"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.RAGLAN_TOP:
        spec = _resolve_raglan_top_spec(profile, gauge)
        yoke_end_r = 1 + spec.yoke_increase_rounds
        yoke_end_st = spec.neck_stitches + 8 * spec.yoke_increase_rounds
        _, _, _, _, body_st, _ = _compute_raglan_split_counts(spec)
        split_r = yoke_end_r + 1
        total_r = split_r + spec.body_rounds
        points = [
            (1, spec.neck_stitches, "领口锁针起针"),
            (yoke_end_r, yoke_end_st, "插肩育克四角加针完成"),
            (split_r, body_st, "分袖形成腋下袖笼"),
            (total_r, body_st, "衣身下摆完成"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.PLEATED_SKIRT:
        spec = _resolve_pleated_skirt_spec(profile, gauge)
        target_hem = int(round(spec.waist_stitches * spec.pleat_multiplier))
        r_expand_end = 3 if target_hem <= spec.waist_stitches * 2 else 4
        total_r = r_expand_end + spec.skirt_rounds
        points = [
            (1, spec.waist_stitches, "裙腰锁针起针"),
            (2, spec.waist_stitches, "腰头短针加固"),
            (r_expand_end, target_hem, "百褶放量加针完成"),
            (total_r, target_hem, "裙摆完成"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.SHOE_BOOT:
        spec = _resolve_shoe_boot_spec(profile, gauge)
        r1_out = 2 * spec.sole_chain + 2
        sole_end_st = r1_out + 6 * (spec.sole_rounds - 1)
        r_blo = spec.sole_rounds + 1
        cuff_st = sole_end_st
        for step_idx in range(spec.toe_decrease_rounds):
            cuff_st -= _compute_shoe_toe_decs(cuff_st, step_idx, spec.toe_decrease_rounds)
        r_toe_end = r_blo + spec.toe_decrease_rounds
        r_cuff_end = r_toe_end + spec.cuff_rounds
        points = [
            (1, r1_out, "椭圆鞋底锁针绕钩起针"),
            (spec.sole_rounds, sole_end_st, "鞋底两端加针完成"),
            (r_blo, sole_end_st, "鞋底内半针(BLO)折角立边"),
            (r_toe_end, cuff_st, "鞋头集中减针塑形完成"),
            (r_cuff_end, cuff_st, "鞋帮/靴筒完成"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.FREEFORM_SCULPT:
        spec = profile.freeform_sculpt
        if spec and spec.stations:
            sorted_st = sorted(spec.stations, key=lambda s: s.round_index)
            points = [
                (s.round_index, s.target_stitches, s.note or "自由截面雕塑控制点")
                for s in sorted_st
            ]
            return _finalize_keyframes(points, color)
        # Fallback continuous dome/teardrop silhouette if stations were omitted
        total_r = max(base_rows, 10)
        peak_r = max(3, int(round(total_r * 0.55)))
        end_st = 6 if profile.closed_end else (open_st or max(12, max_st // 2))
        points = [
            (1, start_st, "自由雕塑起针"),
            (peak_r, max_st, "最大拱背截面向心过渡"),
            (total_r, end_st, "自由雕塑收尾"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.MULTI_BRANCH:
        spec = profile.multi_branch or MultiBranchSpec()
        r1 = spec.branch_count * spec.branch_stitches + max(0, (spec.branch_count - 1) * 2 * spec.bridge_chains)
        points = [
            (1, max(6, r1), "多分支锁针桥接合并"),
            (1 + spec.post_merge_rounds, max(6, min(r1, spec.end_stitches)), "分叉主干收尾"),
        ]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.FLAT_CONTOUR:
        spec = profile.flat_contour or FlatContourSpec(row_widths=[4, 6, 8, 10, 8, 6, 4])
        widths = [max(3, int(w)) for w in (spec.row_widths or [4, 6, 8, 6, 4])]
        points = [(idx + 1, w, "2D轮廓片行宽") for idx, w in enumerate(widths)]
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.POLYHEDRON_BOX:
        spec = profile.polyhedron_box or PolyhedronBoxSpec()
        r1 = max(6, spec.sides * 2)
        inc_per = 2 if (spec.corner_op or "W").upper() == "W" else 1
        base_end = r1 + spec.sides * inc_per * max(0, spec.base_rounds - 1)
        points = [
            (1, r1, f"{spec.sides}边形环起"),
            (spec.base_rounds, base_end, "底面转角扩展完成"),
        ]
        if spec.wall_rounds > 0:
            points.append((spec.base_rounds + spec.wall_rounds, base_end, "立体盒壁完成"))
        return _finalize_keyframes(points, color)

    if shape == ShapePrimitive.ROLLED_RIBBON:
        spec = profile.rolled_ribbon or RolledRibbonSpec()
        points = [
            (1, spec.base_chain, "卷绕长带锁针起针"),
            (2, spec.base_chain * min(3, max(2, spec.petal_density)), "螺旋/波浪花瓣扩针完成"),
        ]
        return _finalize_keyframes(points, color)

    raise ValueError(f"Unsupported ShapePrimitive: {shape}")


def _max_valid_increase(prev_st: int, prev_round_num: int) -> int:
    """Maximum physically valid increase in one round from `prev_st`."""
    if prev_round_num == 1:
        return prev_st
    return min(prev_st, max(6, prev_st // 2))


def _max_valid_decrease(prev_st: int) -> int:
    """Maximum physically valid decrease in one round from `prev_st`."""
    hard_cap = prev_st // 2
    return min(hard_cap, max(6, int(prev_st * 0.4)))


def _choose_transition_step(curr_st: int, target_st: int, max_step: int) -> int:
    """Choose a smooth, crochet-friendly single-round step toward `target_st`."""
    diff = target_st - curr_st
    if abs(diff) <= max_step:
        return target_st
    direction = 1 if diff > 0 else -1
    # Balance the remaining distance across feasible steps, avoiding a large
    # jump followed by a tiny remainder. Cap callers separately bound growth.
    steps = math.ceil(abs(diff) / max(1, max_step))
    step = math.ceil(abs(diff) / steps)
    return curr_st + direction * step


def _merge_adjacent_ops(ops: list[StitchOperation]) -> list[StitchOperation]:
    """Merge adjacent StitchOperation items with identical op, loop_mode, and color."""
    merged: list[StitchOperation] = []
    for item in ops:
        if (
            merged
            and merged[-1].op == item.op
            and merged[-1].loop_mode == item.loop_mode
            and merged[-1].color == item.color
        ):
            merged[-1] = merged[-1].model_copy(update={"count": merged[-1].count + item.count})
        else:
            merged.append(item)
    return merged


def _build_even_buckets(
    singles: int,
    shaping_count: int,
    single_op: str,
    shaping_op: str,
    loop_mode: str,
) -> tuple[list[StitchOperation], int]:
    """Distribute `singles` and `shaping_count` evenly across repeating buckets."""
    g = math.gcd(singles, shaping_count)
    inner_singles = singles // g
    inner_shaping = shaping_count // g
    q, rem = divmod(inner_singles, inner_shaping)

    # Distribute `rem` extra single stitches evenly across `inner_shaping` slots
    ops: list[StitchOperation] = []
    acc = 0
    for _ in range(inner_shaping):
        acc += rem
        extra = 0
        if acc >= inner_shaping:
            extra = 1
            acc -= inner_shaping
        sc_count = q + extra
        if sc_count > 0:
            ops.append(StitchOperation(op=single_op, count=sc_count, loop_mode=loop_mode))
        ops.append(StitchOperation(op=shaping_op, count=1, loop_mode=loop_mode))

    return _merge_adjacent_ops(ops), g


def _decompose_round_operations(
    prev_st: int,
    next_st: int,
    stitch_type: str,
    loop_mode: str,
    is_row: bool,
) -> tuple[list[StitchOperation], int, bool]:
    """Build exact `(operations, repeat_count, staggered)` from `prev_st` to `next_st`."""
    single_op, inc_op, dec_op = BASE_STITCH_FAMILIES.get(stitch_type.upper(), ("X", "V", "A"))
    delta = next_st - prev_st

    if delta == 0:
        return [StitchOperation(op=single_op, count=prev_st, loop_mode=loop_mode)], 1, False

    if delta > 0:
        if delta > prev_st:
            raise ValueError(
                f"Cannot increase from {prev_st} to {next_st} (+{delta}) in a single round."
            )
        singles = prev_st - delta
        if singles == 0:
            return [StitchOperation(op=inc_op, count=delta, loop_mode=loop_mode)], 1, False

        if singles % delta == 0:
            k = singles // delta
            r = delta
            if not is_row and k >= 2 and k % 2 == 0 and r >= 2:
                half = k // 2
                ops: list[StitchOperation] = [
                    StitchOperation(op=single_op, count=half, loop_mode=loop_mode),
                    StitchOperation(op=inc_op, count=1, loop_mode=loop_mode),
                ]
                for _ in range(r - 1):
                    ops.append(StitchOperation(op=single_op, count=k, loop_mode=loop_mode))
                    ops.append(StitchOperation(op=inc_op, count=1, loop_mode=loop_mode))
                ops.append(StitchOperation(op=single_op, count=half, loop_mode=loop_mode))
                return ops, 1, True
            return (
                [
                    StitchOperation(op=single_op, count=k, loop_mode=loop_mode),
                    StitchOperation(op=inc_op, count=1, loop_mode=loop_mode),
                ],
                r,
                False,
            )

        ops, rep = _build_even_buckets(singles, delta, single_op, inc_op, loop_mode)
        return ops, rep, False

    # Decrease round (delta < 0)
    decs = -delta
    if decs > prev_st // 2:
        raise ValueError(
            f"Cannot decrease from {prev_st} to {next_st} (-{decs}) in a single round."
        )
    singles = prev_st - 2 * decs
    if singles == 0:
        return [StitchOperation(op=dec_op, count=decs, loop_mode=loop_mode)], 1, False

    if singles % decs == 0:
        k = singles // decs
        r = decs
        if not is_row and k >= 2 and k % 2 == 0 and r >= 2:
            half = k // 2
            ops = [
                StitchOperation(op=single_op, count=half, loop_mode=loop_mode),
                StitchOperation(op=dec_op, count=1, loop_mode=loop_mode),
            ]
            for _ in range(r - 1):
                ops.append(StitchOperation(op=single_op, count=k, loop_mode=loop_mode))
                ops.append(StitchOperation(op=dec_op, count=1, loop_mode=loop_mode))
            ops.append(StitchOperation(op=single_op, count=half, loop_mode=loop_mode))
            return ops, 1, True
        return (
            [
                StitchOperation(op=single_op, count=k, loop_mode=loop_mode),
                StitchOperation(op=dec_op, count=1, loop_mode=loop_mode),
            ],
            r,
            False,
        )

    ops, rep = _build_even_buckets(singles, decs, single_op, dec_op, loop_mode)
    return ops, rep, False


def _format_single_op(
    op_item: StitchOperation,
    notation: NotationSystem,
    round_loop_mode: str,
) -> str:
    key = op_item.op.upper()
    if notation == NotationSystem.CN_LETTER:
        sym = CN_OP_LABELS.get(key, key)
        token = sym if op_item.count == 1 else f"{op_item.count}{sym}"
        if op_item.loop_mode != "BOTH" and round_loop_mode == "BOTH":
            token = f"{token}({op_item.loop_mode})"
        return token

    sym = US_OP_LABELS.get(key, key.lower())
    token = sym if op_item.count == 1 else f"{op_item.count} {sym}"
    if op_item.loop_mode != "BOTH" and round_loop_mode == "BOTH":
        token = f"{token} ({op_item.loop_mode})"
    return token


def _ops_equal(a: StitchOperation, b: StitchOperation) -> bool:
    return (
        a.op.upper() == b.op.upper()
        and a.count == b.count
        and a.loop_mode == b.loop_mode
        and a.color == b.color
    )


def _format_unrolled_ops(
    ops: list[StitchOperation],
    notation: NotationSystem,
    round_loop_mode: str,
) -> str:
    """Format an unrolled list of StitchOperations, compressing consecutive repeats."""
    parts: list[str] = []
    n = len(ops)
    i = 0
    while i < n:
        compressed = False
        # Prefer compressing 2-op (base, shaping) patterns such as (2X, V)*5
        if (
            i + 3 < n
            and ops[i].op.upper() in BASE_STITCH_OPS
            and ops[i + 1].op.upper() in SHAPING_STITCH_OPS
        ):
            pat = ops[i : i + 2]
            reps = 1
            while i + (reps + 1) * 2 <= n and all(
                _ops_equal(ops[i + reps * 2 + j], pat[j]) for j in range(2)
            ):
                reps += 1
            if reps >= 2:
                inner = ", ".join(_format_single_op(p, notation, round_loop_mode) for p in pat)
                if notation == NotationSystem.CN_LETTER:
                    parts.append(f"({inner})*{reps}")
                else:
                    parts.append(f"({inner}) x{reps}")
                i += reps * 2
                compressed = True

        if not compressed:
            parts.append(_format_single_op(ops[i], notation, round_loop_mode))
            i += 1

    return ", ".join(parts)


def format_round_instruction(
    round_spec: RoundSpec,
    notation: NotationSystem,
) -> str:
    """Format a RoundSpec into canonical CN_LETTER or US_TERM crochet notation."""
    ops = round_spec.operations
    if len(ops) == 1 and ops[0].op.upper() == "FOLD":
        count = ops[0].count * round_spec.repeat_count
        return f"对折 {count}X ({count})" if notation == NotationSystem.CN_LETTER else f"FOLD {count}X ({count})"
    out_cnt = round_spec.stitches_out
    loop_mode = round_spec.loop_mode

    # Special Round 1 start (MR or CH)
    if round_spec.round_num == 1 and round_spec.stitches_in_consumed == 0 and ops:
        if len(ops) == 1 and ops[0].op.upper() == "CH":
            total_ch = ops[0].count * round_spec.repeat_count
            if notation == NotationSystem.CN_LETTER:
                return f"起{total_ch}CH ({out_cnt})"
            return f"ch {total_ch} ({out_cnt})"

        if len(ops) == 1:
            total_st = ops[0].count * round_spec.repeat_count
            key = ops[0].op.upper()
            if notation == NotationSystem.CN_LETTER:
                sym = CN_OP_LABELS.get(key, key)
                return f"环起{total_st}{sym} ({out_cnt})"
            sym = US_OP_LABELS.get(key, key.lower())
            return f"MR, {total_st} {sym} ({out_cnt})"

        body = _format_unrolled_ops(ops, notation, loop_mode)
        if notation == NotationSystem.CN_LETTER:
            return f"环起{body} ({out_cnt})"
        return f"MR, {body} ({out_cnt})"

    if round_spec.repeat_count > 1:
        if len(ops) == 1 and ops[0].count == 1:
            key = ops[0].op.upper()
            if notation == NotationSystem.CN_LETTER:
                body = f"{round_spec.repeat_count}{CN_OP_LABELS.get(key, key)}"
            else:
                body = f"{round_spec.repeat_count} {US_OP_LABELS.get(key, key.lower())}"
        else:
            inner = ", ".join(_format_single_op(o, notation, loop_mode) for o in ops)
            if notation == NotationSystem.CN_LETTER:
                body = f"({inner})*{round_spec.repeat_count}"
            else:
                body = f"({inner}) x{round_spec.repeat_count}"
    else:
        body = _format_unrolled_ops(ops, notation, loop_mode)

    prefix = f"{loop_mode} " if loop_mode in ("BLO", "FLO") else ""
    return f"{prefix}{body} ({out_cnt})"


def _normalize_keyframes(
    profile: PartProfile,
    gauge: GaugeConfig,
) -> list[ContourKeyframe]:
    """Return sorted, validated keyframes starting at round 1."""
    if not profile.keyframes:
        return build_default_keyframes(profile, gauge)

    by_round: dict[int, ContourKeyframe] = {}
    for kf in sorted(profile.keyframes, key=lambda item: item.round_index):
        by_round[kf.round_index] = kf

    sorted_kfs = [by_round[r] for r in sorted(by_round.keys())]
    if sorted_kfs[0].round_index > 1:
        r1_st = (
            sorted_kfs[0].target_stitches
            if profile.start_method.upper() == "CH" or profile.shape in FLAT_SHAPES
            else profile.start_stitches
        )
        sorted_kfs.insert(
            0,
            ContourKeyframe(
                round_index=1,
                target_stitches=max(3, r1_st),
                stitch_type=sorted_kfs[0].stitch_type,
                loop_mode="BOTH",
                color=profile.primary_color,
            ),
        )
    return sorted_kfs


def _resolve_hair_wig_spec(
    profile: PartProfile,
    gauge: GaugeConfig,
) -> tuple[HairWigSpec, int]:
    spec = profile.hair_wig or HairWigSpec()
    cap_max = max(
        12,
        spec.cap_max_stitches
        if spec.cap_max_stitches is not None
        else diameter_to_max_stitches(profile.max_diameter_cm, gauge),
    )
    return spec, cap_max


def _resolve_joined_tubes_spec(
    profile: PartProfile,
    gauge: GaugeConfig,
) -> JoinedTubesSpec:
    if profile.joined_tubes is not None:
        return profile.joined_tubes
    target_max = _rim_stitches(profile.max_diameter_cm, gauge)
    bridge_chains = JoinedTubesSpec.model_fields["bridge_chains"].default
    leg_end = max(6, min(60, round((target_max - 2 * bridge_chains) / 2)))
    upper_rounds = max(4, min(40, cm_to_rows(profile.target_height_cm, gauge) - 1))
    waist_taper = (
        max(6, min(96, _rim_stitches(profile.open_end_diameter_cm, gauge)))
        if profile.open_end_diameter_cm is not None
        else None
    )
    return JoinedTubesSpec(
        leg_end_stitches=leg_end,
        bridge_chains=bridge_chains,
        upper_rounds=upper_rounds,
        waist_taper_stitches=waist_taper,
    )


def _resolve_raglan_top_spec(
    profile: PartProfile,
    gauge: GaugeConfig,
) -> RaglanTopSpec:
    if profile.raglan_top is not None:
        return profile.raglan_top
    neck_diam = profile.open_end_diameter_cm or (profile.max_diameter_cm * 0.65)
    neck_st = max(12, min(96, _rim_stitches(neck_diam, gauge)))
    body_r = max(2, min(30, cm_to_rows(profile.target_height_cm, gauge) - 6))
    return RaglanTopSpec(
        neck_stitches=neck_st,
        open_back=True,
        yoke_increase_rounds=4,
        sleeve_split_chains=3,
        body_rounds=body_r,
        sleeve_rounds=4,
    )


def _resolve_pleated_skirt_spec(
    profile: PartProfile,
    gauge: GaugeConfig,
) -> PleatedSkirtSpec:
    if profile.pleated_skirt is not None:
        return profile.pleated_skirt
    waist_diam = profile.open_end_diameter_cm or (profile.max_diameter_cm * 0.7)
    waist_st = max(12, min(120, _rim_stitches(waist_diam, gauge)))
    skirt_r = max(2, min(25, cm_to_rows(profile.target_height_cm, gauge) - 3))
    return PleatedSkirtSpec(
        waist_stitches=waist_st,
        open_back=True,
        pleat_multiplier=2.0,
        skirt_rounds=skirt_r,
        hem_stitch="F",
        add_ruffle_edge=False,
    )


def _resolve_shoe_boot_spec(
    profile: PartProfile,
    gauge: GaugeConfig,
) -> ShoeBootSpec:
    if profile.shoe_boot is not None:
        return profile.shoe_boot
    sole_ch = max(4, min(16, cm_to_stitches(profile.max_diameter_cm * 0.6, gauge)))
    cuff_r = max(1, min(14, cm_to_rows(profile.target_height_cm, gauge) - 6))
    return ShoeBootSpec(
        sole_chain=sole_ch,
        sole_rounds=3,
        toe_decrease_rounds=2,
        cuff_rounds=cuff_r,
    )


def _compute_raglan_partition(
    neck_stitches: int,
    open_back: bool,
) -> tuple[int, int, int, int]:
    """Partition `neck_stitches - 4` non-corner stitches into (back_or_lb, sleeve, front, rb)."""
    rem = neck_stitches - 4
    sleeve0 = max(1, int(rem * 0.20))
    torso_rem = rem - 2 * sleeve0
    front0 = torso_rem // 2
    back0 = torso_rem - front0
    if open_back:
        lb0 = back0 // 2
        rb0 = back0 - lb0
        return lb0, sleeve0, front0, rb0
    return back0, sleeve0, front0, 0


def _compute_raglan_split_counts(
    spec: RaglanTopSpec,
) -> tuple[int, int, int, int, int, int]:
    """Return `(body_lb_or_back, skip_sleeve, body_front, body_rb, body_total, yoke_end_st)`."""
    p0, sleeve0, front0, rb0 = _compute_raglan_partition(spec.neck_stitches, spec.open_back)
    k_last = spec.yoke_increase_rounds - 1
    skip_sleeve = (sleeve0 + 2 * k_last) + 2
    body_front = (front0 + 2 * k_last) + 4
    yoke_end_st = spec.neck_stitches + 8 * spec.yoke_increase_rounds
    if spec.open_back:
        body_lb = (p0 + k_last) + 2
        body_rb = (rb0 + k_last) + 2
        body_total = body_lb + body_front + body_rb + 2 * spec.sleeve_split_chains
        return body_lb, skip_sleeve, body_front, body_rb, body_total, yoke_end_st
    body_back = (p0 + 2 * k_last) + 4
    body_total = body_back + body_front + 2 * spec.sleeve_split_chains
    return body_back, skip_sleeve, body_front, 0, body_total, yoke_end_st


def _compute_shoe_toe_decs(curr_st: int, step_idx: int, steps: int) -> int:
    """Taper the active toe arc from half to two fifths of the rim."""
    progress = step_idx / max(1, steps - 1)
    active_fraction = 0.5 - 0.1 * progress
    return max(0, min(round(curr_st * active_fraction / 2), curr_st - SC_CAP_STEP))


def _format_hair_strand_group(group: HairStrandGroup) -> tuple[str, str]:
    """Return `(cn_desc, us_desc)` for a single HairStrandGroup."""
    chain_len = group.chain_length
    work_len = max(1, chain_len - 1)
    pat = group.stitch_pattern.strip().upper()

    if pat == "X_ONLY":
        cn_pat = f"{work_len}X"
        us_pat = f"{work_len} sc"
    elif pat == "X_T":
        t_cnt = max(1, work_len - 1)
        cn_pat = f"1X,{t_cnt}T"
        us_pat = f"1 sc, {t_cnt} hdc"
    elif pat == "X_T_F":
        if work_len >= 3:
            f_cnt = work_len - 2
            cn_pat = f"1X,1T,{f_cnt}F"
            us_pat = f"1 sc, 1 hdc, {f_cnt} dc"
        elif work_len == 2:
            cn_pat = "1X,1T"
            us_pat = "1 sc, 1 hdc"
        else:
            cn_pat = "1X"
            us_pat = "1 sc"
    elif pat == "CURL_V":
        cn_pat = f"{work_len}V(卷发)"
        us_pat = f"{work_len} inc (curl)"
    else:
        cn_pat = f"{work_len}X"
        us_pat = f"{work_len} sc"

    color_tag_cn = f", {group.color}" if group.color else ""
    color_tag_us = f", {group.color}" if group.color else ""
    cn = (
        f"[{group.group_name}×{group.strand_count}片: 起{chain_len}CH, "
        f"倒2回钩{cn_pat}, 底边引拔{group.base_stitches_per_strand}针{color_tag_cn}]"
    )
    us = (
        f"[{group.group_name} x{group.strand_count}: ch {chain_len}, "
        f"2nd ch from hook {us_pat}, sl st {group.base_stitches_per_strand} on rim{color_tag_us}]"
    )
    return cn, us


def _build_default_hair_strand_groups(
    cap_rim: int,
    profile: PartProfile,
    gauge: GaugeConfig,
) -> list[HairStrandGroup]:
    """Generate balanced bangs + sideburns + back hair groups summing to `cap_rim`."""
    bangs_count = max(2, min(cap_rim - 4, int(round(cap_rim * 0.22))))
    raw_side = max(2, (int(round(cap_rim * 0.16)) // 2) * 2)
    side_count = min(raw_side, max(2, cap_rim - bangs_count - 2))
    back_count = max(1, cap_rim - bangs_count - side_count)
    # Re-balance strictly to cap_rim in case cap_rim is very small
    diff = cap_rim - (bangs_count + side_count + back_count)
    if diff != 0:
        back_count = max(1, back_count + diff)

    back_ch = max(10, min(40, cm_to_stitches(profile.target_height_cm * 1.1, gauge)))
    bangs_ch = max(6, min(14, int(round(back_ch * 0.55))))
    side_ch = max(8, min(20, int(round(back_ch * 0.75))))

    return [
        HairStrandGroup(
            group_name="前刘海",
            strand_count=bangs_count,
            chain_length=bangs_ch,
            stitch_pattern="X_T_F",
            base_stitches_per_strand=1,
        ),
        HairStrandGroup(
            group_name="两侧鬓角",
            strand_count=side_count,
            chain_length=side_ch,
            stitch_pattern="X_T_F",
            base_stitches_per_strand=1,
        ),
        HairStrandGroup(
            group_name="后发片",
            strand_count=back_count,
            chain_length=back_ch,
            stitch_pattern="X_T_F",
            base_stitches_per_strand=1,
        ),
    ]


def _make_round_spec(
    round_num: int,
    operations: list[StitchOperation],
    repeat_count: int,
    stitches_in_consumed: int,
    stitches_out: int,
    color: str,
    is_row: bool = False,
    loop_mode: str = "BOTH",
    staggered: bool = False,
    note: str = "",
    instruction_cn: Optional[str] = None,
    instruction_us: Optional[str] = None,
) -> RoundSpec:
    exposed = (
        "FLO"
        if loop_mode == "BLO"
        else ("BLO" if loop_mode == "FLO" else None)
    )
    spec = RoundSpec(
        round_num=round_num,
        is_row=is_row,
        loop_mode=loop_mode,
        color=color,
        operations=operations,
        repeat_count=repeat_count,
        stitches_in_consumed=stitches_in_consumed,
        stitches_out=stitches_out,
        staggered=staggered,
        exposes_unused_loops=exposed,
        note=note,
    )
    spec.instruction_cn = (
        instruction_cn
        if instruction_cn is not None
        else format_round_instruction(spec, NotationSystem.CN_LETTER)
    )
    spec.instruction_us = (
        instruction_us
        if instruction_us is not None
        else format_round_instruction(spec, NotationSystem.US_TERM)
    )
    return spec


def _finalize_part_rounds(
    part: PartPattern,
    rounds: list[RoundSpec],
    gauge: GaugeConfig,
    extra_stitches: int = 0,
) -> PartPattern:
    cfg = part.flatten_top
    if cfg is not None and not isinstance(cfg, bool) and cfg.enabled and cfg.seam_closed and rounds:
        n = rounds[-1].stitches_out
        if n % 2:
            raise ValueError("对折平收需要偶数针口，请调整末圈针数")
        fold = RoundSpec(round_num=len(rounds)+1, is_row=True,
            color=rounds[-1].color, operations=[StitchOperation(op="FOLD", count=n//2)],
            stitches_in_consumed=n, stitches_out=n//2, note="顶端压扁，穿过前后两层对应针并钩，不塞棉")
        fold.instruction_cn = format_round_instruction(fold, NotationSystem.CN_LETTER)
        fold.instruction_us = format_round_instruction(fold, NotationSystem.US_TERM)
        rounds = [*rounds, fold]
    total_stitches = sum(r.stitches_out for r in rounds) + max(0, extra_stitches)
    estimated_grams = round(
        total_stitches * part.quantity * gauge.grams_per_100_stitches / 100.0,
        2,
    )
    return part.model_copy(
        deep=True,
        update={
            "rounds": rounds,
            "estimated_yarn_grams": estimated_grams,
        },
    )


def _build_asymmetric_round_ops(
    prev_st: int,
    directive: AsymmetricDirective,
    base_stitch: str,
    loop_mode: str,
) -> tuple[list[StitchOperation], int]:
    """Generate localized asymmetric shaping operations preserving `stitches_in == prev_st`."""
    single_op = BASE_STITCH_FAMILIES.get(base_stitch.upper(), ("X", "V", "A"))[0]
    shaping_op = directive.shaping_op.strip().upper()
    if shaping_op not in STITCH_IO:
        shaping_op = "V"

    in_per = op_in(shaping_op)
    out_per = op_out(shaping_op)
    net_per = out_per - in_per
    zone = directive.zone.strip().lower()

    if zone == "left_right":
        max_c = prev_st // (2 * in_per) if in_per > 0 else directive.cluster_count
        if net_per > 0:
            max_c = min(max_c, prev_st // (2 * net_per))
        elif net_per < 0:
            max_c = min(max_c, (prev_st // 2) // (2 * (-net_per)))
        c = max(0, min(directive.cluster_count, max_c))
        if c == 0:
            return [StitchOperation(op=single_op, count=prev_st, loop_mode=loop_mode)], prev_st

        rem = prev_st - 2 * c * in_per
        front_center = max(1, rem // 3) if rem >= 2 else rem
        back = rem - front_center
        ops: list[StitchOperation] = []
        if front_center > 0:
            ops.append(StitchOperation(op=single_op, count=front_center, loop_mode=loop_mode))
        ops.append(StitchOperation(op=shaping_op, count=c, loop_mode=loop_mode))
        if back > 0:
            ops.append(StitchOperation(op=single_op, count=back, loop_mode=loop_mode))
        ops.append(StitchOperation(op=shaping_op, count=c, loop_mode=loop_mode))
        ops = _merge_adjacent_ops(ops)
        calc_in, calc_out = compute_operations_io(ops, 1)
        assert calc_in == prev_st
        return ops, calc_out

    max_c = prev_st // in_per if in_per > 0 else directive.cluster_count
    if net_per > 0:
        max_c = min(max_c, prev_st // net_per)
    elif net_per < 0:
        max_c = min(max_c, (prev_st // 2) // (-net_per))
    c = max(0, min(directive.cluster_count, max_c))
    if c == 0:
        return [StitchOperation(op=single_op, count=prev_st, loop_mode=loop_mode)], prev_st

    rem = prev_st - c * in_per
    ops = []
    if zone == "back":
        if c >= 2 and rem > 0:
            c_left = c // 2
            c_right = c - c_left
            ops.append(StitchOperation(op=shaping_op, count=c_left, loop_mode=loop_mode))
            ops.append(StitchOperation(op=single_op, count=rem, loop_mode=loop_mode))
            ops.append(StitchOperation(op=shaping_op, count=c_right, loop_mode=loop_mode))
        else:
            ops.append(StitchOperation(op=shaping_op, count=c, loop_mode=loop_mode))
            if rem > 0:
                ops.append(StitchOperation(op=single_op, count=rem, loop_mode=loop_mode))
    else:
        # "front" or "toe": side X + centered cluster + side X
        side_left = rem // 2
        side_right = rem - side_left
        if side_left > 0:
            ops.append(StitchOperation(op=single_op, count=side_left, loop_mode=loop_mode))
        ops.append(StitchOperation(op=shaping_op, count=c, loop_mode=loop_mode))
        if side_right > 0:
            ops.append(StitchOperation(op=single_op, count=side_right, loop_mode=loop_mode))

    ops = _merge_adjacent_ops(ops)
    calc_in, calc_out = compute_operations_io(ops, 1)
    assert calc_in == prev_st
    return ops, calc_out


def _generate_hair_wig_rounds(
    part: PartPattern,
    gauge: GaugeConfig,
) -> PartPattern:
    profile = part.profile
    color = profile.primary_color
    spec, cap_max = _resolve_hair_wig_spec(profile, gauge)

    rounds: list[RoundSpec] = []
    # R1: MR 6X
    rounds.append(
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="X", count=6, loop_mode="BOTH")],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=6,
            color=color,
            note="假发帽顶环形起针",
        )
    )

    # Cap expansion rounds up to cap_max (+6 per round, final partial step if needed)
    curr_st = 6
    while curr_st < cap_max:
        next_st = min(cap_max, curr_st + 6)
        ops, rep, staggered = _decompose_round_operations(
            prev_st=curr_st,
            next_st=next_st,
            stitch_type="X",
            loop_mode="BOTH",
            is_row=False,
        )
        st_in, st_out = compute_operations_io(ops, rep)
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=ops,
                repeat_count=rep,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                staggered=staggered,
                note="帽顶加针完成" if next_st == cap_max else "",
            )
        )
        curr_st = next_st

    # Even rounds after cap increases
    for idx in range(spec.cap_rounds_after_inc):
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=[StitchOperation(op="X", count=cap_max, loop_mode="BOTH")],
                repeat_count=1,
                stitches_in_consumed=cap_max,
                stitches_out=cap_max,
                color=color,
                note="假发帽身平钩过渡" if idx == 0 else "",
            )
        )

    # Rim strand-attachment round
    groups = (
        spec.strand_groups
        if spec.strand_groups
        else _build_default_hair_strand_groups(cap_max, profile, gauge)
    )
    cn_parts: list[str] = []
    us_parts: list[str] = []
    total_group_rim = 0
    extra_strand_stitches = 0
    for grp in groups:
        cn_g, us_g = _format_hair_strand_group(grp)
        cn_parts.append(cn_g)
        us_parts.append(us_g)
        total_group_rim += grp.strand_count * grp.base_stitches_per_strand
        extra_strand_stitches += grp.strand_count * (grp.chain_length * 2 - 1)

    cn_instr = f"沿帽底边分片钩织发片: {' + '.join(cn_parts)} ({cap_max})"
    us_instr = f"Work hair strands around cap rim: {' + '.join(us_parts)} ({cap_max})"
    rim_note = f"共 {sum(g.strand_count for g in groups)} 片分组发片围绕 {cap_max} 针帽底边引拔连接"
    if total_group_rim != cap_max:
        rim_note += f"（发片组累计占用 {total_group_rim} 针底边，可按比例均匀分布于 {cap_max} 针帽缘）"

    rounds.append(
        _make_round_spec(
            round_num=len(rounds) + 1,
            operations=[StitchOperation(op="SL", count=cap_max, loop_mode="BOTH")],
            repeat_count=1,
            stitches_in_consumed=cap_max,
            stitches_out=cap_max,
            color=color,
            note=rim_note,
            instruction_cn=cn_instr,
            instruction_us=us_instr,
        )
    )
    return _finalize_part_rounds(part, rounds, gauge, extra_stitches=extra_strand_stitches)


def _generate_joined_tubes_rounds(
    part: PartPattern,
    gauge: GaugeConfig,
) -> PartPattern:
    profile = part.profile
    color = profile.primary_color
    spec = _resolve_joined_tubes_spec(profile, gauge)

    leg = spec.leg_end_stitches
    ch = spec.bridge_chains
    joined_total = 2 * leg + 2 * ch

    rounds: list[RoundSpec] = [
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="X", count=joined_total, loop_mode="BOTH")],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=joined_total,
            color=color,
            note="双腿锁针桥接连体合并首圈",
            instruction_cn=(
                f"左腿{leg}X + 裆部起{ch}CH + 右腿{leg}X + 锁针反面{ch}X 合并成一圈 ({joined_total})"
            ),
            instruction_us=(
                f"Join legs: {leg} sc on left leg + ch {ch} + {leg} sc on right leg "
                f"+ {ch} sc on opposite side of ch ({joined_total})"
            ),
        )
    ]

    if spec.waist_taper_stitches is not None:
        target_end = spec.waist_taper_stitches
    elif profile.open_end_diameter_cm is not None:
        target_end = max(6, _rim_stitches(profile.open_end_diameter_cm, gauge))
    else:
        target_end = joined_total

    # Plan upper_rounds targets smoothly from joined_total to target_end
    planned_targets: list[int] = []
    upper = spec.upper_rounds
    if target_end == joined_total:
        planned_targets = [joined_total] * upper
    else:
        straight_r = max(1, upper // 3) if upper >= 3 else 0
        shaping_r = max(1, upper - straight_r)
        planned_targets.extend([joined_total] * straight_r)
        for step in range(1, shaping_r + 1):
            t = joined_total + (target_end - joined_total) * (step / shaping_r)
            planned_targets.append(target_end if step == shaping_r else max(6, int(round(t))))

    directive_map: dict[int, AsymmetricDirective] = {
        d.round_num: d for d in profile.asymmetric_directives
    }

    curr_st = joined_total
    prev_planned = joined_total
    for step_idx, raw_target in enumerate(planned_targets):
        r_num = len(rounds) + 1
        if r_num in directive_map:
            directive = directive_map[r_num]
            ops, next_st = _build_asymmetric_round_ops(curr_st, directive, "X", "BOTH")
            st_in, st_out = compute_operations_io(ops, 1)
            note = directive.note or f"局部偏心塑形 ({directive.zone})"
            rounds.append(
                _make_round_spec(
                    round_num=r_num,
                    operations=ops,
                    repeat_count=1,
                    stitches_in_consumed=st_in,
                    stitches_out=st_out,
                    color=color,
                    note=note,
                )
            )
            curr_st = next_st
            prev_planned = raw_target
            continue

        desired = (
            raw_target
            if not profile.asymmetric_directives
            else max(6, curr_st + (raw_target - prev_planned))
        )
        # Ensure physical curvature limits via transition rounds if needed
        while True:
            diff = desired - curr_st
            if diff > 0:
                cap = _max_valid_increase(curr_st, len(rounds))
                if diff > cap:
                    step_st = _choose_transition_step(curr_st, desired, cap)
                    ops, rep, staggered = _decompose_round_operations(curr_st, step_st, "X", "BOTH", False)
                    st_in, st_out = compute_operations_io(ops, rep)
                    rounds.append(
                        _make_round_spec(
                            round_num=len(rounds) + 1,
                            operations=ops,
                            repeat_count=rep,
                            stitches_in_consumed=st_in,
                            stitches_out=st_out,
                            color=color,
                            staggered=staggered,
                            note="自动平滑加针过渡圈",
                        )
                    )
                    curr_st = step_st
                    continue
            elif diff < 0:
                cap = _max_valid_decrease(curr_st)
                if -diff > cap:
                    step_st = _choose_transition_step(curr_st, desired, cap)
                    ops, rep, staggered = _decompose_round_operations(curr_st, step_st, "X", "BOTH", False)
                    st_in, st_out = compute_operations_io(ops, rep)
                    rounds.append(
                        _make_round_spec(
                            round_num=len(rounds) + 1,
                            operations=ops,
                            repeat_count=rep,
                            stitches_in_consumed=st_in,
                            stitches_out=st_out,
                            color=color,
                            staggered=staggered,
                            note="自动平滑减针过渡圈",
                        )
                    )
                    curr_st = step_st
                    continue
            break

        ops, rep, staggered = _decompose_round_operations(curr_st, desired, "X", "BOTH", False)
        st_in, st_out = compute_operations_io(ops, rep)
        is_last = step_idx == len(planned_targets) - 1
        note = "躯干/腰口塑形完成" if is_last else ""
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=ops,
                repeat_count=rep,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                staggered=staggered,
                note=note,
            )
        )
        curr_st = desired
        prev_planned = raw_target

    return _finalize_part_rounds(part, rounds, gauge)



def _generate_raglan_top_rounds(
    part: PartPattern,
    gauge: GaugeConfig,
) -> PartPattern:
    profile = part.profile
    color = profile.primary_color
    spec = _resolve_raglan_top_spec(profile, gauge)
    is_row = spec.open_back

    # R1: Neckline chain start
    rounds: list[RoundSpec] = [
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="CH", count=spec.neck_stitches, loop_mode="BOTH")],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=spec.neck_stitches,
            color=color,
            is_row=is_row,
            note=(
                "领口锁针起针（后开襟片钩，便于娃衣穿脱与缝扣/暗扣）"
                if spec.open_back
                else "领口锁针起针并首尾引拔成圈"
            ),
        )
    ]

    p0, sleeve0, front0, rb0 = _compute_raglan_partition(spec.neck_stitches, spec.open_back)

    # Yoke rows: +8 stitches per row using 4 raglan corners (W = 1->3, net +2 each)
    for k in range(spec.yoke_increase_rounds):
        sl_k = sleeve0 + 2 * k
        fr_k = front0 + 2 * k
        if spec.open_back:
            lb_k = p0 + k
            rb_k = rb0 + k
            ops = [
                StitchOperation(op="X", count=lb_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
                StitchOperation(op="X", count=sl_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
                StitchOperation(op="X", count=fr_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
                StitchOperation(op="X", count=sl_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
                StitchOperation(op="X", count=rb_k, loop_mode="BOTH"),
            ]
        else:
            bk_k = p0 + 2 * k
            ops = [
                StitchOperation(op="X", count=bk_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
                StitchOperation(op="X", count=sl_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
                StitchOperation(op="X", count=fr_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
                StitchOperation(op="X", count=sl_k, loop_mode="BOTH"),
                StitchOperation(op="W", count=1, loop_mode="BOTH"),
            ]
        st_in, st_out = compute_operations_io(ops, 1)
        assert st_in == rounds[-1].stitches_out
        assert st_out == st_in + 8
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=ops,
                repeat_count=1,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                is_row=is_row,
                note=f"插肩育克第{k + 1}行（4个插肩角各钩W，每行净增8针）",
            )
        )

    # Sleeve-split row: body panels + 2*SKIP(sleeve) + 2*CH(underarm)
    body_p1, skip_sleeve, body_front, body_rb, body_st, _ = _compute_raglan_split_counts(spec)
    ch = spec.sleeve_split_chains
    if spec.open_back:
        split_ops = [
            StitchOperation(op="X", count=body_p1, loop_mode="BOTH"),
            StitchOperation(op="CH", count=ch, loop_mode="BOTH"),
            StitchOperation(op="SKIP", count=skip_sleeve, loop_mode="BOTH"),
            StitchOperation(op="X", count=body_front, loop_mode="BOTH"),
            StitchOperation(op="CH", count=ch, loop_mode="BOTH"),
            StitchOperation(op="SKIP", count=skip_sleeve, loop_mode="BOTH"),
            StitchOperation(op="X", count=body_rb, loop_mode="BOTH"),
        ]
    else:
        split_ops = [
            StitchOperation(op="X", count=body_p1, loop_mode="BOTH"),
            StitchOperation(op="CH", count=ch, loop_mode="BOTH"),
            StitchOperation(op="SKIP", count=skip_sleeve, loop_mode="BOTH"),
            StitchOperation(op="X", count=body_front, loop_mode="BOTH"),
            StitchOperation(op="CH", count=ch, loop_mode="BOTH"),
            StitchOperation(op="SKIP", count=skip_sleeve, loop_mode="BOTH"),
        ]
    split_in, split_out = compute_operations_io(split_ops, 1)
    assert split_in == rounds[-1].stitches_out
    assert split_out == body_st
    rounds.append(
        _make_round_spec(
            round_num=len(rounds) + 1,
            operations=split_ops,
            repeat_count=1,
            stitches_in_consumed=split_in,
            stitches_out=split_out,
            color=color,
            is_row=is_row,
            note=f"分袖行：两侧各空过{skip_sleeve}针留出袖笼，腋下起{ch}CH架桥连入衣身",
        )
    )

    # Body rows down to hem
    body_notes_end: list[str] = []
    if spec.open_back:
        body_notes_end.append("后开襟收尾：在后背边缘缝2-3颗迷你暗扣/纽扣便于穿脱")
    if spec.sleeve_rounds > 0:
        sleeve_circ = skip_sleeve + ch
        body_notes_end.append(
            f"袖子另起线：沿每侧袖笼({skip_sleeve}针)与腋下锁针({ch}针)共挑{sleeve_circ}针圈钩{spec.sleeve_rounds}圈"
        )
    final_body_note = "；".join(body_notes_end)

    for b_idx in range(spec.body_rounds):
        is_last = b_idx == spec.body_rounds - 1
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=[StitchOperation(op="X", count=body_st, loop_mode="BOTH")],
                repeat_count=1,
                stitches_in_consumed=body_st,
                stitches_out=body_st,
                color=color,
                is_row=is_row,
                note=final_body_note if is_last else ("衣身平钩段开始" if b_idx == 0 else ""),
            )
        )

    extra_sleeve_st = (
        2 * (skip_sleeve + ch) * spec.sleeve_rounds if spec.sleeve_rounds > 0 else 0
    )
    return _finalize_part_rounds(part, rounds, gauge, extra_stitches=extra_sleeve_st)


def _generate_pleated_skirt_rounds(
    part: PartPattern,
    gauge: GaugeConfig,
) -> PartPattern:
    profile = part.profile
    color = profile.primary_color
    spec = _resolve_pleated_skirt_spec(profile, gauge)
    is_row = spec.open_back

    hem_key = spec.hem_stitch.strip().upper()
    if hem_key not in BASE_STITCH_FAMILIES:
        hem_key = "F"
    single_op, _, _ = BASE_STITCH_FAMILIES[hem_key]

    waist = spec.waist_stitches
    # R1: Waistband chain start
    rounds: list[RoundSpec] = [
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="CH", count=waist, loop_mode="BOTH")],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=waist,
            color=color,
            is_row=is_row,
            note=(
                "裙腰锁针起针（后开襟片钩，方便娃衣穿脱）"
                if spec.open_back
                else "裙腰锁针起针并首尾引拔成圈"
            ),
        ),
        # R2: Waistband single crochet row
        _make_round_spec(
            round_num=2,
            operations=[StitchOperation(op="X", count=waist, loop_mode="BOTH")],
            repeat_count=1,
            stitches_in_consumed=waist,
            stitches_out=waist,
            color=color,
            is_row=is_row,
            note="腰头短针加固行",
        ),
    ]

    # R3..: Pleat expansion (progressive A-line bell flare vs classic gathered waist pleat)
    target_hem = int(round(waist * spec.pleat_multiplier))
    end_notes: list[str] = []
    if spec.add_ruffle_edge:
        end_notes.append("裙摆花边装饰：末行完工后沿底边钩贝壳边/狗牙拉针((X, 3CH, X)或扇形花边)修饰")
    if spec.open_back:
        end_notes.append("后腰缝按扣/系带收口")
    final_note = "；".join(end_notes)

    if spec.progressive_a_line:
        curr_st = waist
        total_flare_rows = max(2, spec.skirt_rounds)
        for s_idx in range(total_flare_rows):
            t = (s_idx + 1) / float(total_flare_rows)
            next_st = target_hem if s_idx == total_flare_rows - 1 else max(curr_st, int(round(waist + (target_hem - waist) * (t ** 0.85))))
            max_step = max(4, int(round(curr_st * 0.40)))
            next_st = min(target_hem, curr_st + min(next_st - curr_st, max_step))
            ops_s, rep_s, stag_s = _decompose_round_operations(
                prev_st=curr_st,
                next_st=next_st,
                stitch_type=hem_key,
                loop_mode="BOTH",
                is_row=is_row,
            )
            in_s, out_s = compute_operations_io(ops_s, rep_s)
            is_last = s_idx == total_flare_rows - 1
            rounds.append(
                _make_round_spec(
                    round_num=len(rounds) + 1,
                    operations=ops_s,
                    repeat_count=rep_s,
                    stitches_in_consumed=in_s,
                    stitches_out=out_s,
                    color=color,
                    is_row=is_row,
                    staggered=stag_s,
                    note=final_note if is_last else f"A字公主裙渐进外扩第 {s_idx + 1} 圈",
                )
            )
            curr_st = out_s
        return _finalize_part_rounds(part, rounds, gauge)

    if target_hem <= waist * 2:
        ops, rep, staggered = _decompose_round_operations(
            prev_st=waist,
            next_st=target_hem,
            stitch_type=hem_key,
            loop_mode="BOTH",
            is_row=is_row,
        )
        st_in, st_out = compute_operations_io(ops, rep)
        rounds.append(
            _make_round_spec(
                round_num=3,
                operations=ops,
                repeat_count=rep,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                is_row=is_row,
                staggered=staggered,
                note=f"百褶放量加针行（放量倍率 {spec.pleat_multiplier:.1f}x）",
            )
        )
        curr_st = st_out
    else:
        # Split >2.0x expansion across R3 (2.0x) and R4 (remaining) so each row <= 2.0x
        r3_target = waist * 2
        ops3, rep3, stag3 = _decompose_round_operations(
            prev_st=waist,
            next_st=r3_target,
            stitch_type=hem_key,
            loop_mode="BOTH",
            is_row=is_row,
        )
        in3, out3 = compute_operations_io(ops3, rep3)
        rounds.append(
            _make_round_spec(
                round_num=3,
                operations=ops3,
                repeat_count=rep3,
                stitches_in_consumed=in3,
                stitches_out=out3,
                color=color,
                is_row=is_row,
                staggered=stag3,
                note="百褶首轮 2.0x 放量加针行",
            )
        )
        ops4, rep4, stag4 = _decompose_round_operations(
            prev_st=out3,
            next_st=target_hem,
            stitch_type=hem_key,
            loop_mode="BOTH",
            is_row=is_row,
        )
        in4, out4 = compute_operations_io(ops4, rep4)
        rounds.append(
            _make_round_spec(
                round_num=4,
                operations=ops4,
                repeat_count=rep4,
                stitches_in_consumed=in4,
                stitches_out=out4,
                color=color,
                is_row=is_row,
                staggered=stag4,
                note=f"百褶二轮放量加针行（总放量倍率 {spec.pleat_multiplier:.1f}x）",
            )
        )
        curr_st = out4

    # Remaining skirt_rounds: even hem_stitch rows
    end_notes: list[str] = []
    if spec.add_ruffle_edge:
        end_notes.append("裙摆花边装饰：末行完工后沿底边钩贝壳边/狗牙拉针((X, 3CH, X)或扇形花边)修饰")
    if spec.open_back:
        end_notes.append("后腰缝按扣/系带收口")
    final_note = "；".join(end_notes)

    for s_idx in range(spec.skirt_rounds):
        is_last = s_idx == spec.skirt_rounds - 1
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=[StitchOperation(op=single_op, count=curr_st, loop_mode="BOTH")],
                repeat_count=1,
                stitches_in_consumed=curr_st,
                stitches_out=curr_st,
                color=color,
                is_row=is_row,
                note=final_note if is_last else "",
            )
        )

    return _finalize_part_rounds(part, rounds, gauge)



def _generate_shoe_boot_rounds(
    part: PartPattern,
    gauge: GaugeConfig,
) -> PartPattern:
    profile = part.profile
    color = profile.primary_color
    spec = _resolve_shoe_boot_spec(profile, gauge)

    sole_ch = spec.sole_chain
    side = sole_ch - 2
    r1_out = 2 * sole_ch + 2

    # R1: Oval sole foundation around sole_chain
    rounds: list[RoundSpec] = [
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="X", count=r1_out, loop_mode="BOTH")],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=r1_out,
            color=color,
            note="椭圆鞋底起针圈",
            instruction_cn=f"起{sole_ch}CH绕椭圆鞋底钩{r1_out}X (两端加针) ({r1_out})",
            instruction_us=f"ch {sole_ch}, work {r1_out} sc around both sides of ch for oval sole ({r1_out})",
        )
    ]

    # R2..sole_rounds: Oval end increases (+6 per round: 3V at heel, 3V at toe)
    curr_st = r1_out
    for k in range(spec.sole_rounds - 1):
        end_ops: list[StitchOperation] = []
        if k == 0:
            end_ops.append(StitchOperation(op="V", count=3, loop_mode="BOTH"))
        else:
            for _ in range(3):
                end_ops.append(StitchOperation(op="X", count=k, loop_mode="BOTH"))
                end_ops.append(StitchOperation(op="V", count=1, loop_mode="BOTH"))
        side_op = StitchOperation(op="X", count=side, loop_mode="BOTH")
        ops = [*end_ops, side_op, *end_ops, side_op]
        st_in, st_out = compute_operations_io(ops, 1)
        assert st_in == curr_st
        assert st_out == curr_st + 6
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=ops,
                repeat_count=1,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                note="椭圆鞋底两端各加3针(鞋头3V+鞋跟3V)",
            )
        )
        curr_st = st_out

    # BLO turn-up round
    rounds.append(
        _make_round_spec(
            round_num=len(rounds) + 1,
            operations=[StitchOperation(op="X", count=curr_st, loop_mode="BLO")],
            repeat_count=1,
            stitches_in_consumed=curr_st,
            stitches_out=curr_st,
            color=color,
            loop_mode="BLO",
            note="鞋底内半针(BLO)折角立边，外半针可做鞋底滚边",
        )
    )

    # Asymmetric front-toe concentrated decrease rounds
    for t_idx in range(spec.toe_decrease_rounds):
        decs = _compute_shoe_toe_decs(curr_st, t_idx, spec.toe_decrease_rounds)
        if decs > 0:
            side_total = curr_st - 2 * decs
            left_side = side_total // 2
            right_side = side_total - left_side
            ops = []
            if left_side > 0:
                ops.append(StitchOperation(op="X", count=left_side, loop_mode="BOTH"))
            ops.append(StitchOperation(op="A", count=decs, loop_mode="BOTH"))
            if right_side > 0:
                ops.append(StitchOperation(op="X", count=right_side, loop_mode="BOTH"))
            st_in, st_out = compute_operations_io(ops, 1)
            assert st_in == curr_st
            rounds.append(
                _make_round_spec(
                    round_num=len(rounds) + 1,
                    operations=ops,
                    repeat_count=1,
                    stitches_in_consumed=st_in,
                    stitches_out=st_out,
                    color=color,
                    note=f"鞋头正面集中减针塑形（前脚背{decs}A收弧）",
                )
            )
            curr_st = st_out
        else:
            rounds.append(
                _make_round_spec(
                    round_num=len(rounds) + 1,
                    operations=[StitchOperation(op="X", count=curr_st, loop_mode="BOTH")],
                    repeat_count=1,
                    stitches_in_consumed=curr_st,
                    stitches_out=curr_st,
                    color=color,
                    note="鞋面平钩过渡",
                )
            )

    # Even ankle / boot cuff rounds
    for c_idx in range(spec.cuff_rounds):
        is_last = c_idx == spec.cuff_rounds - 1
        note = ""
        if is_last:
            note = f"鞋口/靴筒收尾；{spec.strap_note}" if spec.strap_note else "鞋口/靴筒收尾"
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=[StitchOperation(op="X", count=curr_st, loop_mode="BOTH")],
                repeat_count=1,
                stitches_in_consumed=curr_st,
                stitches_out=curr_st,
                color=color,
                note=note,
            )
        )

    return _finalize_part_rounds(part, rounds, gauge)


def _zone_alignment(slot_idx: int, total_slots: int, arch_center_frac: float) -> float:
    """Cosine alignment in [-1, +1]: +1 at spine/arch center, -1 at belly/opposite side."""
    frac = (slot_idx + 0.5) / max(1, total_slots)
    return math.cos(2.0 * math.pi * (frac - arch_center_frac))


def _slot_zone_score(align: float, shaping_zone: str) -> float:
    z = (shaping_zone or "even").strip().lower()
    if z in ("top", "front", "spine", "forehead", "knee"):
        return align
    if z in ("belly", "bottom", "back", "chin", "calf", "butt"):
        return -align
    if z in ("sides", "left_right", "cheeks", "outer"):
        return -abs(align)
    return 0.0


def _dir_center_frac(direction: str, arch_axis: str = "top") -> float:
    """Map anatomical bend/bulge direction to circular fraction in [0, 1) matching 3D topology.js."""
    d = (direction or "front").strip().lower()
    if d in SAGITTAL_ZONE_FRACTIONS:
        return SAGITTAL_ZONE_FRACTIONS[d]
    if d in ("right", "outer_right"):
        return 0.75
    if d in ("left", "outer_left", "outer"):
        return 0.25
    if d in ("top", "spine", "knee"):
        return 0.25
    if d in ("belly", "bottom", "calf", "butt", "heel"):
        return 0.75
    return SAGITTAL_ZONE_FRACTIONS.get((arch_axis or "top").strip().lower(), 0.25)


def readable_bend_pairs(stitches: int) -> int:
    """Each opposing V+A consumes three inputs. Leave 70% of the rim plain."""
    return stitches // 10


def _build_opposing_va_ops(
    prev_st: int,
    bend_pairs: int,
    bend_dir: str,
    arch_axis: str,
    loop_mode: str,
    enforce_readability: bool = True,
    center_frac_override: Optional[float] = None,
    next_st: Optional[int] = None,
) -> tuple[list[StitchOperation], int, bool]:
    """Build exact zero-sum opposing V+A round (k increases on bend_dir, k decreases on opposite side).

    Maintains strict stitch conservation (st_in == prev_st, st_out == prev_st) while creating a true
    anatomical bend/joint (knee cap, ankle crease, elbow, animal hock, chin/buttock contour).
    """
    delta = (next_st if next_st is not None else prev_st) - prev_st
    if enforce_readability and not readable_bend_pairs(prev_st):
        if delta:
            return _build_sculpted_round_ops(prev_st, prev_st+delta, 0.0, 'angle', arch_axis, loop_mode, angle_frac=center_frac_override)
        return [StitchOperation(op="X", count=prev_st, loop_mode=loop_mode)], 1, False
    max_k = readable_bend_pairs(prev_st) if enforce_readability else max(1, prev_st // 4)
    k = min(max(0, bend_pairs), max_k)
    if k <= 0 or prev_st < 3 * k + 2:
        return [StitchOperation(op="X", count=prev_st, loop_mode=loop_mode)], 1, False

    center_frac = center_frac_override if center_frac_override is not None else _dir_center_frac(bend_dir, arch_axis)
    aligns = [_zone_alignment(i, prev_st, center_frac) for i in range(prev_st)]

    # Pick k contiguous or tight-cluster V slots centered at bend_dir (align ~ +1)
    v_ranked = sorted(range(prev_st), key=lambda i: aligns[i], reverse=True)
    v_count = k + max(0, delta)
    a_count = k + max(0, -delta)
    if v_count + 2*a_count > prev_st:
        return _build_sculpted_round_ops(prev_st, prev_st+delta, 0.0, 'angle', arch_axis, loop_mode, angle_frac=center_frac)
    v_slots = set(v_ranked[:v_count])

    # Pick k non-overlapping A pairs (2 slots each) centered on opposite side (align ~ -1), avoiding v_slots
    pair_candidates = sorted(
        [i for i in range(prev_st - 1) if i not in v_slots and (i + 1) not in v_slots],
        key=lambda i: 0.5 * (aligns[i] + aligns[i + 1]),
    )
    a_starts: set[int] = set()
    used_a: set[int] = set()
    for cand in pair_candidates:
        if len(a_starts) >= a_count:
            break
        if cand in used_a or (cand + 1) in used_a:
            continue
        a_starts.add(cand)
        used_a.add(cand)
        used_a.add(cand + 1)

    if len(a_starts) < a_count:
        # Fallback: reduce k to matched opposing count so stitch count stays strictly conserved
        if delta:
            return _build_sculpted_round_ops(prev_st, prev_st+delta, 0.0, 'angle', arch_axis, loop_mode, angle_frac=center_frac)
        k = len(a_starts)
        v_slots = set(v_ranked[:k])

    raw_ops: list[StitchOperation] = []
    i = 0
    while i < prev_st:
        if i in a_starts and i + 1 < prev_st:
            raw_ops.append(StitchOperation(op="A", count=1, loop_mode=loop_mode))
            i += 2
        elif i in v_slots:
            raw_ops.append(StitchOperation(op="V", count=1, loop_mode=loop_mode))
            i += 1
        else:
            raw_ops.append(StitchOperation(op="X", count=1, loop_mode=loop_mode))
            i += 1

    ops = _merge_adjacent_ops(raw_ops)
    st_in, st_out = compute_operations_io(ops, 1)
    assert st_in == prev_st and st_out == prev_st + delta
    return ops, 1, False


def _build_short_row_wedge_ops(
    curr_st: int,
    frac: float,
    bend_dir: str,
    arch_axis: str,
    loop_mode: str,
    center_frac_override: Optional[float] = None,
) -> tuple[list[StitchOperation], int, int]:
    """Build a stitch-conserving local Short Row wedge (active X arc on bend_dir + SL on opposite side).

    Returns (ops, repeat_count, active_span_stitches). Real crocheters may either turn back-and-forth
    across `active_span_stitches` or work continuous X+SL without cutting yarn; both yield identical 3D bend.
    """
    span = max(3, min(curr_st - 2, int(round(curr_st * max(0.30, min(0.75, frac))))))
    center_frac = center_frac_override if center_frac_override is not None else _dir_center_frac(bend_dir, arch_axis)
    aligns = [_zone_alignment(i, curr_st, center_frac) for i in range(curr_st)]
    ranked = sorted(range(curr_st), key=lambda i: aligns[i], reverse=True)
    active = set(ranked[:span])
    raw_ops = [
        StitchOperation(op="X" if i in active else "SL", count=1, loop_mode=loop_mode)
        for i in range(curr_st)
    ]
    ops = _merge_adjacent_ops(raw_ops)
    st_in, st_out = compute_operations_io(ops, 1)
    assert st_in == curr_st and st_out == curr_st
    return ops, 1, span


# With SDK branchYawDeg=-90, local -X is world +Z (front). The
# sagittal plane crosses the back seam and the front midpoint.
SAGITTAL_ZONE_FRACTIONS = {"front": 0.5, "back": 0.0}
SC_CAP_STEP = 6


def mirror_round_ops(ops: list[StitchOperation], repeat_count: int = 1) -> tuple[list[StitchOperation], int]:
    """Reflect each consumed interval [a, b] to [1-b, 1-a] about the seam.

    Reversing whole operations preserves multi-stitch intervals and fixes both
    sagittal endpoints. Rotating the reversed sequence by one stitch would not.
    """
    if not ops:
        return ops, repeat_count
    if repeat_count > 1 and len(ops) == 1:
        return [op.model_copy(deep=True) for op in ops], repeat_count
    unrolled: list[StitchOperation] = []
    for _ in range(max(1, repeat_count)):
        for op in ops:
            for _ in range(op.count):
                unrolled.append(op.model_copy(update={"count": 1}))
    mirrored = _merge_adjacent_ops(list(reversed(unrolled)))
    return mirrored, 1


def mirror_part_pattern(part: PartPattern, new_part_id: Optional[str] = None, new_name: Optional[str] = None) -> PartPattern:
    """Create a true left-right mirrored copy of an asymmetric PartPattern (e.g. left leg -> right leg)."""
    mirrored_rounds: list[RoundSpec] = []
    for rnd in part.rounds:
        if rnd.round_num == 1 and rnd.stitches_in_consumed == 0:
            mirrored_rounds.append(rnd.model_copy(deep=True))
            continue
        m_ops, m_rep = mirror_round_ops(rnd.operations, rnd.repeat_count)
        st_in, st_out = compute_operations_io(m_ops, m_rep)
        mirrored = rnd.model_copy(deep=True, update={
            "operations": m_ops, "repeat_count": m_rep,
            "stitches_in_consumed": st_in, "stitches_out": st_out,
        })
        mirrored.instruction_cn = format_round_instruction(mirrored, NotationSystem.CN_LETTER)
        mirrored.instruction_us = format_round_instruction(mirrored, NotationSystem.US_TERM)
        mirrored_rounds.append(mirrored)
    new_pos = (-part.profile.position_3d[0], part.profile.position_3d[1], part.profile.position_3d[2])
    sculpt = part.profile.freeform_sculpt
    if sculpt:
        sculpt = sculpt.model_copy(deep=True, update={"mirror_lr": not sculpt.mirror_lr})
    return part.model_copy(
        deep=True,
        update={
            "part_id": new_part_id or part.part_id,
            "name": new_name or part.name,
            "profile": part.profile.model_copy(deep=True, update={
                "position_3d": new_pos, "freeform_sculpt": sculpt,
            }),
            "rounds": mirrored_rounds,
        },
    )


def _pick_spaced_subset(indices: list[int], count: int) -> set[int]:
    """Select `count` items evenly spaced across sorted circular `indices`."""
    if count <= 0:
        return set()
    if count >= len(indices):
        return set(indices)
    ordered = sorted(indices)
    n = len(ordered)
    chosen: set[int] = set()
    for k in range(count):
        pos = int(math.floor((k + 0.5) * n / count))
        pos = max(0, min(n - 1, pos))
        while ordered[pos] in chosen:
            pos = (pos + 1) % n
        chosen.add(ordered[pos])
    return chosen


def _rotate_round_ops(
    ops: list[StitchOperation],
    repeat_count: int,
    phase_frac: float,
) -> tuple[list[StitchOperation], int]:
    """Circularly rotate a round's stitch sequence so shaping starts at `phase_frac` of the circumference.

    Rotation keeps every V/A intact and conserves stitches exactly; it only moves where around the
    circle each increase/decrease lands, which prevents shaping from stacking on the round seam (θ=0).
    """
    unrolled: list[StitchOperation] = []
    for _ in range(max(1, repeat_count)):
        for op in ops:
            for _ in range(op.count):
                unrolled.append(op.model_copy(update={"count": 1}))
    total_in = sum(op_in(o.op) for o in unrolled)
    if total_in <= 1:
        return ops, repeat_count
    target = int(round((phase_frac % 1.0) * total_in))
    if target <= 0 or target >= total_in:
        return ops, repeat_count
    acc = 0
    cut = -1
    for idx, o in enumerate(unrolled):
        if acc >= target:
            cut = idx
            break
        acc += op_in(o.op)
    if cut <= 0:
        return ops, repeat_count
    rotated = unrolled[cut:] + unrolled[:cut]
    return _merge_adjacent_ops(rotated), 1


def plan_oval_foundation(major: float, minor: float, stitch_width: float, row_height: float) -> dict:
    """Plan offset ellipses around one fixed foundation chain (all lengths cm).

    Six increases is the near-isotropic special case; measured gauge and the
    final ellipse perimeter decide the integer steps, rather than forcing six.
    """
    if not (major >= minor > 0 and stitch_width > 0 and row_height > 0):
        raise ValueError('Oval semiaxes and gauge must be positive and ordered')
    chain = max(2, min(59, round(2*(major-minor)/stitch_width)+1))
    count = max(1, min(64, round(minor/row_height)))
    axes = [(major-minor+minor*r/count, minor*r/count) for r in range(1,count+1)]
    perimeters = [math.pi*(3*(a+b)-math.sqrt((3*a+b)*(a+3*b))) for a,b in axes]
    stitches = [max(6,min(140,round(p/stitch_width))) for p in perimeters]
    stitches[0] = 2*chain+2
    # Never shrink while expanding the base; sub-gauge bases may be unable to
    # match the perimeter with this yarn, which remains visible in fit errors.
    for i in range(1,count):
        stitches[i] = max(stitches[i-1], stitches[i])
    return dict(chain_count=chain, round_count=count, stitches=stitches,
                semiaxes_cm=axes, perimeters_cm=perimeters,
                major_semiaxis_cm=major, minor_semiaxis_cm=minor,
                stitch_width_cm=stitch_width, row_height_cm=row_height)


def _symmetric_starts(n: int, count: int, width: int, phase: int) -> list[int]:
    """Place whole operations on mirrored slots, expanding each decrease to two inputs."""
    slots = n - (width - 1) * count
    pairs = count // 2
    pitch = slots / count
    # Move each half in opposite directions by 1/6 pitch, bounded by available space.
    shift = phase * min(pitch / 6, (pitch - 1) / 2)
    left = [min(int((i + 0.5) * pitch + shift), (slots - count % 2) // 2 - pairs + i)
            for i in range(pairs)]
    # Alternate the tie-break when the midpoint falls between two slots.
    middle = [(slots - int(phase < 0)) // 2] if count % 2 else []
    indices = left + middle + [slots - 1 - i for i in reversed(left)]
    return [slot + i * (width - 1) for i, slot in enumerate(indices)]


def _build_sculpted_round_ops(
    prev_st: int,
    next_st: int,
    arch_bias: float,
    shaping_zone: str,
    arch_axis: str,
    loop_mode: str,
    angle_frac: Optional[float] = None,
    spread: float = 0.35,
    mirror_phase: int = 0,
) -> tuple[list[StitchOperation], int, bool]:
    """Build exact-conservation ops for a sculpted round with height arching & eccentric shaping.

    When `angle_frac` is given, increases/decreases are concentrated in a lobe of width `spread`
    centred on that exact azimuth (true direction-aware placement measured from a 3D mesh).
    """
    zone = (shaping_zone or "even").strip().lower()
    diff = next_st - prev_st

    if abs(arch_bias) < 0.20 and angle_frac is None and diff:
        width = 1 if diff > 0 else 2
        count = abs(diff)
        starts = []
        if zone == "even" and mirror_phase:
            starts = _symmetric_starts(prev_st, count, width, mirror_phase)
        elif zone == "front":
            first = (prev_st - width * count) // 2
            starts = list(range(first, first + width * count, width))
        elif zone == "back":
            # Use intact operations at either side of the seam.
            first = count // 2
            starts = list(range(0, first * width, width))
            starts.extend(range(prev_st - (count - first) * width, prev_st, width))
        if starts and (count == 1 or all(
            b - a >= width for a, b in zip(starts, starts[1:])
        )):
            ops = []
            cursor = 0
            for start in starts:
                if start > cursor:
                    ops.append(StitchOperation(op="X", count=start - cursor, loop_mode=loop_mode))
                ops.append(StitchOperation(op="V" if diff > 0 else "A", count=1, loop_mode=loop_mode))
                cursor = start + width
            if cursor < prev_st:
                ops.append(StitchOperation(op="X", count=prev_st - cursor, loop_mode=loop_mode))
            return _merge_adjacent_ops(ops), 1, bool(mirror_phase)

    # Fast-path: pure uniform round with negligible arch -> standard staggered crochet notation
    if zone == "even" and angle_frac is None and abs(arch_bias) < 0.20:
        if diff == 0:
            return [StitchOperation(op="X", count=prev_st, loop_mode=loop_mode)], 1, False
        return _decompose_round_operations(
            prev_st=prev_st,
            next_st=next_st,
            stitch_type="X",
            loop_mode=loop_mode,
            is_row=False,
        )

    arch_center_frac = 0.25 if (arch_axis or "top").strip().lower() == "top" else 0.50
    aligns = [_zone_alignment(i, prev_st, arch_center_frac) for i in range(prev_st)]
    if angle_frac is not None:
        # Exact azimuth placement: score = cosine alignment to the measured bulge/indent direction
        place_aligns = [_zone_alignment(i, prev_st, angle_frac) for i in range(prev_st)]
        place_zone = "top"
        place_center = angle_frac
        spread = max(0.08, min(1.0, spread))
    elif zone in SAGITTAL_ZONE_FRACTIONS:
        place_center = SAGITTAL_ZONE_FRACTIONS[zone]
        place_aligns = [_zone_alignment(i, prev_st, place_center) for i in range(prev_st)]
        place_zone = "top"
    else:
        place_aligns = aligns
        place_zone = zone
        place_center = arch_center_frac

    # Base stitch height profile around the circumference
    # For stuffed amigurumi (0.20 <= arch_bias < 0.85), keep tight sc (X) on the arched spine
    # and shorten the flat belly with SL (0.35x height) -> strong dome arch with ZERO stuffing holes!
    base_ops: list[str] = []
    for a in aligns:
        if arch_bias >= 0.85:
            if a > 0.30:
                base_ops.append("T")
            elif a < -0.35:
                base_ops.append("SL")
            else:
                base_ops.append("X")
        elif arch_bias >= 0.20:
            belly_thresh = -0.25 if arch_bias >= 0.55 else -0.45
            if a < belly_thresh:
                base_ops.append("SL")
            else:
                base_ops.append("X")
        elif arch_bias <= -0.20:
            if a < -0.30:
                base_ops.append("F" if arch_bias <= -0.90 else "T")
            elif a > 0.35 and arch_bias <= -0.65:
                base_ops.append("SL")
            else:
                base_ops.append("X")
        else:
            base_ops.append("X")

    if diff == 0:
        ops = _merge_adjacent_ops(
            [StitchOperation(op=op, count=1, loop_mode=loop_mode) for op in base_ops]
        )
        st_in, st_out = compute_operations_io(ops, 1)
        assert st_in == prev_st and st_out == next_st
        return ops, 1, False

    if diff > 0:
        inc_count = min(diff, prev_st)
        if place_zone == "even":
            inc_slots = _pick_spaced_subset(list(range(prev_st)), inc_count)
        else:
            ranked = sorted(
                range(prev_st),
                key=lambda i: (_slot_zone_score(place_aligns[i], place_zone), -abs(i - prev_st * place_center)),
                reverse=True,
            )
            if angle_frac is not None:
                pool_size = min(prev_st, max(inc_count, int(round(spread * prev_st))))
            else:
                pool_size = min(prev_st, max(inc_count, int(round(inc_count * 1.75))))
            inc_slots = _pick_spaced_subset(ranked[:pool_size], inc_count)

        raw_ops: list[StitchOperation] = []
        for i in range(prev_st):
            b = base_ops[i]
            if i in inc_slots:
                op_name = "TV" if b == "T" else ("FV" if b == "F" else "V")
            else:
                op_name = b
            raw_ops.append(StitchOperation(op=op_name, count=1, loop_mode=loop_mode))

        ops = _merge_adjacent_ops(raw_ops)
        st_in, st_out = compute_operations_io(ops, 1)
        assert st_in == prev_st and st_out == prev_st + inc_count
        return ops, 1, False

    # diff < 0: decreases (each consumes 2 adjacent slots and emits 1 stitch)
    dec_count = min(-diff, prev_st // 2)
    pair_starts: set[int] = set()
    used_slots: set[int] = set()

    if dec_count == prev_st // 2:
        for i in range(0, dec_count * 2, 2):
            pair_starts.add(i)
            used_slots.add(i)
            used_slots.add(i + 1)
    elif place_zone == "even":
        step = prev_st / float(dec_count)
        for k in range(dec_count):
            cand = min(prev_st - 2, max(0, int(round(k * step))))
            while cand < prev_st - 1 and (cand in used_slots or (cand + 1) in used_slots):
                cand += 1
            if cand < prev_st - 1 and cand not in used_slots and (cand + 1) not in used_slots:
                pair_starts.add(cand)
                used_slots.add(cand)
                used_slots.add(cand + 1)
    else:
        pair_candidates = sorted(
            range(prev_st - 1),
            key=lambda i: (
                _slot_zone_score(0.5 * (place_aligns[i] + place_aligns[i + 1]), place_zone),
                -abs(i - prev_st * place_center),
            ),
            reverse=True,
        )
        if angle_frac is not None:
            # Spread decreases evenly across the measured indent lobe (no clumping, no seam stacking)
            pool_n = min(prev_st - 1, max(2 * dec_count + 1, int(round(spread * prev_st))))
            for cand in sorted(_pick_spaced_subset(pair_candidates[:pool_n], dec_count)):
                if cand not in used_slots and (cand + 1) not in used_slots:
                    pair_starts.add(cand)
                    used_slots.add(cand)
                    used_slots.add(cand + 1)
        # Prefer gentle spacing inside target zone first (avoid clumping when space allows)
        for cand in pair_candidates:
            if len(pair_starts) >= dec_count:
                break
            if cand in used_slots or (cand + 1) in used_slots:
                continue
            # Soft spacing: skip immediately touching pairs if plenty of candidates left
            if (cand - 1) in used_slots and len(pair_starts) * 3 < prev_st:
                continue
            pair_starts.add(cand)
            used_slots.add(cand)
            used_slots.add(cand + 1)

        # Second pass without soft spacing to guarantee exact dec_count
        if len(pair_starts) < dec_count:
            for cand in pair_candidates:
                if len(pair_starts) >= dec_count:
                    break
                if cand not in used_slots and (cand + 1) not in used_slots:
                    pair_starts.add(cand)
                    used_slots.add(cand)
                    used_slots.add(cand + 1)

    # Final safety fallback if non-contiguous greedy still fell short by 1
    if len(pair_starts) < dec_count:
        pair_starts = {i * 2 for i in range(dec_count)}

    raw_ops = []
    i = 0
    while i < prev_st:
        if i in pair_starts and i + 1 < prev_st:
            b1, b2 = base_ops[i], base_ops[i + 1]
            if "F" in (b1, b2):
                op_name = "FA"
            elif "T" in (b1, b2):
                op_name = "TA"
            else:
                op_name = "A"
            raw_ops.append(StitchOperation(op=op_name, count=1, loop_mode=loop_mode))
            i += 2
        else:
            raw_ops.append(StitchOperation(op=base_ops[i], count=1, loop_mode=loop_mode))
            i += 1

    ops = _merge_adjacent_ops(raw_ops)
    st_in, st_out = compute_operations_io(ops, 1)
    assert st_in == prev_st and st_out == prev_st - dec_count
    return ops, 1, False


def _generate_freeform_sculpt_rounds(
    part: PartPattern,
    gauge: GaugeConfig,
) -> PartPattern:
    """Generate continuous non-cylindrical sculpted rounds with arching & eccentric shaping."""
    profile = part.profile
    spec = profile.freeform_sculpt
    color_default = profile.primary_color

    # A specified sculpt setting is authoritative, followed by a specified
    # profile setting.  Older profiles with neither keep the historical
    # automatic joined-round fallback.
    if spec and "use_joined_rounds" in spec.model_fields_set:
        use_joined = spec.use_joined_rounds
    elif "joined_rounds" in profile.model_fields_set:
        use_joined = profile.joined_rounds
    else:
        use_joined = True

    if not spec or not spec.stations:
        # Auto-build a graceful arched teardrop curve from target height & diameter
        max_st = diameter_to_max_stitches(profile.max_diameter_cm, gauge)
        total_r = max(10, cm_to_rows(profile.target_height_cm, gauge))
        start_st = max(6, profile.start_stitches)
        end_st = 6 if profile.closed_end else max(12, max_st // 2)
        r_mid1 = max(2, int(round(total_r * 0.25)))
        r_peak = max(r_mid1 + 2, int(round(total_r * 0.55)))
        r_mid2 = max(r_peak + 1, int(round(total_r * 0.78)))
        stations = [
            ProfileStation(round_index=1, target_stitches=start_st, arch_bias=0.0, shaping_zone="even", note="自由雕塑环起"),
            ProfileStation(round_index=r_mid1, target_stitches=max(start_st + 6, int(round(max_st * 0.62))), arch_bias=-0.35, shaping_zone="top", note="前段偏心上抬过渡"),
            ProfileStation(round_index=r_peak, target_stitches=max_st, arch_bias=0.45, shaping_zone="top", note="脊背拱弧最宽处"),
            ProfileStation(round_index=r_mid2, target_stitches=max(end_st + 6, int(round(max_st * 0.72))), arch_bias=0.45, shaping_zone="even", note="后背弧线收拢"),
            ProfileStation(round_index=total_r, target_stitches=end_st, arch_bias=0.0, shaping_zone="even", note="尾部收口"),
        ]
        arch_axis = "top"
    else:
        stations = sorted(spec.stations, key=lambda s: s.round_index)
        arch_axis = spec.arch_axis or "top"
    mirror_lr = bool(spec.mirror_lr) if spec else False
    enforce_readability = bool(spec.enforce_readability) if spec else True
    stagger_phase = bool(getattr(spec, "stagger_phase", True)) if spec else True
    cap_enabled = not profile.intentional_ruffle and profile.open_arc_span_rad is None
    opening_cap = cap_enabled and has_closed_ring_start(part, stations[0].target_stitches)
    closing_start = closing_cap_start(part, [s.target_stitches for s in stations])

    # Expand stations into per-round interpolated schedule:
    # (target_st, arch_bias, shaping_zone, loop_mode, color, note, bend_pairs, bend_dir, short_rows, short_row_frac,
    #  shaping_angle_frac, shaping_spread, bend_angle_frac)
    planned: list[tuple] = []
    s0 = stations[0]
    curr_color = s0.color or color_default
    planned.append((
        s0.target_stitches,
        s0.arch_bias,
        s0.shaping_zone,
        s0.loop_mode,
        curr_color,
        s0.note,
        0,
        s0.bend_dir,
        0,
        s0.short_row_frac,
        None,
        s0.shaping_spread,
        None,
    ))

    for idx in range(len(stations) - 1):
        sa = stations[idx]
        sb = stations[idx + 1]
        span = max(1, sb.round_index - sa.round_index)
        st_a = planned[-1][0]
        st_b = sb.target_stitches
        opening_cap = opening_cap and st_b >= st_a
        cap_segment = opening_cap or idx >= closing_start
        if cap_segment:
            span = max(span, math.ceil(abs(st_b - st_a) / SC_CAP_STEP))
        next_color = sb.color or curr_color

        for step in range(1, span + 1):
            t = step / float(span)
            is_end = step == span
            # Linear circumference growth gives the usual +6/-6 single-crochet cap.
            eased_t = 0.5 - 0.5 * math.cos(math.pi * t) if span >= 3 and not cap_segment else t
            raw_target = st_a + (st_b - st_a) * eased_t
            step_target = st_b if is_end else max(6, int(round(raw_target)))
            step_arch = sb.arch_bias if is_end else (sa.arch_bias + (sb.arch_bias - sa.arch_bias) * t)
            step_zone = sb.shaping_zone
            step_color = next_color if is_end else curr_color
            step_loop = sb.loop_mode if is_end else "BOTH"
            step_note = sb.note if is_end else ""
            step_bend_pairs = sb.bend_pairs if is_end else 0
            step_bend_dir = sb.bend_dir
            step_short_rows = sb.short_rows if is_end else 0
            step_sr_frac = sb.short_row_frac
            step_angle = sb.shaping_angle_frac
            step_spread = sb.shaping_spread
            step_bend_angle = sb.bend_angle_frac if is_end else None

            # Enforce physical curvature step bounds automatically
            while True:
                prev_st = planned[-1][0]
                prev_r = len(planned)
                diff = step_target - prev_st
                if diff > 0:
                    cap = _max_valid_increase(prev_st, prev_r)
                    if opening_cap:
                        cap = min(cap, SC_CAP_STEP, prev_st // 2 if prev_r > 1 else prev_st)
                    elif prev_r > 1 and not profile.intentional_ruffle:
                        cap = min(cap, max(1, prev_st // 2))
                    if diff > cap:
                        trans_st = _choose_transition_step(prev_st, step_target, cap)
                        planned.append((trans_st, step_arch, step_zone, "BOTH", curr_color, "自由雕塑平滑加针过渡", 0, step_bend_dir, 0, step_sr_frac, step_angle, step_spread, None))
                        continue
                elif diff < 0:
                    cap = _max_valid_decrease(prev_st)
                    if cap_segment:
                        cap = min(cap, SC_CAP_STEP)
                    if -diff > cap:
                        trans_st = _choose_transition_step(prev_st, step_target, cap)
                        planned.append((trans_st, step_arch, step_zone, "BOTH", curr_color, "自由雕塑平滑减针过渡", 0, step_bend_dir, 0, step_sr_frac, step_angle, step_spread, None))
                        continue
                break

            planned.append((
                step_target,
                step_arch,
                step_zone,
                step_loop,
                step_color,
                step_note,
                step_bend_pairs,
                step_bend_dir,
                step_short_rows,
                step_sr_frac,
                step_angle,
                step_spread,
                step_bend_angle,
            ))

        curr_color = next_color

    rounds: list[RoundSpec] = []
    is_ch_start = profile.start_method.upper() == "CH"
    opening_cap = cap_enabled and has_closed_ring_start(part, stations[0].target_stitches)

    phase = 1
    for idx, (
        target_st,
        arch_bias,
        shaping_zone,
        loop_mode,
        color,
        note,
        bend_pairs,
        bend_dir,
        short_rows,
        short_row_frac,
        shaping_angle_frac,
        shaping_spread,
        bend_angle_frac,
    ) in enumerate(planned):
        eff_loop = loop_mode if loop_mode in ("BOTH", "BLO", "FLO") else "BOTH"
        if idx == 0:
            r1_op = "CH" if is_ch_start else "X"
            oval_chain = profile.oval_chain
            if oval_chain:
                r1_op = "X"
            rounds.append(
                _make_round_spec(
                    round_num=1,
                    operations=[StitchOperation(op=r1_op, count=target_st, loop_mode="BOTH")],
                    repeat_count=1,
                    stitches_in_consumed=0,
                    stitches_out=target_st,
                    color=color,
                    note=note or "自由雕塑起针圈",
                    is_row=profile.open_arc_span_rad is not None,
                    instruction_cn=(f"起{oval_chain}CH，沿锁针两侧绕钩{target_st}X ({target_st})" if oval_chain else None),
                    instruction_us=(f"ch {oval_chain}, work {target_st} sc around both sides ({target_st})" if oval_chain else None),
                )
            )
            continue

        prev_st = rounds[-1].stitches_out
        opening_cap = opening_cap and target_st >= prev_st
        if opening_cap and idx > 1 and target_st - prev_st >= max(4, prev_st // 3 + 1):
            shaping_zone = "even"
            shaping_angle_frac = None
        if bend_pairs > 0:
            ops, rep, staggered = _build_opposing_va_ops(
                prev_st=prev_st,
                bend_pairs=bend_pairs,
                bend_dir=bend_dir,
                arch_axis=arch_axis,
                loop_mode=eff_loop,
                enforce_readability=enforce_readability,
                center_frac_override=bend_angle_frac,
                next_st=target_st,
            )
            eff_note = note or f"同圈对冲关节塑形({bend_dir}侧V / 对侧A)"
        else:
            symmetric = (
                stagger_phase and target_st != prev_st and shaping_angle_frac is None
                and (shaping_zone or "even").strip().lower() == "even"
                and abs(arch_bias) < 0.20 and profile.open_arc_span_rad is None
                and not profile.intentional_ruffle
            )
            if symmetric:
                phase = -phase
            ops, rep, staggered = _build_sculpted_round_ops(
                mirror_phase=phase if symmetric else 0,
                prev_st=prev_st,
                next_st=target_st,
                arch_bias=arch_bias,
                shaping_zone=shaping_zone,
                arch_axis=arch_axis,
                loop_mode=eff_loop,
                angle_frac=shaping_angle_frac,
                spread=shaping_spread,
            )
            eff_note = note

        if mirror_lr:
            ops, rep = mirror_round_ops(ops, rep)

        st_in, st_out = compute_operations_io(ops, rep)
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=ops,
                repeat_count=rep,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                loop_mode=eff_loop,
                staggered=staggered,
                note=eff_note,
                is_row=profile.open_arc_span_rad is not None,
            )
        )
        if shaping_zone in SAGITTAL_ZONE_FRACTIONS and shaping_angle_frac is None and not bend_pairs and st_in != st_out:
            rounds[-1].shaping_zone = shaping_zone

        # Optional stitch-conserving local Short Rows (wedge rows) for 45°~90° sharp bends without holes
        wedge = round(st_out * short_row_frac)
        eff_sr = short_rows if not enforce_readability or min(wedge, st_out - wedge) >= 3 else 0
        for sr_i in range(eff_sr):
            sr_ops, sr_rep, active_span = _build_short_row_wedge_ops(
                curr_st=st_out,
                frac=short_row_frac,
                bend_dir=bend_dir,
                arch_axis=arch_axis,
                loop_mode="BOTH",
                center_frac_override=bend_angle_frac,
            )
            if mirror_lr:
                sr_ops, sr_rep = mirror_round_ops(sr_ops, sr_rep)
            sr_in, sr_out = compute_operations_io(sr_ops, sr_rep)
            rounds.append(
                _make_round_spec(
                    round_num=len(rounds) + 1,
                    operations=sr_ops,
                    repeat_count=sr_rep,
                    stitches_in_consumed=sr_in,
                    stitches_out=sr_out,
                    color=color,
                    loop_mode="BOTH",
                    staggered=False,
                    note=f"局部引返弯折行 {sr_i + 1}/{eff_sr}（{bend_dir}侧加长 {active_span} 针，实钩可往返引返或按 X+SL 连续弯折）",
                )
            )

    updated_profile = profile.model_copy(
        deep=True,
        update={"joined_rounds": use_joined},
    )
    updated_part = part.model_copy(
        deep=True,
        update={
            "profile": updated_profile,
            "rounds": rounds,
        },
    )
    updated_part.estimated_yarn_grams = estimate_weighted_yarn_grams(updated_part, gauge)
    return updated_part


def _generate_multi_branch_rounds(part: PartPattern, gauge: GaugeConfig) -> PartPattern:
    """Topology Family 2: Generic N-branch merge (2-dome heart, 5-finger palm, antlers, cactus, octopus)."""
    profile = part.profile
    spec = profile.multi_branch or MultiBranchSpec()
    color = profile.primary_color
    b_cnt = spec.branch_count
    b_st = spec.branch_stitches
    bridge = spec.bridge_chains
    total_join = b_cnt * b_st + (b_cnt * 2 * bridge if bridge > 0 and b_cnt == 2 else max(0, (b_cnt - 1) * 2 * bridge))

    rounds: list[RoundSpec] = []
    # R1: Bridge-join merge round (represents joining N pre-crocheted branches into one unified tube)
    join_ops: list[StitchOperation] = []
    if bridge > 0:
        for bi in range(b_cnt):
            join_ops.append(StitchOperation(op="X", count=b_st))
            if b_cnt == 2 or bi < b_cnt - 1:
                join_ops.append(StitchOperation(op="CH", count=bridge))
        if b_cnt == 2:
            # Opposite side of bridge chains already accounted when building closed perimeter
            join_ops = [StitchOperation(op="X", count=b_st), StitchOperation(op="CH", count=bridge)]
            rep = 2
            # Add extra return side bridge count cleanly via X so stitch_out == total_join
            extra = total_join - (b_st + bridge) * 2
            if extra > 0:
                join_ops = [StitchOperation(op="X", count=b_st + extra // 2), StitchOperation(op="CH", count=bridge)]
        else:
            join_ops = _merge_adjacent_ops(join_ops)
            rep = 1
    else:
        join_ops = [StitchOperation(op="X", count=b_st * b_cnt)]
        rep = 1

    _, r1_out = compute_operations_io(join_ops, rep)
    rounds.append(
        _make_round_spec(
            round_num=1,
            operations=join_ops,
            repeat_count=rep,
            stitches_in_consumed=0,
            stitches_out=r1_out,
            color=color,
            note=f"通用 {b_cnt} 分支合并圈：将 {b_cnt} 个{spec.branch_label}（各 {b_st} 针）用 {bridge}CH 锁针桥接为统一主干",
        )
    )

    curr = r1_out
    end_st = max(6, min(curr, spec.end_stitches))
    total_post = max(2, spec.post_merge_rounds)
    for step in range(1, total_post + 1):
        t = step / float(total_post)
        if spec.taper_mode == "straight":
            target = curr
        elif spec.taper_mode == "waist":
            # Gentle waist taper in middle, slight re-expand toward chest
            waist = max(end_st, int(round(r1_out * 0.72)))
            target = int(round(r1_out + (waist - r1_out) * math.sin(math.pi * min(1.0, t))))
        else:
            # heart_point: smooth taper to pointed/closed tip
            eased = t * t
            target = max(end_st, int(round(r1_out + (end_st - r1_out) * eased)))

        # Clamp single-round decrease
        if target < curr:
            cap = _max_valid_decrease(curr)
            target = max(target, curr - cap)
        elif target > curr:
            cap = _max_valid_increase(curr, len(rounds))
            target = min(target, curr + cap)

        ops, rep_c, stag = _decompose_round_operations(curr, target, "X", "BOTH", False)
        st_in, st_out = compute_operations_io(ops, rep_c)
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=ops,
                repeat_count=rep_c,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                staggered=stag,
                note="合并后收尖塑形" if step == total_post and target < curr else "",
            )
        )
        curr = st_out

    return _finalize_part_rounds(part, rounds, gauge)


def _generate_flat_contour_rounds(part: PartPattern, gauge: GaugeConfig) -> PartPattern:
    """Topology Family 3A: Arbitrary 2D silhouette flat panel (leaves, wings, petals, clouds, collars)."""
    profile = part.profile
    spec = profile.flat_contour or FlatContourSpec(row_widths=[4, 6, 8, 10, 10, 8, 6, 4])
    widths = [max(2, int(w)) for w in (spec.row_widths or [4, 6, 8, 8, 6, 4])]
    st_type = (spec.stitch_type or "X").upper()
    if st_type not in ("X", "T", "F"):
        st_type = "X"
    color = profile.primary_color

    rounds: list[RoundSpec] = []
    # Row 1: foundation chain / row
    w0 = widths[0]
    rounds.append(
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="CH", count=w0)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=w0,
            color=color,
            is_row=True,
            note=f"2D轮廓片锁针起针（起 {w0}CH，立 1CH 翻转）",
        )
    )

    prev = w0
    for idx, target in enumerate(widths[1:], start=2):
        # Clamp per-row edge expansion/contraction to valid crochet step bounds
        diff = target - prev
        if diff > 0:
            eff_target = prev + min(diff, prev)
        elif diff < 0:
            eff_target = prev - min(-diff, prev // 2)
        else:
            eff_target = prev

        # Edge-symmetric increase/decrease looks cleanest for leaves/wings/petals!
        d = eff_target - prev
        if d == 0:
            ops = [StitchOperation(op=st_type, count=prev)]
            rep = 1
            stag = False
        elif d == 2 and prev >= 2:
            v_op = "TV" if st_type == "T" else ("FV" if st_type == "F" else "V")
            mid = prev - 2
            ops = [StitchOperation(op=v_op, count=1)]
            if mid > 0:
                ops.append(StitchOperation(op=st_type, count=mid))
            ops.append(StitchOperation(op=v_op, count=1))
            rep = 1
            stag = False
        elif d == -2 and prev >= 4:
            a_op = "TA" if st_type == "T" else ("FA" if st_type == "F" else "A")
            mid = prev - 4
            ops = [StitchOperation(op=a_op, count=1)]
            if mid > 0:
                ops.append(StitchOperation(op=st_type, count=mid))
            ops.append(StitchOperation(op=a_op, count=1))
            rep = 1
            stag = False
        else:
            ops, rep, stag = _decompose_round_operations(prev, eff_target, st_type, "BOTH", True)

        st_in, st_out = compute_operations_io(ops, rep)
        rounds.append(
            _make_round_spec(
                round_num=idx,
                operations=ops,
                repeat_count=rep,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                is_row=True,
                staggered=stag,
                note="往返片边缘加针展宽" if d > 0 else ("往返片边缘减针收窄" if d < 0 else "往返片平直过渡"),
            )
        )
        prev = st_out

    if spec.add_border_round and prev >= 2:
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=[StitchOperation(op="X", count=prev)],
                repeat_count=1,
                stitches_in_consumed=prev,
                stitches_out=prev,
                color=color,
                is_row=True,
                note="轮廓片外缘短针包边定型（实钩可沿四周整圈匀钩短针锁边）",
            )
        )

    return _finalize_part_rounds(part, rounds, gauge)


def _generate_polyhedron_box_rounds(part: PartPattern, gauge: GaugeConfig) -> PartPattern:
    """Topology Family 3B: Cornered polyhedron / box / house / star (W-corner increases + BLO wall)."""
    profile = part.profile
    spec = profile.polyhedron_box or PolyhedronBoxSpec()
    sides = spec.sides
    corner_op = "W" if (spec.corner_op or "W").upper() == "W" else "V"
    inc_per_corner = 2 if corner_op == "W" else 1
    color = profile.primary_color

    rounds: list[RoundSpec] = []
    # R1: base polygon ring (sides * 2 stitches for clean corners)
    r1_st = sides * 2 if corner_op == "W" else sides * 2
    rounds.append(
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="X", count=r1_st)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=r1_st,
            color=color,
            note=f"{sides} 边形中心环起（每边 2 针）",
        )
    )

    curr = r1_st
    for br in range(2, spec.base_rounds + 1):
        side_x = (curr // sides) - 1
        ops: list[StitchOperation] = []
        if side_x > 0:
            ops.append(StitchOperation(op="X", count=side_x))
        ops.append(StitchOperation(op=corner_op, count=1))
        st_in, st_out = compute_operations_io(ops, sides)
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=ops,
                repeat_count=sides,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                note=f"{sides} 棱角定点 {corner_op} 加针扩展底面",
            )
        )
        curr = st_out

    # Vertical walls with BLO crease on first wall round
    for wr in range(1, spec.wall_rounds + 1):
        lm = "BLO" if wr == 1 else "BOTH"
        rounds.append(
            _make_round_spec(
                round_num=len(rounds) + 1,
                operations=[StitchOperation(op="X", count=curr, loop_mode=lm)],
                repeat_count=1,
                stitches_in_consumed=curr,
                stitches_out=curr,
                color=color,
                loop_mode=lm,
                note="BLO 内半针立起清晰盒壁折棱" if wr == 1 else f"立体盒壁第 {wr} 圈",
            )
        )

    if spec.closed_top and spec.wall_rounds > 0:
        dec_op = "M" if corner_op == "W" else "A"
        dec_consume = 3 if dec_op == "M" else 2
        for tr in range(spec.base_rounds - 1):
            per_side = curr // sides
            if per_side < dec_consume:
                break
            side_x = per_side - dec_consume
            ops = []
            if side_x > 0:
                ops.append(StitchOperation(op="X", count=side_x))
            ops.append(StitchOperation(op=dec_op, count=1))
            lm = "BLO" if tr == 0 else "BOTH"
            for o in ops:
                o.loop_mode = lm
            st_in, st_out = compute_operations_io(ops, sides)
            rounds.append(
                _make_round_spec(
                    round_num=len(rounds) + 1,
                    operations=ops,
                    repeat_count=sides,
                    stitches_in_consumed=st_in,
                    stitches_out=st_out,
                    color=color,
                    loop_mode=lm,
                    note="BLO 顶盖折棱并对称棱角收口" if tr == 0 else "棱角对称收顶",
                )
            )
            curr = st_out

    return _finalize_part_rounds(part, rounds, gauge)


def _generate_rolled_ribbon_rounds(part: PartPattern, gauge: GaugeConfig) -> PartPattern:
    """Topology Family 5: 1D spiral curls, rolled 3D roses, vines, and ruffle trims."""
    profile = part.profile
    spec = profile.rolled_ribbon or RolledRibbonSpec()
    n_ch = spec.base_chain
    st = (spec.petal_stitch or "F").upper()
    if st not in ("X", "T", "F"):
        st = "F"
    color = profile.primary_color

    rounds: list[RoundSpec] = [
        _make_round_spec(
            round_num=1,
            operations=[StitchOperation(op="CH", count=n_ch)],
            repeat_count=1,
            stitches_in_consumed=0,
            stitches_out=n_ch,
            color=color,
            is_row=True,
            note=f"起 {n_ch} 锁针作为长带基链",
        )
    ]

    if spec.style == "spiral_curl":
        inc_op = "W" if spec.petal_density >= 3 else "V"
        ops = [StitchOperation(op=inc_op, count=1)]
        st_in, st_out = compute_operations_io(ops, n_ch)
        rounds.append(
            _make_round_spec(
                round_num=2,
                operations=ops,
                repeat_count=n_ch,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                is_row=True,
                note="每针回钩高倍扩针，自然盘绕成弹性螺旋卷/藤蔓",
            )
        )
    elif spec.style == "ruffle_wave":
        inc_op = "FV" if st == "F" else ("TV" if st == "T" else "V")
        ops = [StitchOperation(op=inc_op, count=1)]
        st_in, st_out = compute_operations_io(ops, n_ch)
        rounds.append(
            _make_round_spec(
                round_num=2,
                operations=ops,
                repeat_count=n_ch,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                color=color,
                is_row=True,
                note="全行加针撑出柔和荷叶边波浪起伏",
            )
        )
    else:
        # rose_petal: R2 foundation spaces -> R3 alternating scallop petals (SL + W/FV shells)
        rounds.append(
            _make_round_spec(
                round_num=2,
                operations=[StitchOperation(op="X", count=n_ch)],
                repeat_count=1,
                stitches_in_consumed=n_ch,
                stitches_out=n_ch,
                color=color,
                is_row=True,
                note="花瓣底基行（为盘卷留出平整底边）",
            )
        )
        # Group into 3-stitch petal scallops: (SL, W, X) -> consumes 3, emits 5 -> strong organic rose curl!
        groups = n_ch // 3
        rem = n_ch % 3
        petal_ops = [StitchOperation(op="SL", count=1), StitchOperation(op="W", count=1), StitchOperation(op=st, count=1)]
        if rem == 0:
            st_in, st_out = compute_operations_io(petal_ops, groups)
            rounds.append(
                _make_round_spec(
                    round_num=3,
                    operations=petal_ops,
                    repeat_count=groups,
                    stitches_in_consumed=st_in,
                    stitches_out=st_out,
                    color=color,
                    is_row=True,
                    note=f"花瓣扇贝波浪行（共 {groups} 片连续花瓣，由内向外顺时针卷起缝合底边即成 3D 玫瑰）",
                )
            )
        else:
            flat_ops: list[StitchOperation] = []
            for _ in range(groups):
                flat_ops.extend([op.model_copy() for op in petal_ops])
            flat_ops.append(StitchOperation(op="X", count=rem))
            flat_ops = _merge_adjacent_ops(flat_ops)
            st_in, st_out = compute_operations_io(flat_ops, 1)
            rounds.append(
                _make_round_spec(
                    round_num=3,
                    operations=flat_ops,
                    repeat_count=1,
                    stitches_in_consumed=st_in,
                    stitches_out=st_out,
                    color=color,
                    is_row=True,
                    note=f"花瓣扇贝波浪行（共 {groups} 片连续花瓣，卷绕缝合底边即成 3D 玫瑰）",
                )
            )

    return _finalize_part_rounds(part, rounds, gauge)


_STITCH_TOKEN_RE = re.compile(
    r"^(?:(\d+)\s*)?(SKIP|TV|TA|FV|FA|CH|SL|X|V|A|T|F|W|M|空)(?:\s*\(\s*(BLO|FLO|BOTH)\s*\))?$",
    re.IGNORECASE,
)
_GROUP_SEGMENT_RE = re.compile(
    r"^\(\s*(.+?)\s*\)(?:\s*(?:\*|x|X|×)\s*(-?\d+))?$"
)
_LOOP_PREFIX_RE = re.compile(r"^(BLO|FLO|BOTH)(?:[\s,:：]+)", re.IGNORECASE)
_TRAILING_COUNT_RE = re.compile(r"\s*\(\s*\d+\s*\)\s*$")
_R1_PREFIX_RE = re.compile(r"^(?:环起|MR[\s,:：]*|起)", re.IGNORECASE)


def _split_top_level_segments(text: str) -> list[str]:
    """Split an expression by commas / plus signs at parenthesis depth 0."""
    segments: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
            if depth > 1:
                raise ValueError(f"Nested parentheses are not supported in stitch expression: {text!r}")
            buf.append(ch)
        elif ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"Unmatched ')' in stitch expression: {text!r}")
            buf.append(ch)
        elif ch in (",", "，", "+") and depth == 0:
            seg = "".join(buf).strip()
            if not seg:
                raise ValueError(f"Empty segment in stitch expression: {text!r}")
            segments.append(seg)
            buf = []
        else:
            buf.append(ch)

    if depth != 0:
        raise ValueError(f"Unclosed '(' in stitch expression: {text!r}")

    tail = "".join(buf).strip()
    if not tail:
        raise ValueError(f"Trailing separator or empty segment in stitch expression: {text!r}")
    segments.append(tail)
    return segments


def _parse_single_stitch_token(token: str, round_loop_mode: str) -> StitchOperation:
    m = _STITCH_TOKEN_RE.match(token.strip())
    if not m:
        raise ValueError(f"Invalid stitch token: {token!r}")
    raw_count, raw_op, raw_loop = m.groups()
    count = int(raw_count) if raw_count is not None else 1
    if count <= 0:
        raise ValueError(f"Stitch count must be positive in token: {token!r}")
    op_code = "SKIP" if raw_op == "空" else raw_op.upper()
    tok_loop = raw_loop.upper() if raw_loop is not None else round_loop_mode
    return StitchOperation(op=op_code, count=count, loop_mode=tok_loop)


def parse_stitch_expression(
    expr: str,
    prev_stitches: int,
    default_color: str = "奶白色",
    default_loop_mode: str = "BOTH",
) -> dict:
    """Parse concise crochet shorthand (e.g. '(2X, V)*6', 'BLO 24X', '6X, 3V, 6X') into exact round data."""
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError("Stitch expression cannot be empty.")
    if prev_stitches < 0:
        raise ValueError("prev_stitches must be non-negative.")

    norm_default_loop = default_loop_mode.strip().upper()
    if norm_default_loop not in ("BOTH", "BLO", "FLO"):
        raise ValueError(f"Unsupported loop_mode: {default_loop_mode!r}")

    text = expr.strip()
    fold_match = re.fullmatch(r"(?:FOLD|FLAT|对折钩|对折|平收)\s*(\d+)X", text, re.I)
    if fold_match:
        count = int(fold_match.group(1))
        if count < 1 or count * 2 != prev_stitches:
            raise ValueError("对折行必须消耗上一圈两层全部针数")
        rnd = _make_round_spec(round_num=2, operations=[StitchOperation(op="FOLD",count=count)], repeat_count=1, stitches_in_consumed=prev_stitches, stitches_out=count, color=default_color, is_row=True)
        return {"operations": rnd.operations, "repeat_count": 1, "stitches_in_consumed": prev_stitches, "stitches_out": count, "loop_mode": default_loop_mode, "instruction_cn": rnd.instruction_cn, "instruction_us": rnd.instruction_us}

    # Strip optional trailing total count like "(24)" when it is not the entire expression
    candidate = _TRAILING_COUNT_RE.sub("", text).strip()
    if candidate:
        text = candidate

    is_r1_start = prev_stitches == 0
    r1_match = _R1_PREFIX_RE.match(text)
    if r1_match:
        is_r1_start = True
        text = text[r1_match.end() :].strip()

    loop_mode = norm_default_loop
    loop_match = _LOOP_PREFIX_RE.match(text)
    if loop_match:
        loop_mode = loop_match.group(1).upper()
        text = text[loop_match.end() :].strip()

    if not text:
        raise ValueError(f"No stitch operations found in expression: {expr!r}")

    raw_segments = _split_top_level_segments(text)
    parsed_segments: list[tuple[list[StitchOperation], int, bool]] = []

    for seg in raw_segments:
        if seg.startswith("("):
            gm = _GROUP_SEGMENT_RE.match(seg)
            if not gm:
                raise ValueError(f"Malformed repeat group: {seg!r}")
            inner_str, rep_str = gm.groups()
            rep = int(rep_str) if rep_str is not None else 1
            if rep <= 0:
                raise ValueError(f"Repeat count must be positive in group: {seg!r}")
            inner_tokens = [tok.strip() for tok in re.split(r"[,，+]", inner_str)]
            if not inner_tokens or any(not tok for tok in inner_tokens):
                raise ValueError(f"Empty token inside repeat group: {seg!r}")
            group_ops = [_parse_single_stitch_token(tok, loop_mode) for tok in inner_tokens]
            parsed_segments.append((group_ops, rep, True))
        else:
            op = _parse_single_stitch_token(seg, loop_mode)
            parsed_segments.append(([op], 1, False))

    if len(parsed_segments) == 1 and parsed_segments[0][2]:
        operations = parsed_segments[0][0]
        repeat_count = parsed_segments[0][1]
    else:
        operations = []
        for seg_ops, seg_rep, _ in parsed_segments:
            for _ in range(seg_rep):
                operations.extend(seg_ops)
        repeat_count = 1

    calc_in, calc_out = compute_operations_io(operations, repeat_count)
    stitches_in_consumed = 0 if is_r1_start else calc_in
    stitches_out = calc_out
    exposes_unused_loops = (
        "FLO"
        if loop_mode == "BLO"
        else ("BLO" if loop_mode == "FLO" else None)
    )

    temp_spec = RoundSpec(
        round_num=1 if is_r1_start else 2,
        loop_mode=loop_mode,
        color=default_color,
        operations=operations,
        repeat_count=repeat_count,
        stitches_in_consumed=stitches_in_consumed,
        stitches_out=stitches_out,
        exposes_unused_loops=exposes_unused_loops,
    )
    return {
        "operations": operations,
        "repeat_count": repeat_count,
        "stitches_in_consumed": stitches_in_consumed,
        "stitches_out": stitches_out,
        "loop_mode": loop_mode,
        "exposes_unused_loops": exposes_unused_loops,
        "instruction_cn": format_round_instruction(temp_spec, NotationSystem.CN_LETTER),
        "instruction_us": format_round_instruction(temp_spec, NotationSystem.US_TERM),
    }


def generate_part_rounds(
    part: PartPattern,
    gauge: GaugeConfig,
) -> PartPattern:
    """Deterministically generate all rounds and yarn estimate for a PartPattern."""
    profile = part.profile

    # Dispatch v2 specialized structure primitives
    if profile.shape == ShapePrimitive.HAIR_WIG:
        return _generate_hair_wig_rounds(part, gauge)
    if profile.shape == ShapePrimitive.JOINED_TUBES:
        return _generate_joined_tubes_rounds(part, gauge)
    if profile.shape == ShapePrimitive.RAGLAN_TOP:
        return _generate_raglan_top_rounds(part, gauge)
    if profile.shape == ShapePrimitive.PLEATED_SKIRT:
        return _generate_pleated_skirt_rounds(part, gauge)
    if profile.shape == ShapePrimitive.SHOE_BOOT:
        return _generate_shoe_boot_rounds(part, gauge)
    if profile.shape == ShapePrimitive.FREEFORM_SCULPT:
        return _generate_freeform_sculpt_rounds(part, gauge)
    if profile.shape == ShapePrimitive.MULTI_BRANCH:
        return _generate_multi_branch_rounds(part, gauge)
    if profile.shape == ShapePrimitive.FLAT_CONTOUR:
        return _generate_flat_contour_rounds(part, gauge)
    if profile.shape == ShapePrimitive.POLYHEDRON_BOX:
        return _generate_polyhedron_box_rounds(part, gauge)
    if profile.shape == ShapePrimitive.ROLLED_RIBBON:
        return _generate_rolled_ribbon_rounds(part, gauge)

    is_row = profile.shape in FLAT_SHAPES
    is_ch_start = profile.start_method.upper() == "CH" or is_row

    keyframes = _normalize_keyframes(profile, gauge)

    # Expand keyframes into a per-round plan with smooth curvature transition rounds
    # Each entry: (target_stitches, stitch_type, loop_mode, color, note)
    planned: list[tuple[int, str, str, str, str]] = []

    kf0 = keyframes[0]
    curr_color = kf0.color or profile.primary_color
    curr_stitch = kf0.stitch_type or "X"
    planned.append((kf0.target_stitches, curr_stitch, "BOTH", curr_color, kf0.note))
    opening_cap = not profile.intentional_ruffle and not is_ch_start and has_closed_ring_start(part, kf0.target_stitches)
    closing_start = closing_cap_start(part, [kf.target_stitches for kf in keyframes]) if not is_row else len(keyframes)

    for idx in range(len(keyframes) - 1):
        kf_a = keyframes[idx]
        kf_b = keyframes[idx + 1]
        span = max(1, kf_b.round_index - kf_a.round_index)
        st_a = planned[-1][0]
        st_b = kf_b.target_stitches

        next_color = kf_b.color or curr_color
        next_stitch = kf_b.stitch_type or curr_stitch
        opening_cap = opening_cap and st_b >= st_a

        for step in range(1, span + 1):
            is_endpoint = step == span
            raw_target = st_a + (st_b - st_a) * (step / span)
            step_target = st_b if is_endpoint else max(3, int(round(raw_target)))

            # Insert transition rounds if single-round delta violates physical curvature
            while True:
                prev_st = planned[-1][0]
                prev_r = len(planned)
                diff = step_target - prev_st

                if diff > 0:
                    cap = _max_valid_increase(prev_st, prev_r)
                    if opening_cap and next_stitch == "X":
                        cap = min(cap, SC_CAP_STEP, prev_st // 2 if prev_r > 1 else prev_st)
                    if diff > cap:
                        trans_st = _choose_transition_step(prev_st, step_target, cap)
                        planned.append((trans_st, curr_stitch, "BOTH", curr_color, "自动平滑加针过渡圈"))
                        continue
                elif diff < 0:
                    cap = _max_valid_decrease(prev_st)
                    if idx >= closing_start and next_stitch == "X":
                        cap = min(cap, SC_CAP_STEP)
                    if -diff > cap:
                        trans_st = _choose_transition_step(prev_st, step_target, cap)
                        planned.append((trans_st, curr_stitch, "BOTH", curr_color, "自动平滑减针过渡圈"))
                        continue
                break

            if is_endpoint:
                r_color = next_color
                r_stitch = next_stitch
                r_loop = kf_b.loop_mode
                r_note = kf_b.note
            else:
                r_color = curr_color
                r_stitch = curr_stitch
                r_loop = (
                    kf_a.loop_mode
                    if kf_a.loop_mode == kf_b.loop_mode and kf_a.loop_mode != "BOTH"
                    else "BOTH"
                )
                r_note = ""

            planned.append((step_target, r_stitch, r_loop, r_color, r_note))

        curr_color = next_color
        curr_stitch = next_stitch

    directive_map: dict[int, AsymmetricDirective] = {
        d.round_num: d for d in profile.asymmetric_directives
    }
    has_asymmetric = bool(directive_map)

    # Convert planned sequence into validated RoundSpec objects
    rounds: list[RoundSpec] = []
    prev_planned_st = planned[0][0]
    min_st_floor = 3 if is_row else 6

    for idx, (planned_st, stitch_type, loop_mode, color, base_note) in enumerate(planned):
        round_num = len(rounds) + 1
        note_parts: list[str] = [base_note] if base_note else []

        if idx == 0:
            r1_op = "CH" if is_ch_start else (stitch_type.upper() if stitch_type.upper() in BASE_STITCH_OPS else "X")
            operations = [StitchOperation(op=r1_op, count=planned_st, loop_mode="BOTH")]
            repeat_count = 1
            staggered = False
            st_in = 0
            st_out = planned_st
            effective_loop = "BOTH"
            exposed = None
            spec = RoundSpec(
                round_num=round_num,
                is_row=is_row,
                loop_mode=effective_loop,
                color=color,
                operations=operations,
                repeat_count=repeat_count,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                staggered=staggered,
                exposes_unused_loops=exposed,
                note="；".join(note_parts),
            )
            spec.instruction_cn = format_round_instruction(spec, NotationSystem.CN_LETTER)
            spec.instruction_us = format_round_instruction(spec, NotationSystem.US_TERM)
            rounds.append(spec)
            prev_planned_st = planned_st
            continue

        prev_round = rounds[-1]
        prev_st = prev_round.stitches_out
        effective_loop = loop_mode if loop_mode in ("BOTH", "BLO", "FLO") else "BOTH"
        exposed = (
            "FLO"
            if effective_loop == "BLO"
            else ("BLO" if effective_loop == "FLO" else None)
        )

        # Apply localized asymmetric shaping directive when round_num matches
        if round_num in directive_map:
            directive = directive_map[round_num]
            operations, target_st = _build_asymmetric_round_ops(
                prev_st=prev_st,
                directive=directive,
                base_stitch=stitch_type,
                loop_mode=effective_loop,
            )
            repeat_count = 1
            staggered = False
            st_in, st_out = compute_operations_io(operations, repeat_count)
            assert st_in == prev_st, f"Stitch conservation violated at R{round_num}: {st_in} != {prev_st}"
            assert st_out == target_st
            asym_note = directive.note or f"局部偏心塑形 ({directive.zone})"
            if asym_note not in note_parts:
                note_parts.append(asym_note)
            if color != prev_round.color and not profile.joined_rounds and not is_row:
                note_parts.append(SPIRAL_JOG_TIP)

            spec = RoundSpec(
                round_num=round_num,
                is_row=is_row,
                loop_mode=effective_loop,
                color=color,
                operations=operations,
                repeat_count=repeat_count,
                stitches_in_consumed=st_in,
                stitches_out=st_out,
                staggered=staggered,
                exposes_unused_loops=exposed,
                note="；".join(note_parts),
            )
            spec.instruction_cn = format_round_instruction(spec, NotationSystem.CN_LETTER)
            spec.instruction_us = format_round_instruction(spec, NotationSystem.US_TERM)
            rounds.append(spec)
            prev_planned_st = planned_st
            continue

        # Standard round: if asymmetric shaping occurred earlier, preserve relative contour smoothly
        if has_asymmetric:
            delta_planned = planned_st - prev_planned_st
            target_st = max(min_st_floor, prev_st + delta_planned)
            # Clamp steep jumps safely with transition rounds if needed
            while True:
                curr_prev = rounds[-1].stitches_out
                diff = target_st - curr_prev
                if diff > 0:
                    cap = _max_valid_increase(curr_prev, len(rounds))
                    if diff > cap:
                        trans_st = _choose_transition_step(curr_prev, target_st, cap)
                        t_ops, t_rep, t_stag = _decompose_round_operations(
                            curr_prev, trans_st, stitch_type, "BOTH", is_row
                        )
                        t_in, t_out = compute_operations_io(t_ops, t_rep)
                        rounds.append(
                            _make_round_spec(
                                round_num=len(rounds) + 1,
                                operations=t_ops,
                                repeat_count=t_rep,
                                stitches_in_consumed=t_in,
                                stitches_out=t_out,
                                color=color,
                                is_row=is_row,
                                staggered=t_stag,
                                note="自动平滑加针过渡圈",
                            )
                        )
                        continue
                elif diff < 0:
                    cap = _max_valid_decrease(curr_prev)
                    if -diff > cap:
                        trans_st = _choose_transition_step(curr_prev, target_st, cap)
                        t_ops, t_rep, t_stag = _decompose_round_operations(
                            curr_prev, trans_st, stitch_type, "BOTH", is_row
                        )
                        t_in, t_out = compute_operations_io(t_ops, t_rep)
                        rounds.append(
                            _make_round_spec(
                                round_num=len(rounds) + 1,
                                operations=t_ops,
                                repeat_count=t_rep,
                                stitches_in_consumed=t_in,
                                stitches_out=t_out,
                                color=color,
                                is_row=is_row,
                                staggered=t_stag,
                                note="自动平滑减针过渡圈",
                            )
                        )
                        continue
                break
            prev_round = rounds[-1]
            prev_st = prev_round.stitches_out
            round_num = len(rounds) + 1
        else:
            target_st = planned_st

        operations, repeat_count, staggered = _decompose_round_operations(
            prev_st=prev_st,
            next_st=target_st,
            stitch_type=stitch_type,
            loop_mode=effective_loop,
            is_row=is_row,
        )
        st_in, st_out = compute_operations_io(operations, repeat_count)
        assert st_in == prev_st, f"Stitch conservation violated at R{round_num}: {st_in} != {prev_st}"
        assert st_out == target_st, f"Stitch target mismatch at R{round_num}: {st_out} != {target_st}"

        if (
            color != prev_round.color
            and not profile.joined_rounds
            and not is_row
        ):
            note_parts.append(SPIRAL_JOG_TIP)

        spec = RoundSpec(
            round_num=round_num,
            is_row=is_row,
            loop_mode=effective_loop,
            color=color,
            operations=operations,
            repeat_count=repeat_count,
            stitches_in_consumed=st_in,
            stitches_out=st_out,
            staggered=staggered,
            exposes_unused_loops=exposed,
            note="；".join(note_parts),
        )
        spec.instruction_cn = format_round_instruction(spec, NotationSystem.CN_LETTER)
        spec.instruction_us = format_round_instruction(spec, NotationSystem.US_TERM)
        rounds.append(spec)
        prev_planned_st = planned_st

    # If asymmetric shaping left a closed-end shape wider than its closing target, close smoothly
    if has_asymmetric and profile.closed_end and not is_row:
        final_target = planned[-1][0]
        final_stitch = planned[-1][1]
        final_color = planned[-1][3]
        while rounds[-1].stitches_out > final_target:
            curr_prev = rounds[-1].stitches_out
            cap = _max_valid_decrease(curr_prev)
            next_st = _choose_transition_step(curr_prev, final_target, cap)
            ops, rep, staggered = _decompose_round_operations(
                curr_prev, next_st, final_stitch, "BOTH", False
            )
            st_in, st_out = compute_operations_io(ops, rep)
            rounds.append(
                _make_round_spec(
                    round_num=len(rounds) + 1,
                    operations=ops,
                    repeat_count=rep,
                    stitches_in_consumed=st_in,
                    stitches_out=st_out,
                    color=final_color,
                    staggered=staggered,
                    note="偏心塑形后收口过渡圈",
                )
            )

    return _finalize_part_rounds(part, rounds, gauge)



def has_closed_ring_start(part: PartPattern, first_count: int) -> bool:
    profile = part.profile
    return (first_count > 0 and profile.closed_start and profile.shape != ShapePrimitive.SHOE_BOOT and profile.start_method.upper() == "MR"
            and profile.open_arc_span_rad is None
            and not (profile.oval_chain or profile.oval_base or profile.branch_join))


def closing_cap_start(part: PartPattern, counts: list[int]) -> int:
    profile = part.profile
    if (not counts or not profile.closed_end or profile.intentional_ruffle
            or profile.open_arc_span_rad is not None
            or (profile.mesh_shell_mode and (profile.oval_chain or profile.oval_base))):
        return len(counts)
    start = len(counts) - 1
    while start > 0 and counts[start - 1] >= counts[start]:
        start -= 1
    return start


def has_open_mating_rim(part: PartPattern) -> bool:
    """A closed ring at R1 and an open final rim intended to mate to another part."""
    return bool(len(part.rounds) > 1 and not part.rounds[0].is_row and not part.rounds[-1].is_row
                and part.rounds[0].stitches_in_consumed == 0
                and has_closed_ring_start(part, part.rounds[0].stitches_out)
                and not (part.profile.closed_end or part.profile.open_vessel or part.removable)
                and part.profile.mesh_shell_mode != "cup"
                and part.rounds[-1].stitches_out > part.rounds[0].stitches_out)


def sleeve_wrap_delta(rim_stitches: int, join_stitches: int) -> int:
    """Replace the inner body arc with the outer arm arc (N-k) - k."""
    return rim_stitches - 2 * join_stitches


def apply_sleeve_wrap_round(part: PartPattern, shoulder_round: int, rims: list[tuple[int, int]]) -> None:
    """Compile the following round against the merged rim, retaining its designed output."""
    shoulder = next(row for row in part.rounds if row.round_num == shoulder_round)
    wrap = next(row for row in part.rounds if row.round_num == shoulder_round + 1)
    if any(k < 1 or k >= n for n, k in rims) or sum(k for _, k in rims) > shoulder.stitches_out:
        raise ValueError("Sleeve wrap exceeds the available underarm stitches")
    delta = sum(sleeve_wrap_delta(n, k) for n, k in rims)
    ops, repeats, staggered = _decompose_round_operations(
        shoulder.stitches_out + delta, wrap.stitches_out, "X", wrap.loop_mode, False,
    )
    stitch_in, stitch_out = compute_operations_io(ops, repeats)
    if stitch_in != shoulder.stitches_out + delta or stitch_out != wrap.stitches_out:
        raise ValueError("Sleeve wrap round cannot conserve stitches")
    wrap.operations = ops
    wrap.repeat_count = repeats
    wrap.joined_inputs = delta
    wrap.stitches_in_consumed = stitch_in
    wrap.staggered = staggered
    wrap.instruction_cn = format_round_instruction(wrap, NotationSystem.CN_LETTER)
    wrap.instruction_us = format_round_instruction(wrap, NotationSystem.US_TERM)


def crochet_in_round_plan(spec) -> list[dict]:
    """Describe the outer-arm stitches already accounted for in the merged round."""
    from backend.app.engines.exporter import _cro3d_parse_anchor, crochet_in_instruction
    parts = {p.part_id: p for p in spec.parts}
    result = []
    for step in sorted(spec.assembly, key=lambda s: s.step_num):
        if step.anchor_mode != "crochet_in" and step.method != "crochet_in":
            continue
        arm = parts.get(step.source_part_id)
        if not arm or not arm.rounds:
            continue
        rr, _, _ = _cro3d_parse_anchor(step.target_anchor)
        n = arm.rounds[0 if step.attach_end == "first" else -1].stitches_out
        k = step.join_stitches or 0
        sleeve = step.join_style == "sleeve_wrap"
        result.append({"source_part_id": arm.part_id, "target_part_id": step.target_part_id,
            "target_round": step.target_round or (rr[0] if rr else None),
            "join_stitches": k, "outer_arm_stitches": n-k if sleeve else 0,
            "next_round_delta": sleeve_wrap_delta(n, k)*arm.quantity if sleeve else 0,
            "instruction": crochet_in_instruction(step)})
    return result


def _round_height_multiplier(rnd: RoundSpec) -> float:
    """Estimate relative vertical stitch height for a round based on its primary stitch."""
    if not rnd.operations:
        return 1.0
    ops = {o.op.upper() for o in rnd.operations}
    if ops & {"F", "FV", "FA"}:
        return 1.8
    if ops & {"BO", "PC", "PUFF"}:
        return 1.25
    if ops & {"T", "TV", "TA"}:
        return 1.35
    return 1.0


def estimate_weighted_yarn_grams(part: PartPattern, gauge: GaugeConfig) -> float:
    """Estimate yarn consumption (grams) weighted by actual stitch types (e.g. BO=2.65x, F=1.9x)."""
    if not part.rounds:
        return 0.0
    equiv_sc = 0.0
    for rnd in part.rounds:
        if rnd.operations:
            unit = sum(
                STITCH_YARN_WEIGHT.get(op.op.upper(), 1.0) * op.count
                for op in rnd.operations
            )
            equiv_sc += unit * max(1, rnd.repeat_count)
        else:
            equiv_sc += float(rnd.stitches_out)
    return round(equiv_sc * max(1, part.quantity) * gauge.grams_per_100_stitches / 100.0, 2)


def estimate_inflated_dimensions_cm(part: PartPattern, gauge: GaugeConfig) -> dict:
    """Estimate true 3D stuffed axial length & diameter by integrating curved meridional arc-length.

    Accounts for the fact that radial expansion/contraction consumes meridional row height:
        dy_i = sqrt(max((0.28 * ds_i)^2, ds_i^2 - dr_i^2))
    so a sphere cap's rapid increases contribute far less axial length than straight barrel rounds!
    """
    if not part.rounds:
        return {
            "inflated_length_cm": 0.0,
            "inflated_diameter_cm": 0.0,
            "aspect_ratio": 0.0,
            "target_length_cm": part.profile.target_height_cm,
            "length_delta_cm": -part.profile.target_height_cm,
            "recommended_middle_round_delta": 0,
        }

    eff_spc = gauge.stitches_per_cm * gauge.calibration_factor
    eff_rpc = gauge.rows_per_cm * gauge.calibration_factor
    row_h = 1.0 / eff_rpc

    is_stuffed_3d = (
        not part.removable
        and part.profile.shape
        in {
            ShapePrimitive.SPHERE,
            ShapePrimitive.ELLIPSOID,
            ShapePrimitive.PEAR,
            ShapePrimitive.CYLINDER,
            ShapePrimitive.CONE,
            ShapePrimitive.TUBE_CURVED,
            ShapePrimitive.FREEFORM_SCULPT,
        }
    )
    stuffing_inflate = lookup_yarn_stuffing_inflate(gauge.yarn_name) if is_stuffed_3d else 1.0

    radii = [
        (r.stitches_out / eff_spc) / (2.0 * math.pi)
        for r in part.rounds
    ]
    max_r = max(radii, default=0.0)
    inflated_diam = round(max_r * 2.0 * stuffing_inflate, 2)

    total_axial = 0.0
    prev_r = 0.0 if part.profile.start_method.upper() == "MR" else radii[0]
    for idx, rnd in enumerate(part.rounds):
        ds = row_h * _round_height_multiplier(rnd)
        curr_r = radii[idx]
        if idx == 0:
            # First MR ring sits mostly flat radially
            dy = ds * 0.35 if part.profile.start_method.upper() == "MR" else ds * 0.5
        else:
            dr = abs(curr_r - prev_r)
            dy = math.sqrt(max((0.28 * ds) ** 2, ds * ds - dr * dr))
        total_axial += dy
        prev_r = curr_r

    if part.profile.closed_end and radii[-1] > 0.15:
        total_axial += row_h * 0.35

    inflated_len = round(total_axial * stuffing_inflate, 2)
    target_len = float(part.profile.target_height_cm)
    delta_cm = round(inflated_len - target_len, 2)
    # Each straight barrel round adds ~row_h * stuffing_inflate of pure axial length
    barrel_step = row_h * stuffing_inflate
    rec_delta_rounds = int(round((target_len - inflated_len) / max(barrel_step, 0.1)))

    return {
        "inflated_length_cm": inflated_len,
        "inflated_diameter_cm": inflated_diam,
        "aspect_ratio": round(inflated_len / max(inflated_diam, 0.1), 2),
        "target_length_cm": target_len,
        "length_delta_cm": delta_cm,
        "recommended_middle_round_delta": rec_delta_rounds,
    }


def plan_curved_barrel_rounds(
    target_length_cm: float,
    target_diameter_cm: float,
    gauge: GaugeConfig,
    closed_end: bool = True,
    start_stitches: int = 6,
) -> dict:
    """Solve exact front-cap, straight-barrel, and back-cap rounds for a 3D curved amigurumi body.

    Prevents the classic "pancake bun" bug where naive `L * rows_per_cm` forgets spherical arc-length loss!
    """
    eff_spc = gauge.stitches_per_cm * gauge.calibration_factor
    eff_rpc = gauge.rows_per_cm * gauge.calibration_factor
    row_h = 1.0 / eff_rpc
    stuffing_inflate = lookup_yarn_stuffing_inflate(gauge.yarn_name)

    # Target uninflated diameter
    raw_diam = max(0.8, target_diameter_cm / stuffing_inflate)
    max_st = _round_to_multiple_of_6(math.pi * raw_diam * eff_spc, min_stitches=max(6, start_stitches))
    steps_to_max = max(0, (max_st - start_stitches) // 6)

    def _cap_axial_cm(steps: int) -> float:
        axial = row_h * 0.35
        prev_r = (start_stitches / eff_spc) / (2.0 * math.pi)
        for s in range(1, steps + 1):
            curr_r = ((start_stitches + s * 6) / eff_spc) / (2.0 * math.pi)
            dr = abs(curr_r - prev_r)
            axial += math.sqrt(max((0.28 * row_h) ** 2, row_h * row_h - dr * dr))
            prev_r = curr_r
        return axial

    front_cap_rounds = 1 + steps_to_max
    front_axial = _cap_axial_cm(steps_to_max)
    back_cap_rounds = steps_to_max if closed_end else 0
    back_axial = _cap_axial_cm(steps_to_max) if closed_end else 0.0

    needed_barrel_cm = max(0.0, (target_length_cm / stuffing_inflate) - front_axial - back_axial)
    middle_straight_rounds = max(1, int(round(needed_barrel_cm / row_h)))
    total_rounds = front_cap_rounds + middle_straight_rounds + back_cap_rounds
    predicted_len = round((front_axial + middle_straight_rounds * row_h + back_axial) * stuffing_inflate, 2)

    return {
        "max_stitches": max_st,
        "front_cap_rounds": front_cap_rounds,
        "middle_straight_rounds": middle_straight_rounds,
        "back_cap_rounds": back_cap_rounds,
        "total_rounds": total_rounds,
        "predicted_length_cm": predicted_len,
        "predicted_diameter_cm": round((max_st / eff_spc) / math.pi * stuffing_inflate, 2),
    }


def compute_round_radii_cm(
    part: PartPattern,
    gauge: GaugeConfig,
) -> list[dict]:
    """Compute per-round 3D radius and vertical elevation (cm) for rendering & clearance checks."""
    if not part.rounds:
        return []

    eff_spc = gauge.stitches_per_cm * gauge.calibration_factor
    eff_rpc = gauge.rows_per_cm * gauge.calibration_factor
    row_height_cm = 1.0 / eff_rpc
    shape = part.profile.shape

    # Wrap-around garment primitives render as 3D cylindrical/conical tubes even when open_back (is_row=True)
    wrap_garment_shapes = {
        ShapePrimitive.RAGLAN_TOP,
        ShapePrimitive.PLEATED_SKIRT,
    }

    results: list[dict] = []
    y_cursor = 0.0
    waist_radius_cm = (part.rounds[0].stitches_out / eff_spc) / (2.0 * math.pi)
    shoe_turned_up = False

    for idx, rnd in enumerate(part.rounds):
        if shape in wrap_garment_shapes:
            circumference_cm = rnd.stitches_out / eff_spc
            raw_r = circumference_cm / (2.0 * math.pi)
            if shape == ShapePrimitive.PLEATED_SKIRT and raw_r > waist_radius_cm:
                # Pleats fold radially, so visual outer silhouette flares smoothly without over-flattening
                radius_cm = waist_radius_cm + (raw_r - waist_radius_cm) * 0.65
            else:
                radius_cm = raw_r
        elif rnd.is_row:
            radius_cm = (rnd.stitches_out / eff_spc) / 2.0
        else:
            circumference_cm = rnd.stitches_out / eff_spc
            radius_cm = circumference_cm / (2.0 * math.pi)

        # Compute vertical elevation y_cm (always starts at 0.0 and strictly increases)
        if idx == 0:
            y_cm = 0.0
        elif shape == ShapePrimitive.HAIR_WIG and idx == len(part.rounds) - 1 and any(
            op.op.upper() == "SL" for op in rnd.operations
        ):
            # Hair strand rim drapes below the cap edge with slight outer volume
            radius_cm *= 1.06
            spec = part.profile.hair_wig
            if spec and spec.strand_groups:
                avg_ch = sum(g.chain_length for g in spec.strand_groups) / len(spec.strand_groups)
            else:
                avg_ch = max(8.0, part.profile.target_height_cm * eff_spc * 0.7)
            drape_cm = max(row_height_cm, (avg_ch * 0.45) / eff_spc)
            y_cursor += drape_cm
            y_cm = y_cursor
        elif shape == ShapePrimitive.SHOE_BOOT:
            if rnd.loop_mode == "BLO":
                shoe_turned_up = True
            # Flat oval sole grows slowly in Y; after BLO turn-up wall rises full row height
            step_h = row_height_cm if shoe_turned_up else row_height_cm * 0.25
            y_cursor += step_h
            y_cm = y_cursor
        elif shape in wrap_garment_shapes:
            y_cursor += row_height_cm * _round_height_multiplier(rnd)
            y_cm = y_cursor
        else:
            y_cursor = idx * row_height_cm
            y_cm = y_cursor

        results.append(
            {
                "round_num": rnd.round_num,
                "radius_cm": round(radius_cm, 3),
                "y_cm": round(y_cm, 3),
                "stitches": rnd.stitches_out,
                "color": rnd.color,
                "loop_mode": rnd.loop_mode,
            }
        )
    return results
