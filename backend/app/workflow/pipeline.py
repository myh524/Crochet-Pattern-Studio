"""7-Step Human-in-the-Loop Crochet Pattern Pipeline with Parallel Fan-Out & Incremental Revision."""
from __future__ import annotations

import asyncio
import copy
import re
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from backend.app.config import ORDERS_DIR, YARN_PRESETS, ensure_directories
from backend.app.db import OrderRepository
from backend.app.engines import exporter, linter, stitch_math
from backend.app.engines.knowledge import KnowledgeBase
from backend.app.engines.llm_adapter import LLMAdapter
from backend.app.schemas.dsl import (
    BlueprintImportRequest,
    CreateOrderRequest,
    Gate1DecisionRequest,
    Gate2DecisionRequest,
    GaugeConfig,
    PartPattern,
    PatternSpec,
    RevisionLog,
    SubmitFeedbackRequest,
    TestCrochetFeedback,
    UpdateRoundRequest,
    WorkflowStage,
    utc_now_iso,
)


class EventBus:
    """Lightweight in-memory SSE pub/sub per order_id."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)

    def subscribe(self, order_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers[order_id].append(queue)
        return queue

    def unsubscribe(self, order_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        if order_id in self._subscribers and queue in self._subscribers[order_id]:
            self._subscribers[order_id].remove(queue)

    def emit(self, order_id: str, event_type: str, stage: str, message: str, detail: Optional[dict[str, Any]] = None) -> None:
        payload = {
            "order_id": order_id,
            "event": event_type,
            "stage": stage,
            "message": message,
            "detail": detail or {},
            "timestamp": utc_now_iso(),
        }
        for queue in list(self._subscribers.get(order_id, [])):
            queue.put_nowait(payload)


class CrochetPipeline:
    """Orchestrates the 7-stage custom crochet pattern workflow."""

    def __init__(
        self,
        repo: Optional[OrderRepository] = None,
        kb: Optional[KnowledgeBase] = None,
        llm: Optional[LLMAdapter] = None,
        orders_dir: Optional[Path] = None,
        event_bus: Optional[EventBus] = None,
    ) -> None:
        ensure_directories()
        self.repo = repo or OrderRepository()
        self.kb = kb or KnowledgeBase()
        self.llm = llm or LLMAdapter()
        self.orders_dir = orders_dir or ORDERS_DIR
        self.events = event_bus or EventBus()

    def _build_gauge(self, req: CreateOrderRequest) -> GaugeConfig:
        preset = YARN_PRESETS.get(req.yarn_preset or "4ply_milk_cotton", YARN_PRESETS["4ply_milk_cotton"])
        return GaugeConfig(
            yarn_name=req.yarn_name or preset["yarn_name"],
            hook_size_mm=req.hook_size_mm or preset["hook_size_mm"],
            stitches_per_cm=req.stitches_per_cm or preset["stitches_per_cm"],
            rows_per_cm=req.rows_per_cm or preset["rows_per_cm"],
            target_height_cm=req.target_height_cm,
            notation=req.notation,
            grams_per_100_stitches=preset["grams_per_100_stitches"],
        )

    def _order_export_dir(self, order_id: str) -> Path:
        path = self.orders_dir / order_id / "exports"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _append_revision(
        self,
        spec: PatternSpec,
        stage: str,
        actor: str,
        summary: str,
        changes: list[str],
        bump_version: bool = False,
    ) -> None:
        if bump_version:
            spec.version += 1
        spec.revisions.append(
            RevisionLog(
                version=spec.version,
                stage=stage,
                actor=actor,
                summary=summary,
                changes=changes,
            )
        )

    # ------------------------------------------------------------------
    # Step 1 & Step 2 -> Pause at Gate 1
    # ------------------------------------------------------------------
    async def create_order_and_plan(self, req: CreateOrderRequest) -> PatternSpec:
        order_id = f"ord_{uuid.uuid4().hex[:8]}"
        gauge = self._build_gauge(req)

        # Step 1: Understand requirements
        self.events.emit(order_id, "step_start", "brief_ready", "Step 1：正在解析定制需求、尺寸与可拆卸清单...")
        brief = await self.llm.understand_brief(req)

        spec = PatternSpec(
            order_id=order_id,
            version=1,
            stage=WorkflowStage.BRIEF_READY,
            gauge=gauge,
            brief=brief,
        )
        self._append_revision(
            spec,
            stage=WorkflowStage.BRIEF_READY.value,
            actor="ai",
            summary="完成 Step 1 需求理解与核对清单拆解",
            changes=[
                f"目标身高：{gauge.target_height_cm}cm（{gauge.yarn_name} / {gauge.hook_size_mm}mm 钩针）",
                f"提取核对项 {len(brief.checklist)} 条，可拆卸部件 {len(brief.removable_parts)} 项",
            ],
        )
        self.repo.save_spec(spec, actor="ai", summary="Step 1 需求理解完成")

        # Step 2: Plan parts & design decisions
        self.events.emit(order_id, "step_start", "planned_awaiting_gate1", "Step 2：AI 设计师正在规划部件拆分与工艺方案对比...")
        parts, decisions = await self.llm.plan_parts_and_decisions(brief, gauge)
        spec.parts = parts
        spec.decisions = decisions
        spec.stage = WorkflowStage.PLANNED_AWAITING_GATE1
        self._append_revision(
            spec,
            stage=WorkflowStage.PLANNED_AWAITING_GATE1.value,
            actor="ai",
            summary="完成 Step 2 部件规划与多方案对比，等待人工审核（Gate 1）",
            changes=[
                f"拆分为 {len(parts)} 个部件：" + "、".join(p.name for p in parts),
                f"形成 {len(decisions)} 项核心工艺决策对比",
            ],
        )
        self.repo.save_spec(spec, actor="ai", summary="Step 2 部件规划完成，等待 Gate 1 审核")
        self.events.emit(
            order_id,
            "gate_waiting",
            spec.stage.value,
            "等待人工审核 Gate 1：确认部件拆分、备选工艺方案与可拆卸清单",
        )
        return spec

    # ------------------------------------------------------------------
    # Gate 1 -> Parallel Step 3 & Step 4 -> Step 5 -> Step 6 Loop -> Gate 2
    # ------------------------------------------------------------------
    async def handle_gate1(self, order_id: str, decision: Gate1DecisionRequest) -> PatternSpec:
        spec = self.repo.get_spec(order_id)
        if not spec:
            raise KeyError(f"Order {order_id} not found")

        changes: list[str] = []
        needs_replan = False

        if decision.updated_target_height_cm is not None and abs(
            decision.updated_target_height_cm - spec.gauge.target_height_cm
        ) > 0.1:
            old_h = spec.gauge.target_height_cm
            spec.gauge.target_height_cm = decision.updated_target_height_cm
            changes.append(f"调整目标身高：{old_h}cm -> {decision.updated_target_height_cm}cm")
            needs_replan = True

        if decision.updated_removable_parts is not None:
            spec.brief.removable_parts = list(decision.updated_removable_parts)
            changes.append("更新可拆卸清单：" + ("、".join(spec.brief.removable_parts) or "无"))
            needs_replan = True

        if decision.selected_options:
            for d in spec.decisions:
                if d.topic in decision.selected_options:
                    new_opt = decision.selected_options[d.topic]
                    if new_opt != d.selected_option_id:
                        d.selected_option_id = new_opt
                        changes.append(f"决策「{d.topic}」切换为方案 {new_opt}")
                        needs_replan = True

        if not decision.approved or needs_replan:
            parts, decisions = await self.llm.plan_parts_and_decisions(
                spec.brief,
                spec.gauge,
                revision_notes=decision.revision_notes,
                selected_options=decision.selected_options or None,
            )
            spec.parts = parts
            spec.decisions = decisions
            if not decision.approved:
                spec.stage = WorkflowStage.PLANNED_AWAITING_GATE1
                self._append_revision(
                    spec,
                    stage=spec.stage.value,
                    actor="human",
                    summary="Gate 1 打回并按人工意见重新规划部件",
                    changes=changes + ([f"人工修改意见：{decision.revision_notes}"] if decision.revision_notes else []),
                    bump_version=True,
                )
                self.repo.save_spec(spec, actor="human", summary="Gate 1 打回重新规划")
                self.events.emit(order_id, "gate_waiting", spec.stage.value, "已按意见重新规划，请再次确认 Gate 1")
                return spec

        self._append_revision(
            spec,
            stage="gate1_approved",
            actor="human",
            summary="人工确认通过 Gate 1 部件规划，进入批量并行生成",
            changes=changes or ["确认全部部件拆分、尺寸比例与工艺方案"],
            bump_version=bool(changes),
        )
        self.repo.save_spec(spec, actor="human", summary="Gate 1 审核通过")

        # Step 3: Parallel craft reference retrieval across all parts
        spec = await self._run_step3_parallel_craft_lookup(spec)

        # Step 4: Parallel contour design + deterministic stitch math across all parts
        spec = await self._run_step4_parallel_pattern_generation(spec)

        # Step 5: Assembly & removable wear instructions
        spec = await self._run_step5_assembly(spec)

        # Step 6: Deterministic linter + AI review + auto-fix loop (up to 3 rounds)
        spec = await self._run_step6_validate_and_fix(spec, max_iterations=3)

        self.events.emit(
            order_id,
            "gate_waiting",
            spec.stage.value,
            "Step 3–6 已完成！请核查 Linter 校验报告、3D 轮廓预览与设计假设（Gate 2）",
        )
        return spec

    async def _lookup_single_part(self, part: PartPattern) -> PartPattern:
        query = f"{part.name} {part.description} {'可拆卸' if part.removable else ''}"
        results = self.kb.search(
            query=query,
            category=part.category.value,
            shape=part.profile.shape.value,
            removable=part.removable,
            top_k=3,
        )
        # Fallback broader search if strict metadata returned nothing
        if not results:
            results = self.kb.search(query=query, top_k=3)

        candidates = [
            {
                "primitive_id": r.primitive.primitive_id,
                "title": r.primitive.title,
                "source_ref": r.primitive.source_ref,
                "applicable_conditions": r.primitive.applicable_conditions,
                "craft_notes": r.primitive.craft_notes,
                "pitfalls": r.primitive.pitfalls,
                "recommended_params": r.primitive.recommended_params,
                "score": r.score,
                "match_reasons": r.match_reasons,
            }
            for r in results
        ]
        refs, assumptions = await self.llm.evaluate_craft_references(part, candidates)
        updated = part.model_copy(deep=True)
        updated.craft_references = refs
        updated.assumptions = assumptions
        return updated

    async def _run_step3_parallel_craft_lookup(self, spec: PatternSpec) -> PatternSpec:
        self.events.emit(
            spec.order_id,
            "step_start",
            WorkflowStage.CRAFT_REFERENCED.value,
            f"Step 3：正在并行检索 {len(spec.parts)} 个部件的结构化工艺参考与设计假设...",
        )
        updated_parts = await asyncio.gather(*(self._lookup_single_part(p) for p in spec.parts))
        spec.parts = list(updated_parts)
        spec.stage = WorkflowStage.CRAFT_REFERENCED

        total_refs = sum(len(p.craft_references) for p in spec.parts)
        total_asm = sum(len(p.assumptions) for p in spec.parts)
        self._append_revision(
            spec,
            stage=spec.stage.value,
            actor="ai",
            summary="完成 Step 3 批量并行工艺经验检索",
            changes=[f"共匹配工艺原语 {total_refs} 条，显式标注设计假设 {total_asm} 项"],
        )
        return self.repo.save_spec(spec, actor="ai", summary="Step 3 工艺检索完成")

    async def _generate_single_part(
        self,
        part: PartPattern,
        gauge: GaugeConfig,
        feedback_note: str = "",
        keep_existing_profile: bool = False,
    ) -> PartPattern:
        updated = part.model_copy(deep=True)
        if not keep_existing_profile:
            new_profile = await self.llm.design_part_contour(
                updated, gauge, updated.craft_references, feedback_note=feedback_note
            )
            updated.profile = new_profile
        # Deterministic Stitch Math Engine computes every round, stitch count, staggered inc & CN/US strings!
        return stitch_math.generate_part_rounds(updated, gauge)

    async def _run_step4_parallel_pattern_generation(
        self,
        spec: PatternSpec,
        target_part_ids: Optional[set[str]] = None,
        feedback_note: str = "",
        keep_existing_profile: bool = False,
    ) -> PatternSpec:
        affected = [p for p in spec.parts if target_part_ids is None or p.part_id in target_part_ids]
        self.events.emit(
            spec.order_id,
            "step_start",
            WorkflowStage.PATTERN_GENERATED.value,
            f"Step 4：正在并行计算 {len(affected)} 个部件的轮廓与确定性逐圈针法...",
        )

        async def _maybe_gen(part: PartPattern) -> PartPattern:
            if target_part_ids is not None and part.part_id not in target_part_ids:
                return part
            return await self._generate_single_part(
                part,
                spec.gauge,
                feedback_note=feedback_note,
                keep_existing_profile=keep_existing_profile,
            )

        spec.parts = list(await asyncio.gather(*(_maybe_gen(p) for p in spec.parts)))
        spec.stage = WorkflowStage.PATTERN_GENERATED
        total_rounds = sum(len(p.rounds) for p in spec.parts)
        total_grams = round(sum(p.estimated_yarn_grams for p in spec.parts), 1)
        self._append_revision(
            spec,
            stage=spec.stage.value,
            actor="system",
            summary="完成 Step 4 确定性逐圈针法生成",
            changes=[
                f"更新 {len(affected)} 个部件，全套共 {total_rounds} 圈/行，估算总用线 {total_grams}g"
            ],
        )
        return self.repo.save_spec(spec, actor="system", summary="Step 4 逐圈针法生成完成")

    async def _run_step5_assembly(self, spec: PatternSpec) -> PatternSpec:
        self.events.emit(
            spec.order_id,
            "step_start",
            WorkflowStage.ASSEMBLED.value,
            "Step 5：正在生成逐针装配锚点、封合方式与可拆卸衣物穿脱顺序...",
        )
        assembly_steps = await self.llm.plan_assembly(spec.parts, spec.brief, spec.gauge)
        spec.assembly = assembly_steps
        spec.stage = WorkflowStage.ASSEMBLED
        self._append_revision(
            spec,
            stage=spec.stage.value,
            actor="ai",
            summary="完成 Step 5 装配与穿脱步骤编排",
            changes=[f"生成 {len(assembly_steps)} 条有序装配与穿脱指令"],
        )
        return self.repo.save_spec(spec, actor="ai", summary="Step 5 装配编排完成")

    async def _run_step6_validate_and_fix(self, spec: PatternSpec, max_iterations: int = 3) -> PatternSpec:
        self.events.emit(
            spec.order_id,
            "step_start",
            WorkflowStage.CHECKED_AWAITING_GATE2.value,
            "Step 6：正在执行确定性 Linter 校验、装配拓扑检查与 AI 工艺复核...",
        )

        for iteration in range(1, max_iterations + 1):
            report = linter.validate_pattern(spec)
            ai_notes, ai_overrides = await self.llm.review_and_suggest_fixes(spec, report.issues)
            report.ai_review_notes = ai_notes
            spec.validation = report

            if report.passed:
                self._append_revision(
                    spec,
                    stage=WorkflowStage.CHECKED_AWAITING_GATE2.value,
                    actor="system",
                    summary=f"Step 6 自动校验通过（第 {iteration} 轮）：0 错误，{report.warning_count} 条警告",
                    changes=ai_notes[:3] if ai_notes else ["全部针数守恒、曲率、装配锚点与穿脱周长校验通过"],
                )
                break

            # Attempt deterministic auto-fix + AI profile overrides
            fixed_spec, fix_changes = linter.auto_fix_safe_issues(spec)
            spec = fixed_spec
            changed_part_ids: set[str] = set()

            # Detect which parts changed by auto_fix_safe_issues or AI overrides
            for issue in report.issues:
                if issue.part_id and issue.severity.value == "ERROR":
                    changed_part_ids.add(issue.part_id)

            for part_id, overrides in ai_overrides.items():
                part = next((p for p in spec.parts if p.part_id == part_id), None)
                if not part or not isinstance(overrides, dict):
                    continue
                profile_dict = part.profile.model_dump()
                for k, v in overrides.items():
                    if k in profile_dict:
                        profile_dict[k] = v
                part.profile = part.profile.model_validate(profile_dict)
                changed_part_ids.add(part_id)
                fix_changes.append(f"AI 建议修订部件 {part.name} 轮廓参数：{overrides}")

            if changed_part_ids:
                for idx, part in enumerate(spec.parts):
                    if part.part_id in changed_part_ids:
                        spec.parts[idx] = stitch_math.generate_part_rounds(part, spec.gauge)
                spec.assembly = await self.llm.plan_assembly(spec.parts, spec.brief, spec.gauge)

            self._append_revision(
                spec,
                stage=f"step6_autofix_iter_{iteration}",
                actor="system",
                summary=f"Step 6 第 {iteration} 轮自动修订（拦截 {report.error_count} 项错误）",
                changes=fix_changes or ["触发部件轮廓重算与装配锚点同步"],
                bump_version=True,
            )

            # Re-check on final iteration
            if iteration == max_iterations:
                final_report = linter.validate_pattern(spec)
                final_notes, _ = await self.llm.review_and_suggest_fixes(spec, final_report.issues)
                final_report.ai_review_notes = final_notes
                spec.validation = final_report

        spec.stage = WorkflowStage.CHECKED_AWAITING_GATE2
        return self.repo.save_spec(spec, actor="system", summary="Step 6 自动校验完成，等待 Gate 2 审核")

    # ------------------------------------------------------------------
    # Gate 2 -> Export Trial Pattern or Revise
    # ------------------------------------------------------------------
    async def handle_gate2(self, order_id: str, decision: Gate2DecisionRequest) -> PatternSpec:
        spec = self.repo.get_spec(order_id)
        if not spec:
            raise KeyError(f"Order {order_id} not found")

        resolved_set = set(decision.resolved_assumption_ids)
        if resolved_set:
            for part in spec.parts:
                for asm in part.assumptions:
                    if asm.id in resolved_set:
                        asm.resolved = True

        if not decision.approved:
            target_ids = self._infer_parts_from_text(spec, decision.revision_notes)
            self._append_revision(
                spec,
                stage="gate2_revision",
                actor="human",
                summary="Gate 2 人工打回并局部修订图解",
                changes=[decision.revision_notes or "按人工审核意见重算受影响部件"],
                bump_version=True,
            )
            spec = await self._run_step4_parallel_pattern_generation(
                spec,
                target_part_ids=target_ids or None,
                feedback_note=decision.revision_notes,
            )
            spec = await self._run_step5_assembly(spec)
            spec = await self._run_step6_validate_and_fix(spec, max_iterations=3)
            self.events.emit(order_id, "gate_waiting", spec.stage.value, "已完成局部修订，请再次核查 Gate 2")
            return spec

        # Approved for physical trial crochet -> generate trial edition export files
        export_paths = exporter.write_exports(spec, self._order_export_dir(order_id), edition="trial")
        spec.exported_files = sorted(set(spec.exported_files + export_paths))
        self._append_revision(
            spec,
            stage="gate2_approved_trial_ready",
            actor="human",
            summary="Gate 2 审核通过，已生成「试钩校验版」图解等待实物验证",
            changes=[f"已确认设计假设 {len(resolved_set)} 项", f"导出试钩版文件 {len(export_paths)} 份"],
        )
        spec = self.repo.save_spec(spec, actor="human", summary="Gate 2 通过并导出试钩版")
        self.events.emit(order_id, "trial_ready", spec.stage.value, "已导出试钩版图解，请试钩后提交 Step 7 实物反馈")
        return spec

    # ------------------------------------------------------------------
    # Step 7 -> Physical Test Feedback & Incremental Revision
    # ------------------------------------------------------------------
    async def submit_test_feedback(self, order_id: str, fb_req: SubmitFeedbackRequest) -> PatternSpec:
        spec = self.repo.get_spec(order_id)
        if not spec:
            raise KeyError(f"Order {order_id} not found")

        self.events.emit(
            order_id,
            "step_start",
            WorkflowStage.TEST_FEEDBACK_RECEIVED.value,
            "Step 7：正在根据实物试钩反馈计算密度校准与局部部件补丁...",
        )

        feedback = TestCrochetFeedback(
            id=f"fb_{uuid.uuid4().hex[:6]}",
            tester_name=fb_req.tester_name,
            actual_yarn=fb_req.actual_yarn,
            actual_hook_mm=fb_req.actual_hook_mm,
            measured_height_cm=fb_req.measured_height_cm,
            part_measurements=fb_req.part_measurements,
            fit_and_wear_notes=fb_req.fit_and_wear_notes,
            stability_notes=fb_req.stability_notes,
            appearance_notes=fb_req.appearance_notes,
            requested_adjustments=fb_req.requested_adjustments,
        )
        spec.test_feedbacks.append(feedback)

        changes: list[str] = []
        affected_part_ids: set[str] = set()

        # 1. Gauge calibration from measured total height
        if fb_req.measured_height_cm and fb_req.measured_height_cm > 0:
            delta_ratio = abs(fb_req.measured_height_cm - spec.gauge.target_height_cm) / spec.gauge.target_height_cm
            if delta_ratio >= 0.02:
                old_cal = spec.gauge.calibration_factor
                spec.gauge = stitch_math.calibrate_gauge_from_measurement(
                    spec.gauge, spec.gauge.target_height_cm, fb_req.measured_height_cm
                )
                from backend.app.config import record_yarn_calibration_sample

                record_yarn_calibration_sample(
                    yarn_name=fb_req.actual_yarn or spec.gauge.yarn_name,
                    calibration_factor=spec.gauge.calibration_factor,
                    sample_note=f"订单 {order_id} 实测高 {fb_req.measured_height_cm}cm / 目标 {spec.gauge.target_height_cm}cm",
                )
                changes.append(
                    f"实测身高 {fb_req.measured_height_cm}cm（目标 {spec.gauge.target_height_cm}cm），"
                    f"密度修正系数由 {old_cal:.3f} 校准为 {spec.gauge.calibration_factor:.3f}（已回填线材校准库）"
                )
                affected_part_ids.update(p.part_id for p in spec.parts)

        # 2. Explicit + natural-language inferred local part scaling
        scale_map: dict[str, float] = dict(fb_req.part_scale_overrides)
        combined_notes = " ".join(
            [fb_req.fit_and_wear_notes, fb_req.stability_notes, fb_req.appearance_notes]
            + fb_req.requested_adjustments
        )
        inferred_scales = self._infer_scales_from_feedback(spec, combined_notes)
        for pid, factor in inferred_scales.items():
            scale_map.setdefault(pid, factor)

        for idx, part in enumerate(spec.parts):
            if part.part_id in scale_map:
                factor = max(0.75, min(1.35, float(scale_map[part.part_id])))
                spec.parts[idx] = stitch_math.scale_part_profile(part, factor)
                # Also widen stretch allowance slightly if tightness was mentioned on removable item
                if factor > 1.0 and part.removable:
                    spec.parts[idx].profile.stretch_allowance = min(
                        1.45, round(spec.parts[idx].profile.stretch_allowance * 1.04, 2)
                    )
                affected_part_ids.add(part.part_id)
                changes.append(f"局部调整部件「{part.name}」围度/松紧比例 ×{factor:.2f}")

        # 3. Record stability / wear notes onto relevant parts
        if fb_req.stability_notes:
            for part in spec.parts:
                if part.category.value in ("head", "body"):
                    if fb_req.stability_notes not in part.stuffing_note:
                        part.stuffing_note = (
                            f"{part.stuffing_note}；试钩加固建议：{fb_req.stability_notes}".strip("；")
                        )
            changes.append(f"已补充稳定性与塞棉工艺说明：{fb_req.stability_notes}")

        # 4. Mark related assumptions as resolved after real testing
        for part in spec.parts:
            for asm in part.assumptions:
                asm.resolved = True

        self._append_revision(
            spec,
            stage=WorkflowStage.TEST_FEEDBACK_RECEIVED.value,
            actor="human",
            summary=f"录入试钩员「{fb_req.tester_name}」实物反馈并触发增量修订",
            changes=changes or ["记录试钩实测数据，未触发尺寸重算"],
            bump_version=True,
        )

        # Incrementally regenerate affected parts & re-validate
        if affected_part_ids:
            spec = await self._run_step4_parallel_pattern_generation(
                spec,
                target_part_ids=affected_part_ids,
                feedback_note=combined_notes,
                keep_existing_profile=True,
            )
            spec = await self._run_step5_assembly(spec)
            spec = await self._run_step6_validate_and_fix(spec, max_iterations=3)

        spec.stage = WorkflowStage.TEST_FEEDBACK_RECEIVED
        spec = self.repo.save_spec(spec, actor="system", summary="Step 7 试钩反馈增量修订完成")

        if fb_req.mark_verified:
            return await self.verify_and_deliver(order_id)

        self.events.emit(
            order_id,
            "feedback_applied",
            spec.stage.value,
            "试钩修订与复检已完成！核对无误后即可一键发布客户交付版",
        )
        return spec

    # ------------------------------------------------------------------
    # Final Verification, Delivery Export & Knowledge Base Flywheel
    # ------------------------------------------------------------------
    async def verify_and_deliver(
        self,
        order_id: str,
        save_to_kb_part_ids: Optional[list[str]] = None,
    ) -> PatternSpec:
        spec = self.repo.get_spec(order_id)
        if not spec:
            raise KeyError(f"Order {order_id} not found")

        # Run final deterministic lint before certifying
        report = linter.validate_pattern(spec)
        if spec.validation and spec.validation.ai_review_notes:
            report.ai_review_notes = spec.validation.ai_review_notes
        spec.validation = report
        if not report.passed:
            raise ValueError(
                f"Cannot verify order {order_id}: {report.error_count} linter error(s) remain."
            )

        spec.stage = WorkflowStage.VERIFIED
        spec.verified_at = utc_now_iso()
        for item in spec.brief.checklist:
            item.verified = True
        for part in spec.parts:
            for asm in part.assumptions:
                asm.resolved = True

        export_paths = exporter.write_exports(spec, self._order_export_dir(order_id), edition="delivery")
        spec.exported_files = sorted(set(spec.exported_files + export_paths))

        promoted: list[str] = []
        if save_to_kb_part_ids:
            promoted = self.promote_parts_to_kb(spec, save_to_kb_part_ids)

        changes = [f"正式发布客户交付版图解（{len(export_paths)} 份文件）"]
        if promoted:
            changes.append(f"已将 {len(promoted)} 个实钩验证部件沉淀至工艺经验库：" + "、".join(promoted))

        self._append_revision(
            spec,
            stage=WorkflowStage.VERIFIED.value,
            actor="human",
            summary="完成实物验证并正式发布已验证交付版图解",
            changes=changes,
            bump_version=True,
        )
        spec = self.repo.save_spec(spec, actor="human", summary="发布已验证客户交付版")
        self.events.emit(order_id, "verified", spec.stage.value, "已发布正式客户交付版图解！")
        return spec

    def promote_parts_to_kb(self, spec: PatternSpec, part_ids: list[str], notes: str = "") -> list[str]:
        promoted_ids: list[str] = []
        target = set(part_ids)
        for part in spec.parts:
            if part.part_id in target:
                prim = self.kb.save_verified_part_as_primitive(
                    part=part,
                    order_id=spec.order_id,
                    notes=notes or f"来自定制单「{spec.brief.title}」的实钩验证部件",
                )
                promoted_ids.append(prim.primitive_id)
        return promoted_ids

    # ------------------------------------------------------------------
    # v2 Agent-Brain Blueprint Import & Inline Single-Round Live Edit
    # ------------------------------------------------------------------
    async def import_blueprint(self, req: BlueprintImportRequest) -> PatternSpec:
        """Ingest a structured Agent-designed blueprint, run deterministic stitch math & linter, and persist."""
        existing = self.repo.get_spec(req.order_id) if req.order_id else None
        order_id = existing.order_id if existing else (req.order_id or f"ord_{uuid.uuid4().hex[:8]}")
        version = (existing.version + 1) if existing else 1

        # Enrich empty craft_references from local KB and compute deterministic rounds
        processed_parts: list[PartPattern] = []
        for raw_part in req.parts:
            part = raw_part.model_copy(deep=True)
            if not part.craft_references:
                query = f"{part.name} {part.description} {part.profile.shape.value}"
                hits = self.kb.search(
                    query=query,
                    category=part.category.value,
                    shape=part.profile.shape.value,
                    removable=part.removable,
                    top_k=2,
                )
                part.craft_references = [self.kb.to_craft_reference(h) for h in hits]
            if req.regenerate_rounds or not part.rounds:
                part = stitch_math.generate_part_rounds(part, req.gauge)
            processed_parts.append(part)

        spec = PatternSpec(
            order_id=order_id,
            version=version,
            stage=req.target_stage,
            created_at=existing.created_at if existing else utc_now_iso(),
            gauge=req.gauge,
            brief=req.brief,
            decisions=req.decisions,
            parts=processed_parts,
            assembly=req.assembly,
            revisions=list(existing.revisions) if existing else [],
            test_feedbacks=list(existing.test_feedbacks) if existing else [],
            exported_files=list(existing.exported_files) if existing else [],
            base_preset_id=req.base_preset_id or (existing.base_preset_id if existing else None),
        )

        # Deterministic Linter + optional safe auto-fix
        report = linter.validate_pattern(spec)
        auto_fix_notes: list[str] = []
        if not report.passed and req.auto_fix_lint:
            fixed_spec, fix_changes = linter.auto_fix_safe_issues(spec)
            if fix_changes:
                auto_fix_notes.extend(fix_changes)
                for idx, part in enumerate(fixed_spec.parts):
                    if any(part.part_id in c or part.name in c for c in fix_changes):
                        fixed_spec.parts[idx] = stitch_math.generate_part_rounds(part, fixed_spec.gauge)
                spec = fixed_spec
                report = linter.validate_pattern(spec)

        spec.validation = report
        from backend.app.engines.doll_metrics import (
            extract_body_metrics_and_anchors,
            has_doll_body_structure,
        )

        if has_doll_body_structure(spec.parts):
            bm, am = extract_body_metrics_and_anchors(spec)
            spec.body_metrics = bm
            spec.anchor_map = am
            if not spec.base_preset_id and bm.base_preset_id:
                spec.base_preset_id = bm.base_preset_id
        total_rounds = sum(len(p.rounds) for p in spec.parts)
        total_grams = round(sum(p.estimated_yarn_grams for p in spec.parts), 1)
        changes = [
            f"导入 {len(spec.parts)} 个部件（共 {total_rounds} 圈/行，估算用线 {total_grams}g）",
            f"Linter 校验结果：{'通过' if report.passed else '存在错误'}（错误 {report.error_count} / 警告 {report.warning_count}）",
        ] + auto_fix_notes
        self._append_revision(
            spec,
            stage=spec.stage.value,
            actor=req.actor,
            summary=req.summary,
            changes=changes,
            bump_version=False,
        )
        spec = self.repo.save_spec(spec, actor=req.actor, summary=req.summary)
        self.events.emit(
            order_id,
            "blueprint_imported",
            spec.stage.value,
            f"Agent 蓝图导入完成：{spec.brief.title}（错误 {report.error_count} / 警告 {report.warning_count}）",
        )
        return spec

    async def update_single_round(
        self,
        order_id: str,
        part_id: str,
        round_num: int,
        req: UpdateRoundRequest,
    ) -> PatternSpec:
        """Manually tweak a single round from the workbench UI and immediately re-run Linter."""
        spec = self.repo.get_spec(order_id)
        if not spec:
            raise KeyError(f"Order {order_id} not found")

        part = next((p for p in spec.parts if p.part_id == part_id), None)
        if not part:
            raise KeyError(f"Part {part_id} not found in order {order_id}")

        round_idx = next((i for i, r in enumerate(part.rounds) if r.round_num == round_num), None)
        if round_idx is None:
            raise KeyError(f"Round R{round_num} not found in part {part_id}")

        rnd = part.rounds[round_idx]
        changes: list[str] = []

        if req.expression is not None and req.expression.strip():
            prev_st = 0 if round_idx == 0 else part.rounds[round_idx - 1].stitches_out
            parsed = stitch_math.parse_stitch_expression(
                req.expression.strip(),
                prev_stitches=prev_st,
                default_color=req.color or rnd.color,
                default_loop_mode=req.loop_mode or rnd.loop_mode,
            )
            old_cn = rnd.instruction_cn
            rnd.operations = parsed["operations"]
            rnd.repeat_count = parsed["repeat_count"]
            rnd.stitches_in_consumed = parsed["stitches_in_consumed"]
            rnd.stitches_out = parsed["stitches_out"]
            rnd.loop_mode = parsed["loop_mode"]
            rnd.exposes_unused_loops = parsed["exposes_unused_loops"]
            rnd.instruction_cn = req.instruction_cn or parsed["instruction_cn"]
            rnd.instruction_us = req.instruction_us or parsed["instruction_us"]
            changes.append(f"针法改写：{old_cn} -> {rnd.instruction_cn}")
        else:
            if req.loop_mode is not None:
                rnd.loop_mode = req.loop_mode.upper()
                rnd.exposes_unused_loops = (
                    "FLO" if rnd.loop_mode == "BLO" else ("BLO" if rnd.loop_mode == "FLO" else None)
                )
                changes.append(f"半针模式更新为 {rnd.loop_mode}")
            if req.instruction_cn is not None:
                rnd.instruction_cn = req.instruction_cn
            if req.instruction_us is not None:
                rnd.instruction_us = req.instruction_us

        if req.color is not None and req.color.strip():
            rnd.color = req.color.strip()
            changes.append(f"线色更新为 {rnd.color}")

        if req.note is not None:
            rnd.note = req.note.strip()
            changes.append("更新工艺备注")

        # Recompute estimated yarn grams for this part
        total_st = sum(r.stitches_out for r in part.rounds) * part.quantity
        part.estimated_yarn_grams = round(total_st / 100.0 * spec.gauge.grams_per_100_stitches, 2)

        # Immediately re-run deterministic Linter
        prev_ai_notes = spec.validation.ai_review_notes if spec.validation else []
        report = linter.validate_pattern(spec)
        report.ai_review_notes = prev_ai_notes
        spec.validation = report

        from backend.app.engines.doll_metrics import (
            extract_body_metrics_and_anchors,
            has_doll_body_structure,
        )

        if has_doll_body_structure(spec.parts):
            bm, am = extract_body_metrics_and_anchors(spec)
            spec.body_metrics = bm
            spec.anchor_map = am

        self._append_revision(
            spec,
            stage=spec.stage.value,
            actor="human",
            summary=f"手工精修部件「{part.name}」R{round_num}（实时复检：错误 {report.error_count} / 警告 {report.warning_count}）",
            changes=changes or [f"保存部件 {part.name} R{round_num} 修改"],
            bump_version=True,
        )
        spec = self.repo.save_spec(spec, actor="human", summary=f"单圈精修 {part.name} R{round_num}")
        self.events.emit(
            order_id,
            "round_updated",
            spec.stage.value,
            f"已保存「{part.name}」R{round_num} 精修并完成 Linter 实时复检",
        )
        return spec

    # ------------------------------------------------------------------
    # 3D Preview Payload & Snapshot Diff Helpers
    # ------------------------------------------------------------------
    def get_preview_3d_data(self, order_id: str) -> dict[str, Any]:
        spec = self.repo.get_spec(order_id)
        if not spec:
            raise KeyError(f"Order {order_id} not found")

        parts_3d = []
        for part in spec.parts:
            rings = stitch_math.compute_round_radii_cm(part, spec.gauge) if part.rounds else []
            notes_parts = [
                part.description.strip(),
                f"塞棉：{part.stuffing_note.strip()}" if part.stuffing_note.strip() else "",
                f"收尾：{part.finish_off.strip()}" if part.finish_off.strip() else "",
            ]
            crotch_join = None
            if part.profile.joined_tubes:
                crotch_join = {
                    "legStitches": part.profile.joined_tubes.leg_end_stitches,
                    "bridgeStitches": part.profile.joined_tubes.bridge_chains,
                }
            open_back = False
            if part.profile.raglan_top and part.profile.raglan_top.open_back:
                open_back = True
            elif part.profile.pleated_skirt and part.profile.pleated_skirt.open_back:
                open_back = True

            parts_3d.append(
                {
                    "part_id": part.part_id,
                    "name": part.name,
                    "category": part.category.value,
                    "shape": part.profile.shape.value,
                    "removable": part.removable,
                    "quantity": part.quantity,
                    "primary_color": part.profile.primary_color,
                    "primary_hex": part.profile.primary_hex,
                    "start_method": part.profile.start_method,
                    "ovalBase": (dict(part.profile.oval_base) if part.profile.oval_base else {'chainCount': part.profile.oval_chain, 'aspectRatio': part.profile.oval_aspect_ratio} if part.profile.oval_chain else None),
                    "mesh_shell_mode": part.profile.mesh_shell_mode,
                    "closed_start": part.profile.closed_start,
                    "open_arc_span_rad": part.profile.open_arc_span_rad,
                    "open_back_rows": part.profile.open_back_rows,
                    "foundation_chains": part.profile.foundation_chains,
                    "joined_rounds": part.profile.joined_rounds,
                    "closed_end": part.profile.closed_end,
                    "open_vessel": part.profile.open_vessel,
                    "stretch_allowance": part.profile.stretch_allowance,
                    "open_back": open_back,
                    "crotch_join": crotch_join,
                    "branchJoin": part.profile.branch_join,
                    "notes": "；".join(n for n in notes_parts if n),
                    "flattenTop": part.flatten_top if isinstance(part.flatten_top, (bool, type(None))) else part.flatten_top.model_dump(by_alias=True),
                    "position_3d": list(part.profile.position_3d),
                    "rotation_3d": list(part.profile.rotation_3d),
                    "target_height_cm": part.profile.target_height_cm,
                    "max_diameter_cm": part.profile.max_diameter_cm,
                    "rings": rings,
                    "rounds": [r.model_dump() for r in part.rounds],
                }
            )

        anchors = [
            {
                **a.model_dump(),
                "step_num": a.step_num,
                "source_part_id": a.source_part_id,
                "target_part_id": a.target_part_id,
                "source_anchor": a.source_anchor,
                "target_anchor": a.target_anchor,
                "method": a.method,
                "removable": bool(a.removable_action),
                "anchor_mode": a.anchor_mode,
                "tilt_deg": a.tilt_deg,
                "roll_deg": a.roll_deg,
                "offset_cm": a.offset_cm,
                "leg_slot": a.leg_slot,
                "flip_child": a.flip_child,
                "wear_offset_y": a.wear_offset_y,
            }
            for a in spec.assembly
        ]
        # Resolve order reference images into web-accessible URLs for 3D onion-skin comparison
        ref_images: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        img_dir = self.orders_dir / spec.order_id / "images"
        for raw_ref in spec.brief.reference_images:
            if not raw_ref:
                continue
            ref_str = str(raw_ref).strip()
            if ref_str.startswith(("http://", "https://", "/")):
                url = ref_str
                name = Path(ref_str).name or ref_str
            else:
                name = Path(ref_str).name
                if (img_dir / name).exists():
                    url = f"/workspace/orders/{spec.order_id}/images/{name}"
                else:
                    continue
            if url not in seen_urls:
                seen_urls.add(url)
                ref_images.append({"name": name, "url": url})
        # Also include any additional image files stored directly in workspace/orders/{id}/images/
        if img_dir.exists():
            for fp in sorted(img_dir.iterdir()):
                if fp.is_file() and fp.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                    url = f"/workspace/orders/{spec.order_id}/images/{fp.name}"
                    if url not in seen_urls:
                        seen_urls.add(url)
                        ref_images.append({"name": fp.name, "url": url})

        from backend.app.engines.anatomical_presets import compute_body_proportion_report
        from backend.app.engines.doll_metrics import build_studio_fit_extension

        proportion_report = compute_body_proportion_report(spec.parts, spec.gauge)
        studio_fit = build_studio_fit_extension(spec)
        return {
            "order_id": spec.order_id,
            "version": spec.version,
            "stage": spec.stage.value,
            "created_at": spec.created_at,
            "updated_at": spec.updated_at,
            "title": spec.brief.title,
            "description": spec.brief.appearance_summary or spec.brief.raw_description,
            "target_height_cm": spec.gauge.target_height_cm,
            "calibration_factor": spec.gauge.calibration_factor,
            "yarn_name": spec.gauge.yarn_name,
            "gauge": {
                "stitches_per_cm": spec.gauge.stitches_per_cm,
                "rows_per_cm": spec.gauge.rows_per_cm,
                "calibration_factor": spec.gauge.calibration_factor,
            },
            "color_palette": [c.model_dump() for c in spec.brief.color_palette],
            "face_landmarks": spec.brief.face_landmarks.model_dump() if spec.brief.face_landmarks else None,
            "proportion_report": proportion_report,
            "studio_fit": studio_fit,
            "reference_images": ref_images,
            "parts": parts_3d,
            "anchors": anchors,
            "crochet_in_round_plan": stitch_math.crochet_in_round_plan(spec),
        }

    def compute_version_diff(self, order_id: str, from_snapshot_id: int, to_snapshot_id: int) -> dict[str, Any]:
        spec_a = self.repo.get_snapshot_spec(order_id, from_snapshot_id)
        spec_b = self.repo.get_snapshot_spec(order_id, to_snapshot_id)
        if not spec_a or not spec_b:
            raise KeyError("Snapshot not found for given order")

        parts_a = {p.part_id: p for p in spec_a.parts}
        parts_b = {p.part_id: p for p in spec_b.parts}
        all_ids = list(dict.fromkeys(list(parts_a.keys()) + list(parts_b.keys())))

        part_diffs = []
        for pid in all_ids:
            pa = parts_a.get(pid)
            pb = parts_b.get(pid)
            if pa and not pb:
                part_diffs.append({"part_id": pid, "name": pa.name, "status": "removed"})
            elif pb and not pa:
                part_diffs.append({"part_id": pid, "name": pb.name, "status": "added", "rounds_after": len(pb.rounds)})
            elif pa and pb:
                max_a = max((r.stitches_out for r in pa.rounds), default=0)
                max_b = max((r.stitches_out for r in pb.rounds), default=0)
                if (
                    len(pa.rounds) != len(pb.rounds)
                    or max_a != max_b
                    or abs(pa.profile.max_diameter_cm - pb.profile.max_diameter_cm) > 0.01
                ):
                    part_diffs.append(
                        {
                            "part_id": pid,
                            "name": pb.name,
                            "status": "modified",
                            "rounds_before": len(pa.rounds),
                            "rounds_after": len(pb.rounds),
                            "max_stitches_before": max_a,
                            "max_stitches_after": max_b,
                            "diameter_before_cm": pa.profile.max_diameter_cm,
                            "diameter_after_cm": pb.profile.max_diameter_cm,
                        }
                    )

        return {
            "order_id": order_id,
            "from_version": spec_a.version,
            "to_version": spec_b.version,
            "from_stage": spec_a.stage.value,
            "to_stage": spec_b.stage.value,
            "gauge_changed": spec_a.gauge.model_dump() != spec_b.gauge.model_dump(),
            "calibration_before": spec_a.gauge.calibration_factor,
            "calibration_after": spec_b.gauge.calibration_factor,
            "errors_before": spec_a.validation.error_count if spec_a.validation else None,
            "errors_after": spec_b.validation.error_count if spec_b.validation else None,
            "part_diffs": part_diffs,
        }

    # ------------------------------------------------------------------
    # Internal NLP Helpers for Feedback & Revision Routing
    # ------------------------------------------------------------------
    @staticmethod
    def _infer_parts_from_text(spec: PatternSpec, text: str) -> set[str]:
        if not text:
            return set()
        lower = text.lower()
        matched: set[str] = set()
        for p in spec.parts:
            if p.part_id.lower() in lower or p.name in text:
                matched.add(p.part_id)
            elif p.category.value == "ear" and "耳" in text:
                matched.add(p.part_id)
            elif p.category.value == "head" and "头" in text:
                matched.add(p.part_id)
            elif p.category.value == "body" and ("身" in text or "躯干" in text):
                matched.add(p.part_id)
            elif p.category.value == "clothes" and any(k in text for k in ("帽", "衣", "裤", "裙")):
                if ("帽" in text and "帽" in p.name) or ("裤" in text and "裤" in p.name) or ("衣" in text):
                    matched.add(p.part_id)
        return matched

    @staticmethod
    def _infer_scales_from_feedback(spec: PatternSpec, text: str) -> dict[str, float]:
        scales: dict[str, float] = {}
        if not text:
            return scales

        # Hat / beanie tightness or looseness
        if any(k in text for k in ("帽口紧", "帽口略紧", "帽子紧", "帽围小", "帽子偏小", "帽口小")):
            for p in spec.parts:
                if "帽" in p.name or "hat" in p.part_id or "beanie" in p.part_id:
                    scales[p.part_id] = 1.12
        elif any(k in text for k in ("帽口松", "帽子大", "帽围松")):
            for p in spec.parts:
                if "帽" in p.name or "hat" in p.part_id or "beanie" in p.part_id:
                    scales[p.part_id] = 0.92

        # Overalls / clothes tightness
        if any(k in text for k in ("裤腰紧", "背带裤紧", "衣服紧", "穿脱紧", "裤子紧")):
            for p in spec.parts:
                if p.category.value == "clothes" and ("裤" in p.name or "衣" in p.name or "overalls" in p.part_id):
                    scales[p.part_id] = 1.10

        # Ear size feedback
        if any(k in text for k in ("耳朵太长", "耳朵偏大", "耳朵过大")):
            for p in spec.parts:
                if p.category.value == "ear":
                    scales[p.part_id] = 0.88
        elif any(k in text for k in ("耳朵太短", "耳朵偏小", "耳朵不够长")):
            for p in spec.parts:
                if p.category.value == "ear":
                    scales[p.part_id] = 1.15

        return scales
