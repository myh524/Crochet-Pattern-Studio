"""Parametric Anatomical Doll Studio Engine.

Exposes all anatomical doll parameters (preset, dimensions/gauge, sole & crotch
structure, arm join craft, joined/spiral rounds, and full 4-part contour station
tables), validates edits with clear Chinese diagnostics, and compiles a complete
BlueprintImportRequest using the canonical anatomical builder pipeline.
"""
from __future__ import annotations

import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from backend.app.engines.anatomical_examples import build_anatomical_assembly_steps
from backend.app.engines.anatomical_presets import (
    ANATOMICAL_PRESET_META,
    RECIPES,
    build_anatomical_doll_parts_from_recipe,
)
from backend.app.schemas.dsl import (
    BlueprintImportRequest,
    DesignBrief,
    GaugeConfig,
)

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

PART_STATION_LABELS: dict[str, str] = {
    "leg": "腿部 (leg)",
    "body": "躯干 (body)",
    "arm": "手臂 (arm)",
    "head": "头部 (head)",
}

SKIN_SWATCHES: list[dict[str, str]] = [
    {"name": "奶油肤色", "hex": "#FBE3CE"},
    {"name": "象牙白肌", "hex": "#FDF0E4"},
    {"name": "蜜桃粉肤", "hex": "#F8D5C4"},
    {"name": "暖杏自然肤", "hex": "#EFC7A4"},
    {"name": "焦糖小麦肌", "hex": "#D49B72"},
]

