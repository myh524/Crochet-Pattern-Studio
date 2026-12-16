"""Three isolated original body studies; source evidence lives in the review report.

Counts are redesigned, not transcriptions. Every silhouette uses a chain sole,
continuous crotch bridge, gentle calf/waist shaping and a fitted neck seam.
"""
from typing import Any, Optional
from backend.app.engines.stitch_math import apply_sleeve_wrap_round, generate_part_rounds, mirror_part_pattern, estimate_inflated_dimensions_cm
from backend.app.schemas.dsl import GaugeConfig, PartPattern, PartProfile, PartCategory, ShapePrimitive, ProfileStation, FreeformSculptSpec

ANATOMICAL_PRESET_META = {
 'q_chubby_16cm': dict(id='q_chubby_16cm', label='16cm 铃兰 · 萌系连体素体', target_height_cm=16., head_body_ratio='1 : 1.7', highlights='美琳达结构研究：短腿圆腹、2CH裆桥、压扁织入手臂、柔和圆颊；原创试钩稿'),
 'anime_slim_18cm': dict(id='anime_slim_18cm', label='18cm 晨露 · 修长动漫素体', target_height_cm=18., head_body_ratio='1 : 2.5', highlights='精灵罗西结构研究：锁针椭圆足底、1CH连腿、自然腰线、双圈绕臂袖笼；原创试钩稿'),
 'bjd_realistic_25cm': dict(id='bjd_realistic_25cm', label='25cm 白桦 · 高比例精致素体', target_height_cm=25., head_body_ratio='1 : 3.2', highlights='凯琳结构研究：长腿细踝、3CH裆桥、缓收肩颈、低位鼓腮收颌；原创试钩稿'),
}

# (round, circumference, anatomical region). Smooth stations intentionally avoid
# opposite V+A knee spikes; knees are shaped by circumference and light stuffing.
RECIPES = {
 'q_chubby_16cm': dict(chain=4, bridge=2, leg=[(1,10),(2,16),(3,16),(5,10),(7,10),(9,12),(11,11),(14,12)], body=[(1,28),(3,32),(5,32),(9,24),(11,24),(13,28),(15,22),(18,12),(20,12)], arm=[(1,6),(2,10),(4,8),(13,8)], head=[(1,6),(7,42),(9,48),(13,48),(15,42),(18,24),(20,12)], shoulder=15, style='flat_double', k=4),
 'anime_slim_18cm': dict(chain=5, bridge=1, leg=[(1,12),(2,18),(3,18),(6,10),(9,10),(13,13),(16,12),(18,12),(23,16),(26,16)], body=[(1,34),(3,40),(6,40),(11,28),(13,28),(16,34),(18,30),(19,38),(20,28),(21,18),(22,12),(24,12)], arm=[(1,6),(2,10),(5,8),(10,9),(14,10),(19,10)], head=[(1,6),(7,42),(9,48),(13,48),(15,44),(18,24),(20,12)], shoulder=18, style='sleeve_wrap', k=3),
 'bjd_realistic_25cm': dict(chain=6, bridge=3, leg=[(1,14),(2,20),(3,20),(6,12),(10,12),(17,16),(22,14),(25,14),(32,18),(37,18)], body=[(1,42),(4,46),(8,46),(15,32),(18,32),(22,40),(25,36),(26,44),(30,16),(33,16)], arm=[(1,6),(2,12),(5,10),(12,10),(16,11),(23,12),(28,10)], head=[(1,6),(7,42),(10,48),(14,48),(16,52),(18,44),(20,30),(22,16)], shoulder=25, style='sleeve_wrap', k=3),
}

def list_anatomical_doll_presets():
 return [dict(v) for v in ANATOMICAL_PRESET_META.values()]

