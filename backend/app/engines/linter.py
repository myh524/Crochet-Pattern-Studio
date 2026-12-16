"""Deterministic Crochet Linter & Assembly Topology Checker.

Performs pure-math verification of:
1. Per-round stitch operator accounting (in/out totals vs declared counts)
2. Inter-round stitch count continuity
3. Curvature safety (ruffle and pucker risks)
4. Assembly topology (missing parts, anchor round bounds, dependency DAG & cycles)
5. Exposed BLO/FLO loop accounting
6. Removable garment / hat clearance physics
7. Orphan parts and symmetry pair consistency
8. Safe deterministic auto-fixes for recoverable configuration issues
"""
from __future__ import annotations

import math
import re
from collections import deque
from typing import Optional

from backend.app.schemas.dsl import (
    PartCategory,
    PartPattern,
    PatternSpec,
    RoundSpec,
    Severity,
    ShapePrimitive,
    ValidationIssue,
    ValidationReport,
)

# Exact stitch operator math table: op -> (stitches_consumed, stitches_produced)
STITCH_OP_MATH: dict[str, tuple[int, int]] = {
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
    "K": (1, 0),
    "TURN": (0, 0),
    "BO": (1, 1),
    "PC": (1, 1),
    "PUFF": (1, 1),
}

# Round anchor parser: matches R5, R5..R7, R5-R7, R5~R7, R12, etc.
_ANCHOR_ROUND_RE = re.compile(
    r"(?<![A-Za-z0-9])R(\d+)(?:\s*(?:\.\.|-|~|至)\s*R?(\d+))?",
    re.IGNORECASE,
)

# Explicit decorative / fold edge notes that intentionally leave BLO/FLO loops unused
_DECORATIVE_LOOP_KEYWORDS: tuple[str, ...] = (
    "折角",
    "底边",
    "帽檐",
    "装饰",
    "翻边",
    "立边",
    "fold",
    "edge",
    "brim",
    "decorative",
    "ridge",
)

# Keywords indicating a hat/headwear item (prefer widening over back-opening closure)
_HAT_KEYWORDS: tuple[str, ...] = ("hat", "beanie", "cap", "beret", "hood", "帽")

# Keywords indicating footwear (excluded from chest/waist/head doll-fit circumference checks)
_FOOTWEAR_KEYWORDS: tuple[str, ...] = (
    "shoe",
    "boot",
    "sock",
    "slipper",
    "鞋",
    "靴",
    "袜",
)

# Keywords indicating tops/dresses (checked against doll_fit.chest_circ_cm)
_TOP_KEYWORDS: tuple[str, ...] = (
    "top",
    "shirt",
    "sweater",
    "vest",
    "coat",
    "jacket",
    "cardigan",
    "hoodie",
    "tee",
    "blouse",
    "dress",
    "上衣",
    "毛衣",
    "背心",
    "外套",
    "开衫",
    "卫衣",
    "衬衫",
    "连衣裙",
    "马甲",
)

# Keywords indicating skirts/pants/bottoms (checked against doll_fit.waist_circ_cm)
_BOTTOM_KEYWORDS: tuple[str, ...] = (
    "skirt",
    "pant",
    "short",
    "trouser",
    "overalls",
    "bottom",
    "bloomer",
    "裙",
    "裤",
    "下装",
)


def compute_ops_totals(round_spec: RoundSpec) -> tuple[int, int]:
    """Compute exact (calc_in, calc_out) from round_spec.operations * repeat_count.

    Special case: for R1 with MR/CH start where ``stitches_in_consumed == 0``,
    ``calc_in = 0`` and ``calc_out = sum(op_out * count) * repeat_count``.
    """
    unit_in = 0
    unit_out = 0
    for op in round_spec.operations:
        op_code = op.op.strip().upper()
        if op_code not in STITCH_OP_MATH:
            raise ValueError(f"Unknown stitch operator: {op.op!r}")
        op_in, op_out = STITCH_OP_MATH[op_code]
        unit_in += op_in * op.count
        unit_out += op_out * op.count

    calc_out = unit_out * round_spec.repeat_count
    if round_spec.round_num == 1 and round_spec.stitches_in_consumed == 0:
        calc_in = 0
    else:
        calc_in = unit_in * round_spec.repeat_count
    return calc_in, calc_out