PARAM_SCHEMA: list[dict[str, Any]] = [
    # 1. 基础与尺寸
    {
        "key": "base_preset_id",
        "group": "basic",
        "label": "预设起点",
        "unit": "",
        "type": "enum",
        "description": "以此解剖素体预设为初始参数模板，可自由修改全部参数。",
        "recommended": "16cm / 18cm / 25cm",
        "options": [
            {"value": pid, "label": meta["label"]}
            for pid, meta in ANATOMICAL_PRESET_META.items()
        ],
    },
    {
        "key": "title",
        "group": "basic",
        "label": "自定义素体名称",
        "unit": "",
        "type": "string",
        "description": "生成到工单列表的素体标题，便于区分不同试调版本。",
        "recommended": "1~40 字",
    },
    {
        "key": "skin_color",
        "group": "basic",
        "label": "肤色名称",
        "unit": "",
        "type": "string",
        "description": "图解材料表与部件说明中显示的线材颜色名称。",
        "recommended": "奶油肤色 / 蜜桃粉肤等",
    },
    {
        "key": "skin_hex",
        "group": "basic",
        "label": "肤色色号",
        "unit": "HEX",
        "type": "color",
        "description": "用于 3D 预览与图解色卡展示的十六进制颜色。",
        "recommended": "#FBE3CE",
    },
    {
        "key": "target_height_cm",
        "group": "basic",
        "label": "目标身高",
        "unit": "cm",
        "type": "number",
        "min": 6.0,
        "max": 60.0,
        "step": 0.5,
        "description": "期望成品素体站立高度；开启自动针密时据此反推针行密度。",
        "recommended": "12 ~ 30 cm",
    },
    {
        "key": "auto_gauge",
        "group": "basic",
        "label": "自动反推针密",
        "unit": "",
        "type": "boolean",
        "description": "开启后自动按 (腿+躯干+头总圈数) / 目标身高 计算行密与针密。",
        "recommended": "默认开启",
    },
    {
        "key": "rows_per_cm",
        "group": "basic",
        "label": "纵向行密 (rows_per_cm)",
        "unit": "行/cm",
        "type": "number",
        "min": 0.6,
        "max": 9.5,
        "step": 0.05,
        "description": "每厘米高度对应的钩织圈数；关闭自动针密后可手动微调。",
        "recommended": "2.0 ~ 4.2 行/cm",
    },
    {
        "key": "stitches_per_cm",
        "group": "basic",
        "label": "横向针密 (stitches_per_cm)",
        "unit": "针/cm",
        "type": "number",
        "min": 0.6,
        "max": 9.5,
        "step": 0.05,
        "description": "每厘米宽度对应的短针数；通常约为纵向行密的 0.92 倍。",
        "recommended": "1.8 ~ 3.8 针/cm",
    },
    {
        "key": "joined_rounds",
        "group": "basic",
        "label": "引拔齐平 (joined_rounds)",
        "unit": "",
        "type": "boolean",
        "description": "开启为每圈引拔+起立针齐平模式；关闭切换为连续螺旋钩织模式。",
        "recommended": "默认开启（齐平）",
    },
    # 2. 结构与接臂工艺
    {
        "key": "chain",
        "group": "structure",
        "label": "脚底锁针起针数 (chain)",
        "unit": "CH",
        "type": "integer",
        "min": 2,
        "max": 16,
        "step": 1,
        "description": "椭圆足底起针的锁针数，越大脚掌越长。",
        "recommended": "4 ~ 7 CH",
    },
    {
        "key": "sole_aspect_ratio",
        "group": "structure",
        "label": "椭圆足底长宽比",
        "unit": "倍",
        "type": "number",
        "min": 1.0,
        "max": 2.8,
        "step": 0.05,
        "description": "控制足底椭圆前后长与左右宽的比例，1.0 接近正圆。",
        "recommended": "1.45 ~ 1.85",
    },
    {
        "key": "bridge",
        "group": "structure",
        "label": "裆桥锁针数 (bridge)",
        "unit": "CH",
        "type": "integer",
        "min": 0,
        "max": 10,
        "step": 1,
        "description": "双腿连钩躯干时中间架起的裆桥锁针数，影响双腿间距与臀围。",
        "recommended": "1 ~ 4 CH",
    },
    {
        "key": "auto_sync_body_r1",
        "group": "structure",
        "label": "自动同步躯干首圈",
        "unit": "",
        "type": "boolean",
        "description": "开启后自动保持 body.R1 = 2×腿末圈 + 2×裆桥，确保合圈针数守恒。",
        "recommended": "默认开启",
    },
    {
        "key": "auto_sync_shoulder",
        "group": "structure",
        "label": "自动同步肩部控制点",
        "unit": "",
        "type": "boolean",
        "description": "开启后在压扁并钩与绕臂袖笼间切换时，自动移除残留绕臂突增峰点或按 M-2k+2(N-k) 适配肩部下一圈。",
        "recommended": "默认开启",
    },
    {
        "key": "shoulder",
        "group": "structure",
        "label": "接臂躯干圈号 (shoulder)",
        "unit": "圈",
        "type": "integer",
        "min": 2,
        "max": 80,
        "step": 1,
        "description": "左右手臂接入躯干的所在圈号；绕臂袖笼模式下须小于躯干末圈。",
        "recommended": "躯干总圈数的 70%~82%",
    },
    {
        "key": "style",
        "group": "structure",
        "label": "接臂工艺 (style)",
        "unit": "",
        "type": "enum",
        "description": "压扁并钩穿过手臂双层（躯干针数不变）；绕臂袖笼在下一圈绕外臂过渡更自然。",
        "recommended": "flat_double / sleeve_wrap",
        "options": [
            {"value": "flat_double", "label": "flat_double · 压扁并钩"},
            {"value": "sleeve_wrap", "label": "sleeve_wrap · 绕臂袖笼"},
        ],
    },
    {
        "key": "k",
        "group": "structure",
        "label": "腋下并钩针数 (k)",
        "unit": "针",
        "type": "integer",
        "min": 1,
        "max": 12,
        "step": 1,
        "description": "单侧手臂与躯干并钩的针数；压扁模式不超过臂末圈一半，绕臂模式小于臂末圈。",
        "recommended": "2 ~ 4 针",
    },
    # 3. 4大部位轮廓控制点表
    {
        "key": "leg",
        "group": "contours",
        "label": "腿部轮廓控制点 (leg)",
        "unit": "[圈号, 针数]",
        "type": "stations",
        "description": "从脚底 R1 到大腿末圈的轮廓控制点，决定足底、脚踝、小腿肚与大腿围。",
        "recommended": "至少 2 个点，圈号严格递增",
    },
    {
        "key": "body",
        "group": "contours",
        "label": "躯干轮廓控制点 (body)",
        "unit": "[圈号, 针数]",
        "type": "stations",
        "description": "从双腿合圈 R1 到颈口的轮廓控制点，决定臀围、腰线、胸围、肩宽与颈口。",
        "recommended": "至少 2 个点，圈号严格递增",
    },
    {
        "key": "arm",
        "group": "contours",
        "label": "手臂轮廓控制点 (arm)",
        "unit": "[圈号, 针数]",
        "type": "stations",
        "description": "从手掌 R1 到上臂末圈的轮廓控制点，决定手掌、手腕与上臂围。",
        "recommended": "至少 2 个点，圈号严格递增",
    },
    {
        "key": "head",
        "group": "contours",
        "label": "头部轮廓控制点 (head)",
        "unit": "[圈号, 针数]",
        "type": "stations",
        "description": "从头顶 R1 到下颌/颈接口的轮廓控制点，决定头围、鼓腮与收颌曲线。",
        "recommended": "至少 2 个点，圈号严格递增",
    },
]


