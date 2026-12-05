"""End-to-End Demo Script for Crochet Pattern Studio.

Runs the full 7-step Human-in-the-Loop workflow in LLM_MODE=mock for the flagship order:
  "18cm 戴可拆卸毛线帽和背带裤的垂耳小兔（四股牛奶棉，2.0mm 钩针）"

Exports both Trial and Verified Delivery editions (Markdown + Printable HTML) into:
  workspace/demo_output/
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ["LLM_MODE"] = "mock"

from backend.app.config import DEMO_OUTPUT_DIR, ensure_directories
from backend.app.engines import exporter
from backend.app.engines.llm_adapter import LLMAdapter
from backend.app.schemas.dsl import (
    CreateOrderRequest,
    Gate1DecisionRequest,
    Gate2DecisionRequest,
    SubmitFeedbackRequest,
)
from backend.app.workflow.pipeline import CrochetPipeline


async def run_demo() -> None:
    ensure_directories()
    pipeline = CrochetPipeline(llm=LLMAdapter(mode="mock"))

    print("=" * 72)
    print("  Crochet Pattern Studio — 7 步定制图解全链路端到端演练 (Mock 模式)")
    print("=" * 72)

    # Step 1 & Step 2 -> Pause at Gate 1
    req = CreateOrderRequest(
        title="18cm 戴可拆卸毛线帽和背带裤的垂耳小兔",
        raw_description=(
            "奶白色软萌垂耳小兔，成品身高 18cm，四股牛奶棉配 2.0mm 钩针。"
            "温柔黑色豆豆眼加粉色刺绣腮红，双耳自然垂落到肩膀；"
            "头戴姜黄色可拆卸罗纹边毛线帽，身穿雾霾蓝可拆卸背带裤（希望方便穿脱不卡头）。"
        ),
        target_height_cm=18.0,
        yarn_preset="4ply_milk_cotton",
        removable_parts=["毛线帽", "背带裤"],
    )
    spec = await pipeline.create_order_and_plan(req)
    order_id = spec.order_id
    print(f"\n[Step 1-2 完成] 工单号: {order_id} | 当前阶段: {spec.stage.value}")
    print(f"  - 需求核对项: {len(spec.brief.checklist)} 条 | 可拆卸清单: {', '.join(spec.brief.removable_parts)}")
    print(f"  - 规划部件 ({len(spec.parts)} 个): " + "、".join(f"{p.name}{' [可拆]' if p.removable else ''}" for p in spec.parts))
    print(f"  - 工艺决策对比 ({len(spec.decisions)} 项): " + "；".join(f"{d.topic} -> 推荐 {d.selected_option_id}" for d in spec.decisions))

    # Gate 1 Approve -> Parallel Step 3 & Step 4 -> Step 5 -> Step 6 Loop -> Gate 2
    spec = await pipeline.handle_gate1(order_id, Gate1DecisionRequest(approved=True))
    total_refs = sum(len(p.craft_references) for p in spec.parts)
    total_assumptions = sum(len(p.assumptions) for p in spec.parts)
    total_rounds = sum(len(p.rounds) for p in spec.parts)
    total_grams = round(sum(p.estimated_yarn_grams for p in spec.parts), 1)
    print(f"\n[Gate 1 通过 -> Step 3-6 完成] 当前阶段: {spec.stage.value} | 版本: v{spec.version}")
    print(f"  - Step 3 并行工艺检索: 命中原语 {total_refs} 条，显式标注设计假设 {total_assumptions} 项")
    print(f"  - Step 4 并行确定性算针: 总计 {total_rounds} 圈/行，估算总用线 {total_grams}g")
    print(f"  - Step 5 装配拓扑: 生成 {len(spec.assembly)} 条有序装配/穿脱步骤")
    assert spec.validation is not None
    print(
        f"  - Step 6 Linter 校验: passed={spec.validation.passed} "
        f"(错误 {spec.validation.error_count} / 警告 {spec.validation.warning_count})"
    )
    assert spec.validation.passed, "Step 6 validation must pass with 0 errors"

    # Snapshot ID before feedback
    snaps_before = pipeline.repo.list_snapshots(order_id)
    pre_fb_snap_id = snaps_before[-1]["id"]

    # Gate 2 Approve -> Export Trial Edition
    spec = await pipeline.handle_gate2(order_id, Gate2DecisionRequest(approved=True))
    trial_files = exporter.write_exports(spec, DEMO_OUTPUT_DIR, edition="trial")
    print(f"\n[Gate 2 通过] 已导出「试钩校验版」至 demo_output/:")
    for f in trial_files:
        print(f"  - {f}")

    # Step 7: Submit realistic physical test crochet feedback
    hat_before = next(p for p in spec.parts if "帽" in p.name or "hat" in p.part_id)
    hat_max_st_before = max(r.stitches_out for r in hat_before.rounds)
    cal_before = spec.gauge.calibration_factor

    spec = await pipeline.submit_test_feedback(
        order_id,
        SubmitFeedbackRequest(
            tester_name="林试钩（内部打版师）",
            actual_yarn="四股牛奶棉",
            actual_hook_mm=2.0,
            measured_height_cm=19.5,
            fit_and_wear_notes="毛线帽帽口略紧，套过兔头时稍费力，建议放宽帽围；背带裤穿脱顺畅",
            stability_notes="颈部接缝处建议内置扭扭棒/包胶铁丝防低头",
            appearance_notes="垂耳弧度和表情比例非常还原",
            requested_adjustments=["整体身高按 19.5cm -> 18cm 反向校准密度", "毛线帽帽口放宽"],
        ),
    )
    hat_after = next(p for p in spec.parts if p.part_id == hat_before.part_id)
    hat_max_st_after = max(r.stitches_out for r in hat_after.rounds)
    print(f"\n[Step 7 试钩反馈增量修订完成] 当前阶段: {spec.stage.value} | 版本: v{spec.version}")
    print(f"  - 密度修正系数: {cal_before:.3f} -> {spec.gauge.calibration_factor:.3f}")
    print(f"  - 部件「{hat_after.name}」最大针数: {hat_max_st_before}针 -> {hat_max_st_after}针（直径 {hat_before.profile.max_diameter_cm}cm -> {hat_after.profile.max_diameter_cm}cm）")
    assert spec.validation is not None and spec.validation.passed, "Post-feedback validation must pass"
    print(f"  - 修订后复检: passed={spec.validation.passed} (错误 {spec.validation.error_count} / 警告 {spec.validation.warning_count})")

    # Compute Version Diff
    snaps_after = pipeline.repo.list_snapshots(order_id)
    diff = pipeline.compute_version_diff(order_id, pre_fb_snap_id, snaps_after[-1]["id"])
    print(f"\n[版本 Diff 摘要] v{diff['from_version']} -> v{diff['to_version']}: 修订部件 {len(diff['part_diffs'])} 个")
    for pd in diff["part_diffs"][:5]:
        print(
            f"  - {pd['name']}: 圈数 {pd.get('rounds_before')} -> {pd.get('rounds_after')}, "
            f"最大针数 {pd.get('max_stitches_before')} -> {pd.get('max_stitches_after')}"
        )

    # Final Verification & Delivery Export
    spec = await pipeline.verify_and_deliver(order_id)
    delivery_files = exporter.write_exports(spec, DEMO_OUTPUT_DIR, edition="delivery")
    print(f"\n[正式发布已验证交付版] verified_at={spec.verified_at}")
    for f in delivery_files:
        print(f"  - {f}")

    # Verify 3D preview payload readiness
    p3d = pipeline.get_preview_3d_data(order_id)
    print(f"\n[3D 轮廓预览就绪] 部件数: {len(p3d['parts'])} | 装配锚点连线: {len(p3d['anchors'])}")
    print("\n" + "=" * 72)
    print("  E2E 全链路验证成功！可运行 `python run.py` 打开工作台查看该已验证工单。")
    print("=" * 72)


if __name__ == "__main__":
    asyncio.run(run_demo())