def build_anatomical_doll_parts_from_recipe(
    cfg: dict[str, Any],
    gauge: Optional[GaugeConfig] = None,
    *,
    skin_color: str = '奶油肤色',
    skin_hex: str = '#FBE3CE',
    sole_aspect_ratio: float = 1.65,
    joined_rounds: bool = True,
) -> list[PartPattern]:
    g = gauge or GaugeConfig()

    def make(pid, name, category, stations, start='MR', *, sole_chain=None):
        height = round(stations[-1][0] / g.rows_per_cm, 2)
        diam = round(max(n for _, n in stations) / g.stitches_per_cm / 3.14159, 2)
        shaped = []
        # The last station before the first taper is the sole fold.
        fold = next(
            (i for i, (_, n) in enumerate(stations[:-1]) if stations[i + 1][1] < n),
            None,
        ) if sole_chain else None
        toe = False
        for i, (r, n) in enumerate(stations):
            if fold is not None and i > fold:
                toe = (i == fold + 1 or toe) and n < stations[i - 1][1]
            zone = 'front' if toe else 'even'
            shaped.append(
                ProfileStation(
                    round_index=r,
                    target_stitches=n,
                    shaping_zone=zone,
                    note='足底折角；保留外半针作底边，不重复钩织' if i == fold else f'{name}轮廓控制点；按前中记号扣定位',
                    loop_mode='BLO' if i == fold else 'BOTH',
                )
            )
        p = PartPattern(
            part_id=pid,
            name=name,
            category=category,
            quantity=1,
            profile=PartProfile(
                shape=ShapePrimitive.FREEFORM_SCULPT,
                target_height_cm=height,
                max_diameter_cm=diam,
                start_method=start,
                start_stitches=stations[0][1],
                closed_end=False,
                joined_rounds=joined_rounds,
                primary_color=skin_color,
                primary_hex=skin_hex,
                freeform_sculpt=FreeformSculptSpec(stations=shaped, use_joined_rounds=joined_rounds),
            ),
            stuffing_note='分段少量填棉；脚掌与颈部紧实，膝窝与上臂柔软；保持前中线对齐。',
            finish_off='保留开口用于连钩；头部在下颌收针前装眼填棉，再与颈口逐针对缝。',
        )
        if sole_chain:
            p.profile.oval_base = {'chainCount': sole_chain, 'aspectRatio': round(float(sole_aspect_ratio), 3)}
            p.description = f"锁针 {sole_chain} 起，沿链两侧钩织椭圆足底；BLO底边为造型折棱，不用于二次装饰。"
        if pid == 'body':
            p.profile.branch_join = {
                'kind': 'crotch_chain',
                'branches': ['right_leg', 'left_leg'],
                'bridgeChains': cfg['bridge'],
            }
            p.description = f"双腿末圈各 {cfg['leg'][-1][1]} 针，裆桥 {cfg['bridge']}CH，两侧各拾桥链一次，合圈 {stations[0][1]} 针。"
        p = generate_part_rounds(p, g)
        if sole_chain:
            # R1 is the closed oval worked around a foundation chain, not a CH ring.
            from backend.app.schemas.dsl import StitchOperation
            p.rounds[0].operations = [StitchOperation(op='X', count=stations[0][1])]
            p.rounds[0].instruction_cn = f"锁针{sole_chain}，倒2起沿链两侧钩{stations[0][1]}X（两端各3针），记足跟圈首 ({stations[0][1]})"
            p.rounds[0].instruction_us = f"ch {sole_chain}, sc around both sides, 3 sc at each end ({stations[0][1]})"
            p.rounds[0].note = p.description
        if pid == 'body':
            p.rounds[0].instruction_cn = p.description
            p.rounds[0].note = '双腿连钩的首圈；裆桥前后两侧各使用一次，闭合后补缝桥端小孔。'
        return p

    head = make('head', '鼓腮收颌头部', PartCategory.HEAD, cfg['head'])
    body = make('body', '连体腰臀与肩颈', PartCategory.BODY, cfg['body'], 'CH')
    leg = make('left_leg', '左腿 · 椭圆足底与自然小腿', PartCategory.LIMB, cfg['leg'], 'CH', sole_chain=cfg['chain'])
    arm = make('left_arm', '左臂 · 手掌与细腕', PartCategory.LIMB, cfg['arm'])
    if cfg['style'] == 'sleeve_wrap':
        apply_sleeve_wrap_round(body, cfg['shoulder'], [(arm.rounds[-1].stitches_out, cfg['k'])] * 2)
    right_leg = mirror_part_pattern(leg, new_part_id='right_leg', new_name='右腿 · 对称椭圆足底')
    right_arm = mirror_part_pattern(arm, new_part_id='right_arm', new_name='右臂 · 对称手掌细腕')
    for a, b in [(leg, right_leg), (arm, right_arm)]:
        a.symmetry_pair = b.part_id
        b.symmetry_pair = a.part_id
    return [head, body, leg, right_leg, arm, right_arm]


def build_anatomical_doll_parts(preset_id='anime_slim_18cm', gauge: Optional[GaugeConfig]=None, skin_color='奶油肤色', skin_hex='#FBE3CE', sock_color=None, sock_hex=None):
    key = preset_id if preset_id in RECIPES else 'anime_slim_18cm'
    return build_anatomical_doll_parts_from_recipe(
        RECIPES[key],
        gauge=gauge,
        skin_color=skin_color,
        skin_hex=skin_hex,
    )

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
