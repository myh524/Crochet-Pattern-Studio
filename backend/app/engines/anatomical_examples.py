"""Complete deterministic workbench examples using the canonical anatomical recipes."""
from typing import Optional

from backend.app.engines.anatomical_presets import ANATOMICAL_PRESET_META, RECIPES, build_anatomical_doll_parts
from backend.app.engines.stitch_math import has_open_mating_rim
from backend.app.schemas.dsl import AssemblyStep, BlueprintImportRequest, DesignBrief, GaugeConfig, PartPattern


def build_anatomical_assembly_steps(
    parts: list[PartPattern],
    *,
    shoulder: int,
    style: str,
    k: int,
    tilt_deg: Optional[float] = None,
) -> list[AssemblyStep]:
    """Build canonical assembly steps for an anatomical doll from its generated parts."""
    by_id = {p.part_id: p for p in parts}
    body_rounds = len(by_id['body'].rounds)
    assembly: list[AssemblyStep] = []
    for i, pid in enumerate(['left_leg', 'right_leg', 'head', 'left_arm', 'right_arm'], 1):
        leg = 'leg' in pid
        head = pid == 'head'
        target = 1 if leg else body_rounds if head else shoulder
        mate_open_rim = target == body_rounds and has_open_mating_rim(by_id[pid])
        side = 'left' if pid.startswith('left') else 'right'
        assembly.append(AssemblyStep(
            step_num=i,
            source_part_id=pid,
            target_part_id='body',
            source_anchor=f'{pid}.R{len(by_id[pid].rounds)}',
            target_anchor=f'body.R{target}' + (f'[shoulder_{side}]' if not leg and not head else ''),
            anchor_mode='ring_to_ring' if leg or mate_open_rim else 'top_to_bottom' if head else 'crochet_in',
            leg_slot=side if leg else None,
            flip_child=mate_open_rim if leg or mate_open_rim else None,
            tilt_deg=tilt_deg if not leg and not head else None,
            join_style=style if not leg and not head else 'flat_double',
            target_round=target,
            join_stitches=k if not leg and not head else None,
            semantic_zone=f'shoulder_{side}' if not leg and not head else None,
            method='crochet_in' if not leg and not head else '连钩裆桥' if leg else '隐形缝合',
            instruction=(
                f"手臂保持{'扁口' if style == 'flat_double' else '圆口'}，身体 R{target} 在对称肩位并钩 {k} 针；"
                + ('下一圈绕过外臂，两个肩位依次进行。' if style == 'sleeve_wrap' else '穿过手臂前后两层，身体针数不变。')
            ) if not leg and not head else f'{by_id[pid].name}末圈与躯干第 {target} 圈对接；先定位固定，再对称连接。',
        ))
    return assembly


def build_anatomical_example(preset_id: str) -> BlueprintImportRequest:
    meta = ANATOMICAL_PRESET_META[preset_id]
    cfg = RECIPES[preset_id]
    rows = sum(cfg[name][-1][0] for name in ['leg', 'body', 'head']) / meta['target_height_cm']
    gauge = GaugeConfig(
        target_height_cm=meta['target_height_cm'],
        rows_per_cm=round(rows, 3),
        stitches_per_cm=round(rows * 0.92, 3),
    )
    parts = build_anatomical_doll_parts(preset_id, gauge)
    assembly = build_anatomical_assembly_steps(
        parts,
        shoulder=cfg['shoulder'],
        style=cfg['style'],
        k=cfg['k'],
    )
    return BlueprintImportRequest(
        gauge=gauge,
        brief=DesignBrief(
            title=meta['label'],
            raw_description=meta['highlights'],
            appearance_summary=f"目标 {meta['target_height_cm']}cm，头身设计比例 {meta['head_body_ratio']}；实际成品尺寸受线材和试钩密度影响。",
        ),
        parts=parts,
        assembly=assembly,
        regenerate_rounds=False,
        auto_fix_lint=False,
        actor='builtin_example',
        summary=f"加载内置解剖素体：{meta['label']}",
        base_preset_id=preset_id,
    )