def validate_part_rounds(part: PartPattern) -> list[ValidationIssue]:
    """Validate stitch math, round continuity, and curvature rules for one part."""
    issues: list[ValidationIssue] = []

    # 1. EMPTY_ROUNDS (ERROR)
    if not part.rounds:
        issues.append(
            ValidationIssue(
                code="EMPTY_ROUNDS",
                severity=Severity.ERROR,
                part_id=part.part_id,
                message=f"部件 {part.part_id}({part.name}) 没有任何圈数/行数数据。",
                suggestion="请为该部件生成或补充至少 1 圈的针法图解。",
            )
        )
        return issues

    for idx, curr in enumerate(part.rounds):
        # 2. OPERATION_MATH_MISMATCH (ERROR)
        try:
            calc_in, calc_out = compute_ops_totals(curr)
        except ValueError as exc:
            issues.append(
                ValidationIssue(
                    code="OPERATION_MATH_MISMATCH",
                    severity=Severity.ERROR,
                    part_id=part.part_id,
                    round_num=curr.round_num,
                    message=(
                        f"部件 {part.part_id} R{curr.round_num} 包含未知针法操作符: {exc}"
                    ),
                    suggestion=(
                        f"请仅使用受支持的针法操作符: {', '.join(STITCH_OP_MATH.keys())}。"
                    ),
                )
            )
        else:
            if calc_in != curr.stitches_in_consumed or calc_out != curr.stitches_out:
                issues.append(
                    ValidationIssue(
                        code="OPERATION_MATH_MISMATCH",
                        severity=Severity.ERROR,
                        part_id=part.part_id,
                        round_num=curr.round_num,
                        message=(
                            f"部件 {part.part_id} R{curr.round_num} 针法算术不一致: "
                            f"operations×{curr.repeat_count} 计算得 (in={calc_in}, out={calc_out})，"
                            f"但声明为 (in={curr.stitches_in_consumed}, out={curr.stitches_out})。"
                        ),
                        suggestion=(
                            f"请修正 R{curr.round_num} 的针法序列、重复次数或声明针数，使输入/输出针数严格一致。"
                        ),
                    )
                )

        # 3. STITCH_COUNT_MISMATCH (ERROR)
        if idx > 0:
            prev = part.rounds[idx - 1]
            if curr.stitches_in_consumed != prev.stitches_out + curr.joined_inputs:
                issues.append(
                    ValidationIssue(
                        code="STITCH_COUNT_MISMATCH",
                        severity=Severity.ERROR,
                        part_id=part.part_id,
                        round_num=curr.round_num,
                        message=(
                            f"部件 {part.part_id} R{curr.round_num} 消耗针数({curr.stitches_in_consumed}) "
                            f"与上一圈 R{prev.round_num} 输出针数({prev.stitches_out}) 不匹配。"
                        ),
                        suggestion=(
                            f"请调整 R{curr.round_num} 的针法，使其消耗恰好 {prev.stitches_out} 针。"
                        ),
                    )
                )

        st_in = curr.stitches_in_consumed
        st_out = curr.stitches_out

        # 4. CURVATURE_RUFFLE_RISK
        if st_in > 0:
            is_pleated_skirt = part.profile.shape == ShapePrimitive.PLEATED_SKIRT
            is_rolled_ribbon = part.profile.shape == ShapePrimitive.ROLLED_RIBBON
            if part.profile.intentional_ruffle:
                pass
            elif is_rolled_ribbon:
                if st_out > st_in * 1.8:
                    issues.append(
                        ValidationIssue(
                            code="CURVATURE_RUFFLE_RISK",
                            severity=Severity.INFO,
                            part_id=part.part_id,
                            round_num=curr.round_num,
                            message=(
                                f"卷绕花带/螺旋部件 {part.part_id} R{curr.round_num} 执行刻意螺旋扩针 "
                                f"({st_in} -> {st_out}，倍率 {st_out / st_in:.2f}x)，用于自然卷曲/花瓣成型，已放行。"
                            ),
                            suggestion="该圈为刻意高倍率扩针以产生自然卷曲，钩完后顺时针盘卷缝合定型即可。",
                        )
                    )
            elif is_pleated_skirt:
                if st_out > st_in * 2.5:
                    issues.append(
                        ValidationIssue(
                            code="CURVATURE_RUFFLE_RISK",
                            severity=Severity.ERROR,
                            part_id=part.part_id,
                            round_num=curr.round_num,
                            message=(
                                f"百褶裙部件 {part.part_id} R{curr.round_num} 放量过激 "
                                f"({st_in} -> {st_out}，超过百褶裙 2.5 倍上限 {st_in * 2.5:.1f})，会导致过度堆叠变形。"
                            ),
                            suggestion="请将裙摆单圈放量控制在 2.5 倍以内，或将超大裙摆拆分为两圈逐步放量。",
                        )
                    )
                elif (st_out > st_in * 2) or (
                    idx > 1 and (st_out - st_in) / st_in > 0.6
                ):
                    issues.append(
                        ValidationIssue(
                            code="CURVATURE_RUFFLE_RISK",
                            severity=Severity.INFO,
                            part_id=part.part_id,
                            round_num=curr.round_num,
                            message=(
                                f"百褶裙部件 {part.part_id} R{curr.round_num} 执行刻意裙摆放量 "
                                f"({st_in} -> {st_out}，倍率 {st_out / st_in:.2f}x <= 2.5x)，已放行。"
                            ),
                            suggestion="该圈为百褶裙/荷叶边裙摆的刻意放量，钩织时注意均匀分配褶皱。",
                        )
                    )
            elif st_out > st_in * 2:
                issues.append(
                    ValidationIssue(
                        code="CURVATURE_RUFFLE_RISK",
                        severity=Severity.ERROR,
                        part_id=part.part_id,
                        round_num=curr.round_num,
                        message=(
                            f"部件 {part.part_id} R{curr.round_num} 加针过激 "
                            f"({st_in} -> {st_out}，超过 2 倍上限 {st_in * 2})，必然产生严重荷叶边卷曲。"
                        ),
                        suggestion="请将大幅加针拆分为多圈平缓过渡，单圈输出针数不应超过输入针数的 2 倍。",
                    )
                )
            elif idx > 1 and (st_out - st_in) / st_in > 0.6:
                limit = st_in * 0.6
                issues.append(
                    ValidationIssue(
                        code="CURVATURE_RUFFLE_RISK",
                        severity=Severity.WARNING,
                        part_id=part.part_id,
                        round_num=curr.round_num,
                        message=(
                            f"部件 {part.part_id} R{curr.round_num} 单圈加针幅度偏大 "
                            f"({st_in} -> {st_out}，净增 {st_out - st_in} > 阈值 {limit:.1f})，存在荷叶边风险。"
                        ),
                        suggestion="若非刻意设计荷叶边/裙摆，建议将加针分散到相邻两圈中。",
                    )
                )

            # 5. CURVATURE_PUCKER_RISK
            has_skip_op = any(op.op.strip().upper() == "SKIP" for op in curr.operations)
            is_raglan_sleeve_split = (
                part.profile.shape == ShapePrimitive.RAGLAN_TOP and has_skip_op
            )
            if st_out / st_in < 0.45 and not curr.is_row and not curr.joined_inputs and not is_raglan_sleeve_split:
                issues.append(
                    ValidationIssue(
                        code="CURVATURE_PUCKER_RISK",
                        severity=Severity.ERROR,
                        part_id=part.part_id,
                        round_num=curr.round_num,
                        message=(
                            f"部件 {part.part_id} R{curr.round_num} 减针过激 "
                            f"({st_in} -> {st_out}，低于 {st_in * 0.45:.1f} 下限)，会导致织片起皱鼓包或拉扯变形。"
                        ),
                        suggestion="请将急剧减针分摊至多圈，避免在单圈内连续执行过密三并一(M)或跳针。",
                    )
                )

    # 6. HAIR_WIG_BASE_MISMATCH (ERROR)
    if (
        part.profile.shape == ShapePrimitive.HAIR_WIG
        and part.profile.hair_wig is not None
        and part.profile.hair_wig.strand_groups
    ):
        hair_wig = part.profile.hair_wig
        required_base = sum(
            g.strand_count * g.base_stitches_per_strand for g in hair_wig.strand_groups
        )
        rim_stitches = (
            hair_wig.cap_max_stitches
            if hair_wig.cap_max_stitches is not None
            else (
                part.rounds[-1].stitches_out
                if part.rounds[-1].stitches_out > 0
                else max(r.stitches_out for r in part.rounds)
            )
        )
        if required_base != rim_stitches:
            diff = required_base - rim_stitches
            group_summary = " + ".join(
                f"{g.group_name}({g.strand_count}×{g.base_stitches_per_strand})"
                for g in hair_wig.strand_groups
            )
            diff_hint = (
                f"超出 {diff} 针，请减少发片数量或单条占针数，或将假发帽底边扩大至 {required_base} 针"
                if diff > 0
                else f"空缺 {-diff} 针，请增加发片数量或单条占针数，或将假发帽底边调整为 {required_base} 针"
            )
            issues.append(
                ValidationIssue(
                    code="HAIR_WIG_BASE_MISMATCH",
                    severity=Severity.ERROR,
                    part_id=part.part_id,
                    round_num=part.rounds[-1].round_num,
                    message=(
                        f"假发部件 '{part.part_id}' ({part.name}) 发片总占底边针数 ({required_base} 针: {group_summary}) "
                        f"与假发帽底边针数 ({rim_stitches} 针) 不一致。"
                    ),
                    suggestion=f"发片底边总占针{diff_hint}，确保围绕帽底边刚好排满无重叠无空缺。",
                )
            )

    return issues


