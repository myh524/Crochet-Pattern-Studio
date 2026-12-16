"""Delivery & Trial Exporter (Markdown + Standalone Printable A4 HTML) for Crochet Pattern Studio."""
from __future__ import annotations

import html
from collections import defaultdict
from pathlib import Path

from backend.app.schemas.dsl import (
    DesignAssumption,
    DollFitSpec,
    FaceLandmarkSpec,
    NotationSystem,
    PartPattern,
    PatternSpec,
    Severity,
    ShapePrimitive,
    WorkflowStage,
)

# Standard CN / US Crochet Stitch Legend
STITCH_LEGEND: list[tuple[str, str, str, str]] = [
    ("MR", "Magic Ring (MR)", "环形起针", "在手指绕圈起针，拉紧线头可闭合中心孔洞"),
    ("CH", "ch (Chain)", "锁针 / 辫子针", "起立针或片钩起针基础针法"),
    ("X", "sc (Single Crochet)", "短针", "玩偶钩织最核心密实针法"),
    ("V", "inc (sc inc)", "短针加针", "同一针目内钩织 2 个短针"),
    ("A", "dec (sc2tog / inv dec)", "短针减针", "挑相邻 2 针外半针合并为 1 针（推荐隐形减针）"),
    ("W", "3-sc inc", "短针一针加三针", "同一针目内钩织 3 个短针，常用于转角/塑形"),
    ("M", "sc3tog", "短针三针并一针", "连续 3 针合并为 1 针，快速收拢轮廓"),
    ("T", "hdc (Half Double Crochet)", "中长针", "高度介于短针与长针之间，常用于帽身与服饰"),
    ("F", "dc (Double Crochet)", "长针", "织片柔软蓬松，常用于裙摆、荷叶边与围巾"),
    ("SL", "sl st (Slip Stitch)", "引拔针", "用于每圈闭合连接或隐藏收尾"),
    ("BO", "bobble / popcorn", "枣形针 / 爆米花针", "同一针目钩 3–4 针未完成长针后一次性并收，立体颗粒饱满外凸（常用于刺猬背刺、卷毛）"),
    ("BLO", "BLO (Back Loop Only)", "只钩内半针", "钩织远离自己的一根半针，保留外半针形成折痕或挂线位"),
    ("FLO", "FLO (Front Loop Only)", "只钩外半针", "钩织靠近自己的一根半针，常用于外翻卷边或隐形减针"),
]

RISK_LABEL_MAP = {
    "high": "高风险",
    "medium": "中风险",
    "low": "低风险",
}

SHAPE_LABEL_MAP: dict[str, str] = {
    ShapePrimitive.SPHERE.value: "标准圆球",
    ShapePrimitive.ELLIPSOID.value: "椭圆球体",
    ShapePrimitive.PEAR.value: "梨形/水滴体",
    ShapePrimitive.CYLINDER.value: "直筒圆柱",
    ShapePrimitive.CONE.value: "圆锥/尖顶",
    ShapePrimitive.OVAL_FLAT.value: "椭圆平面底片",
    ShapePrimitive.TUBE_CURVED.value: "弯管/弧形肢体",
    ShapePrimitive.GARMENT_TUBE.value: "筒状服饰",
    ShapePrimitive.GARMENT_FLAT.value: "片钩服饰",
    ShapePrimitive.STRAP.value: "细带/背带",
    # v2 动漫 Q 版人物 & 娃衣专属高级结构原语
    ShapePrimitive.HAIR_WIG.value: "动漫假发帽底+发片",
    ShapePrimitive.JOINED_TUBES.value: "双腿锁针连体",
    ShapePrimitive.RAGLAN_TOP.value: "插肩袖上衣",
    ShapePrimitive.PLEATED_SKIRT.value: "放量百褶裙",
    ShapePrimitive.SHOE_BOOT.value: "鞋靴(椭圆底+BLO立边)",
    ShapePrimitive.FREEFORM_SCULPT.value: "自由截面雕塑(拱背/偏心/关节V+A/引返)",
    ShapePrimitive.MULTI_BRANCH.value: "通用N分叉合并体(爱心/多指/分叉)",
    ShapePrimitive.FLAT_CONTOUR.value: "任意2D轮廓往返片(叶片/翅膀/领片)",
    ShapePrimitive.POLYHEDRON_BOX.value: "棱角多面体/方盒/多角星",
    ShapePrimitive.ROLLED_RIBBON.value: "螺旋卷绕花带/波浪饰边",
}


def _shape_label(shape: ShapePrimitive | str) -> str:
    key = shape.value if isinstance(shape, ShapePrimitive) else str(shape)
    return SHAPE_LABEL_MAP.get(key, key)


def _fmt_cm(val: float | None) -> str:
    if val is None:
        return "-"
    return f"{val:.1f} cm"


def _fmt_cm_num(val: float | None) -> str:
    if val is None:
        return "-"
    return f"{val:.1f}"


def _validate_edition(edition: str) -> str:
    ed = edition.strip().lower()
    if ed not in ("trial", "delivery"):
        raise ValueError(f"Unsupported edition '{edition}'. Expected 'trial' or 'delivery'.")
    return ed


def _is_verified(spec: PatternSpec) -> bool:
    return spec.stage == WorkflowStage.VERIFIED or bool(spec.verified_at)


def _collect_assumptions(spec: PatternSpec) -> list[tuple[str, DesignAssumption]]:
    items: list[tuple[str, DesignAssumption]] = []
    for part in spec.parts:
        for asm in part.assumptions:
            items.append((part.name, asm))
    return items


def _estimate_yarn_by_color(spec: PatternSpec) -> tuple[dict[str, float], float]:
    by_color: dict[str, float] = defaultdict(float)
    total = 0.0
    for part in spec.parts:
        grams = round(part.estimated_yarn_grams * part.quantity, 2)
        if grams <= 0 and part.rounds:
            total_st = sum(r.stitches_out for r in part.rounds) * part.quantity
            grams = round(total_st / 100.0 * spec.gauge.grams_per_100_stitches, 2)
        by_color[part.profile.primary_color] += grams
        total += grams
    return {k: round(v, 1) for k, v in by_color.items()}, round(total, 1)


def _primary_secondary_instructions(
    notation: NotationSystem, instruction_cn: str, instruction_us: str
) -> tuple[str, str]:
    cn = instruction_cn or "-"
    us = instruction_us or "-"
    if notation == NotationSystem.US_TERM:
        return us, cn
    return cn, us


def _part_total_rounds(part: PartPattern) -> int:
    return len(part.rounds)


# ======================================================================
# Markdown Exporter
# ======================================================================

