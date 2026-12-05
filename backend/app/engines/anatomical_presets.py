"""Curated Anatomical Doll Body Presets built on top of the Universal Sculpt Compiler.

Instead of simple cylinder legs and straight-tube torsos, these recipes use:
- Elliptical/BLO-creased soles -> slim ankles -> contoured back calves -> opposing V+A knee joints -> fuller thighs
- Automatic bilateral left/right mirroring (`mirror_lr=True`)
- Multi-zone anatomical torso: pelvis/buttock lift -> cinched waist -> gentle chest -> sloped shoulders -> neck
- Built-in post-craft finishing notes (aluminum wire routing + needle sculpting points)
"""
from __future__ import annotations

from typing import Any, Optional

from backend.app.engines.stitch_math import (
    estimate_inflated_dimensions_cm,
    generate_part_rounds,
    mirror_part_pattern,
)
from backend.app.schemas.dsl import (
    FreeformSculptSpec,
    GaugeConfig,
    PartCategory,
    PartPattern,
    PartProfile,
    ProfileStation,
    ShapePrimitive,
)

ANATOMICAL_PRESET_META: dict[str, dict[str, Any]] = {
    "q_chubby_16cm": {
        "id": "q_chubby_16cm",
        "label": "16cm Q版肉感精细素体",
        "target_height_cm": 16.0,
        "head_body_ratio": "1 : 1.4",
        "highlights": "圆润小肉腿（细脚腕+微鼓小腿+肉感大腿）+ 轻度收腰小肚腩 + Q版大圆头",
    },
    "anime_slim_18cm": {
        "id": "anime_slim_18cm",
        "label": "18cm 动漫修长精细素体",
        "target_height_cm": 18.0,
        "head_body_ratio": "1 : 2.1",
        "highlights": "脚掌BLO棱线 → 细脚踝 → 后鼓小腿肚 → 前V后A微曲膝盖 → 圆润大腿（左右镜像）+ 翘臀收腰躯干",
    },
    "bjd_realistic_25cm": {
        "id": "bjd_realistic_25cm",
        "label": "25cm 高比例 BJD 写实娃体",
        "target_height_cm": 25.0,
        "head_body_ratio": "1 : 3.2",
        "highlights": "高针数分辨率（14~18针腿围）：清晰脚背/细踝/小腿肌/双圈膝盖骨/饱满大腿 + 肘部微弯手臂 + 精致腰臀胸廓",
    },
}


def list_anatomical_doll_presets() -> list[dict[str, Any]]:
    return list(ANATOMICAL_PRESET_META.values())


