"""Agent-Brain CLI Bridge: Import a structured Blueprint JSON into Crochet Pattern Studio.

Usage:
    python scripts/apply_blueprint.py path/to/blueprint.json [--verify] [--export-dir workspace/demo_output]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.config import DEMO_OUTPUT_DIR, ensure_directories, settings
from backend.app.engines import exporter
from backend.app.schemas.dsl import BlueprintImportRequest
from backend.app.workflow.pipeline import CrochetPipeline


async def apply_blueprint_file(
    blueprint_path: Path,
    verify: bool = False,
    export_dir: Path | None = None,
    order_id_override: str | None = None,
) -> None:
    ensure_directories()
    raw = json.loads(blueprint_path.read_text(encoding="utf-8"))
    if order_id_override:
        raw["order_id"] = order_id_override
    req = BlueprintImportRequest.model_validate(raw)

    pipeline = CrochetPipeline()
    spec = await pipeline.import_blueprint(req)

    print("=" * 72)
    print(f"  Agent-Brain 蓝图导入完成: {spec.brief.title}")
    print(f"  工单号: {spec.order_id} | 版本: v{spec.version} | 阶段: {spec.stage.value}")
    print("=" * 72)

    total_rounds = sum(len(p.rounds) for p in spec.parts)
    total_grams = round(sum(p.estimated_yarn_grams for p in spec.parts), 1)
    print(f"  部件总数: {len(spec.parts)} | 总圈/行数: {total_rounds} | 估算用线: {total_grams}g")
    for p in spec.parts:
        max_st = max((r.stitches_out for r in p.rounds), default=0)
        rem = " [可拆卸]" if p.removable else ""
        print(
            f"    - {p.name} ({p.part_id}, {p.profile.shape.value}){rem}: "
            f"{len(p.rounds)} 圈/行, 最大 {max_st} 针, 约 {p.estimated_yarn_grams}g"
        )

    assert spec.validation is not None
    print(
        f"\n  Linter 校验: passed={spec.validation.passed} "
        f"(错误 {spec.validation.error_count} / 警告 {spec.validation.warning_count})"
    )
    for issue in spec.validation.issues:
        loc = f"{issue.part_id or '-'}" + (f".R{issue.round_num}" if issue.round_num else "")
        print(f"    [{issue.severity.value}] {issue.code} ({loc}): {issue.message}")
        if issue.suggestion:
            print(f"      -> 建议: {issue.suggestion}")

    out_dir = export_dir or (pipeline.orders_dir / spec.order_id / "exports")
    if verify and spec.validation.passed:
        spec = await pipeline.verify_and_deliver(spec.order_id)
        files = exporter.write_exports(spec, out_dir, edition="delivery")
        print("\n  已认证并导出「客户交付版」:")
        for f in files:
            print(f"    - {f}")
    else:
        files = exporter.write_exports(spec, out_dir, edition="trial")
        print("\n  已导出「试钩校验版」:")
        for f in files:
            print(f"    - {f}")

    print(f"\n  工作台预览地址: http://{settings.host}:{settings.port}")
    print("=" * 72)


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply an Agent-Brain Crochet Blueprint JSON")
    parser.add_argument("blueprint", type=Path, help="Path to blueprint JSON file")
    parser.add_argument("--verify", action="store_true", help="Verify and export delivery edition if 0 errors")
    parser.add_argument("--export-dir", type=Path, default=None, help="Optional export output directory")
    parser.add_argument("--order-id", type=str, default=None, help="Update an existing order_id in-place as a new version")
    args = parser.parse_args()
    asyncio.run(
        apply_blueprint_file(
            args.blueprint,
            verify=args.verify,
            export_dir=args.export_dir,
            order_id_override=args.order_id,
        )
    )


if __name__ == "__main__":
    main()