def _parse_anchor_round_spans(anchor: str) -> list[tuple[int, Optional[int]]]:
    """Extract (start_round, optional_end_round) spans from an anchor string."""
    spans: list[tuple[int, Optional[int]]] = []
    if not anchor:
        return spans
    for match in _ANCHOR_ROUND_RE.finditer(anchor):
        start_r = int(match.group(1))
        end_r = int(match.group(2)) if match.group(2) is not None else None
        spans.append((start_r, end_r))
    return spans


def _find_round_by_num(part: PartPattern, round_num: int) -> Optional[RoundSpec]:
    for r in part.rounds:
        if r.round_num == round_num:
            return r
    if 1 <= round_num <= len(part.rounds):
        return part.rounds[round_num - 1]
    return None


def _is_loop_marked_decorative(part: PartPattern, round_spec: RoundSpec, exposed: str) -> bool:
    """Check if an exposed loop is explicitly documented as a fold/decorative edge or used on the same part."""
    text = f"{round_spec.note} {round_spec.instruction_cn} {round_spec.instruction_us}".lower()
    if any(kw in text for kw in _DECORATIVE_LOOP_KEYWORDS):
        return True

    # Also check if another round on the same part explicitly picks up this round's exposed loops
    round_marker = f"r{round_spec.round_num}"
    loop_markers = (
        exposed.lower(),
        "外半针" if exposed == "FLO" else "内半针",
        "半针",
    )
    for other in part.rounds:
        if other.round_num == round_spec.round_num:
            continue
        other_text = f"{other.note} {other.instruction_cn} {other.instruction_us}".lower()
        if round_marker in other_text and any(m in other_text for m in loop_markers):
            return True
    return False