def export_markdown(spec: PatternSpec, edition: str = "delivery") -> str:
    """Export PatternSpec as a structured Chinese crochet pattern in Markdown.

    - edition="trial": 试钩校验版（含设计假设清单、试钩实测尺寸填写表、各部件逐圈图解、装配顺序）
    - edition="delivery": 客户交付版（含已实钩验证徽章、成品规格密度表、毛线色号与用量汇总、中/美式针法符号说明、分部件逐圈图解、逐针装配与穿脱说明、养护提示）
    """
    ed = _validate_edition(edition)
    verified = _is_verified(spec)
    yarn_by_color, total_yarn_g = _estimate_yarn_by_color(spec)
    assumptions = _collect_assumptions(spec)
    swatch_map = {sw.name: sw for sw in spec.brief.color_palette}
    is_us = spec.gauge.notation == NotationSystem.US_TERM
    primary_label = "美式图解 (US)" if is_us else "中文图解 (CN)"
    secondary_label = "中文对照 (CN)" if is_us else "美式对照 (US)"

    lines: list[str] = []

    if ed == "trial":
        lines.append(f"# {spec.brief.title} — 试钩校验版图解 (v{spec.version})")
        lines.append("")
        lines.append(
            "> **【试钩校验版 · 内部打样专用】** "
            f"订单编号：`{spec.order_id}` ｜ 当前阶段：`{spec.stage.value}` ｜ 更新时间：`{spec.updated_at}`"
        )
        lines.append("> 请试钩员对照下方「设计假设清单」与「试钩实测尺寸填写表」逐项打样核验，完成后回填系统触发密度校准与定版。")
    else:
        lines.append(f"# {spec.brief.title} — 手作钩针图解交付版 (v{spec.version})")
        lines.append("")
        if verified:
            badge = f"✅ **已实钩验证**（验证时间：`{spec.verified_at or spec.updated_at}`）"
        else:
            badge = "⚠️ **待实钩验证**（当前为设计定稿预览，建议完成一次内部试钩校准后再面向客户正式发行）"
        lines.append(f"> {badge} ｜ 订单编号：`{spec.order_id}` ｜ 版本：`v{spec.version}`")

    lines.append("")

    # Section 1: Specs & Gauge
    lines.append("## 1. 成品规格与线材密度表")
    lines.append("")
    if spec.brief.appearance_summary:
        lines.append(f"- **款式概览**：{spec.brief.appearance_summary}")
    if spec.brief.expression_details:
        lines.append(f"- **表情五官**：{spec.brief.expression_details}")
    if spec.brief.removable_parts:
        lines.append(f"- **可拆卸部件**：{'、'.join(spec.brief.removable_parts)}")
    lines.append("")
    lines.append("| 参数项 | 规格数值 | 说明 |")
    lines.append("| :--- | :--- | :--- |")
    lines.append(f"| 目标成品总高度 | **{spec.gauge.target_height_cm:.1f} cm** | 含基础站/坐主体比例（容差 ±1.0cm） |")
    lines.append(f"| 推荐线材 | {spec.gauge.yarn_name} | 建议同批次购买防色差 |")
    lines.append(f"| 推荐钩针型号 | {spec.gauge.hook_size_mm:.2f} mm | 手紧可加大 0.25mm，手松可缩小 0.25mm |")
    lines.append(f"| 参考横密（针/cm） | {spec.gauge.stitches_per_cm:.2f} 针/cm | 校准系数：{spec.gauge.calibration_factor:.2f} |")
    lines.append(f"| 参考纵密（圈/cm） | {spec.gauge.rows_per_cm:.2f} 圈/cm | 每 100 针约耗线 {spec.gauge.grams_per_100_stitches:.2f}g |")
    lines.append(f"| 默认图解制式 | {'美式术语 (US_TERM)' if is_us else '中式字母符号 (CN_LETTER)'} | 下文同时提供中/美式双语对照 |")
    lines.append(f"| 估算总用线量 | 约 **{total_yarn_g:.1f} g** | 建议总备线 ≥ {round(total_yarn_g * 1.2, 1):.1f} g（含 20% 缝合与余量） |")
    lines.append("")

    # Optional: Doll Fit Size Card (Markdown)
    if spec.brief.doll_fit is not None:
        df = spec.brief.doll_fit
        doll_name = df.doll_label or df.doll_preset or "定制素体"
        lines.append("### 娃衣适配尺码卡")
        lines.append("")
        lines.append("| 适配素体 / 娃型 | 头围 (cm) | 颈围 (cm) | 胸围 (cm) | 腰围 (cm) | 臀围 (cm) |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
        lines.append(
            f"| **{doll_name}** | {_fmt_cm_num(df.head_circ_cm)} | {_fmt_cm_num(df.neck_circ_cm)} | "
            f"{_fmt_cm_num(df.chest_circ_cm)} | {_fmt_cm_num(df.waist_circ_cm)} | {_fmt_cm_num(df.hip_circ_cm)} |"
        )
        if df.fit_notes:
            lines.append("")
            lines.append(f"- **适配说明**：{df.fit_notes}")
        lines.append("")

    # Optional: Front Face Landmarks Table (Markdown)
    if spec.brief.face_landmarks is not None:
        fl = spec.brief.face_landmarks
        lines.append("### 正面五官定位表")
        lines.append("")
        lines.append("| 定位项 | 精准参数 |")
        lines.append("| :--- | :--- |")
        lines.append(f"| 眼部圈位 | `{fl.eye_round_range}` |")
        lines.append(f"| 眼距与尺寸 | 间距 **{fl.eye_spacing_stitches} 针**（{fl.eye_size_mm}mm） |")
        lines.append(f"| 眼部工艺 | {fl.eye_style} |")
        lines.append(f"| 眉毛位置 | {fl.eyebrow_position} |")
        lines.append(f"| 腮红位置 | {fl.blush_position} |")
        lines.append(f"| 鼻嘴位置 | {fl.nose_mouth_position} |")
        lines.append(f"| 推荐配色 | 肤色 `{fl.skin_hex}` ｜ 瞳色 `{fl.eye_hex}` ｜ 腮红 `{fl.blush_hex}` |")
        lines.append("")

    # Trial-only sections: Assumptions checklist + Actual measurement table
    if ed == "trial":
        lines.append("## 2. 待验证「设计假设清单」")
        lines.append("")
        if assumptions:
            lines.append("| 编号 | 关联部件 | 风险等级 | 设计假设内容 | 试钩验证要点 | 状态 |")
            lines.append("| :--- | :--- | :---: | :--- | :--- | :---: |")
            for part_name, asm in assumptions:
                risk_cn = RISK_LABEL_MAP.get(asm.risk_level.lower(), asm.risk_level)
                status = "✅ 已确认" if asm.resolved else "⬜ 待验证"
                lines.append(
                    f"| `{asm.id}` | {part_name} | {risk_cn} | {asm.description} | {asm.verification_hint or '-'} | {status} |"
                )
        else:
            lines.append("当前无未决高风险设计假设。")
        lines.append("")

        lines.append("## 3. 试钩实测尺寸填写表")
        lines.append("")
        lines.append("| 测量项目 | 目标高度 (cm) | 目标最大直径 (cm) | 实测高度 (cm) | 实测直径 (cm) | 穿脱/手紧偏差备注 |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :--- |")
        lines.append(
            f"| **成品总高** | {spec.gauge.target_height_cm:.1f} | - | ____ | - | 实测线材 / 钩针：________ |"
        )
        for part in spec.parts:
            lines.append(
                f"| {part.name} (`{part.part_id}`) | {part.profile.target_height_cm:.1f} | "
                f"{part.profile.max_diameter_cm:.1f} | ____ | ____ | {'重点试戴穿脱顺畅度' if part.removable else ''} |"
            )
        lines.append("")

        if spec.brief.checklist:
            lines.append("### 需求验收核对表")
            lines.append("")
            for item in spec.brief.checklist:
                box = "x" if item.verified else " "
                lines.append(f"- [{box}] **{item.category}**：{item.requirement}（{item.notes}）")
            lines.append("")
        sec_offset = 4
    else:
        # Delivery edition: Yarn Palette & Usage Summary + Stitch Legend
        lines.append("## 2. 毛线色号与估算用量汇总")
        lines.append("")
        lines.append("| 颜色名称 | 色值 (HEX) | 推荐线材色号 | 主要用途 | 估算用量 (g) |")
        lines.append("| :--- | :---: | :--- | :--- | :---: |")
        listed_colors: set[str] = set()
        for sw in spec.brief.color_palette:
            listed_colors.add(sw.name)
            g = yarn_by_color.get(sw.name, 0.0)
            g_text = f"{g:.1f} g" if g > 0 else "少量（约 2–3 g）"
            lines.append(f"| {sw.name} | `{sw.hex}` | {sw.yarn_code or '-'} | {sw.usage or '-'} | {g_text} |")
        for cname, g in yarn_by_color.items():
            if cname not in listed_colors:
                lines.append(f"| {cname} | - | - | 部件主色 | {g:.1f} g |")
        lines.append("")
        if spec.brief.accessory_items:
            lines.append("**所需辅料配件**：" + "、".join(spec.brief.accessory_items))
            lines.append("")

        lines.append("## 3. 中 / 美式针法符号说明")
        lines.append("")
        lines.append("| 中式符号 | 美式术语 | 中文名称 | 钩织说明 |")
        lines.append("| :---: | :--- | :--- | :--- |")
        for cn_sym, us_term, zh_name, desc in STITCH_LEGEND:
            lines.append(f"| `{cn_sym}` | `{us_term}` | {zh_name} | {desc} |")
        lines.append("")
        sec_offset = 4

    # Parts Section (both editions)
    lines.append(f"## {sec_offset}. 分部件逐圈图解")
    lines.append("")
    for idx, part in enumerate(spec.parts, start=1):
        rem_tag = " 【可拆卸】" if part.removable else ""
        qty_tag = f" × {part.quantity}" if part.quantity > 1 else ""
        swatch = swatch_map.get(part.profile.primary_color)
        yarn_code_str = f"（{swatch.yarn_code}）" if swatch and swatch.yarn_code else ""
        lines.append(f"### {sec_offset}.{idx} {part.name}{qty_tag}{rem_tag} (`{part.part_id}`)")
        lines.append("")
        lines.append(
            f"- **配色与用量**：{part.profile.primary_color}{yarn_code_str} ｜ "
            f"估算用线约 **{part.estimated_yarn_grams:.1f} g** ｜ "
            f"目标尺寸：高 {part.profile.target_height_cm:.1f} cm × 最大径 {part.profile.max_diameter_cm:.1f} cm"
        )
        shape_cn = _shape_label(part.profile.shape)
        lines.append(
            f"- **工艺方式**：结构：`{shape_cn}` ｜ "
            f"{'每圈引拔起立' if part.profile.joined_rounds else '螺旋连续钩织'} ｜ "
            f"起针：`{part.profile.start_method}` ({part.profile.start_stitches} 针) ｜ 共 {_part_total_rounds(part)} 圈"
        )
        if part.description:
            lines.append(f"- **部件说明**：{part.description}")
        if part.stuffing_note:
            lines.append(f"- **塞棉提示**：{part.stuffing_note}")
        if part.wire_note:
            lines.append(f"- **定型铝丝/骨架**：{part.wire_note}")
        if part.sculpt_thread_note:
            lines.append(f"- **牵引拉线后整理**：{part.sculpt_thread_note}")
        if part.finish_off:
            lines.append(f"- **收尾说明**：{part.finish_off}")
        if ed == "trial" and part.craft_references:
            ref_str = "；".join(
                f"{r.title}（匹配度 {r.match_score:.2f}，来源 `{r.source_ref}`）" for r in part.craft_references
            )
            lines.append(f"- **引用工艺原语**：{ref_str}")
        lines.append("")

        if part.rounds:
            lines.append(f"| 圈数 | 配色 | {primary_label} | {secondary_label} | 本圈针数 | 工艺备注 |")
            lines.append("| :---: | :---: | :--- | :--- | :---: | :--- |")
            for rnd in part.rounds:
                p_inst, s_inst = _primary_secondary_instructions(
                    spec.gauge.notation, rnd.instruction_cn, rnd.instruction_us
                )
                prefix = "Row" if rnd.is_row else "R"
                extra_tags: list[str] = []
                if rnd.loop_mode != "BOTH":
                    extra_tags.append(rnd.loop_mode)
                if rnd.staggered:
                    extra_tags.append("错位加减")
                if rnd.note:
                    extra_tags.append(rnd.note)
                note_cell = "；".join(extra_tags) if extra_tags else "-"
                lines.append(
                    f"| `{prefix}{rnd.round_num}` | {rnd.color} | {p_inst} | {s_inst} | **{rnd.stitches_out}** | {note_cell} |"
                )
        else:
            lines.append("_（尚未生成逐圈针法数据）_")
        lines.append("")

    # Assembly Section
    asm_sec = sec_offset + 1
    lines.append(f"## {asm_sec}. 逐针装配与穿脱说明")
    lines.append("")
    if spec.assembly:
        for step in sorted(spec.assembly, key=lambda s: s.step_num):
            dep_str = (
                f"（前置步骤：{', '.join(f'步骤 {d}' for d in step.depends_on_steps)}）"
                if step.depends_on_steps
                else ""
            )
            lines.append(
                f"### 步骤 {step.step_num}：`{step.source_part_id}` → `{step.target_part_id}`（{step.method}）{dep_str}"
            )
            lines.append("")
            lines.append(f"- **精准锚点**：`{step.source_anchor}` 对齐 `{step.target_anchor}`")
            lines.append(f"- **操作指引**：{step.instruction}")
            if crochet_in_instruction(step):
                lines.append(f"- {crochet_in_instruction(step)}")
            if step.removable_action:
                lines.append(f"- **穿脱方法**：{step.removable_action}")
            if step.clearance_rule:
                cr = step.clearance_rule
                mode_str = "带开口/纽扣穿脱" if cr.has_opening_closure else f"无扣弹性套穿（最小弹性比 ≥ {cr.min_stretch_ratio:.2f}）"
                lines.append(
                    f"- **穿脱余量校验**：`{cr.opening_part_id}.R{cr.opening_round}` 通过 `{cr.pass_through_part_id}`（{mode_str}）"
                )
            lines.append("")
    else:
        lines.append("暂无装配步骤记录。")
        lines.append("")

    # Care, Decisions & Validation Review
    care_sec = asm_sec + 1
    if ed == "delivery":
        lines.append(f"## {care_sec}. 养护建议与防翻车提示")
        lines.append("")
        lines.append("- **张力与防歪斜**：钩织主体时保持均匀略紧手劲，避免露棉；每圈起止使用记号扣标记第一针。")
        lines.append("- **塞棉技巧**：采用「少量多次」方式将珍珠棉撕松后填塞，重点推圆面颊与颈部交界处，避免后期头颈软塌。")
        lines.append("- **安全与清洗**：如含安全眼或木质装饰扣，3 岁以下婴幼儿玩耍前请确认配件缝紧或改用全刺绣五官；日常建议局部轻拍或冷水手洗、毛巾吸干后平铺阴干，切勿机洗暴晒。")
        if spec.validation and spec.validation.ai_review_notes:
            lines.append("")
            lines.append("### 版师工艺审校批注")
            lines.append("")
            for note in spec.validation.ai_review_notes:
                lines.append(f"- {note}")
        lines.append("")
    else:
        if spec.validation:
            lines.append(f"## {care_sec}. 自动化 Linter 与 AI 审查摘要")
            lines.append("")
            lines.append(
                f"- 校验状态：{'✅ 通过' if spec.validation.passed else '❌ 存在待修复项'} "
                f"（ERROR: {spec.validation.error_count}，WARNING: {spec.validation.warning_count}）"
            )
            for issue in spec.validation.issues:
                lines.append(f"- [{issue.severity.value}] `{issue.code}`：{issue.message}（建议：{issue.suggestion or '按试钩情况调整'}）")
            for note in spec.validation.ai_review_notes:
                lines.append(f"- 💡 {note}")
            lines.append("")

    return "\n".join(lines).strip() + "\n"


# ======================================================================
# Standalone Printable HTML Exporter
# ======================================================================

_HTML_CSS = """
:root {
  --bg: #faf6f0;
  --paper: #fffdf9;
  --ink: #2e2620;
  --muted: #6e6259;
  --accent: #b86b4b;
  --accent-soft: #f5e6dc;
  --sage: #3f7254;
  --sage-soft: #e6f2ea;
  --amber: #b87a1c;
  --amber-soft: #fdf2dc;
  --danger: #b53d3d;
  --danger-soft: #fce8e8;
  --border: #e5dacb;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 28px 18px 48px;
  background: var(--bg);
  color: var(--ink);
  font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Segoe UI", system-ui, sans-serif;
  line-height: 1.65;
  font-size: 14px;
}
.sheet {
  max-width: 960px;
  margin: 0 auto;
  background: var(--paper);
  border: 1px solid var(--border);
  border-radius: 16px;
  box-shadow: 0 10px 30px rgba(68, 45, 28, 0.07);
  padding: 36px 40px;
}
.hero {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 20px;
  padding-bottom: 20px;
  border-bottom: 2px dashed var(--border);
  margin-bottom: 24px;
}
.hero h1 {
  margin: 0 0 8px;
  font-size: 26px;
  letter-spacing: 0.5px;
  color: var(--ink);
}
.meta-line {
  color: var(--muted);
  font-size: 13px;
}
.stamp {
  flex-shrink: 0;
  padding: 10px 16px;
  border-radius: 10px;
  font-weight: 700;
  font-size: 13px;
  border: 2px solid currentColor;
  text-align: center;
  white-space: nowrap;
}
.stamp-verified { color: var(--sage); background: var(--sage-soft); }
.stamp-pending { color: var(--amber); background: var(--amber-soft); }
.stamp-trial { color: var(--accent); background: var(--accent-soft); }
h2 {
  font-size: 18px;
  color: var(--accent);
  border-left: 4px solid var(--accent);
  padding-left: 12px;
  margin: 28px 0 14px;
}
h3 {
  font-size: 15px;
  margin: 18px 0 10px;
  color: var(--ink);
}
.card {
  background: #fffaf3;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px 20px;
  margin-bottom: 16px;
}
.part-card {
  background: var(--paper);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 18px 20px;
  margin-bottom: 20px;
  break-inside: avoid;
}
.part-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
  padding-bottom: 8px;
  border-bottom: 1px dashed var(--border);
}
.part-title {
  font-size: 16px;
  font-weight: 700;
  display: flex;
  align-items: center;
  gap: 8px;
}
.pill {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}
.pill-removable { background: var(--accent-soft); color: var(--accent); }
.pill-shape { background: #ede7f6; color: #5b437a; }
.pill-neutral { background: #efe8de; color: var(--muted); }
.pill-high { background: var(--danger-soft); color: var(--danger); }
.pill-medium { background: var(--amber-soft); color: var(--amber); }
.pill-low { background: var(--sage-soft); color: var(--sage); }
.card-header-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.card-header-row h3 {
  margin: 0;
  color: var(--accent);
}
.face-diagram-wrap {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px;
  overflow-x: auto;
}
.grid-fit {
  display: grid;
  grid-template-columns: repeat(5, minmax(100px, 1fr));
  gap: 10px;
  margin: 10px 0;
}
.fit-notes {
  margin: 8px 0 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--accent-soft);
  color: var(--ink);
  font-size: 13px;
}
@media (max-width: 640px) {
  .grid-fit { grid-template-columns: repeat(2, minmax(100px, 1fr)); }
}
.swatch-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 10px 2px 6px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: #ffffff;
  font-size: 12.5px;
}
.swatch-dot {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 1px solid rgba(0, 0, 0, 0.18);
  display: inline-block;
  flex-shrink: 0;
}
.grid-kv {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px;
  margin: 12px 0;
}
.kv-box {
  background: #faf5ee;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
}
.kv-label { font-size: 12px; color: var(--muted); }
.kv-value { font-size: 15px; font-weight: 700; margin-top: 2px; }
table {
  width: 100%;
  border-collapse: collapse;
  margin: 10px 0 14px;
  font-size: 13px;
}
th, td {
  border: 1px solid var(--border);
  padding: 7px 10px;
  text-align: left;
  vertical-align: top;
}
th {
  background: #f5ede2;
  color: var(--ink);
  font-weight: 700;
}
tbody tr:nth-child(even) { background: #fcf9f4; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; }
.center { text-align: center; }
.step-box {
  border-left: 3px solid var(--accent);
  background: #fffaf3;
  border-radius: 0 10px 10px 0;
  padding: 12px 16px;
  margin-bottom: 12px;
  break-inside: avoid;
}
.wear-tip {
  margin-top: 6px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--sage-soft);
  color: #294e38;
  font-size: 13px;
}
.part-notes {
  font-size: 13px;
  color: var(--muted);
  margin: 4px 0 10px;
}
.footer {
  margin-top: 32px;
  padding-top: 14px;
  border-top: 1px dashed var(--border);
  font-size: 12px;
  color: var(--muted);
  display: flex;
  justify-content: space-between;
}
@media print {
  @page { size: A4; margin: 14mm; }
  body {
    background: #ffffff;
    padding: 0;
    font-size: 11.5pt;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }
  .sheet {
    max-width: none;
    border: none;
    border-radius: 0;
    box-shadow: none;
    padding: 0;
  }
  .part-card, .step-box, .card, tr { break-inside: avoid; }
  h2 { break-after: avoid; }
}
"""


def _esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def render_face_landmarks_svg(face: FaceLandmarkSpec) -> str:
    """Render a crisp, print-safe inline SVG front face landmark diagram for chibi dolls."""
    skin = _esc(face.skin_hex or "#FDE8D7")
    eye = _esc(face.eye_hex or "#2C241E")
    blush = _esc(face.blush_hex or "#F4A7B9")

    eye_round_label = _esc(f"{face.eye_round_range} 眼位")
    spacing_label = _esc(f"间距 {face.eye_spacing_stitches} 针 ({face.eye_size_mm}mm)")
    eye_style_text = _esc(face.eye_style)
    eyebrow_text = _esc(face.eyebrow_position)
    blush_text = _esc(face.blush_position)
    nose_mouth_text = _esc(face.nose_mouth_position)
    round_range_text = _esc(face.eye_round_range)

    # Scale eye visual radius smoothly from eye_size_mm within a clean visual range
    eye_r = max(10.0, min(15.5, float(face.eye_size_mm) * 1.45))
    eye_rx = round(eye_r * 0.92, 1)
    eye_ry = round(eye_r * 1.06, 1)
    hl_main_r = round(eye_r * 0.30, 1)
    hl_sub_r = round(eye_r * 0.14, 1)

    lx, rx_pos, ey = 114.0, 182.0, 148.0
    inner_left = round(lx + eye_rx + 3.0, 1)
    inner_right = round(rx_pos - eye_rx - 3.0, 1)

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 286" '
        'width="100%" style="max-width:720px;height:auto;display:block;margin:0 auto;" '
        'role="img" aria-label="正面五官定位示意图">'
        # Background frame
        '<rect x="1" y="1" width="718" height="284" rx="12" fill="#fffdf9" stroke="#e5dacb" stroke-width="1.2"/>'
        # Subtle vertical symmetry axis
        '<line x1="148" y1="42" x2="148" y2="236" stroke="#d5c6b7" stroke-width="1" stroke-dasharray="3 4"/>'
        # Soft chibi doll head silhouette
        f'<path d="M 148 56 C 202 56, 236 90, 238 144 C 240 194, 206 226, 148 226 '
        f'C 90 226, 56 194, 58 144 C 60 90, 94 56, 148 56 Z" '
        f'fill="{skin}" stroke="#8c7361" stroke-width="2"/>'
        # Subtle crochet horizontal round guide lines + right-side round labels
        '<line x1="42" y1="112" x2="254" y2="112" stroke="#a58d7c" stroke-width="1.1" stroke-dasharray="4 3"/>'
        '<text x="260" y="116" font-size="11.5" fill="#6e6259" font-family="sans-serif">R9 眉位</text>'
        '<line x1="42" y1="148" x2="254" y2="148" stroke="#b86b4b" stroke-width="1.2" stroke-dasharray="4 3"/>'
        f'<text x="260" y="152" font-size="11.5" font-weight="700" fill="#b86b4b" font-family="sans-serif">{eye_round_label}</text>'
        '<line x1="42" y1="178" x2="254" y2="178" stroke="#a58d7c" stroke-width="1.1" stroke-dasharray="4 3"/>'
        '<text x="260" y="182" font-size="11.5" fill="#6e6259" font-family="sans-serif">R12–R13 腮红/嘴</text>'
        # Curved eyebrows
        '<path d="M 98 114 Q 114 104 128 112" fill="none" stroke="#5a4336" stroke-width="2.2" stroke-linecap="round"/>'
        '<path d="M 168 112 Q 182 104 198 114" fill="none" stroke="#5a4336" stroke-width="2.2" stroke-linecap="round"/>'
        # Left & right eyes with cute anime highlight dots
        f'<ellipse cx="{lx}" cy="{ey}" rx="{eye_rx}" ry="{eye_ry}" fill="{eye}"/>'
        f'<circle cx="{round(lx - eye_r * 0.30, 1)}" cy="{round(ey - eye_r * 0.32, 1)}" r="{hl_main_r}" fill="#ffffff"/>'
        f'<circle cx="{round(lx + eye_r * 0.25, 1)}" cy="{round(ey + eye_r * 0.30, 1)}" r="{hl_sub_r}" fill="#ffffff" fill-opacity="0.88"/>'
        f'<ellipse cx="{rx_pos}" cy="{ey}" rx="{eye_rx}" ry="{eye_ry}" fill="{eye}"/>'
        f'<circle cx="{round(rx_pos - eye_r * 0.30, 1)}" cy="{round(ey - eye_r * 0.32, 1)}" r="{hl_main_r}" fill="#ffffff"/>'
        f'<circle cx="{round(rx_pos + eye_r * 0.25, 1)}" cy="{round(ey + eye_r * 0.30, 1)}" r="{hl_sub_r}" fill="#ffffff" fill-opacity="0.88"/>'
        # Soft pink blush ovals
        f'<ellipse cx="94" cy="174" rx="14" ry="8" fill="{blush}" fill-opacity="0.68"/>'
        f'<ellipse cx="202" cy="174" rx="14" ry="8" fill="{blush}" fill-opacity="0.68"/>'
        # Tiny nose stitch & cute smile
        '<line x1="145" y1="168" x2="151" y2="168" stroke="#9a6e5b" stroke-width="1.8" stroke-linecap="round"/>'
        '<path d="M 140 179 Q 148 186 156 179" fill="none" stroke="#8a5647" stroke-width="1.9" stroke-linecap="round"/>'
        # Inline horizontal spacing arrow between inner eye edges
        f'<line x1="{inner_left}" y1="{ey}" x2="{inner_right}" y2="{ey}" stroke="#b86b4b" stroke-width="1.3"/>'
        f'<polygon points="{inner_left},{ey} {round(inner_left + 5, 1)},{round(ey - 3.2, 1)} {round(inner_left + 5, 1)},{round(ey + 3.2, 1)}" fill="#b86b4b"/>'
        f'<polygon points="{inner_right},{ey} {round(inner_right - 5, 1)},{round(ey - 3.2, 1)} {round(inner_right - 5, 1)},{round(ey + 3.2, 1)}" fill="#b86b4b"/>'
        # Bottom dimension witness lines + double-headed arrow + crisp spacing label
        f'<line x1="{lx}" y1="{round(ey + eye_ry + 4, 1)}" x2="{lx}" y2="248" stroke="#b86b4b" stroke-width="0.9" stroke-dasharray="2 3" stroke-opacity="0.7"/>'
        f'<line x1="{rx_pos}" y1="{round(ey + eye_ry + 4, 1)}" x2="{rx_pos}" y2="248" stroke="#b86b4b" stroke-width="0.9" stroke-dasharray="2 3" stroke-opacity="0.7"/>'
        f'<line x1="{lx}" y1="244" x2="{rx_pos}" y2="244" stroke="#b86b4b" stroke-width="1.5"/>'
        f'<polygon points="{lx},244 {lx + 6},240.5 {lx + 6},247.5" fill="#b86b4b"/>'
        f'<polygon points="{rx_pos},244 {rx_pos - 6},240.5 {rx_pos - 6},247.5" fill="#b86b4b"/>'
        f'<text x="148" y="266" text-anchor="middle" font-size="12.5" font-weight="700" fill="#b86b4b" font-family="sans-serif">{spacing_label}</text>'
        # Side legend card
        '<rect x="376" y="18" width="326" height="250" rx="10" fill="#faf5ee" stroke="#e5dacb" stroke-width="1.1"/>'
        '<text x="394" y="42" font-size="13.5" font-weight="700" fill="#b86b4b" font-family="sans-serif">正面五官定位图例</text>'
        '<line x1="394" y1="52" x2="684" y2="52" stroke="#e5dacb" stroke-width="1"/>'
        # Legend items
        '<text x="394" y="72" font-size="11" fill="#6e6259" font-family="sans-serif">眼部工艺 · 圈位</text>'
        f'<text x="394" y="89" font-size="12" font-weight="600" fill="#2e2620" font-family="sans-serif">{eye_style_text}（{round_range_text}）</text>'
        '<text x="394" y="112" font-size="11" fill="#6e6259" font-family="sans-serif">眉毛定位</text>'
        f'<text x="394" y="129" font-size="12" fill="#2e2620" font-family="sans-serif">{eyebrow_text}</text>'
        '<text x="394" y="152" font-size="11" fill="#6e6259" font-family="sans-serif">腮红定位</text>'
        f'<text x="394" y="169" font-size="12" fill="#2e2620" font-family="sans-serif">{blush_text}</text>'
        '<text x="394" y="192" font-size="11" fill="#6e6259" font-family="sans-serif">鼻嘴定位</text>'
        f'<text x="394" y="209" font-size="12" fill="#2e2620" font-family="sans-serif">{nose_mouth_text}</text>'
        # Color swatches footer inside legend
        '<line x1="394" y1="224" x2="684" y2="224" stroke="#e5dacb" stroke-width="1"/>'
        f'<circle cx="402" cy="244" r="6" fill="{skin}" stroke="#8c7361" stroke-width="1"/>'
        f'<text x="413" y="248" font-size="11" fill="#6e6259" font-family="monospace">肤 {skin}</text>'
        f'<circle cx="504" cy="244" r="6" fill="{eye}" stroke="#8c7361" stroke-width="1"/>'
        f'<text x="515" y="248" font-size="11" fill="#6e6259" font-family="monospace">瞳 {eye}</text>'
        f'<circle cx="604" cy="244" r="6" fill="{blush}" stroke="#8c7361" stroke-width="1"/>'
        f'<text x="615" y="248" font-size="11" fill="#6e6259" font-family="monospace">腮 {blush}</text>'
        "</svg>"
    )


