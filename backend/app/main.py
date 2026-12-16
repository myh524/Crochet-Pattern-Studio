"""FastAPI server for Crochet Pattern Studio (REST API + SSE Progress + Static Workbench UI)."""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.app.config import (
    DOLL_SIZE_PRESETS,
    FRONTEND_DIR,
    ORDERS_DIR,
    YARN_PRESETS,
    ensure_directories,
    record_yarn_calibration_sample,
    settings,
)
from backend.app.db import OrderRepository
from backend.app.engines import exporter, linter, mesh_slicer, mesh_examples
from backend.app.engines.anatomical_presets import compute_body_proportion_report, list_anatomical_doll_presets
from backend.app.engines.craft_advisor import recommend_craft_decomposition
from backend.app.engines.knowledge import KnowledgeBase
from backend.app.engines.llm_adapter import LLMAdapter
from backend.app.schemas.dsl import (
    BlueprintImportRequest,
    CreateOrderRequest,
    Gate1DecisionRequest,
    Gate2DecisionRequest,
    GaugeConfig,
    PartCategory,
    RevisionLog,
    SubmitFeedbackRequest,
    UpdateRoundRequest,
    WorkflowStage,
)
from backend.app.workflow.pipeline import CrochetPipeline, EventBus


class VerifyRequest(BaseModel):
    save_to_kb_part_ids: list[str] = Field(default_factory=list)


class PromoteKBRequest(BaseModel):
    part_ids: list[str] = Field(min_length=1)
    notes: str = ""


class CraftDecomposeRequest(BaseModel):
    description: str = Field(min_length=1)
    target_height_cm: float = Field(default=15.0, gt=2.0, le=100.0)


class CalibrationSampleRequest(BaseModel):
    yarn_name: str = Field(default="四股牛奶棉")
    calibration_factor: float = Field(gt=0.6, le=1.5)
    stuffing_inflate: Optional[float] = Field(default=None, ge=1.0, le=1.25)
    sample_note: str = ""


