"""Phase 0 Doll BodyMetrics & AnchorMap schemas (strictly aligned with FINAL_PLAN.md)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


MetricUnit = Literal["cm", "sts", "round"]
MetricMethod = Literal["estimated", "measured_3d", "calibrated", "unavailable"]


class MetricValue(BaseModel):
    """Three-state (+ unavailable) metric value that never disguises estimates as measurements."""

    value: Optional[float] = Field(
        default=None,
        description="Numeric metric value; must be None when method == 'unavailable'.",
    )
    unit: MetricUnit = Field(description="Physical/crochet unit: cm | sts | round")
    method: MetricMethod = Field(
        description="Provenance: estimated | measured_3d | calibrated | unavailable"
    )
    source_formula: Optional[str] = Field(
        default=None,
        description="Deterministic formula, measurement source, or reason when unavailable.",
    )

    @model_validator(mode="after")
    def _validate_value_method_consistency(self) -> "MetricValue":
        if self.method == "unavailable":
            if self.value is not None:
                raise ValueError("MetricValue.value must be None when method is 'unavailable'")
        else:
            if self.value is None:
                raise ValueError(f"MetricValue.value is required when method is '{self.method}'")
        return self


class EffectiveGaugeMetrics(BaseModel):
    """Dual-regime gauge descriptor (unstuffed vs. stuffed) preserving C(cm) = N / eff_spc."""

    yarn_name: str
    hook_size_mm: float = Field(gt=0.0)
    stitches_per_cm: float = Field(gt=0.0, description="Nominal horizontal gauge (sts/cm)")
    rows_per_cm: float = Field(gt=0.0, description="Nominal vertical gauge (rows/cm)")
    calibration_factor: float = Field(default=1.0, gt=0.0)
    stuffing_inflate_factor: float = Field(
        default=1.0,
        ge=1.0,
        description="Stuffing expansion factor for amigurumi parts (>1.0 expands finished size)",
    )
    effective_unstuffed_stitches_per_cm: float = Field(
        gt=0.0,
        description="Unstuffed effective horizontal gauge (sts/cm): circ_cm = sts / eff_unstuffed_spc",
    )
    effective_unstuffed_rows_per_cm: float = Field(
        gt=0.0,
        description="Unstuffed effective vertical gauge (rows/cm)",
    )
    effective_stuffed_stitches_per_cm: float = Field(
        gt=0.0,
        description="Stuffed effective horizontal gauge (sts/cm): circ_cm = sts / eff_stuffed_spc",
    )
    effective_stuffed_rows_per_cm: float = Field(
        gt=0.0,
        description="Stuffed effective vertical gauge (rows/cm)",
    )
    stitch_width_cm: float = Field(gt=0.0, description="Unstuffed single stitch width w (cm)")
    row_height_cm: float = Field(gt=0.0, description="Unstuffed single row height h (cm)")


class BodyMetrics(BaseModel):
    """Canonical doll body measurement table derived deterministically from a compiled body."""

    schema_version: str = Field(default="1.0")
    body_hash: str = Field(min_length=8, description="Deterministic SHA-256 short hash of body spec")
    base_preset_id: Optional[str] = Field(default=None)
    gauge: EffectiveGaugeMetrics

    total_height: MetricValue
    head_circ: MetricValue
    neck_circ: MetricValue
    shoulder_span: MetricValue
    chest_circ: MetricValue
    waist_circ: MetricValue
    hip_circ: MetricValue
    arm_max_circ: MetricValue
    wrist_circ: MetricValue
    foot_length: MetricValue
    foot_width: MetricValue
    heel_instep_diag_circ: MetricValue


class AnchorPoint(BaseModel):
    """Semantic anatomical station bound to a real compiled RoundSpec."""

    logical_part_id: str = Field(description="Canonical studio part_id (e.g. head, body, left_leg)")
    round_index: int = Field(ge=1, description="1-based compiled RoundSpec.round_num")
    stitch_count: int = Field(ge=1, description="Exact compiled RoundSpec.stitches_out at round_index")
    y_ratio_hint: float = Field(
        ge=0.0,
        le=1.0,
        description="Normalized vertical ratio [0.0=bottom, 1.0=top] within the logical part",
    )
    part_aliases: list[str] = Field(
        default_factory=list,
        description="Alternative part IDs across DSL / merged-3D representations (e.g. branchJoin)",
    )
    semantic_zone: Optional[str] = Field(
        default=None,
        description="Optional circumferential zone hint (e.g. shoulder_left, shoulder_right)",
    )
    note: str = Field(default="")


REQUIRED_ANCHOR_NAMES: tuple[str, ...] = (
    "crown",
    "hairline",
    "neck_base",
    "shoulder_left",
    "shoulder_right",
    "chest_line",
    "waist_line",
    "hip_line",
    "crotch",
    "ankle_left",
    "ankle_right",
    "sole_center_left",
    "sole_center_right",
)


class AnchorMap(BaseModel):
    """Complete semantic anchor map shielding downstream outfits from topology differences."""

    schema_version: str = Field(default="1.0")
    body_hash: str = Field(min_length=8)
    base_preset_id: Optional[str] = Field(default=None)
    logical_part_aliases: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Mapping from logical part_id to aliased IDs (e.g. branchJoin leg->body merge)",
    )
    anchors: dict[str, AnchorPoint] = Field(
        default_factory=dict,
        description="Semantic station name -> AnchorPoint",
    )


class StudioFitBundle(BaseModel):
    """Read-only fit payload embedded into .cro3d extensions.studioFit (v1.0.0 compatible)."""

    schema_version: str = Field(default="1.0")
    body_hash: str = Field(min_length=8)
    base_preset_id: Optional[str] = Field(default=None)
    body_metrics: BodyMetrics
    anchor_map: AnchorMap