def _render_doll_fit_card_html(doll_fit: DollFitSpec) -> str:
    label = doll_fit.doll_label or doll_fit.doll_preset or "定制素体"
    preset_pill = (
        f'<span class="pill pill-neutral mono">{_esc(doll_fit.doll_preset)}</span>'
        if doll_fit.doll_preset and doll_fit.doll_preset != label
        else ""
    )
    metrics = [
        ("头围", _fmt_cm(doll_fit.head_circ_cm)),
        ("颈围", _fmt_cm(doll_fit.neck_circ_cm)),
        ("胸围", _fmt_cm(doll_fit.chest_circ_cm)),
        ("腰围", _fmt_cm(doll_fit.waist_circ_cm)),
        ("臀围", _fmt_cm(doll_fit.hip_circ_cm)),
    ]
    boxes = "".join(
        f'<div class="kv-box"><div class="kv-label">{_esc(k)}</div>'
        f'<div class="kv-value">{_esc(v)}</div></div>'
        for k, v in metrics
    )
    notes_html = (
        f'<div class="fit-notes"><strong>适配与穿脱说明：</strong>{_esc(doll_fit.fit_notes)}</div>'
        if doll_fit.fit_notes
        else ""
    )
    return (
        '<div class="card fit-card">'
        '<div class="card-header-row">'
        "<h3>娃衣适配尺码卡</h3>"
        f'<div><span class="pill pill-removable">{_esc(label)}</span> {preset_pill}</div>'
        "</div>"
        f'<div class="grid-fit">{boxes}</div>'
        f"{notes_html}"
        "</div>"
    )