def create_app(
    repo: Optional[OrderRepository] = None,
    kb: Optional[KnowledgeBase] = None,
    llm: Optional[LLMAdapter] = None,
    orders_dir: Optional[Path] = None,
) -> FastAPI:
    ensure_directories()
    app = FastAPI(
        title="Crochet Pattern Studio API",
        version="1.0.0",
        description="定制钩织图解智能打版系统（7 步工作流 + 确定性数学引擎 + 自动化 Linter + 试钩闭环）",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def disable_frontend_stale_cache(request, call_next):
        response = await call_next(request)
        p = request.url.path
        if (
            p == "/"
            or p.startswith("/js/")
            or p.startswith("/css/")
            or p.startswith("/vendor/")
            or p.startswith("/crochet3d-sdk/")
        ):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    event_bus = EventBus()
    pipeline = CrochetPipeline(
        repo=repo or OrderRepository(),
        kb=kb or KnowledgeBase(),
        llm=llm or LLMAdapter(),
        orders_dir=orders_dir or ORDERS_DIR,
        event_bus=event_bus,
    )
    app.state.pipeline = pipeline

    # ------------------------------------------------------------------
    # System & Knowledge Base APIs
    # ------------------------------------------------------------------
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        sdk_dir = settings.crochet_3d_sdk_dir
        return {
            "status": "ok",
            "llm_mode": pipeline.llm.mode,
            "llm_model": settings.llm_model,
            "yarn_presets": YARN_PRESETS,
            "doll_size_presets": DOLL_SIZE_PRESETS,
            "anatomical_doll_presets": list_anatomical_doll_presets(),
            "knowledge_primitives_count": len(pipeline.kb.list_primitives()),
            "crochet3d_sdk_dir": str(sdk_dir),
            "crochet3d_sdk_connected": sdk_dir.is_dir(),
        }

    @app.get("/api/presets/anatomical-dolls")
    async def get_anatomical_doll_presets() -> dict[str, Any]:
        return {"presets": list_anatomical_doll_presets()}

    @app.post("/api/craft/decompose")
    async def advise_craft_decomposition(req: CraftDecomposeRequest) -> dict[str, Any]:
        return recommend_craft_decomposition(req.description, req.target_height_cm)

    @app.post("/api/calibration/sample")
    async def save_calibration_sample(req: CalibrationSampleRequest) -> dict[str, Any]:
        entry = record_yarn_calibration_sample(
            yarn_name=req.yarn_name,
            calibration_factor=req.calibration_factor,
            stuffing_inflate=req.stuffing_inflate,
            sample_note=req.sample_note,
        )
        return {"saved": True, "entry": entry}

    @app.get("/api/orders/{order_id}/proportions")
    async def get_order_proportions(order_id: str) -> dict[str, Any]:
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        return compute_body_proportion_report(spec.parts, spec.gauge)

    @app.get("/api/knowledge")
    async def list_or_search_knowledge(
        q: str = Query(default="", description="检索关键词"),
        category: Optional[str] = Query(default=None),
        shape: Optional[str] = Query(default=None),
        removable: Optional[bool] = Query(default=None),
        top_k: int = Query(default=10, ge=1, le=50),
    ) -> dict[str, Any]:
        if q.strip() or shape is not None or removable is not None:
            results = pipeline.kb.search(
                query=q,
                category=category,
                shape=shape,
                removable=removable,
                top_k=top_k,
            )
            return {
                "mode": "search",
                "total": len(results),
                "items": [
                    {
                        "score": r.score,
                        "match_reasons": r.match_reasons,
                        "primitive": r.primitive.model_dump(),
                    }
                    for r in results
                ],
            }
        items = pipeline.kb.list_primitives(category=category)
        return {
            "mode": "list",
            "total": len(items),
            "items": [{"score": 1.0, "match_reasons": [], "primitive": p.model_dump()} for p in items],
        }

    # ------------------------------------------------------------------
    # Order Lifecycle & 7-Step Workflow APIs
    # ------------------------------------------------------------------
    @app.get("/api/orders")
    async def list_orders() -> dict[str, Any]:
        orders = pipeline.repo.list_orders()
        return {"total": len(orders), "orders": orders}

    @app.post("/api/orders")
    async def create_order(req: CreateOrderRequest) -> dict[str, Any]:
        spec = await pipeline.create_order_and_plan(req)
        return spec.model_dump()

    @app.get("/api/examples/anatomical-dolls")
    async def list_anatomical_examples() -> dict[str, Any]:
        from backend.app.engines.anatomical_examples import build_anatomical_example
        from backend.app.engines.doll_metrics import extract_body_metrics_and_anchors

        enriched = []
        for meta in list_anatomical_doll_presets():
            item = dict(meta)
            bp = build_anatomical_example(meta["id"])
            bm, am = extract_body_metrics_and_anchors(bp, preset_meta=meta)
            item["body_hash"] = bm.body_hash
            item["body_metrics"] = bm.model_dump()
            item["anchor_map"] = am.model_dump()
            enriched.append(item)
        return {"examples": enriched}

    @app.post("/api/examples/anatomical-dolls/{preset_id}/load")
    async def load_anatomical_example(preset_id: str) -> dict[str, Any]:
        from backend.app.engines.anatomical_examples import build_anatomical_example
        try:
            blueprint = build_anatomical_example(preset_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown anatomical example") from exc
        return (await pipeline.import_blueprint(blueprint)).model_dump()

    @app.post("/api/examples/melinda-repro/load")
    async def load_melinda_repro() -> dict[str, Any]:
        from backend.app.engines.melinda_repro import build_melinda_repro
        return (await pipeline.import_blueprint(build_melinda_repro())).model_dump()

    @app.get("/api/doll-param-studio/presets")
    async def get_doll_param_studio_presets() -> dict[str, Any]:
        from backend.app.engines.doll_param_studio import list_studio_presets
        return list_studio_presets()

    @app.post("/api/doll-param-studio/generate")
    async def generate_doll_from_param_studio(req_body: dict[str, Any]) -> dict[str, Any]:
        from pydantic import ValidationError
        from backend.app.engines.doll_param_studio import (
            DollParamStudioGenerateRequest,
            DollParamValidationError,
            build_custom_anatomical_request,
        )

        try:
            gen_req = DollParamStudioGenerateRequest.model_validate(req_body)
        except ValidationError as exc:
            err_msgs = []
            for e in exc.errors():
                loc = ".".join(str(x) for x in e.get("loc", []))
                err_msgs.append(f"{loc}: {e.get('msg', '参数格式错误')}" if loc else str(e.get("msg", "参数格式错误")))
            raise HTTPException(status_code=422, detail="参数格式错误：" + "；".join(err_msgs)) from exc

        target_order_id: Optional[str] = None
        if gen_req.in_place and gen_req.order_id:
            if pipeline.repo.get_spec(gen_req.order_id):
                target_order_id = gen_req.order_id

        try:
            blueprint_req, effective_params, param_notices = build_custom_anatomical_request(
                gen_req, order_id=target_order_id
            )
        except DollParamValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.message) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        spec = await pipeline.import_blueprint(blueprint_req)
        proportion_report = compute_body_proportion_report(spec.parts, spec.gauge)
        val = spec.validation or linter.validate_pattern(spec)
        by_id = {p.part_id: p for p in spec.parts}
        eff_rpc = max(0.2, spec.gauge.rows_per_cm * spec.gauge.calibration_factor)
        est_height_cm = round(
            (len(by_id["left_leg"].rounds) + len(by_id["body"].rounds) + len(by_id["head"].rounds)) / eff_rpc,
            2,
        )
        total_rounds = sum(len(p.rounds) for p in spec.parts)
        total_yarn_grams = round(sum(p.estimated_yarn_grams for p in spec.parts), 1)

        return {
            "order_id": spec.order_id,
            "version": spec.version,
            "created_new": target_order_id is None,
            "effective_params": effective_params,
            "param_notices": param_notices,
            "proportion_report": proportion_report,
            "lint_summary": {
                "passed": bool(val.passed),
                "error_count": int(val.error_count),
                "warning_count": int(val.warning_count),
                "issues": [iss.model_dump() for iss in val.issues],
            },
            "estimated_height_cm": est_height_cm,
            "total_rounds": total_rounds,
            "total_yarn_grams": total_yarn_grams,
            "preview_ready": True,
            "spec": spec.model_dump(),
        }

    @app.post("/api/orders/import-blueprint")
    async def import_blueprint(req: BlueprintImportRequest) -> dict[str, Any]:
        try:
            spec = await pipeline.import_blueprint(req)
            return spec.model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/orders/{order_id}/blueprint")
    async def export_blueprint(order_id: str) -> dict[str, Any]:
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        return {
            "order_id": spec.order_id,
            "gauge": spec.gauge.model_dump(),
            "brief": spec.brief.model_dump(),
            "decisions": [d.model_dump() for d in spec.decisions],
            "parts": [p.model_dump() for p in spec.parts],
            "assembly": [a.model_dump() for a in spec.assembly],
            # Preserve compiled mirrored/manual shaping on a blueprint round trip.
            "regenerate_rounds": False,
            "auto_fix_lint": True,
            "target_stage": spec.stage.value,
            "base_preset_id": spec.base_preset_id,
        }

    @app.patch("/api/orders/{order_id}/parts/{part_id}/rounds/{round_num}")
    async def update_round(
        order_id: str,
        part_id: str,
        round_num: int,
        body: UpdateRoundRequest,
    ) -> dict[str, Any]:
        try:
            spec = await pipeline.update_single_round(order_id, part_id, round_num, body)
            return spec.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/orders/{order_id}")
    async def get_order(order_id: str) -> dict[str, Any]:
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        return spec.model_dump()

    @app.delete("/api/orders/{order_id}")
    async def delete_order(order_id: str) -> dict[str, Any]:
        deleted = pipeline.repo.delete_order(order_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        return {"deleted": True, "order_id": order_id}

    @app.post("/api/orders/{order_id}/upload-image")
    async def upload_reference_image(order_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        img_dir = pipeline.orders_dir / order_id / "images"
        img_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(file.filename or "ref.png").suffix or ".png"
        saved_name = f"ref_{uuid.uuid4().hex[:6]}{suffix}"
        dest = img_dir / saved_name
        content = await file.read()
        dest.write_bytes(content)
        rel_url = f"/workspace/orders/{order_id}/images/{saved_name}"
        spec.brief.reference_images.append(str(dest))
        pipeline.repo.save_spec(spec, actor="human", summary=f"上传参考图 {saved_name}")
        return {"filename": saved_name, "path": str(dest), "url": rel_url}

    @app.post("/api/orders/{order_id}/gate1")
    async def submit_gate1(order_id: str, body: Gate1DecisionRequest) -> dict[str, Any]:
        try:
            spec = await pipeline.handle_gate1(order_id, body)
            return spec.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/orders/{order_id}/gate2")
    async def submit_gate2(order_id: str, body: Gate2DecisionRequest) -> dict[str, Any]:
        try:
            spec = await pipeline.handle_gate2(order_id, body)
            return spec.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/orders/{order_id}/feedback")
    async def submit_feedback(order_id: str, body: SubmitFeedbackRequest) -> dict[str, Any]:
        try:
            spec = await pipeline.submit_test_feedback(order_id, body)
            return spec.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/orders/{order_id}/verify")
    async def verify_order(order_id: str, body: Optional[VerifyRequest] = None) -> dict[str, Any]:
        try:
            part_ids = body.save_to_kb_part_ids if body else None
            spec = await pipeline.verify_and_deliver(order_id, save_to_kb_part_ids=part_ids)
            return spec.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/orders/{order_id}/knowledge/promote")
    async def promote_to_kb(order_id: str, body: PromoteKBRequest) -> dict[str, Any]:
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        promoted = pipeline.promote_parts_to_kb(spec, body.part_ids, notes=body.notes)
        return {"order_id": order_id, "promoted_primitive_ids": promoted}

    @app.get('/mesh-preview', include_in_schema=False)
    def mesh_preview_page():
        return FileResponse(FRONTEND_DIR/'mesh-preview.html')

    @app.get('/api/mesh/examples')
    def list_mesh_examples():
        return {'examples': [{'filename': name, 'title': title, 'description': desc} for name, title, desc in mesh_examples.EXAMPLES]}

    @app.get('/api/mesh/examples/{filename}/model')
    def mesh_example_model(filename: str):
        try:
            return FileResponse(mesh_examples.example_path(filename))
        except KeyError:
            raise HTTPException(status_code=404, detail='Unknown built-in mesh')

    @app.get('/api/mesh/examples/{filename}/fit')
    def mesh_example_fit(filename: str):
        try:
            return mesh_examples.review(filename)
        except KeyError:
            raise HTTPException(status_code=404, detail='Unknown built-in mesh')

    @app.post("/api/mesh/preflight")
    async def mesh_preflight(file: UploadFile = File(...), slice_axis: str = Form('Y'),
                             target_height_cm: float = Form(16.0), yarn_name: str = Form('四股牛奶棉'),
                             stitches_per_cm: float = Form(2.4), rows_per_cm: float = Form(2.6)) -> dict[str, Any]:
        try:
            gauge = GaugeConfig(yarn_name=yarn_name, stitches_per_cm=stitches_per_cm, rows_per_cm=rows_per_cm)
            return mesh_slicer.preflight_mesh(await file.read(), file.filename or 'ref.glb', gauge,
                                              target_height_cm=target_height_cm, slice_axis=slice_axis)
        except (ValueError, IndexError, KeyError, ZeroDivisionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/mesh/slice-fit")
    async def slice_mesh_preview(
        file: UploadFile = File(...),
        slice_axis: str = Form("Y"),
        target_height_cm: float = Form(16.0),
        rot_y_deg: float = Form(0.0),
        roi_x_min: float = Form(0.0),
        roi_x_max: float = Form(1.0),
        roi_y_min: float = Form(0.0),
        roi_y_max: float = Form(1.0),
        roi_z_min: float = Form(0.0),
        roi_z_max: float = Form(1.0),
        part_name: str = Form("3D参考壳拟合部件"),
        primary_color: str = Form("奶白色"),
        primary_hex: str = Form("#F5EFE6"),
        closed_start: Optional[bool] = Form(None),
        closed_end: Optional[bool] = Form(None),
        yarn_name: str = Form("四股牛奶棉"),
        stitches_per_cm: float = Form(2.4),
        rows_per_cm: float = Form(2.6),
    ) -> dict[str, Any]:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="上传的 3D 模型文件为空")
        gauge = GaugeConfig(
            yarn_name=yarn_name,
            stitches_per_cm=max(0.6, min(9.0, stitches_per_cm)),
            rows_per_cm=max(0.6, min(9.0, rows_per_cm)),
            target_height_cm=max(3.0, min(90.0, target_height_cm)),
        )
        try:
            res = mesh_slicer.slice_mesh_to_crochet_part(
                data=raw_bytes,
                filename=file.filename or "ref.glb",
                gauge=gauge,
                part_name=part_name,
                slice_axis=slice_axis,
                target_height_cm=target_height_cm,
                rot_y_deg=rot_y_deg,
                roi_x=(roi_x_min, roi_x_max),
                roi_y=(roi_y_min, roi_y_max),
                roi_z=(roi_z_min, roi_z_max),
                primary_color=primary_color,
                primary_hex=primary_hex,
                closed_start=closed_start,
                closed_end=closed_end,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "part": res["part"].model_dump(),
            "lint_passed": res["lint_passed"],
            "lint_errors": res["lint_errors"],
            "lint_warnings": res["lint_warnings"],
            "mesh_stats": res["mesh_stats"],
            "fit_report": res["fit_report"],
        }

    @app.post("/api/orders/{order_id}/fit-mesh")
    async def fit_mesh_into_order(
        order_id: str,
        file: UploadFile = File(...),
        target_part_id: str = Form("__new__"),
        slice_axis: str = Form("Y"),
        target_height_cm: float = Form(0.0),
        rot_y_deg: float = Form(0.0),
        roi_x_min: float = Form(0.0),
        roi_x_max: float = Form(1.0),
        roi_y_min: float = Form(0.0),
        roi_y_max: float = Form(1.0),
        roi_z_min: float = Form(0.0),
        roi_z_max: float = Form(1.0),
        part_name: str = Form(""),
        closed_start: Optional[bool] = Form(None),
        closed_end: Optional[bool] = Form(None),
    ) -> dict[str, Any]:
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="上传的 3D 模型文件为空")

        eff_height = target_height_cm if target_height_cm > 1.0 else spec.gauge.target_height_cm
        existing_idx = next(
            (i for i, p in enumerate(spec.parts) if p.part_id == target_part_id),
            None,
        )
        if existing_idx is not None:
            orig = spec.parts[existing_idx]
            pid = orig.part_id
            pname = part_name.strip() or orig.name
            pcat = orig.category
            pcolor = orig.profile.primary_color
            phex = orig.profile.primary_hex
        else:
            existing_ids = {p.part_id for p in spec.parts}
            seq = 1
            while f"mesh_fit_{seq}" in existing_ids:
                seq += 1
            pid = f"mesh_fit_{seq}"
            pname = part_name.strip() or f"3D切片拟合件 #{seq}"
            pcat = PartCategory.BODY if not spec.parts else PartCategory.FEATURE
            pcolor = spec.brief.color_palette[0].name if spec.brief.color_palette else "奶白色"
            phex = spec.brief.color_palette[0].hex if spec.brief.color_palette else "#F5EFE6"

        try:
            res = mesh_slicer.slice_mesh_to_crochet_part(
                data=raw_bytes,
                filename=file.filename or "ref.glb",
                gauge=spec.gauge,
                part_id=pid,
                part_name=pname,
                category=pcat,
                slice_axis=slice_axis,
                target_height_cm=eff_height,
                rot_y_deg=rot_y_deg,
                roi_x=(roi_x_min, roi_x_max),
                roi_y=(roi_y_min, roi_y_max),
                roi_z=(roi_z_min, roi_z_max),
                primary_color=pcolor,
                primary_hex=phex,
                closed_start=closed_start,
                closed_end=closed_end,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        fitted = res["part"]
        if existing_idx is not None:
            orig = spec.parts[existing_idx]
            fitted.symmetry_pair = orig.symmetry_pair
            fitted.removable = orig.removable
            fitted.quantity = orig.quantity
            fitted.profile.position_3d = orig.profile.position_3d
            spec.parts[existing_idx] = fitted
            action_summary = f"3D 参考壳沿 {slice_axis.upper()} 轴切片拟合更新部件「{fitted.name}」"
        else:
            spec.parts.append(fitted)
            action_summary = f"3D 参考壳沿 {slice_axis.upper()} 轴切片拟合新增部件「{fitted.name}」"

        prev_ai_notes = spec.validation.ai_review_notes if spec.validation else []
        report = linter.validate_pattern(spec)
        report.ai_review_notes = prev_ai_notes
        spec.validation = report
        if spec.stage in (
            WorkflowStage.CREATED,
            WorkflowStage.BRIEF_READY,
            WorkflowStage.PLANNED_AWAITING_GATE1,
        ):
            spec.stage = WorkflowStage.CHECKED_AWAITING_GATE2
        spec.version += 1
        spec.revisions.append(
            RevisionLog(
                version=spec.version,
                stage=spec.stage.value,
                actor="human",
                summary=f"{action_summary}（贴合度 {res['fit_report']['fit_score_pct']:.1f}%，误差 ±{res['fit_report']['mean_radius_error_mm']:.1f}mm）",
                changes=res["fit_report"]["detected_features"],
            )
        )
        spec = pipeline.repo.save_spec(spec, actor="human", summary=action_summary)
        return {
            "spec": spec.model_dump(),
            "fitted_part_id": fitted.part_id,
            "fit_report": res["fit_report"],
            "mesh_stats": res["mesh_stats"],
            "preview_3d": pipeline.get_preview_3d_data(order_id),
        }

    # ------------------------------------------------------------------
    # 3D Preview, Snapshots, Diff, Export & SSE Stream
    # ------------------------------------------------------------------
    @app.get("/api/orders/{order_id}/preview3d")
    async def preview_3d(order_id: str) -> dict[str, Any]:
        try:
            return pipeline.get_preview_3d_data(order_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/orders/{order_id}/snapshots")
    async def list_snapshots(order_id: str) -> dict[str, Any]:
        snaps = pipeline.repo.list_snapshots(order_id)
        return {"order_id": order_id, "snapshots": snaps}

    @app.get("/api/orders/{order_id}/diff")
    async def diff_snapshots(
        order_id: str,
        from_id: int = Query(..., ge=1),
        to_id: int = Query(..., ge=1),
    ) -> dict[str, Any]:
        try:
            return pipeline.compute_version_diff(order_id, from_id, to_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/orders/{order_id}/export")
    async def export_pattern(
        order_id: str,
        edition: str = Query(default="delivery", pattern="^(trial|delivery)$"),
        fmt: str = Query(default="html", pattern="^(md|html)$"),
        download: bool = Query(default=False),
    ):
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        filename = f"{order_id}_{edition}_v{spec.version}.{fmt}"
        headers = (
            {"Content-Disposition": f'attachment; filename="{filename}"'} if download else {}
        )
        if fmt == "md":
            content = exporter.export_markdown(spec, edition=edition)
            return PlainTextResponse(content, media_type="text/markdown; charset=utf-8", headers=headers)
        content = exporter.export_html(spec, edition=edition)
        return HTMLResponse(content, headers=headers)

    @app.get("/api/orders/{order_id}/export-cro3d")
    async def export_order_cro3d(
        order_id: str,
        download: bool = Query(default=True),
    ):
        spec = pipeline.repo.get_spec(order_id)
        if not spec:
            raise HTTPException(status_code=404, detail=f"Order {order_id} not found")
        doc = exporter.export_cro3d(spec)
        filename = f"{order_id}_v{spec.version}.cro3d"
        headers = (
            {"Content-Disposition": f'attachment; filename="{filename}"'} if download else {}
        )
        return PlainTextResponse(
            json.dumps(doc, ensure_ascii=False, indent=2),
            media_type="application/json; charset=utf-8",
            headers=headers,
        )

    @app.get("/api/orders/{order_id}/events")
    async def stream_events(order_id: str):
        queue = event_bus.subscribe(order_id)

        async def _gen():
            try:
                yield f"data: {json.dumps({'event': 'connected', 'order_id': order_id}, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=20.0)
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                event_bus.unsubscribe(order_id, queue)

        return StreamingResponse(_gen(), media_type="text/event-stream")

    # ------------------------------------------------------------------
    # Static Frontend & Workspace Mounting
    # ------------------------------------------------------------------
    if (FRONTEND_DIR / "css").exists():
        app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    if (FRONTEND_DIR / "js").exists():
        app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
    if (FRONTEND_DIR / "vendor").exists():
        app.mount("/vendor", StaticFiles(directory=str(FRONTEND_DIR / "vendor")), name="vendor")
    crochet3d_sdk_dir = settings.crochet_3d_sdk_dir
    if crochet3d_sdk_dir.is_dir():
        app.mount("/crochet3d-sdk", StaticFiles(directory=str(crochet3d_sdk_dir)), name="crochet3d_sdk")
    if pipeline.orders_dir.exists():
        app.mount("/workspace/orders", StaticFiles(directory=str(pipeline.orders_dir)), name="workspace_orders")

    @app.get("/", include_in_schema=False)
    async def serve_index():
        index_file = FRONTEND_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return HTMLResponse("<h1>Crochet Pattern Studio</h1><p>Frontend UI is not built yet.</p>")

    return app


app = create_app()