def build_anatomical_doll_parts(
    preset_id: str = "anime_slim_18cm",
    gauge: Optional[GaugeConfig] = None,
    skin_color: str = "奶油肤色",
    skin_hex: str = "#FBE3CE",
    sock_color: Optional[str] = None,
    sock_hex: Optional[str] = None,
) -> list[PartPattern]:
    """Generate anatomically sculpted doll base parts (head, torso, mirrored L/R legs, mirrored L/R arms)."""
    g = gauge or GaugeConfig()
    key = preset_id if preset_id in ANATOMICAL_PRESET_META else "anime_slim_18cm"
    low_color = sock_color or skin_color
    low_hex = sock_hex or skin_hex

    if key == "q_chubby_16cm":
        leg_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="脚掌环起"),
            ProfileStation(round_index=2, target_stitches=12, note="圆润小脚掌放宽"),
            ProfileStation(round_index=3, target_stitches=12, loop_mode="BLO", note="BLO立起脚底折棱"),
            ProfileStation(round_index=4, target_stitches=10, shaping_zone="front", note="前侧减针收出小脚背与细脚腕"),
            ProfileStation(round_index=6, target_stitches=12, shaping_zone="back", note="后侧微鼓小腿肚"),
            ProfileStation(round_index=8, target_stitches=12, bend_pairs=1, bend_dir="front", note="Q版轻度膝盖微凸(前V后A)"),
            ProfileStation(round_index=11, target_stitches=14, shaping_zone="outer", note="肉感大腿外侧加宽", color=skin_color),
            ProfileStation(round_index=13, target_stitches=14, note="大腿根对接裆部"),
        ]
        torso_stations = [
            ProfileStation(round_index=1, target_stitches=18, note="双腿合并起步底围"),
            ProfileStation(round_index=3, target_stitches=28, shaping_zone="back", note="后侧偏心加针塑造圆润小翘臀"),
            ProfileStation(round_index=5, target_stitches=28, note="臀围饱满过渡"),
            ProfileStation(round_index=8, target_stitches=22, shaping_zone="front", note="轻度收腰"),
            ProfileStation(round_index=11, target_stitches=24, shaping_zone="front", note="微隆胸廓"),
            ProfileStation(round_index=13, target_stitches=18, shaping_zone="sides", note="柔和溜肩收窄"),
            ProfileStation(round_index=15, target_stitches=12, note="脖颈承托圈"),
        ]
        arm_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="小手环起"),
            ProfileStation(round_index=2, target_stitches=9, note="圆润小手掌"),
            ProfileStation(round_index=4, target_stitches=8, note="细手腕微收"),
            ProfileStation(round_index=8, target_stitches=9, note="圆润上臂"),
            ProfileStation(round_index=10, target_stitches=8, note="肩部缝合口"),
        ]
        head_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="头顶环起"),
            ProfileStation(round_index=7, target_stitches=42, note="饱满Q版圆头"),
            ProfileStation(round_index=12, target_stitches=42, note="面部垂直饱满段"),
            ProfileStation(round_index=15, target_stitches=36, shaping_zone="front", note="脸颊柔和收弧"),
            ProfileStation(round_index=18, target_stitches=18, note="下巴收拢"),
            ProfileStation(round_index=19, target_stitches=12, note="颈口对接"),
        ]
        leg_h, leg_d = 5.4, 2.0
        body_h, body_d = 5.8, 4.0
        arm_h, arm_d = 4.2, 1.3
        head_h, head_d = 6.2, 6.4
        wire_leg = "1.0mm 定型铝丝 14cm 对折穿入双腿至臀部，保持肉感小短腿稳站"
    elif key == "bjd_realistic_25cm":
        leg_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="脚掌环起"),
            ProfileStation(round_index=2, target_stitches=12, note="脚底加宽"),
            ProfileStation(round_index=3, target_stitches=16, note="饱满椭圆脚掌"),
            ProfileStation(round_index=4, target_stitches=16, loop_mode="BLO", note="BLO立起清晰脚底棱线"),
            ProfileStation(round_index=5, target_stitches=12, shaping_zone="front", note="脚背前侧收针成形"),
            ProfileStation(round_index=7, target_stitches=10, shaping_zone="even", note="纤细脚踝收紧"),
            ProfileStation(round_index=11, target_stitches=14, shaping_zone="back", note="后侧偏心加针勾勒小腿肚曲线"),
            ProfileStation(round_index=13, target_stitches=13, note="小腿上段微收"),
            ProfileStation(round_index=15, target_stitches=13, bend_pairs=2, bend_dir="front", note="膝盖骨塑形：前2V微凸 + 膝窝后2A收折", color=skin_color),
            ProfileStation(round_index=16, target_stitches=14, note="膝上平稳过渡"),
            ProfileStation(round_index=20, target_stitches=18, shaping_zone="outer", note="大腿外侧与后侧圆润丰满"),
            ProfileStation(round_index=23, target_stitches=18, note="大腿根高围对接胯部"),
        ]
        torso_stations = [
            ProfileStation(round_index=1, target_stitches=22, note="双腿合并起步底围"),
            ProfileStation(round_index=3, target_stitches=34, shaping_zone="back", note="后侧偏心加针塑造丰满翘臀"),
            ProfileStation(round_index=5, target_stitches=34, bend_pairs=2, bend_dir="back", note="臀部后侧微翘曲线(后2V前2A)"),
            ProfileStation(round_index=9, target_stitches=24, shaping_zone="sides", note="两侧与前侧明显收出纤细腰身"),
            ProfileStation(round_index=11, target_stitches=24, note="纤腰定型段"),
            ProfileStation(round_index=14, target_stitches=30, shaping_zone="front", note="前侧偏心加针塑造柔和胸廓"),
            ProfileStation(round_index=16, target_stitches=30, note="上胸与背阔饱满段"),
            ProfileStation(round_index=19, target_stitches=20, shaping_zone="sides", note="两侧对称收出优雅溜肩"),
            ProfileStation(round_index=22, target_stitches=12, note="修长脖颈承托"),
        ]
        arm_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="指尖起针"),
            ProfileStation(round_index=2, target_stitches=10, note="纤细手掌"),
            ProfileStation(round_index=4, target_stitches=8, note="细手腕收紧"),
            ProfileStation(round_index=8, target_stitches=10, note="小臂微丰"),
            ProfileStation(round_index=10, target_stitches=10, bend_pairs=1, bend_dir="back", note="手肘自然微弯(后V前A)"),
            ProfileStation(round_index=15, target_stitches=11, note="柔和上臂"),
            ProfileStation(round_index=17, target_stitches=9, note="肩袖缝合口"),
        ]
        head_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="头顶环起"),
            ProfileStation(round_index=7, target_stitches=42, note="精致头骨弧度"),
            ProfileStation(round_index=13, target_stitches=42, note="面部饱满段"),
            ProfileStation(round_index=16, target_stitches=34, shaping_zone="front", note="鹅蛋脸下颌线收拢"),
            ProfileStation(round_index=19, target_stitches=18, note="下巴收尖"),
            ProfileStation(round_index=20, target_stitches=12, note="颈口对接"),
        ]
        leg_h, leg_d = 9.5, 2.5
        body_h, body_d = 8.8, 4.8
        arm_h, arm_d = 7.2, 1.5
        head_h, head_d = 6.8, 6.2
        wire_leg = "1.5mm 定型铝丝 28cm 从双脚底沿腿骨上穿至腰腹缠绕，支撑 25cm 娃体自由摆姿"
    else:
        # anime_slim_18cm (default)
        leg_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="脚底环起"),
            ProfileStation(round_index=2, target_stitches=12, note="小脚掌展宽"),
            ProfileStation(round_index=3, target_stitches=14, note="椭圆前脚掌"),
            ProfileStation(round_index=4, target_stitches=14, loop_mode="BLO", note="BLO内半针立起清晰脚底棱线"),
            ProfileStation(round_index=5, target_stitches=11, shaping_zone="front", note="脚背前侧减针收出自然足弓"),
            ProfileStation(round_index=7, target_stitches=10, shaping_zone="even", note="纤细脚踝收紧"),
            ProfileStation(round_index=10, target_stitches=12, shaping_zone="back", note="后侧偏心加针塑造圆润小腿肚"),
            ProfileStation(round_index=12, target_stitches=12, bend_pairs=1, bend_dir="front", note="膝盖微曲塑形：前V微凸 + 膝窝后A收折", color=skin_color),
            ProfileStation(round_index=15, target_stitches=14, shaping_zone="outer", note="大腿外侧圆润渐粗"),
            ProfileStation(round_index=17, target_stitches=14, note="大腿根对接躯干"),
        ]
        torso_stations = [
            ProfileStation(round_index=1, target_stitches=20, note="双腿衔接裆部底围"),
            ProfileStation(round_index=3, target_stitches=28, shaping_zone="back", note="后侧偏心加针塑造饱满小翘臀"),
            ProfileStation(round_index=5, target_stitches=28, note="臀部饱满弧度"),
            ProfileStation(round_index=8, target_stitches=22, shaping_zone="sides", note="两侧收针勾勒少女纤腰"),
            ProfileStation(round_index=10, target_stitches=22, note="细腰稳定段"),
            ProfileStation(round_index=13, target_stitches=26, shaping_zone="front", note="前侧微加针塑造自然胸廓"),
            ProfileStation(round_index=15, target_stitches=20, shaping_zone="sides", note="两侧柔和收出溜肩"),
            ProfileStation(round_index=17, target_stitches=12, note="细脖颈承托头部"),
        ]
        arm_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="小手环起"),
            ProfileStation(round_index=2, target_stitches=9, note="圆润小手掌"),
            ProfileStation(round_index=4, target_stitches=8, note="纤细手腕"),
            ProfileStation(round_index=7, target_stitches=9, note="小臂柔和过渡"),
            ProfileStation(round_index=11, target_stitches=10, note="圆润上臂"),
            ProfileStation(round_index=13, target_stitches=8, note="肩部自然收口"),
        ]
        head_stations = [
            ProfileStation(round_index=1, target_stitches=6, note="头顶环起"),
            ProfileStation(round_index=7, target_stitches=42, note="圆润动漫头顶"),
            ProfileStation(round_index=13, target_stitches=42, note="面部垂直饱满段"),
            ProfileStation(round_index=16, target_stitches=30, shaping_zone="front", note="颊部柔收"),
            ProfileStation(round_index=18, target_stitches=18, note="下颌收拢"),
            ProfileStation(round_index=19, target_stitches=12, note="颈口对接"),
        ]
        leg_h, leg_d = 6.8, 2.1
        body_h, body_d = 6.8, 4.1
        arm_h, arm_d = 5.4, 1.4
        head_h, head_d = 6.3, 6.2
        wire_leg = "1.2mm 定型铝丝 20cm 对折穿入双腿至腰胸段，支撑脚踝站立与膝盖自然微弯"

    # 1. Left leg -> true bilateral mirror to Right leg!
    left_leg_raw = PartPattern(
        part_id="left_leg",
        name="左腿（解剖精细版）",
        category=PartCategory.LIMB,
        quantity=1,
        symmetry_pair="right_leg",
        description="非圆柱解剖腿：椭圆脚底 BLO 折棱 → 细脚踝 → 后鼓小腿肚 → 前 V 后 A 膝盖 → 外侧圆润大腿",
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=leg_h,
            max_diameter_cm=leg_d,
            start_method="MR",
            start_stitches=6,
            closed_end=False,
            joined_rounds=True,
            primary_color=low_color,
            primary_hex=low_hex,
            position_3d=(-1.0, 3.0, 0.0),
            freeform_sculpt=FreeformSculptSpec(
                stations=leg_stations,
                arch_axis="front",
                use_joined_rounds=True,
                mirror_lr=False,
                enforce_readability=True,
            ),
        ),
        stuffing_note="脚掌与小腿肚塞紧实，脚踝适度偏软以保留收细曲线，大腿饱满塞棉",
        wire_note=wire_leg,
        sculpt_thread_note="可选在膝窝后侧内轻拉 1 针隐藏牵引线，进一步强化小腿与大腿衔接感",
        finish_off="左腿断线藏线，与右腿镜像配对后衔接躯干",
    )
    left_leg = generate_part_rounds(left_leg_raw, g)
    right_leg = mirror_part_pattern(left_leg, new_part_id="right_leg", new_name="右腿（左右镜像精细版）")
    right_leg.symmetry_pair = "left_leg"

    # 2. Sculpted 5-zone anatomical torso
    body_raw = PartPattern(
        part_id="body",
        name="精细解剖躯干（翘臀/收腰/胸廓/溜肩）",
        category=PartCategory.BODY,
        quantity=1,
        description="5 段解剖围度躯干：裆部起步 → 后侧翘臀 → 两侧收腰 → 前侧胸廓 → 溜肩 → 细脖颈",
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=body_h,
            max_diameter_cm=body_d,
            start_method="CH",
            start_stitches=torso_stations[0].target_stitches,
            closed_end=False,
            joined_rounds=True,
            primary_color=skin_color,
            primary_hex=skin_hex,
            position_3d=(0.0, 8.2, 0.0),
            freeform_sculpt=FreeformSculptSpec(
                stations=torso_stations,
                arch_axis="front",
                use_joined_rounds=True,
                mirror_lr=False,
                enforce_readability=True,
            ),
        ),
        stuffing_note="臀部与胸廓塞紧实，腰部少塞 15% 棉花突出纤细腰线，脖颈务必塞紧防歪头",
        wire_note="1.5mm 铝丝或热熔胶棒从腰腹直穿入脖颈与头部中心，防止大头前倾",
        sculpt_thread_note="臀部下缘中央可垂直轻拉 1 道 2mm 牵引线，立刻呈现圆润臀线",
        finish_off="颈口留长线头与头部无缝对缝",
    )
    body = generate_part_rounds(body_raw, g)

    # 3. Mirrored sculpted arms
    left_arm_raw = PartPattern(
        part_id="left_arm",
        name="左臂（精细手腕/肘部）",
        category=PartCategory.LIMB,
        quantity=1,
        symmetry_pair="right_arm",
        description="手掌微鼓 → 细手腕 → 柔和上臂过渡（大号娃体含手肘微弯）",
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=arm_h,
            max_diameter_cm=arm_d,
            start_method="MR",
            start_stitches=6,
            closed_end=False,
            joined_rounds=True,
            primary_color=skin_color,
            primary_hex=skin_hex,
            position_3d=(-2.3, 9.2, 0.0),
            freeform_sculpt=FreeformSculptSpec(
                stations=arm_stations,
                arch_axis="front",
                use_joined_rounds=True,
                mirror_lr=False,
                enforce_readability=True,
            ),
        ),
        stuffing_note="手掌轻塞少量棉，上臂少塞棉让双臂自然贴身下垂不僵硬",
        wire_note="可选穿入 0.8mm 细铝丝方便摆出托腮/叉腰造型",
        finish_off="顶口捏扁缝合于肩部两侧",
    )
    left_arm = generate_part_rounds(left_arm_raw, g)
    right_arm = mirror_part_pattern(left_arm, new_part_id="right_arm", new_name="右臂（左右镜像精细版）")
    right_arm.symmetry_pair = "left_arm"

    # 4. Sculpted doll head
    head_raw = PartPattern(
        part_id="head",
        name="精细素体圆头",
        category=PartCategory.HEAD,
        quantity=1,
        description="饱满额头与圆润下颌过渡的动漫素体头部",
        profile=PartProfile(
            shape=ShapePrimitive.FREEFORM_SCULPT,
            target_height_cm=head_h,
            max_diameter_cm=head_d,
            start_method="MR",
            start_stitches=6,
            closed_end=False,
            joined_rounds=True,
            primary_color=skin_color,
            primary_hex=skin_hex,
            position_3d=(0.0, 14.5, 0.0),
            freeform_sculpt=FreeformSculptSpec(
                stations=head_stations,
                arch_axis="front",
                use_joined_rounds=True,
                mirror_lr=False,
                enforce_readability=True,
            ),
        ),
        stuffing_note="脸颊两侧塞棉饱满对称，头顶紧实",
        sculpt_thread_note="在眼眶内外侧各入针向后颈轻拉 2~3mm（眼窝牵引），让五官立刻立体有神",
        finish_off="留 25cm 长线头与躯干脖颈对缝",
    )
    head = generate_part_rounds(head_raw, g)

    return [head, body, left_leg, right_leg, left_arm, right_arm]