def export_html(spec: PatternSpec, edition: str = "delivery") -> str:
    """Export PatternSpec as a warm craft-studio standalone HTML document with @media print A4 layout."""
    ed = _validate_edition(edition)
    verified = _is_verified(spec)
    yarn_by_color, total_yarn_g = _estimate_yarn_by_color(spec)
    assumptions = _collect_assumptions(spec)
    swatch_map = {sw.name: sw for sw in spec.brief.color_palette}
    is_us = spec.gauge.notation == NotationSystem.US_TERM
    primary_label = "美式图解 (US)" if is_us else "中文图解 (CN)"
    secondary_label = "中文对照 (CN)" if is_us else "美式对照 (US)"

    if ed == "trial":
        doc_title = f"{spec.brief.title} — 试钩校验版 (v{spec.version})"
        stamp_html = '<div class="stamp stamp-trial">🧵 内部试钩校验版<br><span style="font-weight:400;font-size:11px;">待实测回填校准</span></div>'
    elif verified:
        doc_title = f"{spec.brief.title} — 客户交付版 (v{spec.version})"
        stamp_html = (
            f'<div class="stamp stamp-verified">✅ 已实钩验证<br>'
            f'<span style="font-weight:400;font-size:11px;">{_esc(spec.verified_at or spec.updated_at)}</span></div>'
        )
    else:
        doc_title = f"{spec.brief.title} — 交付预览版 (v{spec.version})"
        stamp_html = '<div class="stamp stamp-pending">⏳ 待实钩验证<br><span style="font-weight:400;font-size:11px;">建议打样校准后发行</span></div>'

    chunks: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f"<title>{_esc(doc_title)}</title>",
        f"<style>{_HTML_CSS}</style>",
        "</head>",
        "<body>",
        '<main class="sheet">',
        '<header class="hero">',
        "<div>",
        f"<h1>{_esc(spec.brief.title)}</h1>",
        f'<div class="meta-line">订单号 <span class="mono">{_esc(spec.order_id)}</span> · '
        f"版本 <strong>v{spec.version}</strong> · "
        f"阶段 <span class=\"mono\">{_esc(spec.stage.value)}</span> · "
        f"更新时间 {_esc(spec.updated_at)}</div>",
        "</div>",
        stamp_html,
        "</header>",
    ]

    # Overview & Gauge grid
    chunks.append("<h2>1. 成品规格与线材密度</h2>")
    chunks.append('<div class="card">')
    if spec.brief.appearance_summary:
        chunks.append(f"<p><strong>款式概览：</strong>{_esc(spec.brief.appearance_summary)}</p>")
    if spec.brief.expression_details:
        chunks.append(f"<p><strong>表情五官：</strong>{_esc(spec.brief.expression_details)}</p>")
    if spec.brief.removable_parts:
        pills = " ".join(f'<span class="pill pill-removable">{_esc(p)}</span>' for p in spec.brief.removable_parts)
        chunks.append(f"<p><strong>可拆卸部件：</strong>{pills}</p>")
    chunks.append('<div class="grid-kv">')
    kv_items = [
        ("目标成品高度", f"{spec.gauge.target_height_cm:.1f} cm"),
        ("推荐线材", spec.gauge.yarn_name),
        ("钩针型号", f"{spec.gauge.hook_size_mm:.2f} mm"),
        ("参考密度", f"{spec.gauge.stitches_per_cm:.2f} 针/cm · {spec.gauge.rows_per_cm:.2f} 圈/cm"),
        ("密度校准系数", f"{spec.gauge.calibration_factor:.2f}"),
        ("估算总用线量", f"约 {total_yarn_g:.1f} g（备线 ≥ {round(total_yarn_g * 1.2, 1):.1f} g）"),
    ]
    for label, val in kv_items:
        chunks.append(
            f'<div class="kv-box"><div class="kv-label">{_esc(label)}</div>'
            f'<div class="kv-value">{_esc(val)}</div></div>'
        )
    chunks.append("</div></div>")

    # Optional: Doll Fit Size Card (HTML)
    if spec.brief.doll_fit is not None:
        chunks.append(_render_doll_fit_card_html(spec.brief.doll_fit))

    # Optional: Front Face Landmarks Inline SVG Diagram (HTML)
    if spec.brief.face_landmarks is not None:
        chunks.append('<div class="card face-card">')
        chunks.append(
            '<div class="card-header-row"><h3>正面五官定位示意图</h3>'
            f'<span class="pill pill-neutral">{_esc(spec.brief.face_landmarks.eye_round_range)} · '
            f'眼距 {spec.brief.face_landmarks.eye_spacing_stitches} 针</span></div>'
        )
        chunks.append(f'<div class="face-diagram-wrap">{render_face_landmarks_svg(spec.brief.face_landmarks)}</div>')
        chunks.append("</div>")

    # Trial-specific vs Delivery-specific middle sections
    if ed == "trial":
        chunks.append("<h2>2. 待验证「设计假设清单」</h2>")
        if assumptions:
            chunks.append(
                "<table><thead><tr><th>编号</th><th>部件</th><th class=\"center\">风险等级</th>"
                "<th>设计假设描述</th><th>试钩验证要点</th><th class=\"center\">状态</th></tr></thead><tbody>"
            )
            for part_name, asm in assumptions:
                lvl = asm.risk_level.lower()
                pill_cls = f"pill-{lvl}" if lvl in ("high", "medium", "low") else "pill-neutral"
                risk_cn = RISK_LABEL_MAP.get(lvl, asm.risk_level)
                status = "✅ 已确认" if asm.resolved else "⬜ 待验证"
                chunks.append(
                    f"<tr><td class=\"mono\">{_esc(asm.id)}</td><td>{_esc(part_name)}</td>"
                    f'<td class="center"><span class="pill {pill_cls}">{_esc(risk_cn)}</span></td>'
                    f"<td>{_esc(asm.description)}</td><td>{_esc(asm.verification_hint or '-')}</td>"
                    f'<td class="center">{status}</td></tr>'
                )
            chunks.append("</tbody></table>")
        else:
            chunks.append('<p class="part-notes">当前无待验证的高风险设计假设。</p>')

        chunks.append("<h2>3. 试钩实测尺寸填写表</h2>")
        chunks.append(
            "<table><thead><tr><th>测量部件</th><th class=\"center\">目标高 (cm)</th>"
            "<th class=\"center\">目标最大径 (cm)</th><th class=\"center\">实测高 (cm)</th>"
            "<th class=\"center\">实测径 (cm)</th><th>手紧偏差 / 穿脱试戴记录</th></tr></thead><tbody>"
        )
        chunks.append(
            f"<tr><td><strong>成品总高度</strong></td><td class=\"center\">{spec.gauge.target_height_cm:.1f}</td>"
            '<td class="center">-</td><td class="center"></td><td class="center"></td><td>实际线材/钩针：</td></tr>'
        )
        for part in spec.parts:
            hint = "重点验证穿脱松紧" if part.removable else ""
            chunks.append(
                f"<tr><td>{_esc(part.name)} <span class=\"mono\">({_esc(part.part_id)})</span></td>"
                f'<td class="center">{part.profile.target_height_cm:.1f}</td>'
                f'<td class="center">{part.profile.max_diameter_cm:.1f}</td>'
                f'<td class="center"></td><td class="center"></td><td>{_esc(hint)}</td></tr>'
            )
        chunks.append("</tbody></table>")
    else:
        chunks.append("<h2>2. 毛线色号与估算用量汇总</h2>")
        chunks.append(
            "<table><thead><tr><th>颜色色卡</th><th>推荐色号</th><th>主要用途</th>"
            "<th class=\"center\">估算用量</th></tr></thead><tbody>"
        )
        listed: set[str] = set()
        for sw in spec.brief.color_palette:
            listed.add(sw.name)
            g = yarn_by_color.get(sw.name, 0.0)
            g_str = f"{g:.1f} g" if g > 0 else "少量 (2–3 g)"
            chip = (
                f'<span class="swatch-chip"><span class="swatch-dot" style="background:{_esc(sw.hex)};"></span>'
                f'{_esc(sw.name)} <span class="mono">{_esc(sw.hex)}</span></span>'
            )
            chunks.append(
                f"<tr><td>{chip}</td><td>{_esc(sw.yarn_code or '-')}</td>"
                f"<td>{_esc(sw.usage or '-')}</td><td class=\"center\"><strong>{g_str}</strong></td></tr>"
            )
        for cname, g in yarn_by_color.items():
            if cname not in listed:
                chunks.append(
                    f"<tr><td>{_esc(cname)}</td><td>-</td><td>部件主色</td>"
                    f'<td class="center"><strong>{g:.1f} g</strong></td></tr>'
                )
        chunks.append("</tbody></table>")
        if spec.brief.accessory_items:
            acc = "、".join(_esc(a) for a in spec.brief.accessory_items)
            chunks.append(f'<p class="part-notes"><strong>辅料配件清单：</strong>{acc}</p>')

        chunks.append("<h2>3. 中 / 美式针法符号说明</h2>")
        chunks.append(
            "<table><thead><tr><th class=\"center\">中式符号</th><th>美式术语</th><th>中文名称</th><th>钩织要点</th></tr></thead><tbody>"
        )
        for cn_sym, us_term, zh_name, desc in STITCH_LEGEND:
            chunks.append(
                f'<tr><td class="center mono"><strong>{_esc(cn_sym)}</strong></td>'
                f'<td class="mono">{_esc(us_term)}</td><td>{_esc(zh_name)}</td><td>{_esc(desc)}</td></tr>'
            )
        chunks.append("</tbody></table>")

    # Parts Section
    chunks.append("<h2>4. 分部件逐圈图解</h2>")
    for idx, part in enumerate(spec.parts, start=1):
        sw = swatch_map.get(part.profile.primary_color)
        hex_code = sw.hex if sw else part.profile.primary_hex
        shape_badge = f'<span class="pill pill-shape">{_esc(_shape_label(part.profile.shape))}</span>'
        rem_badge = '<span class="pill pill-removable">可拆卸</span>' if part.removable else ""
        qty_badge = f'<span class="pill pill-neutral">× {part.quantity}</span>' if part.quantity > 1 else ""
        color_chip = (
            f'<span class="swatch-chip"><span class="swatch-dot" style="background:{_esc(hex_code)};"></span>'
            f"{_esc(part.profile.primary_color)}</span>"
        )

        chunks.append('<section class="part-card">')
        chunks.append('<div class="part-header">')
        chunks.append(
            f'<div class="part-title">4.{idx} {_esc(part.name)} '
            f'<span class="mono" style="color:var(--muted);font-weight:400;">({_esc(part.part_id)})</span> '
            f"{shape_badge} {qty_badge} {rem_badge}</div>"
        )
        chunks.append(
            f"<div>{color_chip} "
            f'<span class="pill pill-neutral">约 {part.estimated_yarn_grams:.1f}g · '
            f"{part.profile.target_height_cm:.1f}×{part.profile.max_diameter_cm:.1f}cm</span></div>"
        )
        chunks.append("</div>")

        meta_notes: list[str] = []
        if part.description:
            meta_notes.append(f"说明：{_esc(part.description)}")
        if part.stuffing_note:
            meta_notes.append(f"塞棉：{_esc(part.stuffing_note)}")
        if part.finish_off:
            meta_notes.append(f"收尾：{_esc(part.finish_off)}")
        if meta_notes:
            chunks.append(f'<div class="part-notes">{" ｜ ".join(meta_notes)}</div>')

        if part.rounds:
            chunks.append(
                f"<table><thead><tr><th class=\"center\">圈数</th><th class=\"center\">配色</th>"
                f"<th>{_esc(primary_label)}</th><th>{_esc(secondary_label)}</th>"
                f'<th class="center">针数</th><th>工艺备注</th></tr></thead><tbody>'
            )
            for rnd in part.rounds:
                p_inst, s_inst = _primary_secondary_instructions(
                    spec.gauge.notation, rnd.instruction_cn, rnd.instruction_us
                )
                prefix = "Row" if rnd.is_row else "R"
                tags: list[str] = []
                if rnd.loop_mode != "BOTH":
                    tags.append(rnd.loop_mode)
                if rnd.staggered:
                    tags.append("错位加减")
                if rnd.note:
                    tags.append(rnd.note)
                chunks.append(
                    f'<tr><td class="center mono"><strong>{prefix}{rnd.round_num}</strong></td>'
                    f'<td class="center">{_esc(rnd.color)}</td>'
                    f"<td>{_esc(p_inst)}</td><td>{_esc(s_inst)}</td>"
                    f'<td class="center"><strong>{rnd.stitches_out}</strong></td>'
                    f"<td>{_esc('；'.join(tags) if tags else '-')}</td></tr>"
                )
            chunks.append("</tbody></table>")
        else:
            chunks.append('<p class="part-notes">尚未生成逐圈针法。</p>')
        chunks.append("</section>")

    # Assembly Section
    chunks.append("<h2>5. 逐针装配与穿脱说明</h2>")
    if spec.assembly:
        for step in sorted(spec.assembly, key=lambda s: s.step_num):
            dep_str = (
                f" · 前置：{', '.join(f'步骤{d}' for d in step.depends_on_steps)}"
                if step.depends_on_steps
                else ""
            )
            chunks.append('<div class="step-box">')
            chunks.append(
                f"<div><strong>步骤 {step.step_num}：{_esc(step.source_part_id)} → {_esc(step.target_part_id)}</strong> "
                f'<span class="pill pill-neutral">{_esc(step.method)}</span>'
                f'<span style="font-size:12px;color:var(--muted);">{_esc(dep_str)}</span></div>'
            )
            chunks.append(
                f'<div class="part-notes">精准锚点：<span class="mono">{_esc(step.source_anchor)}</span> → '
                f'<span class="mono">{_esc(step.target_anchor)}</span></div>'
            )
            chunks.append(f"<div>{_esc(step.instruction)}</div>")
            if crochet_in_instruction(step):
                chunks.append(f"<div>{_esc(crochet_in_instruction(step))}</div>")
            if step.removable_action:
                chunks.append(f'<div class="wear-tip"><strong>穿脱指引：</strong>{_esc(step.removable_action)}</div>')
            chunks.append("</div>")
    else:
        chunks.append('<p class="part-notes">暂无装配步骤。</p>')

    # Care / Review Section
    if ed == "delivery":
        chunks.append("<h2>6. 养护建议与防翻车提示</h2>")
        chunks.append('<div class="card"><ul>')
        chunks.append("<li><strong>均匀手劲：</strong>主体钩织保持略紧且均匀的张力，每圈使用记号扣标记首针防错位。</li>")
        chunks.append("<li><strong>分层塞棉：</strong>珍珠棉扯松后少量多次填入，头部腮帮与颈部交界处需扎实填紧防歪头。</li>")
        chunks.append("<li><strong>安全与清洗：</strong>冷水轻柔手洗并平铺阴干，勿机洗暴晒；低龄儿童使用前请确认安全眼与纽扣牢固。</li>")
        if spec.validation and spec.validation.ai_review_notes:
            for note in spec.validation.ai_review_notes:
                chunks.append(f"<li><strong>版师批注：</strong>{_esc(note)}</li>")
        chunks.append("</ul></div>")
    elif spec.validation:
        chunks.append("<h2>6. Linter 与 AI 工艺审查摘要</h2>")
        chunks.append('<div class="card">')
        chunks.append(
            f"<p>校验结果：<strong>{'通过' if spec.validation.passed else '待修复'}</strong> "
            f"（ERROR: {spec.validation.error_count} / WARNING: {spec.validation.warning_count}）</p><ul>"
        )
        for issue in spec.validation.issues:
            cls = "pill-high" if issue.severity == Severity.ERROR else "pill-medium"
            chunks.append(
                f'<li><span class="pill {cls}">{_esc(issue.severity.value)}</span> '
                f'<span class="mono">{_esc(issue.code)}</span>：{_esc(issue.message)}</li>'
            )
        for note in spec.validation.ai_review_notes:
            chunks.append(f"<li>{_esc(note)}</li>")
        chunks.append("</ul></div>")

    chunks.append(
        f'<footer class="footer"><span>Crochet Pattern Studio · 手作图解工作室</span>'
        f'<span>Order {_esc(spec.order_id)} · v{spec.version} · {ed.upper()}</span></footer>'
    )
    chunks.append("</main></body></html>")
    return "\n".join(chunks)


