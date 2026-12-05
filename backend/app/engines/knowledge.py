"""Structured Crochet Craft Primitive Knowledge Base & Pure-Python Hybrid Retriever."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

from backend.app.config import PRIMITIVES_DIR
from backend.app.schemas.dsl import CraftReference, PartCategory, PartPattern, ShapePrimitive


VALID_CATEGORIES: frozenset[str] = frozenset({c.value for c in PartCategory} | {"technique"})
VALID_SHAPES: frozenset[str] = frozenset({s.value for s in ShapePrimitive})

_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_SANITIZE_ID_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _extract_terms(text: str) -> set[str]:
    """Extract Chinese character 2-grams (plus 1-gram fallback for single chars) and word tokens."""
    norm = _normalize_text(text)
    if not norm:
        return set()

    terms: set[str] = set()

    # ASCII / alphanumeric tokens (e.g. blo, flo, mr, ch, 6x, 3d)
    for tok in _ASCII_TOKEN_RE.findall(norm):
        terms.add(tok)
        if "_" in tok:
            for sub in tok.split("_"):
                if sub:
                    terms.add(sub)

    # Chinese character 2-grams (and 1-gram if isolated single char)
    for run in _CJK_RUN_RE.findall(norm):
        n = len(run)
        if n == 1:
            terms.add(run)
        else:
            for i in range(n - 1):
                terms.add(run[i : i + 2])

    return terms


def _extract_cjk_chars(text: str) -> set[str]:
    norm = _normalize_text(text)
    chars: set[str] = set()
    for run in _CJK_RUN_RE.findall(norm):
        chars.update(run)
    return chars


def _sanitize_id(value: str) -> str:
    cleaned = _SANITIZE_ID_RE.sub("_", value.strip()).strip("_")
    return cleaned or "part"


class CraftPrimitive(BaseModel):
    """Structured craft primitive stored in knowledge_base/primitives/*.json."""

    primitive_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    category: str = Field(min_length=1)
    shapes: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    removable_applicable: bool = False
    source_ref: str = ""
    applicable_conditions: str = ""
    recommended_params: dict[str, Any] = Field(default_factory=dict)
    craft_notes: str = ""
    pitfalls: list[str] = Field(default_factory=list)
    verified_count: int = Field(default=1, ge=1)

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        norm = value.strip().lower()
        if norm not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid primitive category '{value}'. Must be one of {sorted(VALID_CATEGORIES)}."
            )
        return norm

    @field_validator("shapes")
    @classmethod
    def validate_shapes(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for item in values:
            norm = item.strip().lower()
            if norm not in VALID_SHAPES:
                raise ValueError(
                    f"Invalid shape primitive '{item}'. Must be one of {sorted(VALID_SHAPES)}."
                )
            if norm not in normalized:
                normalized.append(norm)
        return normalized


class SearchResult(BaseModel):
    """Single craft primitive search result with normalized relevance score."""

    primitive: CraftPrimitive
    score: float = Field(ge=0.0, le=1.0)
    match_reasons: list[str] = Field(default_factory=list)


class _IndexedPrimitive:
    """Precomputed lexical index for fast pure-Python hybrid retrieval."""

    __slots__ = (
        "primitive",
        "norm_title",
        "title_terms",
        "body_terms",
        "body_chars",
        "norm_tags",
        "tag_terms",
    )

    def __init__(self, primitive: CraftPrimitive):
        self.primitive = primitive
        self.norm_title = _normalize_text(primitive.title)
        self.title_terms = _extract_terms(f"{primitive.title} {primitive.primitive_id}")

        body_text = " ".join(
            [
                primitive.title,
                primitive.primitive_id,
                " ".join(primitive.tags),
                primitive.applicable_conditions,
                primitive.craft_notes,
                " ".join(primitive.pitfalls),
            ]
        )
        self.body_terms = _extract_terms(body_text)
        self.body_chars = _extract_cjk_chars(body_text)
        self.norm_tags = [(_normalize_text(tag), tag) for tag in primitive.tags if tag.strip()]
        self.tag_terms = [(_extract_terms(norm_tag), raw_tag) for norm_tag, raw_tag in self.norm_tags]


class KnowledgeBase:
    """Loads, retrieves, and persists Crochet Craft Primitives without external ML dependencies."""

    def __init__(self, primitives_dir: Optional[Path] = None):
        self.primitives_dir: Path = Path(primitives_dir) if primitives_dir is not None else PRIMITIVES_DIR
        self._primitives: dict[str, CraftPrimitive] = {}
        self._index: dict[str, _IndexedPrimitive] = {}
        self._term_idf: dict[str, float] = {}
        self._tag_idf: dict[str, float] = {}
        self.reload()

    def reload(self) -> int:
        """Reload all *.json primitives from disk and rebuild in-memory lexical indices."""
        self._primitives.clear()
        self._index.clear()
        self._term_idf.clear()
        self._tag_idf.clear()

        if not self.primitives_dir.exists():
            return 0

        for json_path in sorted(self.primitives_dir.glob("*.json")):
            raw = json.loads(json_path.read_text(encoding="utf-8"))
            primitive = CraftPrimitive.model_validate(raw)
            self._primitives[primitive.primitive_id] = primitive
            self._index[primitive.primitive_id] = _IndexedPrimitive(primitive)

        self._rebuild_idf()
        return len(self._primitives)

    def _rebuild_idf(self) -> None:
        total_docs = max(len(self._index), 1)
        term_df: Counter[str] = Counter()
        tag_df: Counter[str] = Counter()

        for entry in self._index.values():
            for term in entry.body_terms:
                term_df[term] += 1
            seen_tags = {norm_tag for norm_tag, _ in entry.norm_tags}
            for norm_tag in seen_tags:
                tag_df[norm_tag] += 1

        self._term_idf = {
            term: math.log((total_docs + 1.0) / (df + 1.0)) + 1.0
            for term, df in term_df.items()
        }
        self._tag_idf = {
            tag: math.log((total_docs + 1.0) / (df + 1.0)) + 1.0
            for tag, df in tag_df.items()
        }

    def list_primitives(self, category: Optional[str] = None) -> list[CraftPrimitive]:
        """List all loaded primitives, optionally filtered by category."""
        items = list(self._primitives.values())
        if category is not None:
            cat = category.strip().lower()
            items = [p for p in items if p.category == cat]
        return sorted(items, key=lambda p: (p.category, p.primitive_id))

    def get_primitive(self, primitive_id: str) -> Optional[CraftPrimitive]:
        """Fetch a single primitive by its exact primitive_id."""
        return self._primitives.get(primitive_id)

    def search(
        self,
        query: str,
        category: Optional[str] = None,
        shape: Optional[str] = None,
        removable: Optional[bool] = None,
        top_k: int = 3,
    ) -> list[SearchResult]:
        """Hybrid pure-Python retrieval combining 2-gram + token + tag + metadata boosts."""
        if top_k <= 0 or not self._index:
            return []

        norm_query = _normalize_text(query)
        query_terms = _extract_terms(norm_query)
        query_chars = _extract_cjk_chars(norm_query)
        query_segments = [seg for seg in re.split(r"[\s,，、/|+]+", norm_query) if len(seg) >= 2]

        norm_category = category.strip().lower() if category else None
        norm_shape = shape.strip().lower() if shape else None

        has_query = bool(norm_query)
        has_any_signal = has_query or (norm_category is not None) or (norm_shape is not None) or (removable is not None)

        if not has_any_signal:
            ranked = sorted(
                self._primitives.values(),
                key=lambda p: (-p.verified_count, p.primitive_id),
            )[:top_k]
            return [
                SearchResult(primitive=p, score=0.5, match_reasons=["默认按验证次数排序"])
                for p in ranked
            ]

        default_idf = math.log((len(self._index) + 1.0) / 1.0) + 1.0
        query_idf_sum = sum(self._term_idf.get(t, default_idf) for t in query_terms) or 1.0

        results: list[SearchResult] = []

        for entry in self._index.values():
            prim = entry.primitive
            reasons: list[str] = []

            title_score = 0.0
            tag_score = 0.0
            body_score = 0.0

            if has_query:
                # 1. Title & primitive_id match (IDF-weighted term recall + direct substring boost)
                title_hits = query_terms & entry.title_terms
                if title_hits:
                    title_idf_hit = sum(self._term_idf.get(t, default_idf) for t in title_hits)
                    title_score = min(1.0, title_idf_hit / query_idf_sum)

                if norm_query in entry.norm_title:
                    title_score = 1.0
                    reasons.append("标题完整命中查询")
                else:
                    seg_hits = [seg for seg in query_segments if seg in entry.norm_title]
                    if seg_hits:
                        title_score = min(1.0, max(title_score, 0.55 + 0.15 * len(seg_hits)))
                        reasons.append(f"标题命中: {', '.join(seg_hits[:3])}")
                    elif title_hits:
                        reasons.append(f"标题词元重合({len(title_hits)}项)")

                # 2. Tag exact / substring / partial overlap boost (weighted by tag IDF)
                exact_matched_tags: list[str] = []
                partial_matched_tags: list[str] = []
                tag_signal = 0.0
                max_possible_tag_signal = 0.0

                # Estimate ideal tag signal scaled to query length so high-specificity tags stand out
                query_cjk_len = sum(len(r) for r in _CJK_RUN_RE.findall(norm_query))
                ideal_tag_slots = max(1.0, min(3.0, query_cjk_len / 3.0 if query_cjk_len else 1.5))
                max_possible_tag_signal = ideal_tag_slots * default_idf

                for (norm_tag, raw_tag), (t_terms, _) in zip(entry.norm_tags, entry.tag_terms):
                    t_idf = self._tag_idf.get(norm_tag, default_idf)
                    if norm_tag == norm_query:
                        tag_signal += t_idf * 1.6
                        exact_matched_tags.append(raw_tag)
                    elif len(norm_tag) >= 2 and (norm_tag in norm_query or norm_query in norm_tag):
                        # Substring match between query and tag; reward longer specific tags
                        coverage_bonus = 1.0 + min(0.5, len(norm_tag) / max(len(norm_query), 1))
                        tag_signal += t_idf * coverage_bonus
                        exact_matched_tags.append(raw_tag)
                    elif t_terms and query_terms:
                        overlap = query_terms & t_terms
                        if overlap:
                            overlap_ratio = len(overlap) / max(len(t_terms), 1)
                            tag_signal += t_idf * 0.55 * overlap_ratio
                            partial_matched_tags.append(raw_tag)

                if tag_signal > 0.0:
                    tag_score = min(1.0, tag_signal / max(max_possible_tag_signal, 1e-6))
                    if exact_matched_tags:
                        reasons.append(f"标签精确命中: {', '.join(exact_matched_tags[:4])}")
                    elif partial_matched_tags:
                        reasons.append(f"标签部分命中: {', '.join(partial_matched_tags[:3])}")

                # 3. Full-text body 2-gram + word token IDF recall (with gentle char fallback)
                body_hits = query_terms & entry.body_terms
                if body_hits:
                    body_idf_hit = sum(self._term_idf.get(t, default_idf) for t in body_hits)
                    body_score = min(1.0, body_idf_hit / query_idf_sum)
                    if not reasons:
                        reasons.append(f"工艺正文重合({len(body_hits)}项)")
                elif query_chars:
                    char_hits = query_chars & entry.body_chars
                    if char_hits:
                        body_score = 0.25 * (len(char_hits) / len(query_chars))
                        reasons.append("正文字符弱匹配")

            # 4. Metadata boosts
            weighted_sum = 0.0
            total_weight = 0.0

            if has_query:
                weighted_sum += 0.30 * title_score + 0.42 * tag_score + 0.28 * body_score
                total_weight += 1.0

            if norm_category is not None:
                total_weight += 0.22
                if prim.category == norm_category:
                    weighted_sum += 0.22
                    reasons.append(f"部位类别匹配: {prim.category}")

            if norm_shape is not None:
                total_weight += 0.18
                if norm_shape in prim.shapes:
                    weighted_sum += 0.18
                    reasons.append(f"基础几何匹配: {norm_shape}")

            if removable is not None:
                total_weight += 0.14
                if prim.removable_applicable == removable:
                    weighted_sum += 0.14
                    reasons.append("可拆卸工艺匹配" if removable else "固定结构工艺匹配")

            raw_score = weighted_sum / total_weight if total_weight > 0 else 0.0

            # Skip zero-match items unless query is empty and metadata didn't match anything
            if raw_score <= 0.0:
                continue

            # Small tie-breaker for higher verified_count without distorting ranking
            verified_bonus = min(0.015, 0.002 * max(prim.verified_count - 1, 0))
            final_score = round(min(1.0, max(0.0, raw_score + verified_bonus)), 4)

            results.append(
                SearchResult(
                    primitive=prim,
                    score=final_score,
                    match_reasons=reasons,
                )
            )

        results.sort(
            key=lambda r: (-r.score, -r.primitive.verified_count, r.primitive.primitive_id)
        )
        return results[:top_k]

    def save_verified_part_as_primitive(
        self,
        part: PartPattern,
        order_id: str,
        notes: str = "",
    ) -> CraftPrimitive:
        """Persist a verified part from Step 7 into primitives_dir and reload into memory."""
        safe_order = _sanitize_id(order_id)
        safe_part = _sanitize_id(part.part_id)
        primitive_id = f"verified_{safe_order}_{safe_part}"

        existing = self._primitives.get(primitive_id)
        verified_count = (existing.verified_count + 1) if existing else 1

        # Build rich tags from part attributes
        tags: list[str] = []
        candidates = [
            part.name,
            part.category.value,
            part.profile.shape.value,
            "已验证工艺",
            "试钩沉淀",
        ]
        if part.removable:
            candidates.append("可拆卸")
            candidates.append("穿脱")
        if part.profile.joined_rounds:
            candidates.append("引拔起立")
        else:
            candidates.append("螺旋钩织")

        # Include meaningful CJK phrases from part name & description
        for phrase in _CJK_RUN_RE.findall(part.name):
            if len(phrase) >= 2:
                candidates.append(phrase)

        for tag in candidates:
            cleaned = tag.strip()
            if cleaned and cleaned not in tags:
                tags.append(cleaned)

        max_stitches = max((r.stitches_out for r in part.rounds), default=part.profile.start_stitches)
        recommended_params: dict[str, Any] = {
            "target_height_cm": part.profile.target_height_cm,
            "max_diameter_cm": part.profile.max_diameter_cm,
            "start_method": part.profile.start_method,
            "start_stitches": part.profile.start_stitches,
            "closed_end": part.profile.closed_end,
            "joined_rounds": part.profile.joined_rounds,
            "stretch_allowance": part.profile.stretch_allowance,
            "total_rounds": len(part.rounds),
            "max_stitches_per_round": max_stitches,
            "estimated_yarn_grams": part.estimated_yarn_grams,
        }
        if part.profile.open_end_diameter_cm is not None:
            recommended_params["open_end_diameter_cm"] = part.profile.open_end_diameter_cm

        note_parts = [
            notes.strip(),
            part.description.strip(),
            f"塞棉说明：{part.stuffing_note.strip()}" if part.stuffing_note.strip() else "",
            f"收尾方式：{part.finish_off.strip()}" if part.finish_off.strip() else "",
        ]
        craft_notes = "；".join(p for p in note_parts if p) or f"来自工单 {order_id} 的实测已验证部件图解。"

        pitfalls: list[str] = []
        for assumption in part.assumptions:
            hint = f"（核查要点：{assumption.verification_hint}）" if assumption.verification_hint else ""
            pitfalls.append(f"{assumption.description}{hint}")
        if not pitfalls:
            pitfalls.append("试钩复刻时需先核对线材与钩针密度是否与原工单一致，必要时按比例微调总针数。")

        applicable_conditions = (
            f"适用于高度约 {part.profile.target_height_cm}cm、最大直径约 {part.profile.max_diameter_cm}cm 的"
            f"{'可拆卸' if part.removable else '固定式'}{part.name}部件（几何原型：{part.profile.shape.value}）。"
        )

        primitive = CraftPrimitive(
            primitive_id=primitive_id,
            title=f"{part.name}（实测验证工艺）",
            category=part.category.value,
            shapes=[part.profile.shape.value],
            tags=tags,
            removable_applicable=part.removable,
            source_ref=f"已验证工单沉淀 {order_id} / 部件 {part.part_id}",
            applicable_conditions=applicable_conditions,
            recommended_params=recommended_params,
            craft_notes=craft_notes,
            pitfalls=pitfalls,
            verified_count=verified_count,
        )

        self.primitives_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.primitives_dir / f"{primitive_id}.json"
        out_path.write_text(
            json.dumps(primitive.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.reload()
        return self._primitives[primitive_id]

    @staticmethod
    def to_craft_reference(result: SearchResult, differences: str = "") -> CraftReference:
        """Convert a SearchResult into a CraftReference suitable for PartPattern.craft_references."""
        prim = result.primitive
        return CraftReference(
            primitive_id=prim.primitive_id,
            title=prim.title,
            source_ref=prim.source_ref,
            applicable_conditions=prim.applicable_conditions,
            differences=differences or "按当前工单目标身高与实测线材密度缩放总针数与圈数。",
            adopted_notes=prim.craft_notes,
            match_score=result.score,
        )