def _detect_dependency_cycles(
    step_nums: list[int],
    deps_map: dict[int, list[int]],
) -> list[int]:
    """Run Kahn's topological sort and return sorted step_nums stuck in cycles (empty if DAG)."""
    in_degree: dict[int, int] = {n: 0 for n in step_nums}
    adj: dict[int, list[int]] = {n: [] for n in step_nums}

    for step_num, deps in deps_map.items():
        seen_deps: set[int] = set()
        for dep in deps:
            if dep in in_degree and dep != step_num and dep not in seen_deps:
                seen_deps.add(dep)
                adj[dep].append(step_num)
                in_degree[step_num] += 1

    queue: deque[int] = deque(sorted(n for n, deg in in_degree.items() if deg == 0))
    visited = 0

    while queue:
        curr = queue.popleft()
        visited += 1
        for nxt in adj[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if visited == len(step_nums):
        return []

    # Prune nodes with out-degree 0 among remaining nodes so we report the actual cycle members
    remaining = {n for n, deg in in_degree.items() if deg > 0}
    changed = True
    while changed:
        changed = False
        for node in list(remaining):
            if not any(nxt in remaining for nxt in adj[node]):
                remaining.remove(node)
                changed = True

    return sorted(remaining) if remaining else sorted(n for n, deg in in_degree.items() if deg > 0)


def validate_assembly(spec: PatternSpec) -> list[ValidationIssue]:
    """Validate assembly topology, anchors, dependency DAG, exposed loops, clearance, orphans, and symmetry."""
    issues: list[ValidationIssue] = []
    parts_by_id: dict[str, PartPattern] = {p.part_id: p for p in spec.parts}
    steps_by_num = {s.step_num: s for s in spec.assembly}

    # Track exposed loop references from assembly steps (normalized uppercase)
    used_exposed_refs: list[str] = []
    referenced_parts: set[str] = set()
    deps_map: dict[int, list[int]] = {}

    effective_st_per_cm = spec.gauge.stitches_per_cm * spec.gauge.calibration_factor

    for step in spec.assembly:
        referenced_parts.add(step.source_part_id)
        referenced_parts.add(step.target_part_id)
        deps_map[step.step_num] = list(step.depends_on_steps)

        if step.uses_exposed_loops:
            used_exposed_refs.append(step.uses_exposed_loops.strip().upper())

        # 1. ASSEMBLY_MISSING_PART (ERROR)
        source_part = parts_by_id.get(step.source_part_id)
        target_part = parts_by_id.get(step.target_part_id)
        if source_part is None:
            issues.append(
                ValidationIssue(
                    code="ASSEMBLY_MISSING_PART",
                    severity=Severity.ERROR,
                    part_id=step.source_part_id,
                    assembly_step=step.step_num,
                    message=f"装配步骤 {step.step_num} 引用的源部件 '{step.source_part_id}' 不存在。",
                    suggestion="请确认部件 ID 拼写正确，或先在 parts 中定义该部件。",
                )
            )
        if target_part is None:
            issues.append(
                ValidationIssue(
                    code="ASSEMBLY_MISSING_PART",
                    severity=Severity.ERROR,
                    part_id=step.target_part_id,
                    assembly_step=step.step_num,
                    message=f"装配步骤 {step.step_num} 引用的目标部件 '{step.target_part_id}' 不存在。",
                    suggestion="请确认部件 ID 拼写正确，或先在 parts 中定义该部件。",
                )
            )

        # 2. ASSEMBLY_INVALID_ANCHOR (ERROR)
        anchor_checks: list[tuple[Optional[PartPattern], str, str]] = [
            (source_part, step.source_anchor, "source_anchor"),
            (target_part, step.target_anchor, "target_anchor"),
        ]
        for part_obj, anchor_str, anchor_label in anchor_checks:
            if part_obj is None:
                continue
            max_round = len(part_obj.rounds)
            for start_r, end_r in _parse_anchor_round_spans(anchor_str):
                if end_r is not None and end_r < start_r:
                    issues.append(
                        ValidationIssue(
                            code="ASSEMBLY_INVALID_ANCHOR",
                            severity=Severity.ERROR,
                            part_id=part_obj.part_id,
                            round_num=start_r,
                            assembly_step=step.step_num,
                            message=(
                                f"装配步骤 {step.step_num} 的 {anchor_label} '{anchor_str}' "
                                f"圈数区间倒置 (R{start_r}..R{end_r})。"
                            ),
                            suggestion="请按从小到大的顺序填写锚点圈数区间。",
                        )
                    )
                    continue
                check_rounds = [start_r] if end_r is None else [start_r, end_r]
                for r_num in check_rounds:
                    if r_num < 1 or r_num > max_round:
                        issues.append(
                            ValidationIssue(
                                code="ASSEMBLY_INVALID_ANCHOR",
                                severity=Severity.ERROR,
                                part_id=part_obj.part_id,
                                round_num=r_num,
                                assembly_step=step.step_num,
                                message=(
                                    f"装配步骤 {step.step_num} 的 {anchor_label} '{anchor_str}' "
                                    f"引用了 R{r_num}，超出部件 '{part_obj.part_id}' 的有效圈数范围 1..{max_round}。"
                                ),
                                suggestion=(
                                    f"请将锚点修正为 1..{max_round} 范围内的有效圈数。"
                                    if max_round > 0
                                    else f"请先为部件 '{part_obj.part_id}' 生成圈数数据。"
                                ),
                            )
                        )

        # 3a. ASSEMBLY_INVALID_DEPENDENCY (ERROR)
        for dep in step.depends_on_steps:
            if dep == step.step_num:
                issues.append(
                    ValidationIssue(
                        code="ASSEMBLY_INVALID_DEPENDENCY",
                        severity=Severity.ERROR,
                        assembly_step=step.step_num,
                        message=f"装配步骤 {step.step_num} 存在自依赖 (depends_on_steps 包含自身 {dep})。",
                        suggestion=f"请从步骤 {step.step_num} 的 depends_on_steps 中移除 {dep}。",
                    )
                )
            elif dep not in steps_by_num:
                issues.append(
                    ValidationIssue(
                        code="ASSEMBLY_INVALID_DEPENDENCY",
                        severity=Severity.ERROR,
                        assembly_step=step.step_num,
                        message=f"装配步骤 {step.step_num} 依赖了不存在的前置步骤 {dep}。",
                        suggestion=f"请移除无效依赖 {dep} 或补充步骤 {dep}。",
                    )
                )

        # 5. REMOVABLE_CLEARANCE_FAIL (ERROR)
        rule = step.clearance_rule
        if rule is not None and not rule.has_opening_closure:
            opening_part = parts_by_id.get(rule.opening_part_id)
            pass_part = parts_by_id.get(rule.pass_through_part_id)
            if opening_part is None:
                issues.append(
                    ValidationIssue(
                        code="ASSEMBLY_MISSING_PART",
                        severity=Severity.ERROR,
                        part_id=rule.opening_part_id,
                        assembly_step=step.step_num,
                        message=(
                            f"装配步骤 {step.step_num} 的穿脱净空规则引用了不存在的开口部件 "
                            f"'{rule.opening_part_id}'。"
                        ),
                        suggestion="请检查 clearance_rule.opening_part_id 配置。",
                    )
                )
                continue
            if pass_part is None:
                issues.append(
                    ValidationIssue(
                        code="ASSEMBLY_MISSING_PART",
                        severity=Severity.ERROR,
                        part_id=rule.pass_through_part_id,
                        assembly_step=step.step_num,
                        message=(
                            f"装配步骤 {step.step_num} 的穿脱净空规则引用了不存在的通过部件 "
                            f"'{rule.pass_through_part_id}'。"
                        ),
                        suggestion="请检查 clearance_rule.pass_through_part_id 配置。",
                    )
                )
                continue

            opening_round_spec = _find_round_by_num(opening_part, rule.opening_round)
            if opening_round_spec is None:
                issues.append(
                    ValidationIssue(
                        code="ASSEMBLY_INVALID_ANCHOR",
                        severity=Severity.ERROR,
                        part_id=opening_part.part_id,
                        round_num=rule.opening_round,
                        assembly_step=step.step_num,
                        message=(
                            f"装配步骤 {step.step_num} 的穿脱净空规则引用了开口圈 R{rule.opening_round}，"
                            f"但部件 '{opening_part.part_id}' 仅有 {len(opening_part.rounds)} 圈。"
                        ),
                        suggestion="请修正 clearance_rule.opening_round 为有效圈数。",
                    )
                )
                continue

            if not pass_part.rounds:
                continue

            opening_st = opening_round_spec.stitches_out
            max_pass_st = max(r.stitches_out for r in pass_part.rounds)
            opening_stretched_cm = (
                opening_st / effective_st_per_cm
            ) * opening_part.profile.stretch_allowance
            pass_through_cm = max_pass_st / effective_st_per_cm
            required_cm = pass_through_cm * rule.min_stretch_ratio

            if opening_stretched_cm + 1e-9 < required_cm:
                min_req_st = math.ceil(
                    (max_pass_st * rule.min_stretch_ratio)
                    / opening_part.profile.stretch_allowance
                )
                issues.append(
                    ValidationIssue(
                        code="REMOVABLE_CLEARANCE_FAIL",
                        severity=Severity.ERROR,
                        part_id=opening_part.part_id,
                        round_num=rule.opening_round,
                        assembly_step=step.step_num,
                        message=(
                            f"可拆卸部件 '{opening_part.part_id}' 开口 R{rule.opening_round} ({opening_st}针) "
                            f"拉伸周长 {opening_stretched_cm:.2f}cm 小于通过部件 '{pass_part.part_id}' "
                            f"最大围度 {pass_through_cm:.2f}cm × 安全系数 {rule.min_stretch_ratio:.2f} "
                            f"(需 >= {required_cm:.2f}cm)，无法顺利穿脱！最低要求 {min_req_st} 针。"
                        ),
                        suggestion=(
                            f"请将 '{opening_part.part_id}' 开口扩大至至少 {min_req_st} 针，"
                            "或增加后背开口/纽扣/系带并设置 has_opening_closure=True。"
                        ),
                    )
                )

    # 3b. ASSEMBLY_CYCLE (ERROR)
    if spec.assembly:
        cycle_nodes = _detect_dependency_cycles(list(steps_by_num.keys()), deps_map)
        if cycle_nodes:
            cycle_str = ", ".join(f"Step {n}" for n in cycle_nodes)
            issues.append(
                ValidationIssue(
                    code="ASSEMBLY_CYCLE",
                    severity=Severity.ERROR,
                    assembly_step=cycle_nodes[0],
                    message=f"装配步骤存在循环依赖，涉及步骤: {cycle_str}。",
                    suggestion="请打破循环依赖，确保装配顺序构成有向无环图 (DAG)。",
                )
            )

    # 4. UNUSED_EXPOSED_LOOPS (WARNING)
    for part in spec.parts:
        for r in part.rounds:
            if not r.exposes_unused_loops:
                continue
            exposed = r.exposes_unused_loops.strip().upper()
            if exposed not in {"FLO", "BLO"}:
                continue

            expected_token = f"{part.part_id}.R{r.round_num}.{exposed}".upper()
            is_used_in_assembly = any(
                ref == expected_token or expected_token in ref
                for ref in used_exposed_refs
            )
            if is_used_in_assembly:
                continue

            if _is_loop_marked_decorative(part, r, exposed):
                continue

            issues.append(
                ValidationIssue(
                    code="UNUSED_EXPOSED_LOOPS",
                    severity=Severity.WARNING,
                    part_id=part.part_id,
                    round_num=r.round_num,
                    message=(
                        f"部件 {part.part_id} R{r.round_num} 暴露了未使用的 {exposed} 半针 "
                        f"({part.part_id}.R{r.round_num}.{exposed})，未在任何装配步骤的 uses_exposed_loops 中引用，"
                        "也未标注为折角/底边/帽檐/装饰用途。"
                    ),
                    suggestion=(
                        f"请在相应装配步骤设置 uses_exposed_loops='{part.part_id}.R{r.round_num}.{exposed}'，"
                        "或在圈数备注中明确说明其为折角/底边/帽檐/装饰边。"
                    ),
                )
            )

    # 6. ORPHAN_PART (WARNING)
    for part in spec.parts:
        if part.category in {PartCategory.BODY, PartCategory.HEAD}:
            continue
        if part.part_id not in referenced_parts:
            issues.append(
                ValidationIssue(
                    code="ORPHAN_PART",
                    severity=Severity.WARNING,
                    part_id=part.part_id,
                    message=(
                        f"部件 '{part.part_id}' ({part.name}, category={part.category.value}) "
                        "从未出现在装配步骤中，可能是遗漏装配的孤立部件。"
                    ),
                    suggestion=f"请补充将 '{part.part_id}' 缝合/穿戴到主体的装配步骤。",
                )
            )

    # 7. SYMMETRY_PAIR_MISSING (WARNING)
    for part in spec.parts:
        if not part.symmetry_pair:
            continue
        paired = parts_by_id.get(part.symmetry_pair)
        if paired is None:
            issues.append(
                ValidationIssue(
                    code="SYMMETRY_PAIR_MISSING",
                    severity=Severity.WARNING,
                    part_id=part.part_id,
                    message=(
                        f"部件 '{part.part_id}' 声明的对称部件 '{part.symmetry_pair}' 不存在。"
                    ),
                    suggestion=f"请补充对称部件 '{part.symmetry_pair}' 或修正 symmetry_pair 字段。",
                )
            )
        elif len(paired.rounds) != len(part.rounds):
            issues.append(
                ValidationIssue(
                    code="SYMMETRY_PAIR_MISSING",
                    severity=Severity.WARNING,
                    part_id=part.part_id,
                    message=(
                        f"对称部件 '{part.part_id}' ({len(part.rounds)}圈) 与 "
                        f"'{paired.part_id}' ({len(paired.rounds)}圈) 圈数不一致。"
                    ),
                    suggestion=f"请对齐 '{part.part_id}' 与 '{paired.part_id}' 的圈数以保证左右对称。",
                )
            )

    # 8. DOLL_FIT_TIGHT_WARN (WARNING)
    doll_fit = spec.brief.doll_fit
    if doll_fit is not None:
        doll_name = doll_fit.doll_label or doll_fit.doll_preset or "目标娃体"
        for part in spec.parts:
            if not part.removable or not part.rounds:
                continue
            is_auditable_garment = part.category == PartCategory.CLOTHES or (
                part.category == PartCategory.ACCESSORY and _is_hat_like(part)
            )
            if not is_auditable_garment:
                continue
            if _is_garment_open_back(part, spec):
                continue

            target_info = _resolve_doll_fit_target(part, spec)
            if target_info is None:
                continue
            target_label, target_cm = target_info
            if target_cm <= 0:
                continue

            ref_st = _get_garment_fit_stitches(part)
            stretched_cm = (
                ref_st / effective_st_per_cm
            ) * part.profile.stretch_allowance
            if stretched_cm + 1e-9 < target_cm:
                min_req_st = math.ceil(
                    (target_cm * effective_st_per_cm) / part.profile.stretch_allowance
                )
                issues.append(
                    ValidationIssue(
                        code="DOLL_FIT_TIGHT_WARN",
                        severity=Severity.WARNING,
                        part_id=part.part_id,
                        message=(
                            f"可穿脱娃衣 '{part.part_id}' ({part.name}) 为闭合套筒结构，"
                            f"最大拉伸围度 {stretched_cm:.2f}cm ({ref_st}针) 小于 {doll_name} "
                            f"{target_label} {target_cm:.2f}cm，可能偏紧难以穿脱！建议至少 {min_req_st} 针。"
                        ),
                        suggestion=(
                            f"建议将 '{part.part_id}' 围度扩大至至少 {min_req_st} 针，"
                            "或改为后开襟/纽扣/系带设计 (open_back=True) 以方便穿脱。"
                        ),
                    )
                )

    return issues


def validate_part_aspect_ratio(spec: PatternSpec) -> list[ValidationIssue]:
    """Check 3D curved arc-length & stuffing inflated length against target_height_cm."""
    from backend.app.engines.stitch_math import estimate_inflated_dimensions_cm

    issues: list[ValidationIssue] = []
    volumetric_shapes = {
        ShapePrimitive.SPHERE,
        ShapePrimitive.ELLIPSOID,
        ShapePrimitive.PEAR,
        ShapePrimitive.CYLINDER,
        ShapePrimitive.CONE,
        ShapePrimitive.TUBE_CURVED,
    }
    for part in spec.parts:
        if (
            part.removable
            or part.profile.shape not in volumetric_shapes
            or len(part.rounds) < 8
            or part.profile.target_height_cm < 3.5
            or any(r.is_row for r in part.rounds)
        ):
            continue
        est = estimate_inflated_dimensions_cm(part, spec.gauge)
        target_len = est["target_length_cm"]
        inflated_len = est["inflated_length_cm"]
        if target_len <= 0:
            continue
        rel_err = abs(inflated_len - target_len) / target_len
        if rel_err > 0.22:
            rec_delta = est["recommended_middle_round_delta"]
            direction = "偏短" if inflated_len < target_len else "偏长"
            action_hint = (
                f"建议中段增加约 {rec_delta} 圈不加不减平针（或略收窄最大围度）。"
                if rec_delta > 0
                else f"建议中段减少约 {abs(rec_delta)} 圈平针。"
            )
            issues.append(
                ValidationIssue(
                    code="ASPECT_RATIO_DRIFT",
                    severity=Severity.WARNING,
                    part_id=part.part_id,
                    message=(
                        f"部件 {part.part_id}({part.name}) 考虑曲面弧长与塞棉膨胀后预计实长约 "
                        f"{inflated_len:.1f}cm（直径约 {est['inflated_diameter_cm']:.1f}cm），"
                        f"相对目标 {target_len:.1f}cm {direction}（偏差 {rel_err * 100:.0f}%）。"
                    ),
                    suggestion=action_hint,
                )
            )
    return issues


def validate_crochet_in(spec: PatternSpec) -> list[ValidationIssue]:
    from backend.app.engines.exporter import _cro3d_parse_anchor
    parts = {p.part_id: p for p in spec.parts}
    issues = []
    for step in spec.assembly:
        if step.anchor_mode != "crochet_in" and step.method != "crochet_in":
            continue
        source, target = parts.get(step.source_part_id), parts.get(step.target_part_id)
        if not source or not target or not source.rounds:
            continue
        def issue(code, message, error=False):
            issues.append(ValidationIssue(code=code, severity=Severity.ERROR if error else Severity.WARNING,
                part_id=source.part_id, assembly_step=step.step_num, message=message,
                suggestion="请对齐身体织入圈、织入跨度与手臂口针数，并用记号扣标注肩部。"))
        rr, sr, _ = _cro3d_parse_anchor(step.target_anchor)
        r = step.target_round or (rr[0] if rr else 0)
        target_row = next((row for row in target.rounds if row.round_num == r), None)
        if target_row is None:
            issue("CROCHET_IN_TARGET", f"目标织入圈 R{r} 不存在", True)
            continue
        k = step.join_stitches
        if not k or k > target_row.stitches_out:
            issue("CROCHET_IN_COUNT", "join_stitches 必须为有效的身体并钩针数", True)
            continue
        rim = source.rounds[0] if step.attach_end == "first" else source.rounds[-1]
        folded = any(op.op.upper() == "FOLD" for op in rim.operations)
        n = rim.stitches_out
        if step.join_style == "flat_double" and (n != k if folded else n != 2*k):
            issue("CROCHET_IN_SPAN", f"手臂口 {n} 针与并钩 {k} 针不匹配；留扁口应为 2k，已平收应为 k")
        if step.join_style == "full_rim" and (folded or n != k):
            issue("CROCHET_IN_RIM", "整圈织入要求手臂活口针数等于织入针数", True)
        if step.join_style == "sleeve_wrap":
            if source.flatten_top:
                issue("CROCHET_IN_FLATTEN", "绕臂袖笼应保留圆口，建议关闭 flattenTop")
            if folded or k >= n:
                issue("CROCHET_IN_SLEEVE", "绕臂袖笼需要未平收圆口，且内侧 k 小于圆口 N", True)
            if not any(row.round_num == r+1 for row in target.rounds):
                issue("CROCHET_IN_TARGET", "袖笼需要目标圈的下一圈绕外臂", True)
        span = step.stitch_range or sr
        if span and (span[0] >= target_row.stitches_out or span[1] >= target_row.stitches_out + k):
            issue("CROCHET_IN_SPAN", "织入针位超出身体圈有效范围，请检查跨圈针位")
        if span and (span[0] < 0 or span[1] < span[0] or span[1]-span[0]+1 != k):
            issue("CROCHET_IN_SPAN", "起止针位按 0 起始、含两端计算，跨度应等于 join_stitches")
    return issues


def _physics_cap_issues(part: PartPattern) -> list[ValidationIssue]:
    from backend.app.engines.stitch_math import SC_CAP_STEP, closing_cap_start, has_closed_ring_start

    if not part.rounds or part.profile.intentional_ruffle or part.profile.open_arc_span_rad is not None:
        return []
    if part.profile.shape in (ShapePrimitive.PLEATED_SKIRT, ShapePrimitive.ROLLED_RIBBON):
        return []
    issues = []
    rounds = part.rounds
    first, last = rounds[0], rounds[-1]
    for direction, pole, cap_rounds in (
        (1, not first.is_row and first.stitches_in_consumed == 0
         and has_closed_ring_start(part, first.stitches_out), rounds[1:]),
        (-1, not last.is_row and closing_cap_start(part, [r.stitches_out for r in rounds]) < len(rounds),
         reversed(rounds[1:])),
    ):
        if not pole:
            continue
        for offset, rnd in enumerate(cap_rounds):
            delta = direction * (rnd.stitches_out - rnd.stitches_in_consumed)
            if rnd.is_row or rnd.joined_inputs or delta < 0:
                break
            # Taller stitches and decorative stitch families have different growth rates.
            runs = [op.op.upper() for op in rnd.operations for _ in range(op.count)] * rnd.repeat_count
            if not runs or set(runs) - {"X", "SL", "V", "A"}:
                break
            # The first expansion may legitimately double a tiny foundation ring.
            limit = rnd.stitches_in_consumed if direction == 1 and offset == 0 else SC_CAP_STEP
            # A dense run spanning more than one third of the entire rim
            # differs from intentional local toe shaping on a wider rim.
            cluster = max(4, rnd.stitches_in_consumed // 3 + 1)
            crowded = (direction == 1 and offset > 0
                       and "V" * cluster in "".join(runs + runs[:cluster - 1]))
            if delta > limit or crowded:
                issues.append(ValidationIssue(
                    code="PHYSICS_CAP_GROWTH", severity=Severity.ERROR, part_id=part.part_id,
                    round_num=rnd.round_num, message="闭合球冠单圈变径过大或加针连续堆叠。",
                    suggestion="按约 6 针一圈均匀增长或收拢，将集中加针拆到相邻圈。",
                ))
    return issues


def _shaping_centers(rnd: RoundSpec) -> list[float]:
    n = rnd.stitches_in_consumed
    delta = rnd.stitches_out - n
    if not n or not delta:
        return []
    cursor = 0
    centers = []
    for op in rnd.operations * rnd.repeat_count:
        consumed, produced = STITCH_OP_MATH.get(op.op.upper(), (0, 0))
        if (produced - consumed) * delta > 0:
            centers.extend((cursor + (i + 0.5) * consumed) / n for i in range(op.count))
        cursor += op.count * consumed
    return centers


def _mirrored_centers(centers: list[float], n: int) -> bool:
    """Accept an odd remainder on either axis within half a stitch."""
    def paired(values):
        return all(abs(values[i] + values[-1-i] - 1) <= 1e-8 for i in range(len(values) // 2))

    if len(centers) % 2 == 0:
        return paired(centers)
    for i in (len(centers) // 2, 0, len(centers) - 1):
        f = centers[i]
        if min(f, abs(f - 0.5), 1 - f) <= 0.5 / n + 1e-8 and paired(centers[:i] + centers[i+1:]):
            return True
    return False


def _physics_symmetry_issues(part: PartPattern, pair: Optional[PartPattern]) -> list[ValidationIssue]:
    from backend.app.engines.stitch_math import SAGITTAL_ZONE_FRACTIONS

    issues = []
    sculpt = part.profile.freeform_sculpt
    stations = sorted(sculpt.stations, key=lambda station: station.round_index) if sculpt else []
    peer_rounds = {r.round_num: r for r in pair.rounds} if pair and part.part_id < pair.part_id else {}
    for rnd in part.rounds:
        n = rnd.stitches_in_consumed
        delta = rnd.stitches_out - n
        if not n or not delta or rnd.is_row or rnd.joined_inputs:
            continue
        station = next((s for s in stations if s.round_index >= rnd.round_num), None)
        zone = rnd.shaping_zone
        if not zone and station and station.shaping_angle_frac is None and not station.bend_pairs:
            zone = station.shaping_zone
        axis = SAGITTAL_ZONE_FRACTIONS.get(zone)
        uniform = (zone == "even" and station and sculpt.stagger_phase
                   and not part.profile.intentional_ruffle and abs(station.arch_bias) < 0.20
                   and all(op.op in {"X", "V" if delta > 0 else "A"} for op in rnd.operations))
        if axis is None and not uniform:
            continue
        centers = _shaping_centers(rnd)
        if not centers:
            continue
        if uniform:
            off_axis = not _mirrored_centers(centers, n)
        else:
            x = sum(math.cos(math.tau * frac) for frac in centers)
            y = sum(math.sin(math.tau * frac) for frac in centers)
            center = math.atan2(y, x) / math.tau
            off_axis = math.hypot(x, y) < 1e-8 or abs((center - axis + 0.5) % 1 - 0.5) > 1 / n
        if off_axis:
            issues.append(ValidationIssue(
                code="PHYSICS_SHAPING_AXIS", severity=Severity.WARNING, part_id=part.part_id,
                round_num=rnd.round_num, message="塑形针偏离声明的前后轴。",
                suggestion="将前侧塑形居中于半圈、后侧居中于圈首，左右件沿这条轴镜像。",
            ))
        peer = peer_rounds.get(rnd.round_num)
        if peer and (peer.shaping_zone == zone or uniform):
            reflected = sorted((1 - frac) % 1 for frac in centers)
            actual = _shaping_centers(peer)
            if len(reflected) != len(actual) or any(
                not math.isclose(a, b, abs_tol=1e-8) for a, b in zip(reflected, actual)
            ):
                issues.append(ValidationIssue(
                    code="PHYSICS_SAGITTAL_MIRROR", severity=Severity.WARNING, part_id=part.part_id,
                    round_num=rnd.round_num, message=f"与 {pair.part_id} 的塑形针未沿矢状面成对镜像。",
                    suggestion="以圈首与半圈为镜像轴，翻转左右针位并保留原前后方位。",
                ))
    return issues


def validate_pattern_physics(spec: PatternSpec) -> list[ValidationIssue]:
    """Check cap geometry, sagittal shaping, mating ends and merged sleeve rims."""
    from backend.app.engines.exporter import _cro3d_parse_anchor
    from backend.app.engines.stitch_math import has_open_mating_rim, sleeve_wrap_delta

    parts = {p.part_id: p for p in spec.parts}
    issues = []
    sleeve_groups = {}
    for part in spec.parts:
        issues.extend(_physics_cap_issues(part))
        issues.extend(_physics_symmetry_issues(part, parts.get(part.symmetry_pair)))
    for step in spec.assembly:
        child, parent = parts.get(step.source_part_id), parts.get(step.target_part_id)
        if not child or not child.rounds or not parent or not parent.rounds:
            continue
        target, _, _ = _cro3d_parse_anchor(step.target_anchor)
        source, _, _ = _cro3d_parse_anchor(step.source_anchor)
        last_parent = parent.rounds[-1].round_num
        target_round = step.target_round or (target[0] if target else last_parent)
        if step.anchor_mode == "crochet_in" or step.method == "crochet_in":
            if step.join_style == "sleeve_wrap" and step.join_stitches:
                n = child.rounds[0 if step.attach_end == "first" else -1].stitches_out
                k = step.join_stitches
                if k > 0.35 * n:
                    issues.append(ValidationIssue(
                        code="PHYSICS_SLEEVE_RATIO", severity=Severity.WARNING, part_id=child.part_id,
                        assembly_step=step.step_num, message=f"袖笼内侧并钩 {k}/{n} 超过 35%。",
                        suggestion="缩短腋下并钩跨度，留出外臂圆弧。",
                    ))
                sleeve_groups.setdefault((parent.part_id, target_round), []).append((n, k, child.quantity))
            continue
        if (target_round == last_parent and has_open_mating_rim(child)
                and step.anchor_mode in (None, "top_to_bottom", "ring_to_ring")):
            last_child = child.rounds[-1].round_num
            source_round = source[1] if source else (1 if step.attach_end == "first" else last_child)
            if step.anchor_mode == "top_to_bottom" or source_round != last_child or step.flip_child is False:
                issues.append(ValidationIssue(
                    code="PHYSICS_INVERTED_RIM", severity=Severity.ERROR, part_id=child.part_id,
                    assembly_step=step.step_num, message="闭合环起端朝内，宽开口端没有套合父件顶圈。",
                    suggestion="将子件末圈对接父件顶圈，采用 ring_to_ring 和 flip_child=True。",
                ))
    for (part_id, r), rims in sleeve_groups.items():
        parent = parts[part_id]
        shoulder, wrap = _find_round_by_num(parent, r), _find_round_by_num(parent, r + 1)
        if shoulder is None or wrap is None:
            continue
        delta = sum(sleeve_wrap_delta(n, k) * quantity for n, k, quantity in rims)
        consumed = sum(k * quantity for _, k, quantity in rims)
        if (consumed > shoulder.stitches_out or wrap.joined_inputs != delta
                or wrap.stitches_in_consumed != shoulder.stitches_out + delta):
            legacy_overlay = (
                consumed <= shoulder.stitches_out and not wrap.joined_inputs
                and wrap.stitches_in_consumed == shoulder.stitches_out
            )
            issues.append(ValidationIssue(
                code="PHYSICS_SLEEVE_CONSERVATION",
                severity=Severity.WARNING if legacy_overlay else Severity.ERROR, part_id=part_id,
                round_num=r + 1, message=f"绕臂圈应从合并后的 {shoulder.stitches_out + delta} 针开始。",
                suggestion="扣除身体两侧腋下针，再加回各袖口未参与并钩的外臂针。",
            ))
    return issues


def validate_pattern(spec: PatternSpec) -> ValidationReport:
    """Run all part-level and assembly-level deterministic checks and build a ValidationReport."""
    issues: list[ValidationIssue] = []
    for part in spec.parts:
        issues.extend(validate_part_rounds(part))
    issues.extend(validate_assembly(spec))
    issues.extend(validate_crochet_in(spec))
    issues.extend(validate_pattern_physics(spec))
    issues.extend(validate_part_aspect_ratio(spec))

    error_count = sum(1 for issue in issues if issue.severity == Severity.ERROR)
    warning_count = sum(1 for issue in issues if issue.severity == Severity.WARNING)
    return ValidationReport(
        passed=(error_count == 0),
        error_count=error_count,
        warning_count=warning_count,
        issues=issues,
    )


def _is_hat_like(part: PartPattern) -> bool:
    label = f"{part.part_id} {part.name} {part.description}".lower()
    return any(kw in label for kw in _HAT_KEYWORDS)


def _is_footwear_like(part: PartPattern) -> bool:
    if part.profile.shape == ShapePrimitive.SHOE_BOOT:
        return True
    label = f"{part.part_id} {part.name} {part.description}".lower()
    return any(kw in label for kw in _FOOTWEAR_KEYWORDS)


def _is_garment_open_back(part: PartPattern, spec: PatternSpec) -> bool:
    if part.profile.raglan_top is not None and part.profile.raglan_top.open_back:
        return True
    if part.profile.pleated_skirt is not None and part.profile.pleated_skirt.open_back:
        return True
    for step in spec.assembly:
        if (
            step.clearance_rule is not None
            and step.clearance_rule.opening_part_id == part.part_id
            and step.clearance_rule.has_opening_closure
        ):
            return True
    return False


def _resolve_doll_fit_target(
    part: PartPattern, spec: PatternSpec
) -> Optional[tuple[str, float]]:
    doll_fit = spec.brief.doll_fit
    if doll_fit is None or _is_footwear_like(part):
        return None

    label = f"{part.part_id} {part.name} {part.description}".lower()
    if _is_hat_like(part):
        return ("头围", doll_fit.head_circ_cm) if doll_fit.head_circ_cm is not None else None

    if part.profile.shape == ShapePrimitive.RAGLAN_TOP:
        return ("胸围", doll_fit.chest_circ_cm) if doll_fit.chest_circ_cm is not None else None

    if part.profile.shape in {ShapePrimitive.PLEATED_SKIRT, ShapePrimitive.JOINED_TUBES}:
        return ("腰围", doll_fit.waist_circ_cm) if doll_fit.waist_circ_cm is not None else None

    if any(kw in label for kw in _TOP_KEYWORDS):
        if doll_fit.chest_circ_cm is not None:
            return ("胸围", doll_fit.chest_circ_cm)
        if doll_fit.waist_circ_cm is not None:
            return ("腰围", doll_fit.waist_circ_cm)
        return None

    if any(kw in label for kw in _BOTTOM_KEYWORDS):
        return ("腰围", doll_fit.waist_circ_cm) if doll_fit.waist_circ_cm is not None else None

    if doll_fit.chest_circ_cm is not None:
        return ("胸围", doll_fit.chest_circ_cm)
    if doll_fit.waist_circ_cm is not None:
        return ("腰围", doll_fit.waist_circ_cm)
    return None


def _get_garment_fit_stitches(part: PartPattern) -> int:
    if part.profile.shape == ShapePrimitive.RAGLAN_TOP:
        for idx, r in enumerate(part.rounds):
            if any(op.op.strip().upper() == "SKIP" for op in r.operations):
                return max(rd.stitches_out for rd in part.rounds[idx:])
    if part.profile.shape == ShapePrimitive.PLEATED_SKIRT:
        return part.rounds[0].stitches_out
    return max(r.stitches_out for r in part.rounds)


def auto_fix_safe_issues(spec: PatternSpec) -> tuple[PatternSpec, list[str]]:
    """Safely auto-fix deterministic configuration issues and return (updated_spec, changes).

    Fixes:
    1. Invalid ``depends_on_steps`` pointing to self or non-existent step numbers.
    2. ``REMOVABLE_CLEARANCE_FAIL`` on removable garments/hats by either widening
       ``max_diameter_cm`` / ``open_end_diameter_cm`` and scaling keyframes, or
       enabling a back-opening closure (``has_opening_closure=True``) when widening
       would distort a garment collar excessively.
    """
    fixed = spec.model_copy(deep=True)
    changes: list[str] = []

    valid_step_nums = {s.step_num for s in fixed.assembly}
    parts_by_id = {p.part_id: p for p in fixed.parts}
    effective_st_per_cm = fixed.gauge.stitches_per_cm * fixed.gauge.calibration_factor

    # 1. Fix invalid depends_on_steps (self-dependency or missing step number)
    for step in fixed.assembly:
        cleaned_deps: list[int] = []
        removed_deps: list[int] = []
        seen: set[int] = set()
        for dep in step.depends_on_steps:
            if dep == step.step_num or dep not in valid_step_nums:
                removed_deps.append(dep)
            elif dep not in seen:
                seen.add(dep)
                cleaned_deps.append(dep)
        if removed_deps:
            step.depends_on_steps = cleaned_deps
            changes.append(
                f"装配步骤 {step.step_num} 移除了无效/自引用依赖 {removed_deps}。"
            )

    # 2. Fix REMOVABLE_CLEARANCE_FAIL
    for step in fixed.assembly:
        rule = step.clearance_rule
        if rule is None or rule.has_opening_closure:
            continue

        opening_part = parts_by_id.get(rule.opening_part_id)
        pass_part = parts_by_id.get(rule.pass_through_part_id)
        if opening_part is None or pass_part is None or not pass_part.rounds:
            continue

        opening_round_spec = _find_round_by_num(opening_part, rule.opening_round)
        if opening_round_spec is None:
            continue

        opening_st = opening_round_spec.stitches_out
        max_pass_st = max(r.stitches_out for r in pass_part.rounds)
        opening_stretched_cm = (
            opening_st / effective_st_per_cm
        ) * opening_part.profile.stretch_allowance
        pass_through_cm = max_pass_st / effective_st_per_cm
        required_cm = pass_through_cm * rule.min_stretch_ratio

        if opening_stretched_cm + 1e-9 >= required_cm:
            continue

        min_req_st = math.ceil(
            (max_pass_st * rule.min_stretch_ratio)
            / opening_part.profile.stretch_allowance
        )
        scale_ratio = min_req_st / max(opening_st, 1)

        is_garment_requiring_closure = (
            scale_ratio > 1.35
            and not _is_hat_like(opening_part)
            and (
                opening_part.category == PartCategory.CLOTHES
                or opening_part.profile.shape
                in {
                    ShapePrimitive.GARMENT_TUBE,
                    ShapePrimitive.GARMENT_FLAT,
                    ShapePrimitive.RAGLAN_TOP,
                    ShapePrimitive.PLEATED_SKIRT,
                }
            )
        )

        if is_garment_requiring_closure:
            rule.has_opening_closure = True
            closure_note = "（已自动增加后背开口+纽扣/系带设计，确保可顺利穿过头部/身体）"
            if closure_note not in step.instruction:
                step.instruction = f"{step.instruction} {closure_note}".strip()
            changes.append(
                f"部件 '{opening_part.part_id}' 开口缩放比达 {scale_ratio:.2f}x（强行扩口会破坏衣领版型），"
                f"已为装配步骤 {step.step_num} 启用后背开口/纽扣设计 (has_opening_closure=True)。"
            )
        else:
            # Add slight 3% margin so regenerated rounds comfortably exceed min_req_st
            target_st = math.ceil(min_req_st * 1.03)
            required_diameter_cm = round(
                (target_st / effective_st_per_cm) / math.pi, 2
            )

            old_max_d = opening_part.profile.max_diameter_cm
            old_open_d = opening_part.profile.open_end_diameter_cm

            new_open_d = max(old_open_d or 0.0, required_diameter_cm)
            new_max_d = max(old_max_d, required_diameter_cm)

            opening_part.profile.open_end_diameter_cm = new_open_d
            opening_part.profile.max_diameter_cm = new_max_d

            if opening_part.profile.keyframes:
                for kf in opening_part.profile.keyframes:
                    if kf.round_index == rule.opening_round:
                        kf.target_stitches = max(kf.target_stitches, target_st)
                    else:
                        kf.target_stitches = max(
                            3, int(round(kf.target_stitches * scale_ratio))
                        )

            if (
                opening_part.profile.start_method.strip().upper() == "CH"
                and rule.opening_round == 1
            ):
                opening_part.profile.start_stitches = max(
                    opening_part.profile.start_stitches,
                    min(120, target_st),
                )

            changes.append(
                f"已扩大可拆卸部件 '{opening_part.part_id}' 开口尺寸以通过 '{pass_part.part_id}': "
                f"max_diameter_cm {old_max_d:.2f} -> {new_max_d:.2f}cm, "
                f"open_end_diameter_cm {old_open_d} -> {new_open_d:.2f}cm "
                f"(目标开口 >= {min_req_st} 针，请重新生成圈数并复检)。"
            )

    return fixed, changes