def compute_body_proportion_report(parts: list[PartPattern], gauge: GaugeConfig) -> dict[str, Any]:
    """Compute anatomical circumference & proportion diagnostics (head/waist/hip/thigh/calf/ankle)."""
    eff_spc = gauge.stitches_per_cm * gauge.calibration_factor

    def _circ_cm(stitches: int) -> float:
        return round(stitches / max(eff_spc, 0.2), 2)

    by_id = {p.part_id: p for p in parts}
    head = by_id.get("head") or next((p for p in parts if p.category == PartCategory.HEAD), None)
    body = by_id.get("body") or next((p for p in parts if p.category == PartCategory.BODY), None)
    leg = by_id.get("left_leg") or next((p for p in parts if "leg" in p.part_id.lower() or "腿" in p.name), None)

    metrics: dict[str, Any] = {}
    if head and head.rounds:
        h_max = max(r.stitches_out for r in head.rounds)
        metrics["head_max_circ_cm"] = _circ_cm(h_max)
        metrics["head_dims"] = estimate_inflated_dimensions_cm(head, gauge)

    if body and body.rounds:
        counts = [r.stitches_out for r in body.rounds]
        n = len(counts)
        lower = counts[: max(1, int(n * 0.45))]
        mid = counts[max(0, int(n * 0.35)) : max(1, int(n * 0.72))]
        upper = counts[max(0, int(n * 0.55)) : max(1, n - 1)]
        hip_st = max(lower)
        waist_st = min(mid)
        chest_st = max(upper)
        neck_st = counts[-1]
        metrics["hip_circ_cm"] = _circ_cm(hip_st)
        metrics["waist_circ_cm"] = _circ_cm(waist_st)
        metrics["chest_circ_cm"] = _circ_cm(chest_st)
        metrics["neck_circ_cm"] = _circ_cm(neck_st)
        metrics["waist_to_hip_ratio"] = round(waist_st / max(1, hip_st), 2)
        metrics["body_dims"] = estimate_inflated_dimensions_cm(body, gauge)

    if leg and leg.rounds:
        counts = [r.stitches_out for r in leg.rounds]
        n = len(counts)
        ankle_slice = counts[max(1, int(n * 0.22)) : max(2, int(n * 0.48))]
        calf_slice = counts[max(1, int(n * 0.42)) : max(2, int(n * 0.72))]
        thigh_slice = counts[max(1, int(n * 0.72)) :]
        ankle_st = min(ankle_slice) if ankle_slice else min(counts)
        calf_st = max(calf_slice) if calf_slice else max(counts)
        thigh_st = max(thigh_slice) if thigh_slice else max(counts)
        metrics["ankle_circ_cm"] = _circ_cm(ankle_st)
        metrics["calf_circ_cm"] = _circ_cm(calf_st)
        metrics["thigh_circ_cm"] = _circ_cm(thigh_st)
        metrics["ankle_to_thigh_ratio"] = round(ankle_st / max(1, thigh_st), 2)
        metrics["has_leg_contour"] = thigh_st > ankle_st

    notes: list[str] = []
    if "waist_to_hip_ratio" in metrics:
        r = metrics["waist_to_hip_ratio"]
        if r <= 0.82:
            notes.append(f"腰臀比 {r:.2f}（收腰曲线清晰自然）")
        elif r >= 0.96:
            notes.append(f"腰臀比 {r:.2f}（躯干偏直筒，建议腰部减 4~6 针增强线条）")
        else:
            notes.append(f"腰臀比 {r:.2f}（Q版柔和微收腰）")
    if "ankle_to_thigh_ratio" in metrics:
        r = metrics["ankle_to_thigh_ratio"]
        if r <= 0.78:
            notes.append(f"脚踝/大腿比 {r:.2f}（腿部粗细起伏明显，非圆柱直腿）")
        elif r >= 0.95:
            notes.append(f"脚踝/大腿比 {r:.2f}（腿部偏直筒，建议脚踝收细 2~4 针并加小腿微鼓）")
        else:
            notes.append(f"脚踝/大腿比 {r:.2f}（柔和肉感过渡）")

    return {"metrics": metrics, "summary_notes": notes}