# ======================================================================
# File Writer
# ======================================================================

def write_exports(spec: PatternSpec, output_dir: Path, edition: str = "delivery") -> list[str]:
    """Write Markdown (.md) and Printable HTML (.html) files into output_dir and return their paths."""
    ed = _validate_edition(edition)
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    safe_order_id = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in spec.order_id)
    base_name = f"{safe_order_id}_v{spec.version}_{ed}"

    md_path = target_dir / f"{base_name}.md"
    html_path = target_dir / f"{base_name}.html"

    md_content = export_markdown(spec, edition=ed)
    html_content = export_html(spec, edition=ed)

    md_path.write_text(md_content, encoding="utf-8")
    html_path.write_text(html_content, encoding="utf-8")

    return [str(md_path), str(html_path)]


# ======================================================================
# Crochet3D v1.0.0 (.cro3d) Standard Format Exporter
# ======================================================================

_CRO3D_OP_MAP = {
    "SKIP": "K",
}

_CRO3D_ALLOWED_OPS = frozenset(
    {
        "X", "V", "A", "W", "M",
        "T", "TV", "TA", "TW", "TM",
        "F", "FV", "FA", "FW", "FM",
        "E", "EV", "EW", "SL", "CH", "K",
        "BO", "PC", "PUFF",
    }
)


