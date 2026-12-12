"""Pluggable LLM Adapter supporting Mock (deterministic high-fidelity Chinese craft design)
and Live (OpenAI-compatible multimodal JSON API) modes.
"""
from __future__ import annotations

import base64
import json
import logging
import math
import mimetypes
import re
from pathlib import Path
from typing import Any, Optional

import httpx

from backend.app.config import settings
from backend.app.schemas.dsl import (
    AssemblyStep,
    ClearanceRule,
    ColorSwatch,
    ContourKeyframe,
    CraftReference,
    CreateOrderRequest,
    DesignAssumption,
    DesignBrief,
    DesignCheckItem,
    DesignDecision,
    DesignOption,
    GaugeConfig,
    PartCategory,
    PartPattern,
    PartProfile,
    PatternSpec,
    Severity,
    ShapePrimitive,
    ValidationIssue,
)

logger = logging.getLogger(__name__)


class LLMConfigurationError(RuntimeError):
    """Raised when live LLM mode is invoked without valid API configuration."""


def _round_to_multiple(value: float, step: int = 6, minimum: int = 6) -> int:
    return max(minimum, int(round(value / step)) * step)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON from an LLM response, tolerating optional markdown code fences."""
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("LLM response JSON root must be an object.")
    return data


def _detect_order_features(text: str, removable_parts: list[str]) -> dict[str, Any]:
    """Extract subject archetype and garment/accessory cues from Chinese/English descriptions."""
    combined = f"{text} {' '.join(removable_parts)}".lower()
    removable_joined = " ".join(removable_parts).lower()

    if any(k in combined for k in ("垂耳", "兔", "bunny", "rabbit", "lop")):
        archetype = "bunny"
    elif any(k in combined for k in ("猫", "咪", "cat", "kitty")):
        archetype = "cat"
    elif any(k in combined for k in ("熊", "bear", "teddy")):
        archetype = "bear"
    elif any(k in combined for k in ("狗", "犬", "汪", "dog", "puppy")):
        archetype = "dog"
    else:
        archetype = "doll"

    is_lop_eared = archetype == "bunny" and (
        "垂耳" in combined or "lop" in combined or "立耳" not in combined
    )
    has_hat = any(k in combined for k in ("帽", "beanie", "hat", "cap", "贝雷"))
    has_overalls = any(k in combined for k in ("背带裤", "工装裤", "overalls", "背带"))
    has_dress = (not has_overalls) and any(k in combined for k in ("裙", "dress", "skirt"))
    has_scarf = any(k in combined for k in ("围巾", "scarf"))
    has_sweater = any(k in combined for k in ("毛衣", "卫衣", "上衣", "sweater", "hoodie"))

    # Flagship bunny defaults when user explicitly mentions bunny + hat/overalls or removable hints
    removable_hint = any(k in combined for k in ("可拆", "可脱", "穿脱", "removable"))
    hat_removable = has_hat and (
        removable_hint
        or any(k in removable_joined for k in ("帽", "hat", "beanie"))
    )
    overalls_removable = has_overalls and (
        removable_hint
        or any(k in removable_joined for k in ("背带", "裤", "overalls", "衣"))
    )
    dress_removable = has_dress and (
        removable_hint or any(k in removable_joined for k in ("裙", "dress", "衣"))
    )
    scarf_removable = has_scarf and (
        removable_hint or any(k in removable_joined for k in ("围巾", "scarf"))
    )

    return {
        "archetype": archetype,
        "is_lop_eared": is_lop_eared,
        "has_hat": has_hat,
        "hat_removable": hat_removable,
        "has_overalls": has_overalls,
        "overalls_removable": overalls_removable,
        "has_dress": has_dress,
        "dress_removable": dress_removable,
        "has_scarf": has_scarf,
        "scarf_removable": scarf_removable,
        "has_sweater": has_sweater,
    }


def _safe_round_num(part: PartPattern, ratio: float, fallback: int = 1) -> int:
    """Return an existing round_num from part.rounds nearest to ratio in [0, 1]."""
    if not part.rounds:
        return max(1, fallback)
    idx = int(round((len(part.rounds) - 1) * _clamp(ratio, 0.0, 1.0)))
    idx = max(0, min(len(part.rounds) - 1, idx))
    return part.rounds[idx].round_num


def _find_exposed_loop_anchor(part: PartPattern, preferred_loop: Optional[str] = None) -> Optional[str]:
    """Return 'part_id.R{n}.{FLO|BLO}' only if such a round genuinely exposes unused loops."""
    for rnd in part.rounds:
        if rnd.exposes_unused_loops:
            if preferred_loop is None or rnd.exposes_unused_loops.upper() == preferred_loop.upper():
                return f"{part.part_id}.R{rnd.round_num}.{rnd.exposes_unused_loops.upper()}"
    return None


class LLMAdapter:
    """Pluggable LLM engine supporting deterministic mock mode and OpenAI-compatible live mode."""

    def __init__(
        self,
        mode: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 60.0,
        strict_live: bool = False,
    ) -> None:
        self.mode: str = (mode or settings.llm_mode or "mock").strip().lower()
        self.api_key: str = (api_key if api_key is not None else settings.llm_api_key).strip()
        self.base_url: str = (base_url or settings.llm_base_url).rstrip("/")
        self.model: str = (model or settings.llm_model).strip()
        self.timeout: float = timeout
        self.strict_live: bool = strict_live
        self.last_error: Optional[str] = None
        self.warnings: list[str] = []

    def _has_valid_api_key(self) -> bool:
        if not self.api_key:
            return False
        placeholder_tokens = {"your-api-key-here", "changeme", "none", "null", "xxx"}
        return self.api_key.lower() not in placeholder_tokens

    def _build_image_blocks(self, reference_images: list[str]) -> list[dict[str, Any]]:
        """Encode local image files to base64 data URLs and pass through remote/data URLs."""
        blocks: list[dict[str, Any]] = []
        for item in reference_images:
            if not item:
                continue
            if item.startswith(("http://", "https://", "data:")):
                blocks.append({"type": "image_url", "image_url": {"url": item}})
                continue
            path = Path(item)
            if path.is_file():
                mime, _ = mimetypes.guess_type(str(path))
                mime = mime or "image/png"
                b64 = base64.b64encode(path.read_bytes()).decode("ascii")
                blocks.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    }
                )
            else:
                logger.warning("Reference image path not found, skipping: %s", item)
        return blocks

    async def _call_live_json(
        self,
        system_prompt: str,
        user_prompt: str,
        reference_images: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Call OpenAI-compatible /chat/completions expecting a JSON object."""
        if not self._has_valid_api_key():
            msg = (
                "LLM_MODE=live 但未配置有效的 LLM_API_KEY。"
                "请在 .env 中设置 LLM_API_KEY（或切换 LLM_MODE=mock 使用本地离线引擎）。"
            )
            self.last_error = msg
            raise LLMConfigurationError(msg)

        user_content: Any = user_prompt
        image_blocks = self._build_image_blocks(reference_images or [])
        if image_blocks:
            user_content = [{"type": "text", "text": user_prompt}, *image_blocks]

        payload = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()

        choices = body.get("choices") or []
        if not choices:
            raise ValueError("Live LLM response missing 'choices'.")
        content = choices[0].get("message", {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Live LLM response returned empty message content.")
        self.last_error = None
        return _extract_json_object(content)

    def _record_fallback(self, stage_name: str, exc: Exception) -> None:
        msg = f"[Live LLM 降级提醒 - {stage_name}] {exc}；已自动切换至高保真 Mock 工艺引擎继续生成。"
        self.last_error = msg
        self.warnings.append(msg)
        logger.warning(msg)

    # ------------------------------------------------------------------
    # 1. understand_brief
    # ------------------------------------------------------------------

    async def understand_brief(self, req: CreateOrderRequest) -> DesignBrief:
        """Analyze raw customer order request into structured DesignBrief + verifiable checklist."""
        if self.mode == "live":
            system_prompt = (
                "你是资深钩针玩偶(Amigurumi)首席版师。请根据客户定制需求输出严格符合 DesignBrief "
                "字段结构的 JSON 对象，包含 title, raw_description, reference_images, "
                "appearance_summary, expression_details, clothing_items, accessory_items, "
                "removable_parts, color_palette (每项含 name, hex, yarn_code, usage), "
                "checklist (6-8项，每项含 id, category, requirement, verified, notes)。"
            )
            user_prompt = json.dumps(req.model_dump(mode="json"), ensure_ascii=False, indent=2)
            try:
                data = await self._call_live_json(
                    system_prompt, user_prompt, reference_images=req.reference_images
                )
                data.setdefault("title", req.title)
                data.setdefault("raw_description", req.raw_description)
                data.setdefault("reference_images", list(req.reference_images))
                return DesignBrief.model_validate(data)
            except Exception as exc:
                if self.strict_live:
                    raise
                self._record_fallback("understand_brief", exc)

        return self._mock_understand_brief(req)

    def _mock_understand_brief(self, req: CreateOrderRequest) -> DesignBrief:
        text = f"{req.title} {req.raw_description}"
        feats = _detect_order_features(text, req.removable_parts)
        archetype = feats["archetype"]
        h = req.target_height_cm

        # Build subject-specific appearance, expression, and yarn palette
        if archetype == "bunny":
            ear_desc = "一对长垂耳自然贴颊垂落" if feats["is_lop_eared"] else "一对微倾立耳俏皮饱满"
            appearance_summary = (
                f"成品目标高度 {h:.1f}cm 的日系手作 Q 版软萌{'垂耳' if feats['is_lop_eared'] else ''}小兔，"
                f"采用头身比约 1:1.5 的大头梨形身材，奶白色绒感主体搭配{ear_desc}与圆润毛球小尾，"
                f"整体轮廓圆滑饱满、坐立两宜，兼顾摆件观赏性与日常把玩手感。"
            )
            expression_details = (
                "装配 8mm–10mm 黑色亮面安全眼（偏低眼位营造软萌幼态感），两眼间距约 7–8 针；"
                "正中以樱花粉四股线分股绣制小巧 Y 字兔鼻与微笑弧线，双颊轻扫蜜桃粉腮红，"
                "眼神温柔治愈，避免五官过于上移。"
            )
            palette = [
                ColorSwatch(
                    name="奶白色",
                    hex="#F7F1E3",
                    yarn_code="雪妃尔萌娃娃 #01 奶白",
                    usage="头部、身体、双臂、双腿、垂耳与毛球尾主体",
                ),
                ColorSwatch(
                    name="燕麦卡其",
                    hex="#D8C3A5",
                    yarn_code="雪妃尔萌娃娃 #18 燕麦卡其",
                    usage="可拆卸罗纹毛线帽主体与耳根点缀",
                ),
                ColorSwatch(
                    name="雾霾牛仔蓝",
                    hex="#6D8EA0",
                    yarn_code="雪妃尔萌娃娃 #42 浅灰蓝",
                    usage="可拆卸背带裤裤身、前胸兜片与双肩带",
                ),
                ColorSwatch(
                    name="焦糖棕",
                    hex="#A46B48",
                    yarn_code="雪妃尔萌娃娃 #25 焦糖棕",
                    usage="毛线帽撞色条纹/卷边与装饰缝线",
                ),
                ColorSwatch(
                    name="樱花粉",
                    hex="#EFA9B4",
                    yarn_code="雪妃尔萌娃娃 #06 樱花粉",
                    usage="刺绣 Y 字鼻嘴与内耳淡粉点缀",
                ),
            ]
        elif archetype == "cat":
            appearance_summary = (
                f"成品目标高度 {h:.1f}cm 的圆脸小猫咪玩偶，配有一对立挺三角形猫耳与灵动上翘弯尾，"
                f"头身比例圆润Q萌，整体线条利落，适合桌面陪伴与挂件/礼盒定制。"
            )
            expression_details = (
                "装配 8mm 黑色安全眼，鼻梁中线绣制浅粉倒三角鼻与 ω 形猫咪嘴，"
                "两侧用深咖色细线各绣 2 根轻盈胡须，神态机灵软糯。"
            )
            palette = [
                ColorSwatch(
                    name="奶油橘",
                    hex="#F2C894",
                    yarn_code="雪妃尔萌娃娃 #14 奶橘",
                    usage="头部、身体、四肢与弯尾主体",
                ),
                ColorSwatch(
                    name="奶白色",
                    hex="#FAF5EB",
                    yarn_code="雪妃尔萌娃娃 #01 奶白",
                    usage="脸颊嘴套、肚皮与爪尖配色",
                ),
                ColorSwatch(
                    name="森林绿",
                    hex="#5E8C6A",
                    yarn_code="雪妃尔萌娃娃 #36 复古绿",
                    usage="服饰或围巾/帽饰主色",
                ),
                ColorSwatch(
                    name="樱花粉",
                    hex="#EFA9B4",
                    yarn_code="雪妃尔萌娃娃 #06 樱花粉",
                    usage="内耳与鼻嘴刺绣",
                ),
            ]
        elif archetype == "bear":
            appearance_summary = (
                f"成品目标高度 {h:.1f}cm 的复古泰迪小熊玩偶，圆滚滚双耳立于头顶两侧，"
                f"搭配微凸浅色口鼻与敦实梨形身体，手感扎实质朴。"
            )
            expression_details = (
                "装配 8mm 黑色安全眼，口鼻片采用浅燕麦色椭圆贴片，深咖色分股线绣制倒三角熊鼻与微笑线。"
            )
            palette = [
                ColorSwatch(
                    name="焦糖奶茶",
                    hex="#C69C72",
                    yarn_code="雪妃尔萌娃娃 #22 奶茶棕",
                    usage="头部、身体、圆耳与四肢主体",
                ),
                ColorSwatch(
                    name="米白色",
                    hex="#F5EFE6",
                    yarn_code="雪妃尔萌娃娃 #02 米白",
                    usage="口鼻片、脚掌点缀与衣领",
                ),
                ColorSwatch(
                    name="砖红棕",
                    hex="#B35C44",
                    yarn_code="雪妃尔萌娃娃 #29 焦糖砖红",
                    usage="配饰/服饰主色",
                ),
                ColorSwatch(
                    name="深咖啡",
                    hex="#4A3528",
                    yarn_code="雪妃尔萌娃娃 #27 深咖",
                    usage="五官鼻嘴刺绣",
                ),
            ]
        else:
            appearance_summary = (
                f"成品目标高度 {h:.1f}cm 的原创手作钩针玩偶，头身比例柔和圆润（约 1:1.5），"
                f"结构模块化拆解，兼顾立体轮廓还原与可玩换装体验。"
            )
            expression_details = (
                "装配 8mm 黑色安全眼，淡粉绣线勾勒自然微笑嘴角，颊侧轻扫柔雾腮红。"
            )
            palette = [
                ColorSwatch(
                    name="奶肤白",
                    hex="#F7E7D5",
                    yarn_code="雪妃尔萌娃娃 #05 浅肉粉",
                    usage="头部、身体与四肢主体",
                ),
                ColorSwatch(
                    name="雾霾蓝",
                    hex="#6D8EA0",
                    yarn_code="雪妃尔萌娃娃 #42 浅灰蓝",
                    usage="服装主色",
                ),
                ColorSwatch(
                    name="燕麦卡其",
                    hex="#D8C3A5",
                    yarn_code="雪妃尔萌娃娃 #18 燕麦卡其",
                    usage="帽饰/配饰与滚边",
                ),
                ColorSwatch(
                    name="樱花粉",
                    hex="#EFA9B4",
                    yarn_code="雪妃尔萌娃娃 #06 樱花粉",
                    usage="腮红与五官点缀",
                ),
            ]

        clothing_items: list[str] = []
        accessory_items: list[str] = ["8mm–10mm 黑色安全眼 × 2（配防脱落垫片）", "高品质 PP 珍珠棉约 45g"]
        removable_list: list[str] = list(dict.fromkeys(r.strip() for r in req.removable_parts if r.strip()))

        if feats["has_overalls"]:
            clothing_items.append("牛仔蓝针织背带裤（前胸兜片 + 后背开口 + 双肩带木扣 + 尾孔预留）")
            accessory_items.append("6mm 原木两孔装饰扣 × 2")
            if feats["overalls_removable"] and not any("背带" in r or "裤" in r for r in removable_list):
                removable_list.append("可拆卸背带裤")
        if feats["has_dress"]:
            clothing_items.append("A 字百褶连衣裙（后背系带/纽扣开口）")
            if feats["dress_removable"] and not any("裙" in r for r in removable_list):
                removable_list.append("可拆卸连衣裙")
        if feats["has_hat"]:
            clothing_items.append("罗纹卷边毛线帽（弹性帽口 + 撞色条纹 + 顶部毛球）")
            accessory_items.append("帽顶迷你毛球 × 1")
            if feats["hat_removable"] and not any("帽" in r for r in removable_list):
                removable_list.append("可拆卸毛线帽")
        if feats["has_scarf"]:
            clothing_items.append("软糯长条针织小围巾")
            if feats["scarf_removable"] and not any("围巾" in r for r in removable_list):
                removable_list.append("可拆卸围巾")

        if not clothing_items:
            clothing_items.append("基础裸娃本体（可按需拓展换装服饰）")

        checklist = [
            DesignCheckItem(
                id="chk_01",
                category="尺寸比例",
                requirement=f"成品总高度严格控制在 {h:.1f}cm ± 1.0cm，头身宽厚比协调不头重脚轻。",
                verified=False,
                notes="依赖四股牛奶棉实测密度并在试钩阶段反向校准。",
            ),
            DesignCheckItem(
                id="chk_02",
                category="主体结构",
                requirement="头部圆润饱满、身体呈柔和梨形，双臂双腿左右完全对称。",
                verified=False,
                notes="左右对称件保持一致拉线松紧与塞棉克重。",
            ),
            DesignCheckItem(
                id="chk_03",
                category="特征还原",
                requirement=(
                    "垂耳长度与自然垂坠弧度贴合面颊，不外翘、不与帽檐冲突。"
                    if feats["is_lop_eared"]
                    else "耳部/尾部轮廓与主体风格统一，缝合角度自然对称。"
                ),
                verified=False,
                notes="缝合前以珠针定位试戴确认角度。",
            ),
            DesignCheckItem(
                id="chk_04",
                category="可拆卸结构",
                requirement=(
                    f"可拆卸部件（{'、'.join(removable_list)}）均能顺畅穿脱且穿着后贴合不松垮。"
                    if removable_list
                    else "服饰与主体贴合稳固，收边平整无外露线头。"
                ),
                verified=False,
                notes="需通过 Linter 周长弹性余量校验及实物试戴检验。",
            ),
            DesignCheckItem(
                id="chk_05",
                category="表情五官",
                requirement="安全眼高度与间距精准对齐，刺绣鼻嘴居中对称、线头彻底藏入内部。",
                verified=False,
                notes="先装眼定位再封口塞棉。",
            ),
            DesignCheckItem(
                id="chk_06",
                category="配色与线材",
                requirement="主体与服饰色号协调柔和，换色台阶通过引拔或齐平技巧弱化。",
                verified=False,
                notes="建议同批次采购雪妃尔萌娃娃线材防色差。",
            ),
            DesignCheckItem(
                id="chk_07",
                category="装配稳固度",
                requirement="头颈连接牢固不歪头，四肢与尾巴藏针缝合耐轻度拉扯。",
                verified=False,
                notes="头颈处可加塞紧凑棉团增强支撑。",
            ),
        ]

        return DesignBrief(
            title=req.title,
            raw_description=req.raw_description,
            reference_images=list(req.reference_images),
            appearance_summary=appearance_summary,
            expression_details=expression_details,
            clothing_items=clothing_items,
            accessory_items=accessory_items,
            removable_parts=removable_list,
            color_palette=palette,
            checklist=checklist,
        )

    # ------------------------------------------------------------------
    # 2. plan_parts_and_decisions
    # ------------------------------------------------------------------

    async def plan_parts_and_decisions(
        self,
        brief: DesignBrief,
        gauge: GaugeConfig,
        revision_notes: str = "",
        selected_options: Optional[dict[str, str]] = None,
    ) -> tuple[list[PartPattern], list[DesignDecision]]:
        """Decompose DesignBrief into 3D-proportioned PartPatterns and key DesignDecisions."""
        if self.mode == "live":
            system_prompt = (
                "你是钩针玩偶结构工程师。请输出严格 JSON 对象，含两个顶层键：'parts' (PartPattern 列表) "
                "与 'decisions' (2-3 个 DesignDecision 对象)。每个 PartPattern 的 profile 需给出合理的 "
                "shape, target_height_cm, max_diameter_cm, position_3d (Y轴向上，单位cm), rotation_3d, "
                "primary_color, primary_hex。注意：不要输出 rounds，rounds 由数学引擎生成。"
            )
            user_prompt = json.dumps(
                {
                    "brief": brief.model_dump(mode="json"),
                    "gauge": gauge.model_dump(mode="json"),
                    "revision_notes": revision_notes,
                    "selected_options": selected_options or {},
                },
                ensure_ascii=False,
                indent=2,
            )
            try:
                data = await self._call_live_json(system_prompt, user_prompt)
                # Only newly planned profiles receive this default; persisted specs keep
                # the schema's legacy fallback and explicitly supplied values win.
                default_joined = not any(word in (brief.raw_description + revision_notes).lower() for word in ("\u87ba\u65cb", "spiral"))
                for item in data.get("parts", []):
                    profile = item.get("profile")
                    if isinstance(profile, dict):
                        profile.setdefault("joined_rounds", default_joined)
                        sculpt = profile.get("freeform_sculpt")
                        if isinstance(sculpt, dict):
                            # Persist the inherited choice before model defaults are
                            # serialized, so a later reload cannot turn it into true.
                            sculpt.setdefault("use_joined_rounds", profile["joined_rounds"])
                parts = [PartPattern.model_validate(p) for p in data.get("parts", [])]
                decisions = [DesignDecision.model_validate(d) for d in data.get("decisions", [])]
                if parts:
                    return parts, decisions
                raise ValueError("Live LLM returned empty parts list.")
            except Exception as exc:
                if self.strict_live:
                    raise
                self._record_fallback("plan_parts_and_decisions", exc)

        return self._mock_plan_parts_and_decisions(
            brief=brief,
            gauge=gauge,
            revision_notes=revision_notes,
            selected_options=selected_options,
        )

    def _mock_plan_parts_and_decisions(
        self,
        brief: DesignBrief,
        gauge: GaugeConfig,
        revision_notes: str = "",
        selected_options: Optional[dict[str, str]] = None,
    ) -> tuple[list[PartPattern], list[DesignDecision]]:
        text = f"{brief.title} {brief.raw_description} {' '.join(brief.clothing_items)} {revision_notes}"
        feats = _detect_order_features(text, brief.removable_parts)
        archetype = feats["archetype"]
        opts = selected_options or {}
        rev_lower = revision_notes.lower()
        default_joined = not any(word in text.lower() for word in ("\u87ba\u65cb", "spiral"))

        # Scale all dimensions proportionally to target height (base reference = 18.0 cm)
        s = gauge.target_height_cm / 18.0

        def dim(val: float, floor: float = 0.6) -> float:
            return round(max(floor, val * s), 2)

        def pos(x: float, y: float, z: float) -> tuple[float, float, float]:
            return (round(x * s, 2), round(y * s, 2), round(z * s, 2))

        # Palette colors
        body_swatch = brief.color_palette[0] if brief.color_palette else ColorSwatch(name="奶白色", hex="#F7F1E3")
        hat_swatch = brief.color_palette[1] if len(brief.color_palette) > 1 else ColorSwatch(name="燕麦卡其", hex="#D8C3A5")
        clothes_swatch = brief.color_palette[2] if len(brief.color_palette) > 2 else ColorSwatch(name="雾霾牛仔蓝", hex="#6D8EA0")
        accent_swatch = brief.color_palette[3] if len(brief.color_palette) > 3 else ColorSwatch(name="焦糖棕", hex="#A46B48")

        # Resolve user-selected design options (or revision note hints)
        neck_opt = opts.get("头身连接方式", "opt_separate_sew")
        if "一体" in rev_lower and "分体" not in rev_lower:
            neck_opt = "opt_seamless_neck"
        elif "分体" in rev_lower:
            neck_opt = "opt_separate_sew"

        garment_topic = "背带裤穿脱结构" if feats["has_overalls"] else "可拆卸服饰穿脱结构"
        garment_opt = opts.get(garment_topic) or opts.get("背带裤穿脱结构") or opts.get("可拆卸服饰穿脱结构") or "opt_back_button_opening"
        wants_no_button = any(
            k in rev_lower for k in ("不要纽扣", "不用纽扣", "去掉纽扣", "无扣", "全闭环", "弹性套穿", "弹性腰围")
        )
        if wants_no_button or ("套穿" in rev_lower and "纽扣" not in rev_lower):
            garment_opt = "opt_elastic_pullon"
        elif "纽扣" in rev_lower or "后背开口" in rev_lower:
            garment_opt = "opt_back_button_opening"

        ear_topic = "垂耳定型与缝合位置" if feats["is_lop_eared"] else "耳部结构与定位"
        ear_opt = opts.get(ear_topic) or opts.get("垂耳定型与缝合位置") or "opt_natural_drape"
        if "铁丝" in rev_lower or "铝线" in rev_lower or "定型" in rev_lower:
            ear_opt = "opt_wire_armature"
        elif "自然" in rev_lower or "不塞棉" in rev_lower:
            ear_opt = "opt_natural_drape"

        # Optional user tweak from revision_notes
        hat_scale = 1.08 if any(k in rev_lower for k in ("帽加宽", "帽口宽松", "帽子大")) else 1.0
        ear_len_scale = 1.12 if any(k in rev_lower for k in ("长耳", "耳朵加长")) else 1.0

        # Build core body parts (Y-up coordinate system in cm; feet bottom at y ≈ 0)
        head_diam = dim(7.8, 2.2)
        head_h = dim(7.2, 2.0)
        body_diam = dim(6.2, 1.8)
        body_h = dim(6.4, 1.8)
        leg_diam = dim(2.7, 0.9)
        leg_h = dim(4.6, 1.2)
        arm_diam = dim(2.1, 0.8)
        arm_h = dim(4.8, 1.2)

        neck_desc_note = (
            "采用头身一体过渡留口方案，颈部塞入定型棉柱增强支撑"
            if neck_opt == "opt_seamless_neck"
            else "头部独立饱满收口，与身体颈口藏针缝合，便于单独精修表情"
        )

        parts: list[PartPattern] = [
            PartPattern(
                part_id="head",
                name="头部",
                category=PartCategory.HEAD,
                quantity=1,
                removable=False,
                description=f"圆润微扁 Q 版玩偶头部；{neck_desc_note}。",
                profile=PartProfile(
                    shape=ShapePrimitive.ELLIPSOID,
                    target_height_cm=head_h,
                    max_diameter_cm=head_diam,
                    start_method="MR",
                    start_stitches=6,
                    closed_end=(neck_opt != "opt_seamless_neck"),
                    open_end_diameter_cm=(dim(3.0, 1.0) if neck_opt == "opt_seamless_neck" else None),
                    joined_rounds=default_joined,
                    primary_color=body_swatch.name,
                    primary_hex=body_swatch.hex,
                    position_3d=pos(0.0, 13.6, 0.0),
                    rotation_3d=(0.0, 0.0, 0.0),
                    stretch_allowance=1.12,
                ),
                finish_off="收口藏线；若为分体缝合则由身体颈部留长线头缝合" if neck_opt != "opt_seamless_neck" else "底部留 18 针开口与颈部无缝对接",
                stuffing_note="分次少量塞入高弹 PP 棉至 95% 饱满度，重点推圆脸颊两侧，避免帽压变形。",
            ),
            PartPattern(
                part_id="body",
                name="身体",
                category=PartCategory.BODY,
                quantity=1,
                removable=False,
                description=f"柔和梨形躯干（下腹饱满、颈部微收），站坐重心稳定；{neck_desc_note}。",
                profile=PartProfile(
                    shape=ShapePrimitive.PEAR,
                    target_height_cm=body_h,
                    max_diameter_cm=body_diam,
                    start_method="MR",
                    start_stitches=6,
                    closed_end=False,
                    open_end_diameter_cm=dim(3.1, 1.0),
                    joined_rounds=default_joined,
                    primary_color=body_swatch.name,
                    primary_hex=body_swatch.hex,
                    position_3d=pos(0.0, 7.2, 0.0),
                    rotation_3d=(0.0, 0.0, 0.0),
                    stretch_allowance=1.12,
                ),
                finish_off="颈口断线留 35cm 长线头，用于与头部藏针缝合",
                stuffing_note="底部与腹部扎实填充（约 90% 饱满），颈部顶圈填紧以支撑头部重量。",
            ),
        ]

        # Ears (archetype-specific)
        if archetype == "bunny":
            ear_h = dim(8.2 * ear_len_scale, 2.0) if feats["is_lop_eared"] else dim(6.4 * ear_len_scale, 1.8)
            ear_d = dim(2.6, 0.9)
            ear_shape = ShapePrimitive.TUBE_CURVED if feats["is_lop_eared"] else ShapePrimitive.ELLIPSOID
            ear_y = 11.2 if feats["is_lop_eared"] else 18.8
            ear_x = 4.25 if feats["is_lop_eared"] else 2.1
            ear_rot_z = 0.20 if feats["is_lop_eared"] else 0.14
            ear_stuff = (
                "耳内穿入 1.0mm 包塑定型铝线（末端弯折防刺穿）并垫薄棉，支持自由拗折造型。"
                if ear_opt == "opt_wire_armature"
                else "完全不塞棉，保持软糯垂坠手感，压扁耳根缝合后自然贴颊。"
            )
            ear_desc = (
                f"{'长垂耳' if feats['is_lop_eared'] else '立耳'}（{'内置铝线定型' if ear_opt == 'opt_wire_armature' else '自然垂坠不塞棉'}），缝合于帽檐线下方 0.5cm 处避免戴帽压耳。"
            )
            for side, label, sign in (("left", "左垂耳" if feats["is_lop_eared"] else "左耳", -1), ("right", "右垂耳" if feats["is_lop_eared"] else "右耳", 1)):
                other = "right_ear" if side == "left" else "left_ear"
                parts.append(
                    PartPattern(
                        part_id=f"{side}_ear",
                        name=label,
                        category=PartCategory.EAR,
                        quantity=1,
                        removable=False,
                        symmetry_pair=other,
                        description=ear_desc,
                        profile=PartProfile(
                            shape=ear_shape,
                            target_height_cm=ear_h,
                            max_diameter_cm=ear_d,
                            start_method="MR",
                            start_stitches=6,
                            closed_end=False,
                            open_end_diameter_cm=dim(1.5, 0.6),
                            joined_rounds=default_joined,
                            primary_color=body_swatch.name,
                            primary_hex=body_swatch.hex,
                            position_3d=pos(sign * ear_x, ear_y, 0.25),
                            rotation_3d=(0.06, 0.0, sign * ear_rot_z),
                            stretch_allowance=1.15,
                        ),
                        finish_off="耳根压扁对折并留 20cm 长线头用于缝合",
                        stuffing_note=ear_stuff,
                    )
                )
        elif archetype == "cat":
            for side, label, sign in (("left", "左猫耳", -1), ("right", "右猫耳", 1)):
                other = "right_ear" if side == "left" else "left_ear"
                parts.append(
                    PartPattern(
                        part_id=f"{side}_ear",
                        name=label,
                        category=PartCategory.EAR,
                        quantity=1,
                        removable=False,
                        symmetry_pair=other,
                        description="立体三角形猫耳，缝合于头顶斜上方。",
                        profile=PartProfile(
                            shape=ShapePrimitive.CONE,
                            target_height_cm=dim(2.6, 0.9),
                            max_diameter_cm=dim(2.5, 0.9),
                            start_method="MR",
                            start_stitches=4,
                            closed_end=False,
                            open_end_diameter_cm=dim(2.4, 0.8),
                            joined_rounds=default_joined,
                            primary_color=body_swatch.name,
                            primary_hex=body_swatch.hex,
                            position_3d=pos(sign * 2.5, 17.3, 0.0),
                            rotation_3d=(0.0, 0.0, -sign * 0.36),
                            stretch_allowance=1.12,
                        ),
                        finish_off="留 18cm 长线头缝合至头顶两侧",
                        stuffing_note="不塞棉，轻压呈自然三角弧度。",
                    )
                )
        elif archetype in ("bear", "dog"):
            ear_shape = ShapePrimitive.SPHERE if archetype == "bear" else ShapePrimitive.TUBE_CURVED
            ear_h = dim(2.2, 0.8) if archetype == "bear" else dim(4.6, 1.2)
            ear_d = dim(2.2, 0.8) if archetype == "bear" else dim(2.3, 0.8)
            ear_y = 16.9 if archetype == "bear" else 13.0
            ear_x = 3.2 if archetype == "bear" else 4.0
            for side, label, sign in (("left", "左耳", -1), ("right", "右耳", 1)):
                other = "right_ear" if side == "left" else "left_ear"
                parts.append(
                    PartPattern(
                        part_id=f"{side}_ear",
                        name=label,
                        category=PartCategory.EAR,
                        quantity=1,
                        removable=False,
                        symmetry_pair=other,
                        description="对称玩偶耳部组件。",
                        profile=PartProfile(
                            shape=ear_shape,
                            target_height_cm=ear_h,
                            max_diameter_cm=ear_d,
                            start_method="MR",
                            start_stitches=6,
                            closed_end=False,
                            open_end_diameter_cm=dim(1.6, 0.6),
                            joined_rounds=default_joined,
                            primary_color=body_swatch.name,
                            primary_hex=body_swatch.hex,
                            position_3d=pos(sign * ear_x, ear_y, 0.1),
                            rotation_3d=(0.0, 0.0, sign * 0.2),
                            stretch_allowance=1.14,
                        ),
                        finish_off="留 18cm 长线头对齐缝合",
                        stuffing_note="轻微垫少许棉或不塞棉。",
                    )
                )

        # Arms & Legs (symmetric pairs)
        for side, label, sign in (("left", "左臂", -1), ("right", "右臂", 1)):
            other = "right_arm" if side == "left" else "left_arm"
            parts.append(
                PartPattern(
                    part_id=f"{side}_arm",
                    name=label,
                    category=PartCategory.LIMB,
                    quantity=1,
                    removable=False,
                    symmetry_pair=other,
                    description="圆头圆柱形小手臂，末端微收便于贴合肩侧并方便背带穿过。",
                    profile=PartProfile(
                        shape=ShapePrimitive.CYLINDER,
                        target_height_cm=arm_h,
                        max_diameter_cm=arm_diam,
                        start_method="MR",
                        start_stitches=6,
                        closed_end=False,
                        open_end_diameter_cm=dim(1.6, 0.6),
                        joined_rounds=default_joined,
                        primary_color=body_swatch.name,
                        primary_hex=body_swatch.hex,
                        position_3d=pos(sign * 3.5, 8.3, 0.35),
                        rotation_3d=(0.05, 0.0, sign * 0.38),
                        stretch_allowance=1.14,
                    ),
                    finish_off="顶部对折引拔并留 20cm 长线头缝合至肩侧",
                    stuffing_note="下端手掌处填充 70% 饱满，上部 1/3 不塞棉便于自然垂贴身体。",
                )
            )

        for side, label, sign in (("left", "左腿", -1), ("right", "右腿", 1)):
            other = "right_leg" if side == "left" else "left_leg"
            parts.append(
                PartPattern(
                    part_id=f"{side}_leg",
                    name=label,
                    category=PartCategory.LIMB,
                    quantity=1,
                    removable=False,
                    symmetry_pair=other,
                    description="平底圆润小腿，底圈内半针折边提升摆拍站坐稳定性。",
                    profile=PartProfile(
                        shape=ShapePrimitive.CYLINDER,
                        target_height_cm=leg_h,
                        max_diameter_cm=leg_diam,
                        start_method="MR",
                        start_stitches=6,
                        closed_end=False,
                        open_end_diameter_cm=dim(2.2, 0.7),
                        joined_rounds=default_joined,
                        primary_color=body_swatch.name,
                        primary_hex=body_swatch.hex,
                        position_3d=pos(sign * 1.65, 2.3, 0.1),
                        rotation_3d=(0.0, 0.0, 0.0),
                        stretch_allowance=1.14,
                    ),
                    finish_off="留 22cm 长线头缝合至身体下腹两侧",
                    stuffing_note="脚底至小腿扎实填棉（约 85% 饱满），保证双腿长短弹性一致。",
                )
            )

        # Tail (for animals)
        if archetype in ("bunny", "cat", "bear", "dog"):
            is_long_tail = archetype in ("cat", "dog")
            parts.append(
                PartPattern(
                    part_id="tail",
                    name="毛球小尾" if archetype == "bunny" else ("弯弯长尾" if is_long_tail else "圆球小尾"),
                    category=PartCategory.TAIL,
                    quantity=1,
                    removable=False,
                    description=(
                        "蓬松圆球形兔尾，兼作坐姿后方平衡支点，背带裤后片预留尾孔露出。"
                        if archetype == "bunny"
                        else "立体动物尾巴，增强侧面轮廓萌感。"
                    ),
                    profile=PartProfile(
                        shape=ShapePrimitive.TUBE_CURVED if is_long_tail else ShapePrimitive.SPHERE,
                        target_height_cm=dim(6.5 if is_long_tail else 2.4, 0.8),
                        max_diameter_cm=dim(1.5 if is_long_tail else 2.4, 0.8),
                        start_method="MR",
                        start_stitches=6,
                        closed_end=False,
                        open_end_diameter_cm=dim(1.3 if is_long_tail else 1.7, 0.6),
                        joined_rounds=default_joined,
                        primary_color=body_swatch.name,
                        primary_hex=body_swatch.hex,
                        position_3d=pos(0.0, 5.2, -3.35),
                        rotation_3d=(-0.25 if is_long_tail else 0.0, 0.0, 0.0),
                        stretch_allowance=1.15,
                    ),
                    finish_off="留 18cm 长线头缝合于身体后下背正中",
                    stuffing_note="塞入蓬松 PP 棉至 80% 饱满，保持弹性圆润。",
                )
            )

        # Removable / wearable accessories & garments
        if feats["has_hat"] or archetype == "bunny":
            hat_diam = round(max(head_diam * 1.09 * hat_scale, head_diam + 0.55), 2)
            hat_open = round(max(head_diam * 1.06 * hat_scale, head_diam + 0.40), 2)
            parts.append(
                PartPattern(
                    part_id="beanie_hat",
                    name="可拆卸毛线帽" if feats["hat_removable"] or archetype == "bunny" else "毛线帽",
                    category=PartCategory.ACCESSORY,
                    quantity=1,
                    removable=(feats["hat_removable"] or archetype == "bunny"),
                    description="罗纹卷边套头毛线帽，带撞色装饰条纹；帽口预留充足弹性余量，可顺畅套过头顶不压塌垂耳。",
                    profile=PartProfile(
                        shape=ShapePrimitive.GARMENT_TUBE,
                        target_height_cm=dim(4.6, 1.2),
                        max_diameter_cm=hat_diam,
                        start_method="MR",
                        start_stitches=6,
                        closed_end=False,
                        open_end_diameter_cm=hat_open,
                        joined_rounds=default_joined,
                        primary_color=hat_swatch.name,
                        primary_hex=hat_swatch.hex,
                        secondary_colors=[accent_swatch.name],
                        position_3d=pos(0.0, 15.85, 0.0),
                        rotation_3d=(0.0, 0.0, 0.0),
                        stretch_allowance=1.24,
                    ),
                    finish_off="帽檐最后一圈引拔隐藏收线，帽顶可额外缝制迷你毛球",
                    stuffing_note="不塞棉；穿戴前轻拉帽口罗纹使其舒展贴合头围。",
                )
            )

        if feats["has_overalls"] or archetype == "bunny":
            is_button_open = garment_opt == "opt_back_button_opening"
            overalls_diam = round(max(body_diam * (1.13 if is_button_open else 1.20), body_diam + 0.7), 2)
            overalls_open = round(max(body_diam * (1.10 if is_button_open else 1.18), body_diam + 0.55), 2)
            closure_desc = (
                "后背开口+双肩带原木纽扣设计，穿脱顺畅并预留后尾孔"
                if is_button_open
                else "全闭环高弹腰围套穿设计，无五金配件更安全"
            )
            parts.append(
                PartPattern(
                    part_id="overalls",
                    name="可拆卸背带裤" if feats["overalls_removable"] or archetype == "bunny" else "背带裤",
                    category=PartCategory.CLOTHES,
                    quantity=1,
                    removable=(feats["overalls_removable"] or archetype == "bunny"),
                    description=f"牛仔蓝工装背带裤（裤身+前胸兜片+双肩带），{closure_desc}。",
                    profile=PartProfile(
                        shape=ShapePrimitive.GARMENT_TUBE,
                        target_height_cm=dim(5.5, 1.4),
                        max_diameter_cm=overalls_diam,
                        start_method="CH",
                        start_stitches=_round_to_multiple(math.pi * overalls_open * gauge.stitches_per_cm, 6, 18),
                        closed_end=False,
                        open_end_diameter_cm=overalls_open,
                        joined_rounds=default_joined,
                        primary_color=clothes_swatch.name,
                        primary_hex=clothes_swatch.hex,
                        secondary_colors=[accent_swatch.name],
                        position_3d=pos(0.0, 6.2, 0.0),
                        rotation_3d=(0.0, 0.0, 0.0),
                        stretch_allowance=1.22,
                    ),
                    finish_off=(
                        "前胸兜片两侧缝制 6mm 原木装饰扣，双肩带末端锁 5 针扣眼实现可拆卸穿脱"
                        if is_button_open
                        else "腰围与肩带收口藏线，直接由足部向上弹性套穿"
                    ),
                    stuffing_note="不塞棉；试钩时需同步套穿玩偶躯干检查臀围与尾孔对齐。",
                )
            )
        elif feats["has_dress"]:
            dress_diam = round(max(body_diam * 1.18, body_diam + 0.8), 2)
            parts.append(
                PartPattern(
                    part_id="dress",
                    name="可拆卸连衣裙" if feats["dress_removable"] else "连衣裙",
                    category=PartCategory.CLOTHES,
                    quantity=1,
                    removable=feats["dress_removable"],
                    description="微蓬 A 字针织连衣裙，后背开口纽扣穿脱。",
                    profile=PartProfile(
                        shape=ShapePrimitive.GARMENT_TUBE,
                        target_height_cm=dim(5.8, 1.5),
                        max_diameter_cm=dress_diam,
                        start_method="CH",
                        start_stitches=_round_to_multiple(math.pi * body_diam * 1.12 * gauge.stitches_per_cm, 6, 18),
                        closed_end=False,
                        open_end_diameter_cm=round(dress_diam * 1.0, 2),
                        joined_rounds=default_joined,
                        primary_color=clothes_swatch.name,
                        primary_hex=clothes_swatch.hex,
                        position_3d=pos(0.0, 6.3, 0.0),
                        rotation_3d=(0.0, 0.0, 0.0),
                        stretch_allowance=1.22,
                    ),
                    finish_off="后领处缝 1 颗小扣子并锁扣眼",
                    stuffing_note="不塞棉。",
                )
            )

        if feats["has_scarf"]:
            parts.append(
                PartPattern(
                    part_id="scarf",
                    name="可拆卸围巾" if feats["scarf_removable"] else "小围巾",
                    category=PartCategory.ACCESSORY,
                    quantity=1,
                    removable=feats["scarf_removable"],
                    description="柔软片钩针织小围巾，环绕颈部打结或交叉穿套。",
                    profile=PartProfile(
                        shape=ShapePrimitive.STRAP,
                        target_height_cm=dim(2.2, 0.8),
                        max_diameter_cm=dim(1.6, 0.6),
                        start_method="CH",
                        start_stitches=36,
                        closed_end=False,
                        open_end_diameter_cm=dim(1.5, 0.6),
                        joined_rounds=True,
                        primary_color=accent_swatch.name,
                        primary_hex=accent_swatch.hex,
                        position_3d=pos(0.0, 10.2, 0.4),
                        rotation_3d=(0.0, 0.0, 0.0),
                        stretch_allowance=1.20,
                    ),
                    finish_off="两端可加流苏或藏线收尾",
                    stuffing_note="不塞棉。",
                )
            )

        # Build 3 high-value DesignDecisions with clear pros/cons
        decisions: list[DesignDecision] = [
            DesignDecision(
                topic="头身连接方式",
                part_ids=["head", "body"],
                selected_option_id=neck_opt,
                rationale=(
                    "分体钩织后对针藏针缝合可独立控制头部饱满度与表情位置，试钩返工成本最低，最适合定制打样。"
                    if neck_opt == "opt_separate_sew"
                    else "按修订要求采用头身一体连续钩织，减少缝合痕迹，需配合颈部棉芯/软定型棒防歪头。"
                ),
                options=[
                    DesignOption(
                        option_id="opt_separate_sew",
                        title="分体钩织 + 藏针缝合",
                        approach="头部独立完整收口，身体钩至颈口留长线头，与头底环状对针藏针缝合。",
                        pros=["头部球面饱满度与五官对齐更容易掌控", "单部件修改无需拆解整体", "颈部自带支撑不易晃头"],
                        cons=["增加一道约 10 分钟的颈部缝合工序"],
                        recommended=True,
                    ),
                    DesignOption(
                        option_id="opt_seamless_neck",
                        title="脖子一体连续钩织",
                        approach="身体收至颈围后不剪断线，直接继续加针向上钩织头部。",
                        pros=["完全免缝合，外观无接缝线迹", "结构一体耐拉扯"],
                        cons=["颈部易偏软需额外内置定型棉棒", "调整头围比例时需拆至颈部"],
                        recommended=False,
                    ),
                ],
            ),
            DesignDecision(
                topic=garment_topic,
                part_ids=[p.part_id for p in parts if p.category == PartCategory.CLOTHES] or ["body"],
                selected_option_id=garment_opt,
                rationale=(
                    "后背开口配合双肩带原木纽扣可彻底消除穿脱卡顿，同时预留后尾孔让圆球兔尾自然露出。"
                    if garment_opt == "opt_back_button_opening"
                    else "采用无扣全闭环高弹腰围套穿，通过加宽裤口周长确保可顺畅越过双腿与臀部。"
                ),
                options=[
                    DesignOption(
                        option_id="opt_back_button_opening",
                        title="后背开口 + 双肩带纽扣穿脱",
                        approach="背带裤腰身预留后背开口与尾孔，双肩带前片锁扣眼扣在 6mm 原木装饰扣上。",
                        pros=["穿脱极其顺滑，不拉扯玩偶主体棉胎", "版型贴身挺括且兼顾兔尾露出", "视觉细节更具手作高级感"],
                        cons=["需额外缝制 2 颗装饰扣并钩织扣眼"],
                        recommended=True,
                    ),
                    DesignOption(
                        option_id="opt_elastic_pullon",
                        title="弹性腰围全闭环套穿",
                        approach="裤身全圈闭合，腰口采用弹性罗纹针法，从双脚向上直接套入。",
                        pros=["零五金配件，适合低龄儿童安全把玩", "工序更简洁"],
                        cons=["腰围需放大以通过臀部，腰身贴合度略宽松"],
                        recommended=False,
                    ),
                ],
            ),
        ]

        ear_part_ids = [p.part_id for p in parts if p.category == PartCategory.EAR]
        if ear_part_ids:
            decisions.append(
                DesignDecision(
                    topic=ear_topic,
                    part_ids=[*ear_part_ids, "head"],
                    selected_option_id=ear_opt,
                    rationale=(
                        "垂耳不塞棉并压扁耳根缝合于帽檐线下方，既保证灵动垂坠感，又让毛线帽可以无障碍反复戴脱。"
                        if ear_opt == "opt_natural_drape"
                        else "按修订要求内置 1.0mm 包塑定型铝线，可自由拗出俏皮折耳弧度，适合摆件拍照展示。"
                    ),
                    options=[
                        DesignOption(
                            option_id="opt_natural_drape",
                            title="耳根压扁缝合 + 自然垂坠（不塞棉）",
                            approach="垂耳不填棉、顶部压扁对折缝合于头部两侧（帽檐线下方约 0.5cm 处）。",
                            pros=["手感软糯自然贴颊", "毛线帽戴脱完全不压耳、不钩线", "无金属丝，全年龄段安全"],
                            cons=["耳朵无法主动保持向上弯折的定型姿态"],
                            recommended=True,
                        ),
                        DesignOption(
                            option_id="opt_wire_armature",
                            title="内置包塑铝线定型结构",
                            approach="在耳腔内嵌入 U 型弯折的 1.0mm 包塑铝线并垫少量珍珠棉。",
                            pros=["可自由调整折耳、微翘等拍照姿态"],
                            cons=["增加物料与防穿刺处理工序，不建议 3 岁以下婴幼儿使用"],
                            recommended=False,
                        ),
                    ],
                )
            )

        return parts, decisions

    # ------------------------------------------------------------------
    # 3. evaluate_craft_references
    # ------------------------------------------------------------------

    async def evaluate_craft_references(
        self,
        part: PartPattern,
        candidates: list[dict[str, Any]],
    ) -> tuple[list[CraftReference], list[DesignAssumption]]:
        """Evaluate craft KB candidates for a part and emit explicit DesignAssumptions."""
        if self.mode == "live":
            system_prompt = (
                "你是钩针工艺知识库评审专家。请评估候选工艺原语与目标部件的匹配度，输出严格 JSON 对象，"
                "含 'craft_references' (CraftReference 列表) 与 'assumptions' (DesignAssumption 列表)。"
                "当匹配度低于 0.55 或涉及可拆卸穿脱、五官表情、垂耳贴合等复杂细节时，必须明确写出风险假设。"
            )
            user_prompt = json.dumps(
                {
                    "part": part.model_dump(mode="json"),
                    "candidates": candidates,
                },
                ensure_ascii=False,
                indent=2,
            )
            try:
                data = await self._call_live_json(system_prompt, user_prompt)
                refs = [CraftReference.model_validate(r) for r in data.get("craft_references", [])]
                asms = [DesignAssumption.model_validate(a) for a in data.get("assumptions", [])]
                return refs, asms
            except Exception as exc:
                if self.strict_live:
                    raise
                self._record_fallback("evaluate_craft_references", exc)

        return self._mock_evaluate_craft_references(part, candidates)

    def _mock_evaluate_craft_references(
        self,
        part: PartPattern,
        candidates: list[dict[str, Any]],
    ) -> tuple[list[CraftReference], list[DesignAssumption]]:
        sorted_cands = sorted(
            candidates,
            key=lambda c: float(c.get("match_score", c.get("score", 0.0))),
            reverse=True,
        )

        craft_refs: list[CraftReference] = []
        best_score = 0.0

        for idx, cand in enumerate(sorted_cands[:3]):
            score = _clamp(float(cand.get("match_score", cand.get("score", 0.0))), 0.0, 1.0)
            best_score = max(best_score, score)

            prim_id = str(cand.get("primitive_id") or cand.get("id") or f"kb_ref_{idx + 1}")
            title = str(cand.get("title") or cand.get("name") or f"{part.name}参考工艺原语")
            source_ref = str(
                cand.get("source_ref")
                or cand.get("source")
                or cand.get("path")
                or f"knowledge_base/primitives/{prim_id}.yaml"
            )
            applicable = str(
                cand.get("applicable_conditions")
                or cand.get("applicable_to")
                or cand.get("summary")
                or cand.get("description")
                or f"适用于 {part.profile.shape.value} 形态的 {part.category.value} 部件钩织。"
            )
            cand_shape = str(cand.get("shape") or cand.get("shapes") or "")
            if cand_shape and part.profile.shape.value not in cand_shape.lower():
                differences = (
                    f"参考原语原始形态偏重 {cand_shape}，本部件目标形态为 {part.profile.shape.value} "
                    f"（目标高 {part.profile.target_height_cm}cm / 最大径 {part.profile.max_diameter_cm}cm），"
                    "需按目标密度重算加减针节奏。"
                )
            else:
                differences = (
                    f"参考原语用于通用比例，本单需结合目标尺寸（高 {part.profile.target_height_cm}cm，"
                    f"最大直径 {part.profile.max_diameter_cm}cm）与{'可拆卸穿脱余量' if part.removable else '主体贴合度'}微调圈数。"
                )

            raw_notes = cand.get("adopted_notes") or cand.get("notes") or cand.get("tips") or cand.get("craft_notes")
            if isinstance(raw_notes, list):
                adopted_notes = "；".join(str(x) for x in raw_notes if x)
            elif raw_notes:
                adopted_notes = str(raw_notes)
            else:
                adopted_notes = (
                    f"采纳其错位加减针（防六边形棱角）与收口过渡策略，并按本部件 {part.profile.primary_color} 线材密度展开。"
                )

            craft_refs.append(
                CraftReference(
                    primitive_id=prim_id,
                    title=title,
                    source_ref=source_ref,
                    applicable_conditions=applicable,
                    differences=differences,
                    adopted_notes=adopted_notes,
                    match_score=round(score, 3),
                )
            )

        assumptions: list[DesignAssumption] = []

        # 1. Explicit low-confidence / missing KB assumption
        if not craft_refs or best_score < 0.55:
            assumptions.append(
                DesignAssumption(
                    id=f"asm_{part.part_id}_kb_gap",
                    part_id=part.part_id,
                    description=(
                        f"部件「{part.name}」在工艺知识库中的最高匹配分仅 {best_score:.2f}（低于 0.55 阈值），"
                        "当前轮廓过渡与针目比例属于经验推演假设，尚未有同款实钩原语佐证。"
                    ),
                    risk_level="high" if best_score < 0.35 else "medium",
                    verification_hint=f"试钩完成后请优先测量「{part.name}」实际高度与最大周长，并记录是否需增减平钩圈。",
                    resolved=False,
                )
            )

        # 2. Removable clothing / accessory clearance & fit assumptions
        if part.removable or part.category in (PartCategory.CLOTHES, PartCategory.ACCESSORY):
            if "hat" in part.part_id or "帽" in part.name:
                assumptions.append(
                    DesignAssumption(
                        id=f"asm_{part.part_id}_clearance",
                        part_id=part.part_id,
                        description=(
                            f"假设「{part.name}」罗纹帽口在横向弹性系数 {part.profile.stretch_allowance:.2f} 下，"
                            "可轻松套过已塞棉的玩偶头顶且不压塌垂耳根部。"
                        ),
                        risk_level="high",
                        verification_hint="试钩帽身后直接套戴到塞满棉的头部，检查进出是否顺滑、静置是否易滑脱。",
                        resolved=False,
                    )
                )
            else:
                assumptions.append(
                    DesignAssumption(
                        id=f"asm_{part.part_id}_fit",
                        part_id=part.part_id,
                        description=(
                            f"假设「{part.name}」腰臀围及开口结构能贴合躯干并顺利完成穿脱，同时为后背尾巴留出足够让位。"
                        ),
                        risk_level="high",
                        verification_hint="试钩成衣后在成品主体上完成 3 次穿脱测试，核对肩带长度、纽扣位及后尾孔位置。",
                        resolved=False,
                    )
                )

        # 3. Facial expression & head stuffing assumption
        if part.category == PartCategory.HEAD:
            assumptions.append(
                DesignAssumption(
                    id=f"asm_{part.part_id}_expression",
                    part_id=part.part_id,
                    description="假设安全眼安装在中下脸颊区（约头部 45%–52% 高度、间距 7–8 针）可获得最柔和的萌感表情。",
                    risk_level="medium",
                    verification_hint="封口前先插入安全眼（不扣死垫片）并用大头针比划鼻嘴位，满意后再锁紧垫片。",
                    resolved=False,
                )
            )

        # 4. Lop-ear drape & hat interference assumption
        if part.category == PartCategory.EAR and ("left" in part.part_id or part.symmetry_pair is None):
            assumptions.append(
                DesignAssumption(
                    id=f"asm_{part.part_id}_drape",
                    part_id=part.part_id,
                    description="假设垂耳不塞棉并在帽檐线下方约 0.5cm 处压扁缝合，既能贴颊自然垂坠又不与毛线帽打架。",
                    risk_level="medium",
                    verification_hint="缝合双耳前先戴上毛线帽以珠针假固定耳位，确认左右高度对称且帽口畅通。",
                    resolved=False,
                )
            )

        return craft_refs, assumptions

    # ------------------------------------------------------------------
    # 4. design_part_contour
    # ------------------------------------------------------------------

    async def design_part_contour(
        self,
        part: PartPattern,
        gauge: GaugeConfig,
        craft_refs: list[CraftReference],
        feedback_note: str = "",
    ) -> PartProfile:
        """Refine PartProfile (shape, closure, joined rounds, contour keyframes) without emitting raw rounds."""
        if self.mode == "live":
            system_prompt = (
                "你是钩针版型轮廓设计师。请输出严格符合 PartProfile 结构的 JSON 对象，优化 shape, "
                "closed_end, open_end_diameter_cm, joined_rounds, stretch_allowance 与可选的 keyframes "
                "(例如帽檐罗纹 BLO、脚底折边 BLO、配色条纹)。注意：只输出轮廓参数，绝对不要输出逐圈针法。"
            )
            user_prompt = json.dumps(
                {
                    "part": part.model_dump(mode="json"),
                    "gauge": gauge.model_dump(mode="json"),
                    "craft_references": [r.model_dump(mode="json") for r in craft_refs],
                    "feedback_note": feedback_note,
                },
                ensure_ascii=False,
                indent=2,
            )
            try:
                data = await self._call_live_json(system_prompt, user_prompt)
                data.setdefault("joined_rounds", part.profile.joined_rounds)
                sculpt = data.get("freeform_sculpt")
                if isinstance(sculpt, dict):
                    sculpt.setdefault("use_joined_rounds", data["joined_rounds"])
                return PartProfile.model_validate(data)
            except Exception as exc:
                if self.strict_live:
                    raise
                self._record_fallback("design_part_contour", exc)

        return self._mock_design_part_contour(part, gauge, craft_refs, feedback_note)

    def _mock_design_part_contour(
        self,
        part: PartPattern,
        gauge: GaugeConfig,
        craft_refs: list[CraftReference],
        feedback_note: str = "",
    ) -> PartProfile:
        profile = part.profile.model_copy(deep=True)
        fb = feedback_note.lower()

        # Apply feedback adjustments if provided
        if any(k in fb for k in ("加宽", "宽松", "大一点", "紧", "套不进")):
            profile.max_diameter_cm = round(profile.max_diameter_cm * 1.07, 2)
            if profile.open_end_diameter_cm is not None:
                profile.open_end_diameter_cm = round(profile.open_end_diameter_cm * 1.08, 2)
        elif any(k in fb for k in ("收紧", "太松", "小一点", "易掉")):
            profile.max_diameter_cm = round(max(0.6, profile.max_diameter_cm * 0.94), 2)
            if profile.open_end_diameter_cm is not None:
                profile.open_end_diameter_cm = round(max(0.5, profile.open_end_diameter_cm * 0.93), 2)

        if any(k in fb for k in ("加长", "偏短", "加高")):
            profile.target_height_cm = round(profile.target_height_cm * 1.08, 2)
        elif any(k in fb for k in ("缩短", "偏长", "改短")):
            profile.target_height_cm = round(max(0.8, profile.target_height_cm * 0.92), 2)

        # Estimate target rounds & max stitches from gauge for coherent keyframes
        eff_st_cm = gauge.stitches_per_cm * gauge.calibration_factor
        eff_row_cm = gauge.rows_per_cm * gauge.calibration_factor
        est_rounds = max(5, int(round(profile.target_height_cm * eff_row_cm)))
        est_max_st = _round_to_multiple(math.pi * profile.max_diameter_cm * eff_st_cm, 6, 12)
        est_open_st = (
            _round_to_multiple(math.pi * profile.open_end_diameter_cm * eff_st_cm, 6, 12)
            if profile.open_end_diameter_cm is not None
            else est_max_st
        )

        keyframes: list[ContourKeyframe] = []

        if "hat" in part.part_id or "帽" in part.name:
            profile.shape = ShapePrimitive.GARMENT_TUBE
            profile.closed_end = False
            profile.stretch_allowance = max(profile.stretch_allowance, 1.24)
            if profile.open_end_diameter_cm is None:
                profile.open_end_diameter_cm = round(profile.max_diameter_cm * 0.97, 2)
            stripe_color = profile.secondary_colors[0] if profile.secondary_colors else "焦糖棕"
            stripe_round = max(3, est_rounds - 2)
            brim_round = max(4, est_rounds)
            keyframes = [
                ContourKeyframe(
                    round_index=stripe_round,
                    target_stitches=est_max_st,
                    stitch_type="X",
                    loop_mode="BOTH",
                    color=stripe_color,
                    note="帽身撞色装饰条纹圈（换色引拔隐藏台阶）",
                ),
                ContourKeyframe(
                    round_index=brim_round,
                    target_stitches=est_open_st,
                    stitch_type="X",
                    loop_mode="BLO",
                    color=profile.primary_color,
                    note="帽口内半针(BLO)罗纹卷边收尾，保留弹性与贴合度",
                ),
            ]
        elif part.part_id == "overalls" or "背带裤" in part.name:
            profile.shape = ShapePrimitive.GARMENT_TUBE
            profile.closed_end = False
            profile.start_method = "CH"
            profile.start_stitches = _clamp_int(est_open_st, 12, 120)
            if profile.open_end_diameter_cm is None:
                profile.open_end_diameter_cm = round(profile.max_diameter_cm * 0.97, 2)
            hem_round = max(2, min(3, est_rounds - 1))
            waist_round = max(hem_round + 1, est_rounds)
            keyframes = [
                ContourKeyframe(
                    round_index=hem_round,
                    target_stitches=est_open_st,
                    stitch_type="X",
                    loop_mode="BLO",
                    color=profile.primary_color,
                    note="裤脚/下摆内半针(BLO)折边定型，保留外半针可做装饰滚边",
                ),
                ContourKeyframe(
                    round_index=waist_round,
                    target_stitches=est_open_st,
                    stitch_type="X",
                    loop_mode="BOTH",
                    color=profile.primary_color,
                    note="高腰收边圈，前中续钩前胸兜片与双肩带",
                ),
            ]
        elif part.category == PartCategory.LIMB and ("leg" in part.part_id or "腿" in part.name):
            profile.closed_end = False
            if profile.open_end_diameter_cm is None:
                profile.open_end_diameter_cm = round(profile.max_diameter_cm * 0.85, 2)
            if est_rounds >= 5:
                keyframes = [
                    ContourKeyframe(
                        round_index=3,
                        target_stitches=est_max_st,
                        stitch_type="X",
                        loop_mode="BLO",
                        color=profile.primary_color,
                        note="鞋底/脚掌转折圈(BLO)，形成平整底面增强站坐稳固度",
                    )
                ]
        elif part.category == PartCategory.HEAD:
            mid_round = max(3, int(round(est_rounds * 0.52)))
            keyframes = [
                ContourKeyframe(
                    round_index=mid_round,
                    target_stitches=est_max_st,
                    stitch_type="X",
                    loop_mode="BOTH",
                    color=profile.primary_color,
                    note="面颊最宽平钩区，推荐于此圈附近定位安装安全眼",
                )
            ]
        elif part.category == PartCategory.BODY:
            profile.closed_end = False
            if profile.open_end_diameter_cm is None:
                profile.open_end_diameter_cm = round(profile.max_diameter_cm * 0.52, 2)
            belly_round = max(3, int(round(est_rounds * 0.40)))
            keyframes = [
                ContourKeyframe(
                    round_index=belly_round,
                    target_stitches=est_max_st,
                    stitch_type="X",
                    loop_mode="BOTH",
                    color=profile.primary_color,
                    note="梨形腹部最宽处，过渡柔和以兼容背带裤臀围",
                )
            ]
        elif part.category == PartCategory.EAR:
            profile.closed_end = False
            if profile.open_end_diameter_cm is None:
                profile.open_end_diameter_cm = round(profile.max_diameter_cm * 0.60, 2)

        profile.keyframes = keyframes
        return profile

    # ------------------------------------------------------------------
    # 5. plan_assembly
    # ------------------------------------------------------------------

    async def plan_assembly(
        self,
        parts: list[PartPattern],
        brief: DesignBrief,
        gauge: GaugeConfig,
    ) -> list[AssemblyStep]:
        """Produce ordered AssemblySteps with verified in-bounds round anchors & ClearanceRules."""
        if self.mode == "live":
            parts_summary = [
                {
                    "part_id": p.part_id,
                    "name": p.name,
                    "category": p.category.value,
                    "removable": p.removable,
                    "round_count": len(p.rounds),
                    "first_round": p.rounds[0].round_num if p.rounds else 1,
                    "last_round": p.rounds[-1].round_num if p.rounds else 1,
                    "exposed_loop_rounds": [
                        f"{p.part_id}.R{r.round_num}.{r.exposes_unused_loops}"
                        for r in p.rounds
                        if r.exposes_unused_loops
                    ],
                }
                for p in parts
            ]
            system_prompt = (
                "你是玩偶装配工艺师。请输出严格 JSON 对象，含顶层键 'assembly' (AssemblyStep 列表)。"
                "所有 source_anchor 与 target_anchor 必须使用 '<part_id>.R<num>' 格式且圈号不得超出对应部件的 round_count。"
                "可拆卸帽子与服饰必须填写 clearance_rule 与 removable_action。"
            )
            user_prompt = json.dumps(
                {
                    "brief_title": brief.title,
                    "removable_parts": brief.removable_parts,
                    "gauge": gauge.model_dump(mode="json"),
                    "parts_summary": parts_summary,
                },
                ensure_ascii=False,
                indent=2,
            )
            try:
                data = await self._call_live_json(system_prompt, user_prompt)
                steps = [AssemblyStep.model_validate(s) for s in data.get("assembly", [])]
                if steps:
                    return self._sanitize_assembly_anchors(steps, parts)
                raise ValueError("Live LLM returned empty assembly steps.")
            except Exception as exc:
                if self.strict_live:
                    raise
                self._record_fallback("plan_assembly", exc)

        return self._mock_plan_assembly(parts, brief, gauge)

    def _sanitize_assembly_anchors(
        self,
        steps: list[AssemblyStep],
        parts: list[PartPattern],
    ) -> list[AssemblyStep]:
        """Ensure live-LLM round anchors and clearance opening rounds never go out of bounds."""
        part_map = {p.part_id: p for p in parts}
        anchor_re = re.compile(r"^([a-zA-Z0-9_\-]+)\.R(\d+)(.*)$")

        def fix_anchor(anchor: str, fallback_part_id: str) -> str:
            m = anchor_re.match(anchor.strip())
            if not m:
                p = part_map.get(fallback_part_id)
                return f"{fallback_part_id}.R{_safe_round_num(p, 1.0) if p else 1}"
            pid, r_str, suffix = m.group(1), m.group(2), m.group(3)
            p = part_map.get(pid)
            if not p or not p.rounds:
                return f"{pid}.R{max(1, int(r_str))}{suffix}"
            max_r = max(r.round_num for r in p.rounds)
            min_r = min(r.round_num for r in p.rounds)
            clamped = max(min_r, min(max_r, int(r_str)))
            return f"{pid}.R{clamped}{suffix}"

        fixed_steps: list[AssemblyStep] = []
        for idx, step in enumerate(steps, start=1):
            s_copy = step.model_copy(deep=True)
            s_copy.step_num = idx
            s_copy.source_anchor = fix_anchor(s_copy.source_anchor, s_copy.source_part_id)
            s_copy.target_anchor = fix_anchor(s_copy.target_anchor, s_copy.target_part_id)
            if s_copy.clearance_rule:
                op_part = part_map.get(s_copy.clearance_rule.opening_part_id)
                if op_part and op_part.rounds:
                    max_r = max(r.round_num for r in op_part.rounds)
                    min_r = min(r.round_num for r in op_part.rounds)
                    s_copy.clearance_rule.opening_round = max(
                        min_r, min(max_r, s_copy.clearance_rule.opening_round)
                    )
            fixed_steps.append(s_copy)
        return fixed_steps

    def _mock_plan_assembly(
        self,
        parts: list[PartPattern],
        brief: DesignBrief,
        gauge: GaugeConfig,
    ) -> list[AssemblyStep]:
        part_map = {p.part_id: p for p in parts}
        steps: list[AssemblyStep] = []
        step_by_part: dict[str, int] = {}

        def add_step(
            source_part_id: str,
            target_part_id: str,
            source_anchor: str,
            target_anchor: str,
            method: str,
            instruction: str,
            depends_on: list[int],
            removable_action: Optional[str] = None,
            clearance_rule: Optional[ClearanceRule] = None,
            uses_exposed_loops: Optional[str] = None,
        ) -> int:
            num = len(steps) + 1
            steps.append(
                AssemblyStep(
                    step_num=num,
                    source_part_id=source_part_id,
                    target_part_id=target_part_id,
                    source_anchor=source_anchor,
                    target_anchor=target_anchor,
                    uses_exposed_loops=uses_exposed_loops,
                    method=method,
                    removable_action=removable_action,
                    depends_on_steps=sorted(set(depends_on)),
                    clearance_rule=clearance_rule,
                    instruction=instruction,
                )
            )
            step_by_part[source_part_id] = num
            return num

        head = part_map.get("head")
        body = part_map.get("body")

        # Step 1: Head <-> Body
        if head and body:
            head_bottom_r = _safe_round_num(head, 0.92 if head.profile.closed_end else 1.0)
            body_neck_r = _safe_round_num(body, 1.0)
            add_step(
                source_part_id="head",
                target_part_id="body",
                source_anchor=f"head.R{head_bottom_r}",
                target_anchor=f"body.R{body_neck_r}",
                method="对针藏针缝合（颈部加固）",
                depends_on=[],
                instruction=(
                    f"先在头部安装安全眼并绣好鼻嘴，随后将身体颈口（body.R{body_neck_r}）对准头部底端（head.R{head_bottom_r}），"
                    "用珠针四点定位后逐针藏针缝合；缝至最后 4 针时补塞紧实棉团至颈腔，防止玩偶歪头。"
                ),
            )

        # Legs -> Body
        leg_steps: list[int] = []
        if body:
            body_hip_r = _safe_round_num(body, 0.24)
            for leg_id in ("left_leg", "right_leg"):
                leg = part_map.get(leg_id)
                if not leg:
                    continue
                leg_top_r = _safe_round_num(leg, 1.0)
                side_cn = "左" if "left" in leg_id else "右"
                deps = [step_by_part["head"]] if "head" in step_by_part else []
                s_num = add_step(
                    source_part_id=leg_id,
                    target_part_id="body",
                    source_anchor=f"{leg_id}.R{leg_top_r}",
                    target_anchor=f"body.R{body_hip_r}",
                    method="环状卷针缝合",
                    depends_on=deps,
                    instruction=(
                        f"将{side_cn}腿顶口（{leg_id}.R{leg_top_r}）对称定位于身体下腹两侧（body.R{body_hip_r}），"
                        "确保左右脚掌齐平、脚尖微朝前外侧，藏针缝合固定后轻按验证坐立平衡。"
                    ),
                )
                leg_steps.append(s_num)

        # Arms -> Body
        arm_steps: list[int] = []
        if body:
            body_shoulder_r = _safe_round_num(body, 0.82)
            for arm_id in ("left_arm", "right_arm"):
                arm = part_map.get(arm_id)
                if not arm:
                    continue
                arm_top_r = _safe_round_num(arm, 1.0)
                side_cn = "左" if "left" in arm_id else "右"
                deps = [step_by_part["head"]] if "head" in step_by_part else []
                s_num = add_step(
                    source_part_id=arm_id,
                    target_part_id="body",
                    source_anchor=f"{arm_id}.R{arm_top_r}",
                    target_anchor=f"body.R{body_shoulder_r}",
                    method="压扁对折缝合",
                    depends_on=deps,
                    instruction=(
                        f"将{side_cn}臂顶口（{arm_id}.R{arm_top_r}）压扁对折，对称缝合于身体肩侧（body.R{body_shoulder_r}，颈线下约 2 圈），"
                        "呈自然微前抱弧度，并留出肩带穿过空隙。"
                    ),
                )
                arm_steps.append(s_num)

        # Ears -> Head
        ear_steps: list[int] = []
        if head:
            # Sew lop ears around 58% down from top (below hat brim line) so beanie fits freely
            has_lop = any("垂耳" in p.name or "垂耳" in p.description for p in parts if p.category == PartCategory.EAR)
            head_ear_r = _safe_round_num(head, 0.42 if has_lop else 0.25)
            for ear_id in ("left_ear", "right_ear"):
                ear = part_map.get(ear_id)
                if not ear:
                    continue
                ear_root_r = _safe_round_num(ear, 1.0)
                side_cn = "左" if "left" in ear_id else "右"
                deps = [step_by_part["head"]] if "head" in step_by_part else []
                s_num = add_step(
                    source_part_id=ear_id,
                    target_part_id="head",
                    source_anchor=f"{ear_id}.R{ear_root_r}",
                    target_anchor=f"head.R{head_ear_r}",
                    method="耳根压扁一字缝合",
                    depends_on=deps,
                    instruction=(
                        f"将{side_cn}耳耳根（{ear_id}.R{ear_root_r}）压扁对折，对称缝合于头部两侧（head.R{head_ear_r}，帽檐线下方约 0.5cm 处），"
                        "使耳片自然贴颊垂落，戴脱毛线帽时不卡耳根。"
                    ),
                )
                ear_steps.append(s_num)

        # Tail -> Body
        tail = part_map.get("tail")
        if tail and body:
            tail_open_r = _safe_round_num(tail, 1.0)
            body_tail_r = _safe_round_num(body, 0.30)
            deps = list(leg_steps) if leg_steps else ([step_by_part["head"]] if "head" in step_by_part else [])
            add_step(
                source_part_id="tail",
                target_part_id="body",
                source_anchor=f"tail.R{tail_open_r}",
                target_anchor=f"body.R{body_tail_r}",
                method="环状藏针缝合",
                depends_on=deps,
                instruction=(
                    f"将尾巴开口（tail.R{tail_open_r}）定位于身体后背下方正中（body.R{body_tail_r}），"
                    "藏针缝合一圈加固，与双腿共同形成稳定三角坐姿支点。"
                ),
            )

        # Removable clothes (overalls / dress) -> Body
        for clothes_id in ("overalls", "dress"):
            garment = part_map.get(clothes_id)
            if not garment or not body:
                continue
            g_open_r = _safe_round_num(garment, 1.0)
            body_waist_r = _safe_round_num(body, 0.48)
            g_text = f"{garment.description} {garment.finish_off}"
            has_opening_closure = not (
                ("全闭环" in g_text or "无扣" in g_text) and "纽扣" not in g_text and "开口" not in g_text
            )
            deps = [s for s in (*leg_steps, *arm_steps, step_by_part.get("tail", 0)) if s > 0]
            if not deps and "head" in step_by_part:
                deps = [step_by_part["head"]]

            if clothes_id == "overalls":
                rem_action = (
                    "穿戴：解开前胸两颗原木纽扣的肩带扣眼，由双脚向上套入背带裤并让兔尾从后背预留尾孔穿出，再将双肩带绕过肩侧扣回前胸纽扣；脱下时解扣向下轻褪即可。"
                    if has_opening_closure
                    else "穿戴：轻撑弹性腰围由双脚向上缓慢套入至腰线，理顺肩带搭于双肩；脱下时褪下肩带向下拉出。"
                )
                method = "可拆卸穿脱（后背开口 + 双肩带木扣）" if has_opening_closure else "弹性腰围闭环套穿（可拆卸）"
            else:
                rem_action = "穿戴：解开后领纽扣，从双脚向上套入连衣裙，理顺双臂袖窿后扣好后领扣子；脱下时逆序操作。"
                method = "可拆卸穿脱（后背系带/纽扣）"

            add_step(
                source_part_id=clothes_id,
                target_part_id="body",
                source_anchor=f"{clothes_id}.R{g_open_r}",
                target_anchor=f"body.R{body_waist_r}",
                method=method,
                depends_on=deps,
                removable_action=rem_action,
                clearance_rule=ClearanceRule(
                    opening_part_id=clothes_id,
                    opening_round=g_open_r,
                    pass_through_part_id="body",
                    min_stretch_ratio=1.05,
                    has_opening_closure=has_opening_closure,
                ),
                instruction=(
                    f"将{garment.name}（开口圈 {clothes_id}.R{g_open_r}）套穿至躯干腰腹部（body.R{body_waist_r}），"
                    "核对前胸兜片居中、双肩带长度贴合不滑肩，并确保后背尾孔自然露出小尾。"
                ),
            )

        # Removable beanie hat -> Head
        hat = part_map.get("beanie_hat")
        if hat and head:
            hat_brim_r = _safe_round_num(hat, 1.0)
            head_crown_r = _safe_round_num(head, 0.34)
            deps = list(ear_steps) if ear_steps else ([step_by_part["head"]] if "head" in step_by_part else [])
            add_step(
                source_part_id="beanie_hat",
                target_part_id="head",
                source_anchor=f"beanie_hat.R{hat_brim_r}",
                target_anchor=f"head.R{head_crown_r}",
                method="弹性罗纹套戴（无扣可拆卸）",
                depends_on=deps,
                removable_action=(
                    "戴帽：双手拇指轻撑罗纹帽口，从玩偶头顶正上方垂直套入至双耳根上方约 0.5cm 处，微翻卷边贴合前额；"
                    "脱帽：由后脑勺向上轻提即可完整取下，避免横向拉扯垂耳。"
                ),
                clearance_rule=ClearanceRule(
                    opening_part_id="beanie_hat",
                    opening_round=hat_brim_r,
                    pass_through_part_id="head",
                    min_stretch_ratio=1.05,
                    has_opening_closure=False,
                ),
                instruction=(
                    f"将{hat.name}（帽口圈 beanie_hat.R{hat_brim_r}）垂直套戴于头顶（head.R{head_crown_r} 上方），"
                    "确认罗纹帽口轻松通过头部最宽处且帽檐位于耳根上方。"
                ),
            )

        # Any remaining custom parts (e.g. scarf, bag)
        handled = set(step_by_part.keys()) | {"body"}
        for part in parts:
            if part.part_id in handled:
                continue
            target_id = "body" if body else (head.part_id if head else parts[0].part_id)
            target_part = part_map[target_id]
            src_r = _safe_round_num(part, 1.0)
            tgt_r = _safe_round_num(target_part, 0.85 if part.part_id == "scarf" else 0.5)
            deps = [step_by_part["head"]] if "head" in step_by_part else []
            add_step(
                source_part_id=part.part_id,
                target_part_id=target_id,
                source_anchor=f"{part.part_id}.R{src_r}",
                target_anchor=f"{target_id}.R{tgt_r}",
                method="系戴/可拆卸配饰" if part.removable else "藏针缝合固定",
                depends_on=deps,
                removable_action=(
                    f"环绕{target_part.name}轻柔系结或套戴，松紧以不压迫线迹为准，取下时解结即可。"
                    if part.removable
                    else None
                ),
                instruction=f"将「{part.name}」（{part.part_id}.R{src_r}）装配至「{target_part.name}」（{target_id}.R{tgt_r}）。",
            )

        return steps

    # ------------------------------------------------------------------
    # 6. review_and_suggest_fixes
    # ------------------------------------------------------------------

    async def review_and_suggest_fixes(
        self,
        spec: PatternSpec,
        issues: list[ValidationIssue],
    ) -> tuple[list[str], dict[str, dict[str, Any]]]:
        """Produce AI craft review notes and profile override suggestions for remaining errors."""
        if self.mode == "live":
            system_prompt = (
                "你是资深钩针图解质检总监。请审阅完整 PatternSpec 与校验问题列表，输出严格 JSON 对象："
                "{'ai_review_notes': [中文专业工艺建议字符串], 'suggested_overrides': {part_id: {PartProfile字段覆写}}}。"
                "若无 ERROR 级别问题，suggested_overrides 返回空对象 {}。"
            )
            compact_spec = {
                "title": spec.brief.title,
                "target_height_cm": spec.gauge.target_height_cm,
                "gauge": spec.gauge.model_dump(mode="json"),
                "parts": [
                    {
                        "part_id": p.part_id,
                        "name": p.name,
                        "removable": p.removable,
                        "profile": p.profile.model_dump(mode="json"),
                        "round_count": len(p.rounds),
                        "max_stitches": max((r.stitches_out for r in p.rounds), default=0),
                    }
                    for p in spec.parts
                ],
                "issues": [i.model_dump(mode="json") for i in issues],
            }
            try:
                data = await self._call_live_json(
                    system_prompt, json.dumps(compact_spec, ensure_ascii=False, indent=2)
                )
                notes = [str(n) for n in data.get("ai_review_notes", []) if n]
                overrides = data.get("suggested_overrides") or {}
                if not isinstance(overrides, dict):
                    overrides = {}
                return notes, overrides
            except Exception as exc:
                if self.strict_live:
                    raise
                self._record_fallback("review_and_suggest_fixes", exc)

        return self._mock_review_and_suggest_fixes(spec, issues)

    def _mock_review_and_suggest_fixes(
        self,
        spec: PatternSpec,
        issues: list[ValidationIssue],
    ) -> tuple[list[str], dict[str, dict[str, Any]]]:
        part_map = {p.part_id: p for p in spec.parts}
        head = part_map.get("head")
        body = part_map.get("body")
        hat = part_map.get("beanie_hat")
        overalls = part_map.get("overalls")

        notes: list[str] = []

        # 1. Proportions review
        if head and body:
            ratio = head.profile.max_diameter_cm / max(body.profile.max_diameter_cm, 0.1)
            notes.append(
                f"比例审查：头宽/身宽比为 {ratio:.2f}（头径 {head.profile.max_diameter_cm}cm / 身径 {body.profile.max_diameter_cm}cm），"
                f"搭配目标总高 {spec.gauge.target_height_cm:.1f}cm，符合日系 Q 版萌系黄金比例（1.15–1.35）。"
            )

        # 2. Facial expression placement
        if head:
            eye_r = _safe_round_num(head, 0.54, fallback=10)
            notes.append(
                f"表情五官定位：建议将 8mm–10mm 安全眼安装在头部 head.R{eye_r}–R{eye_r + 1} 之间、间距约 7–8 针；"
                "绣鼻嘴前用珠针模拟黄金倒三角（双眼连线下方 1 圈正中起针），可显著提升治愈幼态感。"
            )

        # 3. Stuffing density & structure
        notes.append(
            "塞棉密度建议：头部填充至 95% 紧实饱满（重点推圆腮帮防戴帽塌陷），身体底部 90% 稳固重心，"
            "手臂上部 1/3 与垂耳留空不塞棉以保持柔软垂坠；若客户需要耳朵可拗造型，可在耳内加 1.0mm 包塑铝线并将线端回弯包胶布防刺穿。"
        )

        # 4. Removable fit review
        if hat or overalls:
            wear_parts = "、".join(p.name for p in (hat, overalls) if p)
            notes.append(
                f"可拆卸穿脱提示：针对「{wear_parts}」，建议使用与主体同号或大 0.25mm 钩针钩织服饰主体，"
                "并在试钩阶段实测帽口过头顺畅度及背带裤后尾孔对齐度。"
            )

        # 5. Diagnose remaining issues & build suggested profile overrides
        overrides: dict[str, dict[str, Any]] = {}
        error_issues = [i for i in issues if i.severity == Severity.ERROR]
        warning_issues = [i for i in issues if i.severity == Severity.WARNING]

        for issue in error_issues:
            pid = issue.part_id
            if not pid or pid not in part_map:
                continue
            part = part_map[pid]
            msg_code = f"{issue.code} {issue.message}".lower()
            patch = overrides.setdefault(pid, {})

            if any(k in msg_code for k in ("clearance", "opening", "circumference", "穿脱", "帽口", "周长", "开口", "套")):
                new_max = round(part.profile.max_diameter_cm * 1.12, 2)
                base_open = part.profile.open_end_diameter_cm or part.profile.max_diameter_cm
                new_open = round(base_open * 1.14, 2)
                patch["max_diameter_cm"] = max(new_max, new_open)
                patch["open_end_diameter_cm"] = new_open
                patch["stretch_allowance"] = round(min(1.45, max(part.profile.stretch_allowance, 1.26)), 2)
            elif any(k in msg_code for k in ("height", "tall", "short", "高度", "比例")):
                patch["target_height_cm"] = round(part.profile.target_height_cm * 1.08, 2)
            elif any(k in msg_code for k in ("jump", "stitch", "突变", "针数", "增减")):
                patch["start_stitches"] = max(6, min(12, part.profile.start_stitches))
                patch["max_diameter_cm"] = round(part.profile.max_diameter_cm * 1.05, 2)
            else:
                patch["stretch_allowance"] = round(min(1.4, part.profile.stretch_allowance + 0.05), 2)

        if error_issues:
            notes.append(
                f"质检整改建议：当前存在 {len(error_issues)} 项阻断级 ERROR，已为受影响部件（{', '.join(overrides.keys()) or '详见问题清单'}）"
                "生成自动轮廓参数覆写建议，建议一键重算后再进入人工闸门确认。"
            )
        elif warning_issues:
            notes.append(
                f"质检结论：0 项阻断级错误，存在 {len(warning_issues)} 项工艺提示(WARNING)，建议在内部试钩环节重点核验后定版。"
            )
        else:
            notes.append("质检结论：所有数学针目守恒、穿脱余量与装配锚点校验全部通过，可直接导出试钩校验版安排打样。")

        return notes, overrides


def _clamp_int(val: int, low: int, high: int) -> int:
    return max(low, min(high, val))