class DollParamValidationError(ValueError):
    """Structured parameter validation error with clear Chinese feedback."""

    def __init__(self, message: str, field: Optional[str] = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class DollParamStudioParams(BaseModel):
    base_preset_id: str = Field(default="anime_slim_18cm")
    title: str = Field(default="自定义参数素体")
    skin_color: str = Field(default="奶油肤色")
    skin_hex: str = Field(default="#FBE3CE")

    target_height_cm: float = Field(default=18.0)
    auto_gauge: bool = Field(default=True)
    rows_per_cm: Optional[float] = Field(default=None)
    stitches_per_cm: Optional[float] = Field(default=None)

    chain: int = Field(default=5)
    sole_aspect_ratio: float = Field(default=1.65)
    bridge: int = Field(default=1)
    shoulder: int = Field(default=18)
    style: Literal["flat_double", "sleeve_wrap"] = Field(default="sleeve_wrap")
    k: int = Field(default=3)
    tilt_deg: Optional[float] = Field(default=None)
    joined_rounds: bool = Field(default=True)
    auto_sync_body_r1: bool = Field(default=True)
    auto_sync_shoulder: bool = Field(default=True)

    leg: list[list[int]]
    body: list[list[int]]
    arm: list[list[int]]
    head: list[list[int]]


class DollParamStudioGenerateRequest(DollParamStudioParams):
    order_id: Optional[str] = Field(default=None, description="可选：原地迭代更新的目标工单 ID")
    in_place: bool = Field(default=True, description="提供 order_id 时是否原地更新同一工单")


def recommended_arm_join_k(arm_end_stitches: int, style: str) -> int:
    """Compute generic recommended underarm join stitch count k from arm rim N and join style."""
    n = max(4, int(arm_end_stitches))
    if style == "flat_double":
        return max(2, n // 2)
    return max(2, min(n - 2, round(n * 0.3)))


def _interp_station_stitches(stations: list[tuple[int, int]], round_num: int) -> int:
    """Linearly interpolate target stitches at `round_num` from sorted (round, stitches) stations."""
    if not stations:
        return 0
    if round_num <= stations[0][0]:
        return stations[0][1]
    if round_num >= stations[-1][0]:
        return stations[-1][1]
    for i in range(len(stations) - 1):
        r0, s0 = stations[i]
        r1, s1 = stations[i + 1]
        if r0 == round_num:
            return s0
        if r1 == round_num:
            return s1
        if r0 < round_num < r1:
            t = (round_num - r0) / float(r1 - r0)
            return int(round(s0 + (s1 - s0) * t))
    return stations[-1][1]


def sync_shoulder_stations_for_style(
    body: list[tuple[int, int]],
    *,
    shoulder: int,
    arm_end_st: int,
    style: str,
    k: int,
) -> tuple[list[tuple[int, int]], list[str]]:
    """Apply generic topological shoulder-station sync for flat_double <-> sleeve_wrap."""
    updated = list(body)
    notices: list[str] = []
    r_wrap = shoulder + 1

    if style == "flat_double":
        idx = next((i for i, (r, _) in enumerate(updated) if r == r_wrap), None)
        if idx is not None and 0 < idx < len(updated) - 1:
            m_shoulder = _interp_station_stitches(updated, shoulder)
            s_wrap = updated[idx][1]
            s_next = updated[idx + 1][1]
            if s_wrap > m_shoulder and s_wrap > s_next:
                updated.pop(idx)
                notices.append(
                    f"已自动移除压扁并钩模式下躯干 R{r_wrap} 的残留绕臂突增峰点（{s_wrap} 针），恢复肩部自然平顺收针过渡。"
                )
    elif style == "sleeve_wrap" and r_wrap < updated[-1][0]:
        m_shoulder = _interp_station_stitches(updated, shoulder)
        merged_in = m_shoulder + 2 * (arm_end_st - 2 * k)
        idx = next((i for i, (r, _) in enumerate(updated) if r == r_wrap), None)
        curr_wrap = updated[idx][1] if idx is not None else _interp_station_stitches(updated, r_wrap)
        needs_adapt = (
            idx is None
            or curr_wrap < m_shoulder
            or curr_wrap < (merged_in + 1) // 2
            or curr_wrap > merged_in * 2
        )
        if merged_in >= 4 and curr_wrap != merged_in and needs_adapt:
            if idx is not None:
                updated[idx] = (r_wrap, merged_in)
            else:
                updated.append((r_wrap, merged_in))
                updated.sort(key=lambda pair: pair[0])
            notices.append(
                f"已自动按绕臂公式 M-2k+2(N-k) 适配躯干 R{r_wrap} 为 {merged_in} 针（肩位 M={m_shoulder}、臂末 N={arm_end_st}、并钩 k={k}）。"
            )
    return updated, notices


def adapt_params_for_arm_style(
    params: dict[str, Any],
    new_style: Literal["flat_double", "sleeve_wrap"],
) -> tuple[dict[str, Any], list[str]]:
    """Switch arm join style on a parameter dict using generic k and shoulder-station rules."""
    import copy

    out = copy.deepcopy(params)
    out["style"] = new_style
    arm = [(int(r), int(n)) for r, n in out["arm"]]
    body = [(int(r), int(n)) for r, n in out["body"]]
    arm_end_st = arm[-1][1]
    new_k = recommended_arm_join_k(arm_end_st, new_style)
    notices: list[str] = []
    if int(out.get("k", new_k)) != new_k:
        old_k = out.get("k")
        out["k"] = new_k
        notices.append(f"已按 {new_style} 工艺自动同步并钩针数 k：{old_k} → {new_k}（臂末 {arm_end_st} 针）。")
    shoulder = int(out["shoulder"])
    if new_style == "sleeve_wrap" and shoulder >= body[-1][0]:
        shoulder = max(2, body[-1][0] - 1)
        out["shoulder"] = shoulder
    if out.get("auto_sync_shoulder", True):
        synced_body, shoulder_notices = sync_shoulder_stations_for_style(
            body,
            shoulder=shoulder,
            arm_end_st=arm_end_st,
            style=new_style,
            k=int(out["k"]),
        )
        out["body"] = [[r, n] for r, n in synced_body]
        notices.extend(shoulder_notices)
    return out, notices


def _compute_auto_gauge(
    leg: list[tuple[int, int]],
    body: list[tuple[int, int]],
    head: list[tuple[int, int]],
    target_height_cm: float,
) -> tuple[float, float]:
    total_height_rounds = leg[-1][0] + body[-1][0] + head[-1][0]
    rows_per_cm = round(total_height_rounds / target_height_cm, 3)
    stitches_per_cm = round(rows_per_cm * 0.92, 3)
    return rows_per_cm, stitches_per_cm


def get_preset_param_payload(preset_id: str) -> dict[str, Any]:
    if preset_id not in RECIPES or preset_id not in ANATOMICAL_PRESET_META:
        raise KeyError(f"未知素体预设: {preset_id}")
    meta = ANATOMICAL_PRESET_META[preset_id]
    cfg = RECIPES[preset_id]
    rows_per_cm, stitches_per_cm = _compute_auto_gauge(
        cfg["leg"], cfg["body"], cfg["head"], float(meta["target_height_cm"])
    )
    return {
        "base_preset_id": preset_id,
        "title": f"{meta['label']} · 参数调校",
        "skin_color": "奶油肤色",
        "skin_hex": "#FBE3CE",
        "target_height_cm": float(meta["target_height_cm"]),
        "auto_gauge": True,
        "rows_per_cm": rows_per_cm,
        "stitches_per_cm": stitches_per_cm,
        "chain": int(cfg["chain"]),
        "sole_aspect_ratio": 1.65,
        "bridge": int(cfg["bridge"]),
        "shoulder": int(cfg["shoulder"]),
        "style": str(cfg["style"]),
        "k": int(cfg["k"]),
        "joined_rounds": True,
        "auto_sync_body_r1": True,
        "auto_sync_shoulder": True,
        "leg": [[int(r), int(n)] for r, n in cfg["leg"]],
        "body": [[int(r), int(n)] for r, n in cfg["body"]],
        "arm": [[int(r), int(n)] for r, n in cfg["arm"]],
        "head": [[int(r), int(n)] for r, n in cfg["head"]],
    }


def list_studio_presets() -> dict[str, Any]:
    presets = []
    for pid, meta in ANATOMICAL_PRESET_META.items():
        presets.append(
            {
                "id": pid,
                "label": meta["label"],
                "target_height_cm": meta["target_height_cm"],
                "head_body_ratio": meta["head_body_ratio"],
                "highlights": meta["highlights"],
                "params": get_preset_param_payload(pid),
            }
        )
    return {
        "presets": presets,
        "schema": PARAM_SCHEMA,
        "skin_swatches": SKIN_SWATCHES,
    }


def _validate_stations(part_key: str, raw_stations: list[list[int]]) -> list[tuple[int, int]]:
    label = PART_STATION_LABELS.get(part_key, part_key)
    if not raw_stations or len(raw_stations) < 2:
        raise DollParamValidationError(
            f"{label} 至少需要 2 个轮廓控制点（起始圈与末圈）。", field=part_key
        )
    parsed: list[tuple[int, int]] = []
    prev_r = 0
    for idx, item in enumerate(raw_stations, 1):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise DollParamValidationError(
                f"{label} 第 {idx} 行控制点格式错误，须为 [圈号, 目标针数]。", field=part_key
            )
        r_raw, n_raw = item
        if isinstance(r_raw, bool) or isinstance(n_raw, bool):
            raise DollParamValidationError(
                f"{label} 第 {idx} 行控制点圈号与针数必须为整数。", field=part_key
            )
        try:
            r = int(r_raw)
            n = int(n_raw)
        except (TypeError, ValueError) as exc:
            raise DollParamValidationError(
                f"{label} 第 {idx} 行控制点圈号与针数必须为整数。", field=part_key
            ) from exc
        if r != r_raw or n != n_raw:
            raise DollParamValidationError(
                f"{label} 第 {idx} 行控制点圈号与针数必须为整数。", field=part_key
            )
        if r < 1 or r > 200:
            raise DollParamValidationError(
                f"{label} 第 {idx} 行圈号 {r} 超出有效范围（1~200）。", field=part_key
            )
        if idx == 1 and r != 1:
            raise DollParamValidationError(
                f"{label} 第 1 个控制点必须从第 1 圈 (R1) 开始，当前为 R{r}。", field=part_key
            )
        if r <= prev_r:
            raise DollParamValidationError(
                f"{label} 控制点圈号必须严格递增（第 {idx} 行 R{r} <= 前一行 R{prev_r}）。",
                field=part_key,
            )
        if n < 4 or n > 200:
            raise DollParamValidationError(
                f"{label} R{r} 目标针数 {n} 超出有效范围（须 ≥ 4 且 ≤ 200）。",
                field=part_key,
            )
        parsed.append((r, n))
        prev_r = r
    return parsed


def build_custom_anatomical_request(
    params: DollParamStudioParams | dict[str, Any],
    *,
    order_id: Optional[str] = None,
) -> tuple[BlueprintImportRequest, dict[str, Any], list[str]]:
    """Validate full parametric doll inputs and compile a BlueprintImportRequest."""
    model = params if isinstance(params, DollParamStudioParams) else DollParamStudioParams.model_validate(params)
    notices: list[str] = []

    if model.base_preset_id not in RECIPES:
        raise DollParamValidationError(
            f"未知预设起点 base_preset_id='{model.base_preset_id}'，可选值为：{', '.join(RECIPES.keys())}。",
            field="base_preset_id",
        )

    title = (model.title or "").strip()
    if not title:
        raise DollParamValidationError("自定义素体名称不能为空。", field="title")
    if len(title) > 120:
        raise DollParamValidationError("自定义素体名称不能超过 120 个字符。", field="title")

    skin_color = (model.skin_color or "").strip() or "奶油肤色"
    skin_hex = (model.skin_hex or "").strip()
    if not _HEX_RE.match(skin_hex):
        raise DollParamValidationError(
            f"肤色色号 '{skin_hex}' 格式无效，请使用 #RRGGBB（例如 #FBE3CE）。",
            field="skin_hex",
        )

    if not (4.0 <= model.target_height_cm <= 80.0):
        raise DollParamValidationError(
            f"目标身高 {model.target_height_cm}cm 超出允许范围（4.0 ~ 80.0 cm）。",
            field="target_height_cm",
        )
    if not (2 <= model.chain <= 20):
        raise DollParamValidationError(
            f"脚底锁针起针数 chain={model.chain} 超出允许范围（2 ~ 20 CH）。",
            field="chain",
        )
    if not (1.0 <= model.sole_aspect_ratio <= 3.0):
        raise DollParamValidationError(
            f"椭圆足底长宽比 sole_aspect_ratio={model.sole_aspect_ratio} 超出允许范围（1.0 ~ 3.0）。",
            field="sole_aspect_ratio",
        )
    if not (0 <= model.bridge <= 12):
        raise DollParamValidationError(
            f"裆桥锁针数 bridge={model.bridge} 超出允许范围（0 ~ 12 CH）。",
            field="bridge",
        )
    if model.tilt_deg is not None and not (-120.0 <= model.tilt_deg <= 30.0):
        raise DollParamValidationError(
            f"手臂下垂角度 tilt_deg={model.tilt_deg}° 超出允许范围（-120° ~ 30°）。",
            field="tilt_deg",
        )

    leg = _validate_stations("leg", model.leg)
    body = _validate_stations("body", model.body)
    arm = _validate_stations("arm", model.arm)
    head = _validate_stations("head", model.head)

    # Sync or validate crotch-bridge stitch conservation: body.R1 = 2 * leg_end + 2 * bridge
    expected_body_r1 = 2 * leg[-1][1] + 2 * model.bridge
    if model.auto_sync_body_r1:
        if body[0][1] != expected_body_r1:
            old_r1 = body[0][1]
            body[0] = (body[0][0], expected_body_r1)
            notices.append(
                f"已自动同步躯干 R1 针数：{old_r1} → {expected_body_r1}（= 2×腿末圈 {leg[-1][1]} + 2×裆桥 {model.bridge}）"
            )
    else:
        diff = body[0][1] - expected_body_r1
        if diff != 0:
            notices.append(
                f"合圈针数差异提示：躯干 R1 当前为 {body[0][1]} 针，而 2×腿末圈({leg[-1][1]}) + 2×裆桥({model.bridge}) = {expected_body_r1} 针（相差 {diff:+d} 针）。"
            )

    # Validate shoulder round range against body rounds
    body_total_rounds = body[-1][0]
    if model.style == "sleeve_wrap":
        if not (2 <= model.shoulder <= body_total_rounds - 1):
            raise DollParamValidationError(
                f"绕臂袖笼模式下，接臂圈号 shoulder={model.shoulder} 须在 2 ~ {body_total_rounds - 1} 之间（需保留下一圈 R{model.shoulder + 1} 绕过外臂）。",
                field="shoulder",
            )
    else:
        if not (2 <= model.shoulder <= body_total_rounds):
            raise DollParamValidationError(
                f"接臂圈号 shoulder={model.shoulder} 超出躯干有效圈范围（2 ~ {body_total_rounds}）。",
                field="shoulder",
            )

    # Validate arm join stitch count k against arm end stitches
    arm_end_st = arm[-1][1]
    if model.k < 1:
        raise DollParamValidationError("腋下并钩针数 k 须为 ≥ 1 的整数。", field="k")
    if model.style == "sleeve_wrap":
        if model.k >= arm_end_st:
            raise DollParamValidationError(
                f"绕臂袖笼模式下，腋下并钩针数 k={model.k} 必须严格小于手臂末圈针数（当前为 {arm_end_st} 针）。",
                field="k",
            )
    else:
        max_flat_k = arm_end_st // 2
        if model.k > max_flat_k:
            raise DollParamValidationError(
                f"压扁并钩 (flat_double) 模式下，腋下并钩针数 k={model.k} 不能超过手臂末圈针数的一半（当前臂末圈 {arm_end_st} 针，最多并钩 {max_flat_k} 针）。",
                field="k",
            )
        rec_flat_k = recommended_arm_join_k(arm_end_st, "flat_double")
        if model.k < rec_flat_k:
            notices.append(
                f"接臂提示：压扁并钩 (flat_double) 会将手臂末圈 {arm_end_st} 针对折为 {max_flat_k} 针宽，"
                f"当前 k={model.k} 偏小（易留出未闭合悬空开口），建议设为 k={rec_flat_k}。"
            )

    # Generic topological shoulder station synchronization (flat_double <-> sleeve_wrap)
    if model.auto_sync_shoulder:
        body, shoulder_notices = sync_shoulder_stations_for_style(
            body,
            shoulder=int(model.shoulder),
            arm_end_st=arm_end_st,
            style=model.style,
            k=int(model.k),
        )
        notices.extend(shoulder_notices)

    # Compute or validate gauge
    if model.auto_gauge:
        rows_per_cm, stitches_per_cm = _compute_auto_gauge(
            leg, body, head, float(model.target_height_cm)
        )
        if not (0.5 < rows_per_cm <= 10.0) or not (0.5 < stitches_per_cm <= 10.0):
            total_h_rounds = leg[-1][0] + body[-1][0] + head[-1][0]
            raise DollParamValidationError(
                f"当前总高度圈数 ({total_h_rounds} 圈) 与目标身高 ({model.target_height_cm}cm) 推算出的针密为 "
                f"{rows_per_cm} 行/cm × {stitches_per_cm} 针/cm，超出有效线材密度范围 (0.5~10.0)；"
                "请调整目标身高、增减部位圈数，或关闭自动针密后手动输入。",
                field="target_height_cm",
            )
    else:
        if model.rows_per_cm is None or model.stitches_per_cm is None:
            raise DollParamValidationError(
                "关闭自动反推针密后，必须同时填写纵向行密 (rows_per_cm) 与横向针密 (stitches_per_cm)。",
                field="rows_per_cm",
            )
        rows_per_cm = round(float(model.rows_per_cm), 3)
        stitches_per_cm = round(float(model.stitches_per_cm), 3)
        if not (0.5 < rows_per_cm <= 10.0):
            raise DollParamValidationError(
                f"纵向行密 rows_per_cm={rows_per_cm} 超出允许范围（0.5 < 值 ≤ 10.0）。",
                field="rows_per_cm",
            )
        if not (0.5 < stitches_per_cm <= 10.0):
            raise DollParamValidationError(
                f"横向针密 stitches_per_cm={stitches_per_cm} 超出允许范围（0.5 < 值 ≤ 10.0）。",
                field="stitches_per_cm",
            )

    gauge = GaugeConfig(
        target_height_cm=round(float(model.target_height_cm), 2),
        rows_per_cm=rows_per_cm,
        stitches_per_cm=stitches_per_cm,
    )

    recipe_cfg: dict[str, Any] = {
        "chain": int(model.chain),
        "bridge": int(model.bridge),
        "leg": leg,
        "body": body,
        "arm": arm,
        "head": head,
        "shoulder": int(model.shoulder),
        "style": model.style,
        "k": int(model.k),
    }

    try:
        parts = build_anatomical_doll_parts_from_recipe(
            recipe_cfg,
            gauge=gauge,
            skin_color=skin_color,
            skin_hex=skin_hex,
            sole_aspect_ratio=float(model.sole_aspect_ratio),
            joined_rounds=bool(model.joined_rounds),
        )
    except ValueError as exc:
        err_msg = str(exc)
        if "Sleeve wrap exceeds the available underarm stitches" in err_msg:
            raise DollParamValidationError(
                f"绕臂袖笼接入失败：双臂并钩总针数 (2×{model.k}={2 * model.k}) 超过躯干肩位 R{model.shoulder} 的可用针数，或 k ≥ 手臂末圈针数，请调小 k 或增加躯干肩部针数。",
                field="k",
            ) from exc
        if "Sleeve wrap round cannot conserve stitches" in err_msg:
            raise DollParamValidationError(
                f"绕臂袖笼接入失败：躯干 R{model.shoulder + 1} 无法实现针数守恒（肩位并入外臂后的合并输入针数与 R{model.shoulder + 1} 目标针数差幅过大），请调近躯干 R{model.shoulder + 1} 针数、调整 k 或切换为压扁并钩 (flat_double)。",
                field="body",
            ) from exc
        raise DollParamValidationError(f"针法生成失败：{err_msg}") from exc

    by_id = {p.part_id: p for p in parts}
    shoulder_round_spec = next(
        (r for r in by_id["body"].rounds if r.round_num == model.shoulder), None
    )
    if shoulder_round_spec and 2 * model.k > shoulder_round_spec.stitches_out:
        raise DollParamValidationError(
            f"双臂腋下并钩总针数 (2×{model.k}={2 * model.k}) 超过躯干 R{model.shoulder} 的总针数 ({shoulder_round_spec.stitches_out})，请调小 k 或增加躯干肩位针数。",
            field="k",
        )

    assembly = build_anatomical_assembly_steps(
        parts,
        shoulder=int(model.shoulder),
        style=model.style,
        k=int(model.k),
        tilt_deg=float(model.tilt_deg) if model.tilt_deg is not None else None,
    )

    meta = ANATOMICAL_PRESET_META[model.base_preset_id]
    head_r = head[-1][0]
    body_leg_r = leg[-1][0] + body[-1][0]
    est_ratio = f"1 : {round(body_leg_r / max(1, head_r), 2)}"
    est_height = round((leg[-1][0] + body[-1][0] + head[-1][0]) / rows_per_cm, 1)
    tilt_desc = f" / 倾角 {model.tilt_deg}°" if model.tilt_deg is not None else ""

    req = BlueprintImportRequest(
        order_id=order_id,
        gauge=gauge,
        brief=DesignBrief(
            title=title,
            raw_description=(
                f"素体参数工坊自定义生成（基于 {meta['label']}）："
                f"目标身高 {gauge.target_height_cm}cm，针密 {stitches_per_cm}针×{rows_per_cm}行/cm，"
                f"足底 {model.chain}CH（长宽比 {model.sole_aspect_ratio}），裆桥 {model.bridge}CH，"
                f"接臂 R{model.shoulder} / {model.style} / k={model.k}{tilt_desc}，"
                f"{'引拔齐平' if model.joined_rounds else '连续螺旋'}。"
            ),
            appearance_summary=(
                f"目标 {gauge.target_height_cm}cm（按当前针密估算约 {est_height}cm），"
                f"头身圈数比 {est_ratio}，肤色 {skin_color}({skin_hex})。"
            ),
        ),
        parts=parts,
        assembly=assembly,
        regenerate_rounds=False,
        auto_fix_lint=False,
        actor="doll_param_studio",
        summary=f"素体参数工坊生成：{title}",
        base_preset_id=model.base_preset_id,
    )

    effective_params: dict[str, Any] = {
        "base_preset_id": model.base_preset_id,
        "title": title,
        "skin_color": skin_color,
        "skin_hex": skin_hex,
        "target_height_cm": gauge.target_height_cm,
        "auto_gauge": bool(model.auto_gauge),
        "rows_per_cm": rows_per_cm,
        "stitches_per_cm": stitches_per_cm,
        "chain": int(model.chain),
        "sole_aspect_ratio": round(float(model.sole_aspect_ratio), 3),
        "bridge": int(model.bridge),
        "shoulder": int(model.shoulder),
        "style": model.style,
        "k": int(model.k),
        "joined_rounds": bool(model.joined_rounds),
        "auto_sync_body_r1": bool(model.auto_sync_body_r1),
        "auto_sync_shoulder": bool(model.auto_sync_shoulder),
        "leg": [[r, n] for r, n in leg],
        "body": [[r, n] for r, n in body],
        "arm": [[r, n] for r, n in arm],
        "head": [[r, n] for r, n in head],
    }
    if model.tilt_deg is not None:
        effective_params["tilt_deg"] = round(float(model.tilt_deg), 1)

    return req, effective_params, notices