def _cro3d_part_pattern(part: PartPattern, color_hex_map: dict[str, str]) -> str:
    rounds = part.rounds or []
    if not rounds:
        return "R1: MR 6X\nR2: 6V\nR3: 12X"

    effective_rounds = list(rounds)
    if (
        part.profile.shape.value == "hair_wig"
        and len(effective_rounds) >= 4
        and len(effective_rounds[-1].operations) == 1
        and effective_rounds[-1].operations[0].op.upper() == "SL"
    ):
        effective_rounds = effective_rounds[:-1]

    primary_hex = (part.profile.primary_hex or "#F5EFE6").upper()
    last_hex = primary_hex
    lines: list[str] = []

    for idx, rnd in enumerate(effective_rounds):
        rnum = idx + 1
        r_hex = color_hex_map.get(rnd.color, primary_hex).upper()
        color_prefix = f"[{r_hex}] " if r_hex != last_hex else ""
        last_hex = r_hex

        loop_mode = (rnd.loop_mode or "BOTH").upper()
        loop_prefix = f"{loop_mode} " if loop_mode in ("BLO", "FLO") else ""

        if idx == 0 and not part.profile.open_back_rows and rnd.stitches_in_consumed == 0:
            start_st = max(4, rnd.stitches_out or part.profile.start_stitches)
            is_chain = (
                part.profile.start_method.upper() == "CH"
                or (len(rnd.operations) == 1 and rnd.operations[0].op.upper() == "CH")
                or part.profile.shape.value
                in ("raglan_top", "pleated_skirt", "joined_tubes", "shoe_boot", "garment_tube", "garment_flat", "strap")
            )
            lines.append(f"R1: {color_prefix}{start_st}CH" if is_chain else f"R1: {color_prefix}MR {start_st}X")
            continue

        if any(op.op.upper() == "FOLD" for op in rnd.operations):
            lines.append(f"R{rnum}: {color_prefix}FOLD {rnd.stitches_out}X")
            continue
        ops = rnd.operations or []
        repeat = max(1, rnd.repeat_count or 1)
        if ops:
            segs: list[str] = []
            has_inline_color = False
            last_inline_hex = r_hex
            for item in ops:
                raw_code = item.op.strip().upper()
                code = _CRO3D_OP_MAP.get(raw_code, raw_code)
                if code not in _CRO3D_ALLOWED_OPS:
                    code = "X"
                cnt = max(1, item.count)
                item_loop = (item.loop_mode or "BOTH").upper()
                lp = f"{item_loop} " if item_loop in ("BLO", "FLO") and item_loop != loop_mode else ""
                cp = ""
                if item.color:
                    item_hex = color_hex_map.get(item.color, r_hex).upper()
                    cp = f"[{item_hex}] "
                    has_inline_color = True
                    last_inline_hex = item_hex
                segs.append(f"{cp}{lp}{code}" if cnt == 1 else (f"{cp}{lp}K{cnt}" if code == "K" else f"{cp}{lp}{cnt}{code}"))
            if has_inline_color:
                last_hex = last_inline_hex
            if repeat > 1:
                if len(segs) == 1 and " " not in segs[0] and not has_inline_color:
                    raw_code = ops[0].op.strip().upper()
                    code = _CRO3D_OP_MAP.get(raw_code, raw_code)
                    if code not in _CRO3D_ALLOWED_OPS:
                        code = "X"
                    body = f"{ops[0].count * repeat}{code}"
                else:
                    body = f"({', '.join(segs)})*{repeat}"
            else:
                body = ", ".join(segs)
        else:
            body = f"{max(4, rnd.stitches_out)}X"

        turn = ' TURN' if rnd.is_row or part.profile.open_arc_span_rad is not None else ''
        lines.append(f"R{rnum}: {color_prefix}{loop_prefix}{body}{turn}")

    return "\n".join(lines)


import re


_CRO3D_ROUND_RE = re.compile(r"R(\d+)(?:\s*(?:\.\.|-|~)\s*R?(\d+))?", re.IGNORECASE)
_CRO3D_STITCH_RE = re.compile(r"st\s*\[?\s*(\d+)(?:\s*(?:\.\.|-|~)\s*(\d+))?\s*\]?", re.IGNORECASE)
_CRO3D_ZONE_RE = re.compile(r"\[([a-z_]+)\]", re.IGNORECASE)
_UNSTUFFED_NOTE_RE = re.compile(r"^(?:完全)?(?:不|无需|免)(?:塞棉|填棉|填充)|(?:无需塞棉|无需填棉|完全不塞棉)")


def _is_unstuffed_note(note: str | None) -> bool:
    s = (note or "").strip()
    if not s:
        return False
    if _UNSTUFFED_NOTE_RE.search(s):
        return True
    return "不塞棉" in s and not any(tok in s for tok in ("填充", "填棉", "塞入", "饱满", "1/3", "垫少许"))

_HORIZ_ZONE_FRAC: dict[str, float] = {
    "right": 0.0,
    "shoulder_right": 0.0,
    "top_right": 0.14,
    "ear_right": 0.14,
    "top_center": 0.25,
    "spine": 0.25,
    "top_left": 0.36,
    "ear_left": 0.36,
    "left": 0.50,
    "shoulder_left": 0.50,
    "belly_left": 0.64,
    "leg_left": 0.64,
    "belly_center": 0.75,
    "rump_bottom": 0.75,
    "belly_right": 0.86,
    "leg_right": 0.86,
    "rump_center": 0.0,
    "back_center": 0.0,
}

_VERT_ZONE_FRAC: dict[str, float] = {
    "right": 0.0,
    "shoulder_right": 0.0,
    "top_right": 0.0,
    "ear_right": 0.0,
    "front_right": 0.12,
    "front_center": 0.25,
    "front_left": 0.38,
    "left": 0.50,
    "shoulder_left": 0.50,
    "top_left": 0.50,
    "ear_left": 0.50,
    "back_left": 0.62,
    "back_center": 0.75,
    "rump_bottom": 0.75,
    "rump_center": 0.75,
    "back_right": 0.88,
    "belly_left": 0.42,
    "leg_left": 0.42,
    "belly_right": 0.08,
    "leg_right": 0.08,
    "belly_center": 0.25,
    "top_center": 0.25,
    "spine": 0.75,
}


def resolve_semantic_zone(zone_name: str | None, target_part: PartPattern, round_num: int) -> list[int] | None:
    """Resolve semantic anchor zone (e.g. 'belly_left', 'top_right') to exact [s0, s1] stitchRange."""
    if not zone_name:
        return None
    key = zone_name.strip().lower()
    rot = target_part.profile.rotation_3d or (0.0, 0.0, 0.0)
    is_horiz = abs(float(rot[0])) > 1.0
    table = _HORIZ_ZONE_FRAC if is_horiz else _VERT_ZONE_FRAC
    if key not in table:
        return None

    r_idx = max(0, min(len(target_part.rounds) - 1, (round_num or 1) - 1)) if target_part.rounds else 0
    n_st = max(6, target_part.rounds[r_idx].stitches_out) if target_part.rounds else 24
    if key == "rump_center" or (is_horiz and key == "back_center"):
        return [0, min(5, max(2, n_st - 1))]
    span = max(2, min(4, round(n_st / 10)))
    center = round(table[key] * n_st) % n_st
    s0 = (center - span // 2) % n_st
    return [s0, s0 + span]


def _cro3d_parse_anchor(anchor_str: str) -> tuple[list[int] | None, list[int] | None, str | None]:
    r_range = None
    st_range = None
    zone = None
    rm = _CRO3D_ROUND_RE.search(anchor_str or "")
    if rm:
        r0 = int(rm.group(1))
        r1 = int(rm.group(2)) if rm.group(2) else r0
        r_range = [min(r0, r1), max(r0, r1)]
    sm = _CRO3D_STITCH_RE.search(anchor_str or "")
    if sm:
        s0 = int(sm.group(1))
        s1 = int(sm.group(2)) if sm.group(2) else s0 + 2
        st_range = [min(s0, s1), max(s0, s1)]
    else:
        zm = _CRO3D_ZONE_RE.search(anchor_str or "")
        if zm:
            zone = zm.group(1).lower()
    return r_range, st_range, zone


def _cro3d_is_shoe(part: PartPattern) -> bool:
    pid = part.part_id.lower()
    return part.profile.shape.value == "shoe_boot" or "鞋" in part.name or "靴" in part.name or "shoe" in pid or "boot" in pid


def _cro3d_is_hat(part: PartPattern) -> bool:
    pid = part.part_id.lower()
    return "帽" in part.name or "hat" in pid or "beanie" in pid or "beret" in pid


def _cro3d_is_lower_garment(part: PartPattern) -> bool:
    pid = part.part_id.lower()
    return (
        part.profile.shape.value == "pleated_skirt"
        or "裙" in part.name
        or "裤" in part.name
        or "skirt" in pid
        or "pants" in pid
        or "overalls" in pid
    )


def _cro3d_eff_round_count(part: PartPattern) -> int:
    rounds = part.rounds or []
    if (
        part.profile.shape.value == "hair_wig"
        and len(rounds) >= 4
        and len(rounds[-1].operations) == 1
        and rounds[-1].operations[0].op.upper() == "SL"
    ):
        return len(rounds) - 1
    return max(1, len(rounds))


def crochet_in_instruction(step) -> str:
    if step.anchor_mode != "crochet_in" and step.method != "crochet_in":
        return ""
    if step.join_style == "full_rim":
        return "整圈活口直接织入：按身体针序绕手臂全部活口7针继续，左右各一次；不压扁，不替换身体底针。"
    label = "绕臂连体袖笼" if step.join_style == "sleeve_wrap" else "对折压扁并钩"
    rr, sr, zone = _cro3d_parse_anchor(step.target_anchor)
    target = step.target_round or (rr[0] if rr else "待指定")
    span = step.stitch_range or sr
    location = f"针位 {span[0]}–{span[1]}（0 起始，含两端）" if span else (step.semantic_zone or zone or "肩部，先用记号扣定位")
    if span and (step.semantic_zone or zone):
        location += f"，方位 {step.semantic_zone or zone}"
    action = ("保持手臂圆口，内侧 k 针与身体腋下并钩；下一圈跳过腋下 k 针，绕手臂外侧 N−k 针继续身体，合圈总针数增加 N−2k。" if step.join_style == "sleeve_wrap" else "手臂顶端少塞棉，对折压扁；留扁口时穿过前后两层与身体并钩，已对折平收时沿扁脊逐针并钩，身体针数不变。")
    return f"免缝合织入手臂（{label}）：身体 R{target}，{location}，并钩 {step.join_stitches or '待指定'} 针（k）。先钩手臂，再钩身体至织入圈。{action}"


def _cro3d_compile_assembly(
    part: PartPattern,
    anchor,
    parts_by_id: dict[str, PartPattern],
    rows_per_cm: float,
    side_suffix: str = "",
) -> dict:
    body_part = parts_by_id.get("body") or next((p for p in parts_by_id.values() if p.category.value == "body"), None)
    head_part = parts_by_id.get("head") or next((p for p in parts_by_id.values() if p.category.value == "head"), None)
    target_id = (anchor.target_part_id if anchor else None) or (body_part.part_id if part.category.value == "head" and body_part else None)
    target_part = parts_by_id.get(target_id) if target_id else None
    t_rr, t_sr, t_zone = _cro3d_parse_anchor(anchor.target_anchor if anchor else "")
    s_rr, _, _ = _cro3d_parse_anchor(anchor.source_anchor if anchor else "")
    child_last = _cro3d_eff_round_count(part)

    if anchor and (anchor.anchor_mode == "crochet_in" or anchor.method == "crochet_in"):
        attach = {"targetPart": anchor.target_part_id, "anchorMode": "crochet_in",
                  "joinStyle": anchor.join_style, "attachEnd": anchor.attach_end}
        values = {"targetRound": anchor.target_round or (t_rr[0] if t_rr else None),
                  "stitchRange": list(anchor.stitch_range) if anchor.stitch_range else t_sr,
                  "semanticZone": anchor.semantic_zone or t_zone,
                  "joinStitches": anchor.join_stitches, "tiltDeg": anchor.tilt_deg,
                  "rollDeg": anchor.roll_deg, "conformStrength": anchor.conform_strength,
                  "clearanceCm": anchor.clearance_cm, "offsetCm": anchor.offset_cm}
        attach.update({k: v for k, v in values.items() if v is not None})
        return {"attachTo": attach}

    if anchor and anchor.anchor_mode == "ring_to_surface" and part.profile.open_back_rows:
        # Standalone garment controls require fitting metadata. Omit wearOnPart so
        # the assembler keeps the explicit surface attachment rather than remounting.
        fitting = {"passOverParts": [head_part.part_id] if head_part else [],
                   "topDown": True, "openingEnd": "first", "openBack": True,
                   "maxStretchFactor": part.profile.stretch_allowance}
        return {"garmentConfig": fitting, "attachTo": {"targetPart": anchor.target_part_id, "anchorMode": "ring_to_surface",
            "roundRange": t_rr, "attachEnd": anchor.attach_end, "alignWorldDown": True,
            "rollDeg": anchor.roll_deg, "conformStrength": anchor.conform_strength,
            **({"offsetCm": anchor.offset_cm} if anchor.offset_cm is not None else {})}}

    # 1. Shoes attach via ring_to_ring to left_leg / right_leg (or body crotch legSlot)
    if _cro3d_is_shoe(part):
        left_leg = parts_by_id.get("left_leg")
        right_leg = parts_by_id.get("right_leg")
        is_left = side_suffix == "_L" or "left" in part.part_id.lower() or "左" in part.name
        is_right = side_suffix == "_R" or "right" in part.part_id.lower() or "右" in part.name
        if is_left and left_leg:
            attach = {
                "targetPart": left_leg.part_id,
                "anchorMode": "ring_to_ring",
                "targetRound": 1,
                "attachRound": 1,
                "flipChild": False,
            }
            if anchor and anchor.offset_cm is not None:
                attach["offsetCm"] = anchor.offset_cm
            if anchor and anchor.conform_strength is not None:
                attach["conformStrength"] = anchor.conform_strength
            return {"attachTo": attach}
        if is_right and right_leg:
            attach = {
                "targetPart": right_leg.part_id,
                "anchorMode": "ring_to_ring",
                "targetRound": 1,
                "attachRound": 1,
                "flipChild": False,
            }
            if anchor and anchor.offset_cm is not None:
                attach["offsetCm"] = anchor.offset_cm
            if anchor and anchor.conform_strength is not None:
                attach["conformStrength"] = anchor.conform_strength
            return {"attachTo": attach}
        if body_part and body_part.profile.joined_tubes:
            attach = {
                "targetPart": body_part.part_id,
                "anchorMode": "ring_to_ring",
                "targetRound": 1,
                "attachRound": child_last,
                "flipChild": True,
                "legSlot": "left" if is_left else "right",
            }
            if anchor and anchor.offset_cm is not None:
                attach["offsetCm"] = anchor.offset_cm
            if anchor and anchor.conform_strength is not None:
                attach["conformStrength"] = anchor.conform_strength
            return {"attachTo": attach}
        return {}

    # 2. Removable garments & hats
    if part.removable or part.category.value == "clothes":
        is_hat = _cro3d_is_hat(part)
        mount = (head_part or target_part) if is_hat else (body_part or target_part)
        if not mount:
            return {}
        open_back = bool(
            (part.profile.raglan_top and part.profile.raglan_top.open_back)
            or (part.profile.pleated_skirt and part.profile.pleated_skirt.open_back)
        )
        garment_cfg = {
            "wearOnPart": mount.part_id,
            "topDown": True,
            "passOverParts": [mount.part_id] if is_hat else [head_part.part_id if head_part else mount.part_id],
            "openingEnd": "last" if is_hat else "first",
            "maxStretchFactor": part.profile.stretch_allowance,
            "openBack": open_back,
        }
        if anchor and anchor.wear_offset_y is not None:
            garment_cfg["wearOffsetY"] = anchor.wear_offset_y
        return {"garmentConfig": garment_cfg}

    # 3. Hair wig -> head
    if part.profile.shape.value == "hair_wig" and head_part:
        h_rounds = _cro3d_eff_round_count(head_part)
        t_round = t_rr[0] if (t_rr and t_rr[0] > 1) else max(2, round(h_rounds * 0.56))
        attach = {
            "targetPart": head_part.part_id,
            "anchorMode": (anchor.anchor_mode if anchor and anchor.anchor_mode else "ring_to_ring"),
            "targetRound": t_round,
            "attachRound": child_last,
            "flipChild": bool(anchor.flip_child) if (anchor and anchor.flip_child is not None) else True,
        }
        if anchor and anchor.offset_cm is not None:
            attach["offsetCm"] = anchor.offset_cm
        if anchor and anchor.conform_strength is not None:
            attach["conformStrength"] = anchor.conform_strength
        return {"attachTo": attach}

    # 4. Explicit rim mating, or a closed-ring child whose last rim mates to the parent top.
    from backend.app.engines.stitch_math import has_open_mating_rim
    if target_part:
        target_last = _cro3d_eff_round_count(target_part)
        target_round = (anchor.target_round if anchor else None) or (t_rr[0] if t_rr else target_last)
        source_round = s_rr[1] if s_rr else (1 if anchor and anchor.attach_end == "first" else child_last)
        mode = anchor.anchor_mode if anchor else None
        mate_open_rim = has_open_mating_rim(part) and source_round == child_last and target_round == target_last
        # Existing crotch rings retain their branch-specific slot and default direction.
        crotch_ring = (part.category.value == "limb" and target_round == 1 and
                       (target_part.profile.branch_join or target_part.profile.joined_tubes))
        if not crotch_ring and (mode == "ring_to_ring" or (not mode and mate_open_rim)):
            attach = {
                "targetPart": target_part.part_id,
                "anchorMode": "ring_to_ring",
                "targetRound": max(1, min(target_last, target_round)),
                "attachRound": max(1, min(child_last, source_round)),
                "flipChild": anchor.flip_child if anchor and anchor.flip_child is not None else mate_open_rim,
            }
            if anchor and anchor.leg_slot:
                attach["legSlot"] = anchor.leg_slot
            if anchor and anchor.offset_cm is not None:
                attach["offsetCm"] = anchor.offset_cm
            if anchor and anchor.conform_strength is not None:
                attach["conformStrength"] = anchor.conform_strength
            return {"attachTo": attach}

    # Head with a bottom-up or explicitly authored seam.
    if part.category.value == "head" and body_part:
        attach = {
            "targetPart": body_part.part_id,
            "anchorMode": (anchor.anchor_mode if anchor and anchor.anchor_mode else "top_to_bottom"),
        }
        if anchor and anchor.offset_cm is not None:
            attach["offsetCm"] = anchor.offset_cm
        return {"attachTo": attach}

    # 5. Legs -> body
    pid_lower = part.part_id.lower()
    if part.category.value == "limb" and ("leg" in pid_lower or "腿" in part.name) and (target_part or body_part):
        parent = target_part or body_part
        leg_slot = (anchor.leg_slot if anchor and anchor.leg_slot else ("left" if ("left" in pid_lower or "左" in part.name) else "right"))
        if parent.profile.joined_tubes or (anchor and anchor.anchor_mode == "ring_to_ring"):
            attach_r = s_rr[1] if s_rr else child_last
            default_flip = attach_r <= max(1, child_last // 2)
            attach = {
                "targetPart": parent.part_id,
                "anchorMode": "ring_to_ring",
                "targetRound": t_rr[0] if t_rr else 1,
                "attachRound": attach_r,
                "flipChild": bool(anchor.flip_child) if (anchor and anchor.flip_child is not None) else default_flip,
                "legSlot": leg_slot,
            }
            if anchor and anchor.offset_cm is not None:
                attach["offsetCm"] = anchor.offset_cm
            if anchor and anchor.conform_strength is not None:
                attach["conformStrength"] = anchor.conform_strength
            return {"attachTo": attach}

    # 6. Limbs / ears / tail -> top_to_bottom or ring_to_surface
    if target_part:
        if anchor and anchor.anchor_mode == "top_to_bottom":
            attach = {
                "targetPart": target_part.part_id,
                "anchorMode": "top_to_bottom",
            }
            if anchor.offset_cm is not None:
                attach["offsetCm"] = anchor.offset_cm
            return {"attachTo": attach}

        p_rounds = _cro3d_eff_round_count(target_part)
        default_rr = [max(1, p_rounds - 3), max(1, p_rounds - 2)]
        if part.category.value == "ear":
            default_rr = [max(2, round(p_rounds * 0.68)), max(3, round(p_rounds * 0.78))]
        elif part.category.value == "tail":
            default_rr = [3, min(5, p_rounds)]

        rr = t_rr or default_rr
        rr = [max(1, min(p_rounds, rr[0])), max(1, min(p_rounds, rr[1]))]
        if not t_sr and t_zone:
            t_sr = resolve_semantic_zone(t_zone, target_part, rr[0])
        if not t_sr:
            r_idx = max(0, min(len(target_part.rounds) - 1, rr[0] - 1)) if target_part.rounds else 0
            n_st = target_part.rounds[r_idx].stitches_out if target_part.rounds else 24
            span = max(2, min(4, round(n_st / 8)))
            if "left" in pid_lower or "左" in part.name:
                st0 = round(n_st * 0.22)
                t_sr = [st0, st0 + span]
            elif "right" in pid_lower or "右" in part.name:
                st0 = round(n_st * 0.72)
                t_sr = [st0, st0 + span]
            elif part.category.value == "tail" or "尾" in part.name:
                st0 = round(n_st * 0.48)
                t_sr = [st0, st0 + max(1, span - 1)]
            else:
                t_sr = [0, span]
        attach_end = "first" if (s_rr and s_rr[0] == 1 and s_rr[1] == 1) else "last"
        attach_obj: dict = {
            "targetPart": target_part.part_id,
            "anchorMode": "ring_to_surface",
            "roundRange": rr,
            "stitchRange": t_sr,
            "attachEnd": attach_end,
        }
        if t_zone:
            attach_obj["semanticZone"] = t_zone
        if anchor and anchor.tilt_deg is not None:
            attach_obj["tiltDeg"] = anchor.tilt_deg
        if anchor and anchor.roll_deg is not None:
            attach_obj["rollDeg"] = anchor.roll_deg
        if anchor and anchor.offset_cm is not None:
            attach_obj["offsetCm"] = anchor.offset_cm
        if anchor and anchor.conform_strength is not None:
            attach_obj["conformStrength"] = anchor.conform_strength
        return {"attachTo": attach_obj}
    return {}


def export_cro3d(spec: PatternSpec) -> dict:
    """Export PatternSpec as a canonical Crochet3D v1.0.0 (`.cro3d`) JSON dict with full sewing anchors."""
    color_hex_map: dict[str, str] = {}
    yarn_palette: list[dict] = []
    seen_hex: set[str] = set()

    for sw in spec.brief.color_palette:
        hx = (sw.hex or "#F5EFE6").strip().upper()
        color_hex_map[sw.name] = hx
        if hx not in seen_hex:
            seen_hex.add(hx)
            yarn_palette.append(
                {
                    "key": f"yarn_{len(yarn_palette) + 1}",
                    "name": sw.name,
                    "hex": hx,
                    "brand": spec.gauge.yarn_name,
                    "code": sw.yarn_code or "",
                }
            )

    for part in spec.parts:
        hx = (part.profile.primary_hex or "#F5EFE6").strip().upper()
        color_hex_map.setdefault(part.profile.primary_color, hx)
        if hx not in seen_hex:
            seen_hex.add(hx)
            yarn_palette.append(
                {
                    "key": f"yarn_{len(yarn_palette) + 1}",
                    "name": part.profile.primary_color or f"{part.name}主色",
                    "hex": hx,
                    "brand": spec.gauge.yarn_name,
                    "code": "",
                }
            )

    cal = spec.gauge.calibration_factor
    rows_per_cm = round(spec.gauge.rows_per_cm * cal, 3)
    parts_by_id = {p.part_id: p for p in spec.parts}
    anchor_by_source = {}
    for step in spec.assembly:
        if step.source_part_id not in anchor_by_source:
            anchor_by_source[step.source_part_id] = step

    cro3d_parts: list[dict] = []
    total_stitches = 0
    for part in spec.parts:
        role = (
            "accessory"
            if _cro3d_is_shoe(part)
            else (
                "garment"
                if (part.removable or part.category.value == "clothes")
                else ("body" if part.category.value in ("head", "body") else ("limb" if part.category.value in ("limb", "ear", "tail") else "accessory"))
            )
        )
        stuffing = (
            0.0
            if (
                role == "garment"
                or _cro3d_is_shoe(part)
                or part.profile.shape.value == "hair_wig"
                or part.profile.mesh_shell_mode in ("cup", "open_bottom", "tube", "open_arc")
                or _is_unstuffed_note(part.stuffing_note)
            )
            else (
                0.90
                if part.category.value == "head"
                else (
                    0.85
                    if part.category.value == "body"
                    else (
                        0.22
                        if part.category.value == "ear"
                        else (
                            0.72
                            if part.category.value == "tail"
                            else (0.50 if part.category.value == "limb" else 0.35)
                        )
                    )
                )
            )
        )
        pattern_txt = _cro3d_part_pattern(part, color_hex_map)
        part_st = sum(r.stitches_out for r in part.rounds)
        total_stitches += part_st * part.quantity

        notes_list = [
            (f"椭圆闭底：起{part.profile.oval_chain}CH，沿两侧绕钩{part.rounds[0].stitches_out}X；ovalBase 原生闭底" if part.profile.oval_chain and part.rounds else ""),
            part.description.strip(),
            f"塞棉：{part.stuffing_note.strip()}" if part.stuffing_note.strip() else "",
            f"收尾：{part.finish_off.strip()}" if part.finish_off.strip() else "",
        ]
        notes_str = "；".join(n for n in notes_list if n)
        anchor = anchor_by_source.get(part.part_id)

        def _make_entry(eid: str, ename: str, side_suffix: str, fallback_pos: list[float]) -> dict:
            compiled = _cro3d_compile_assembly(part, anchor, parts_by_id, rows_per_cm, side_suffix)
            entry: dict = {
                "id": eid,
                "name": ename,
                "role": role,
                "color": (part.profile.primary_hex or "#F5EFE6").upper(),
                "stuffing": stuffing,
                "mode": "joined" if part.profile.joined_rounds else "spiral",
                "visible": True,
                "pattern": pattern_txt,
            }
            if part.profile.oval_chain:
                entry['ovalBase'] = {'chainCount': part.profile.oval_chain, 'aspectRatio': part.profile.oval_aspect_ratio}
            if part.profile.mesh_shell_mode in ('cup','open_bottom','tube','open_arc'):
                entry['stuffing'] = 0.0
                entry['role'] = 'body' if part.profile.closed_end else 'accessory' if part.profile.closed_start else 'garment'
            if part.profile.open_arc_span_rad is not None:
                entry['openArcStartRound'] = 0
                entry['openArcSpanRad'] = part.profile.open_arc_span_rad
            if part.profile.open_back_rows:
                entry["openBackRows"] = part.profile.open_back_rows
                entry["foundationChains"] = part.profile.foundation_chains
            if part.flatten_top is not None:
                entry["flattenTop"] = part.flatten_top if isinstance(part.flatten_top, bool) else part.flatten_top.model_dump(by_alias=True)
            if part.profile.joined_tubes:
                entry["crotchJoin"] = {
                    "legStitches": part.profile.joined_tubes.leg_end_stitches,
                    "bridgeStitches": part.profile.joined_tubes.bridge_chains,
                }
            if part.profile.oval_base:
                entry["ovalBase"] = dict(part.profile.oval_base)
            if part.profile.branch_join:
                entry["branchJoin"] = dict(part.profile.branch_join)
            if part.profile.shape.value == "hair_wig":
                entry["wrapOverParent"] = True
                entry["sphericalWrap"] = True
            first_open_idx = next((idx for idx, rnd in enumerate(part.rounds) if idx > 1 and rnd.is_row and not any(op.op.upper() == "FOLD" for op in rnd.operations)), -1)
            if first_open_idx > 1 and part.rounds and not part.rounds[0].is_row:
                cap_st = max(1, part.rounds[first_open_idx - 1].stitches_out)
                row_st = max(1, part.rounds[first_open_idx].stitches_out)
                rad = min(6.2830, (row_st / float(cap_st)) * 6.2831853)
                entry["openArcStartRound"] = first_open_idx
                entry["openArcSpanRad"] = round(rad, 4)
                entry["wrapOverParent"] = True
            if "garmentConfig" in compiled:
                entry["garmentConfig"] = compiled["garmentConfig"]
            if "attachTo" in compiled:
                entry["attachTo"] = compiled["attachTo"]
            elif "garmentConfig" in compiled:
                entry["garmentConfig"] = compiled["garmentConfig"]
            else:
                rot = [float(v) for v in part.profile.rotation_3d]
                if any(abs(v) > 1e-4 for v in rot):
                    entry["baseRotation"] = rot
                if part.category.value != "body":
                    entry["baseOffset"] = fallback_pos
            if notes_str:
                entry["notes"] = notes_str
            return entry

        if part.quantity == 2 and abs(part.profile.position_3d[0]) < 0.25:
            spread = max(1.1, round(part.profile.max_diameter_cm * 0.58, 2))
            for side, suffix, label in ((-1, "_L", "(左)"), (1, "_R", "(右)")):
                cro3d_parts.append(
                    _make_entry(
                        f"{part.part_id}{suffix}",
                        f"{part.name}{label}",
                        suffix,
                        [
                            round(part.profile.position_3d[0] + side * spread, 2),
                            float(part.profile.position_3d[1]),
                            float(part.profile.position_3d[2]),
                        ],
                    )
                )
        else:
            cro3d_parts.append(_make_entry(part.part_id, part.name, "", [float(v) for v in part.profile.position_3d]))

    max_width = max((p.profile.max_diameter_cm for p in spec.parts), default=6.0)
    from backend.app.engines.doll_metrics import build_studio_fit_extension

    studio_fit = build_studio_fit_extension(spec)

    body_or_first = next((p for p in spec.parts if p.category.value == "body"), None) or (spec.parts[0] if spec.parts else None)
    stretch_factor = round(float(body_or_first.profile.stretch_allowance), 3) if body_or_first else 1.2

    doc = {
        "$format": "crochet3d",
        "version": "1.0.0",
        "meta": {
            "id": spec.order_id,
            "name": spec.brief.title,
            "author": "Crochet Pattern Studio",
            "description": spec.brief.appearance_summary or spec.brief.raw_description,
            "tags": ["crochet3d", f"v{spec.version}", spec.stage.value],
            "createdAt": spec.created_at,
            "updatedAt": spec.updated_at,
            "exportedBy": "Crochet Pattern Studio (Crochet3D v1.0.0)",
        },
        "yarnPalette": yarn_palette,
        "gauge": {
            "stitchesPerCm": round(spec.gauge.stitches_per_cm * cal, 3),
            "rowsPerCm": rows_per_cm,
            "stretchFactor": stretch_factor,
        },
        "simulation": {
            "spiralMode": True,
            "spiralShift": 0.5,
            "globalInflation": 1.0,
            "bendingStiffness": 0.38,
            "iterations": 160,
        },
        "viewport": {
            "renderMode": "yarn3d",
            "studioTheme": "light",
            "flipVertical": False,
            "showRuler": True,
            "showAnchors": True,
            "showPassRing": True,
            "showFaceDecor": True,
            "camera": None,
        },
        **({"faceLandmarks": spec.brief.face_landmarks.model_dump()} if spec.brief.face_landmarks else {}),
        "parts": cro3d_parts,
        "stats": {
            "partCount": len(cro3d_parts),
            "totalStitches": total_stitches,
            "dimensionsCm": {
                "height": round(spec.gauge.target_height_cm, 1),
                "width": round(max_width, 1),
                "depth": round(max_width, 1),
            },
        },
    }
    if studio_fit is not None:
        doc["extensions"] = {"studioFit": studio_fit}
    return doc
