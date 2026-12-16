"""Crochet DSL v1 - Single Source of Truth across all 7 workflow stages."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional, Literal

from pydantic import BaseModel, Field, ConfigDict, AliasChoices

from backend.app.schemas.doll_metrics import AnchorMap, BodyMetrics


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class WorkflowStage(str, Enum):
    CREATED = "created"
    BRIEF_READY = "brief_ready"
    PLANNED_AWAITING_GATE1 = "planned_awaiting_gate1"
    CRAFT_REFERENCED = "craft_referenced"
    PATTERN_GENERATED = "pattern_generated"
    ASSEMBLED = "assembled"
    CHECKED_AWAITING_GATE2 = "checked_awaiting_gate2"
    TEST_FEEDBACK_RECEIVED = "test_feedback_received"
    VERIFIED = "verified"


class NotationSystem(str, Enum):
    CN_LETTER = "CN_LETTER"
    US_TERM = "US_TERM"


class PartCategory(str, Enum):
    HEAD = "head"
    BODY = "body"
    LIMB = "limb"
    EAR = "ear"
    TAIL = "tail"
    CLOTHES = "clothes"
    ACCESSORY = "accessory"
    FEATURE = "feature"


class ShapePrimitive(str, Enum):
    SPHERE = "sphere"
    ELLIPSOID = "ellipsoid"
    PEAR = "pear"
    CYLINDER = "cylinder"
    CONE = "cone"
    OVAL_FLAT = "oval_flat"
    TUBE_CURVED = "tube_curved"
    GARMENT_TUBE = "garment_tube"
    GARMENT_FLAT = "garment_flat"
    STRAP = "strap"
    # v2 动漫 Q 版人物 & 娃衣专属高级结构原语
    HAIR_WIG = "hair_wig"
    JOINED_TUBES = "joined_tubes"
    RAGLAN_TOP = "raglan_top"
    PLEATED_SKIRT = "pleated_skirt"
    SHOE_BOOT = "shoe_boot"
    # v4 自由截面雕塑（非圆柱连续变径 + 拱背/平腹高矮针 + 偏心加减针 + 同圈V+A + 局部引返行）
    FREEFORM_SCULPT = "freeform_sculpt"
    # v5 物理世界 5 大拓扑积木补齐（通用 N 分叉 / 任意 2D 轮廓片 / 棱角盒体多角星 / 卷绕花带）
    MULTI_BRANCH = "multi_branch"
    FLAT_CONTOUR = "flat_contour"
    POLYHEDRON_BOX = "polyhedron_box"
    ROLLED_RIBBON = "rolled_ribbon"


class Severity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class GaugeConfig(BaseModel):
    yarn_name: str = Field(default="四股牛奶棉", description="线材名称")
    hook_size_mm: float = Field(default=2.0, gt=0.4, le=15.0, description="钩针型号(mm)")
    stitches_per_cm: float = Field(default=2.4, gt=0.5, le=10.0, description="每厘米短针数")
    rows_per_cm: float = Field(default=2.6, gt=0.5, le=10.0, description="每厘米行数/圈数")
    target_height_cm: float = Field(default=18.0, gt=3.0, le=100.0, description="目标成品总高度(cm)")
    notation: NotationSystem = Field(default=NotationSystem.CN_LETTER, description="默认图解术语制式")
    calibration_factor: float = Field(default=1.0, gt=0.5, le=1.8, description="试钩实测密度修正系数")
    grams_per_100_stitches: float = Field(default=1.35, gt=0.1, le=20.0, description="每100针估算用线克数")


class ColorSwatch(BaseModel):
    name: str
    hex: str = "#F5EFE6"
    yarn_code: str = ""
    usage: str = ""


class DesignCheckItem(BaseModel):
    id: str
    category: str
    requirement: str
    verified: bool = False
    notes: str = ""


class FaceLandmarkSpec(BaseModel):
    """动漫 Q 版人物 / 玩偶正面五官精准定位参数（用于交付 SVG 示意图与装配核对）。"""
    eye_round_range: str = "R11–R12"
    eye_spacing_stitches: int = Field(default=7, ge=2, le=24)
    eye_size_mm: float = Field(default=8.0, gt=2.0, le=24.0)
    eye_style: str = "动漫刺绣眼 / 安全眼"
    blush_position: str = "眼下外侧 1 针（R12–R13）"
    nose_mouth_position: str = "R12 中央横绣 2 针"
    eyebrow_position: str = "眼上方 2 圈（R9）斜绣 2 针"
    skin_hex: str = "#FDE8D7"
    eye_hex: str = "#2C241E"
    blush_hex: str = "#F4A7B9"


class DollFitSpec(BaseModel):
    """棉花娃娃 / 素体尺码适配规范（用于娃衣穿脱校验与交付尺码卡）。"""
    doll_preset: str = ""
    doll_label: str = ""
    head_circ_cm: Optional[float] = None
    neck_circ_cm: Optional[float] = None
    chest_circ_cm: Optional[float] = None
    waist_circ_cm: Optional[float] = None
    hip_circ_cm: Optional[float] = None
    fit_notes: str = ""


class DesignBrief(BaseModel):
    title: str
    raw_description: str
    reference_images: list[str] = Field(default_factory=list)
    appearance_summary: str = ""
    expression_details: str = ""
    clothing_items: list[str] = Field(default_factory=list)
    accessory_items: list[str] = Field(default_factory=list)
    removable_parts: list[str] = Field(default_factory=list)
    color_palette: list[ColorSwatch] = Field(default_factory=list)
    checklist: list[DesignCheckItem] = Field(default_factory=list)
    face_landmarks: Optional[FaceLandmarkSpec] = None
    doll_fit: Optional[DollFitSpec] = None


class DesignOption(BaseModel):
    option_id: str
    title: str
    approach: str
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    recommended: bool = False


class DesignDecision(BaseModel):
    topic: str
    part_ids: list[str] = Field(default_factory=list)
    selected_option_id: str
    rationale: str
    options: list[DesignOption] = Field(default_factory=list)


class ContourKeyframe(BaseModel):
    round_index: int = Field(ge=1)
    target_stitches: int = Field(ge=3)
    stitch_type: str = Field(default="X", description="基础针法: X/T/F")
    loop_mode: str = Field(default="BOTH", description="BOTH | BLO | FLO")
    color: Optional[str] = None
    note: str = ""


class HairStrandGroup(BaseModel):
    """动漫假发分组发片定义（刘海、鬓角、后发、呆毛等）。"""
    group_name: str
    strand_count: int = Field(ge=1, le=60)
    chain_length: int = Field(ge=3, le=60)
    stitch_pattern: str = Field(default="X_T_F", description="X_ONLY | X_T | X_T_F | CURL_V")
    base_stitches_per_strand: int = Field(default=1, ge=1, le=4)
    color: Optional[str] = None
    note: str = ""


class HairWigSpec(BaseModel):
    """动漫假发帽底 + 围绕底边分组发片规范。"""
    cap_max_stitches: Optional[int] = Field(default=None, ge=12, le=120)
    cap_rounds_after_inc: int = Field(default=2, ge=0, le=12)
    strand_groups: list[HairStrandGroup] = Field(default_factory=list)


class JoinedTubesSpec(BaseModel):
    """双腿锁针连体躯干 / 背带裤分腿合并规范。"""
    leg_end_stitches: int = Field(ge=6, le=60)
    bridge_chains: int = Field(default=3, ge=1, le=12)
    upper_rounds: int = Field(default=10, ge=2, le=40)
    waist_taper_stitches: Optional[int] = Field(default=None, ge=6, le=96)


class AsymmetricDirective(BaseModel):
    """局部偏心加减针塑形指令（脸颊鼓包、鞋头收针、翘臀、弯膝等）。"""
    round_num: int = Field(ge=2)
    zone: str = Field(default="front", description="front | back | left_right | toe")
    shaping_op: str = Field(default="V", description="V | A | TV | TA | W | M")
    cluster_count: int = Field(default=3, ge=1, le=12)
    note: str = ""


class RaglanTopSpec(BaseModel):
    """娃衣自上而下插肩袖上衣 / 后开襟开衫规范。"""
    neck_stitches: int = Field(ge=12, le=96)
    open_back: bool = True
    yoke_increase_rounds: int = Field(default=4, ge=2, le=12)
    sleeve_split_chains: int = Field(default=3, ge=1, le=8)
    body_rounds: int = Field(default=6, ge=2, le=30)
    sleeve_rounds: int = Field(default=4, ge=0, le=20)


class PleatedSkirtSpec(BaseModel):
    """娃衣放量百褶裙 / 洛丽塔裙摆 / 娃娃领规范。"""
    waist_stitches: int = Field(ge=12, le=120)
    open_back: bool = True
    pleat_multiplier: float = Field(default=2.0, ge=1.5, le=3.0)
    skirt_rounds: int = Field(default=6, ge=2, le=25)
    hem_stitch: str = Field(default="F", description="X | T | F")
    add_ruffle_edge: bool = False
    progressive_a_line: bool = Field(
        default=False,
        description="True=逐圈渐进 A 字外扩公主蓬蓬裙摆；False=首圈集中放量百褶裙",
    )


class ShoeBootSpec(BaseModel):
    """椭圆底 + BLO 立边 + 鞋头减针塑形鞋靴规范。"""
    sole_chain: int = Field(default=6, ge=4, le=16)
    sole_rounds: int = Field(default=3, ge=2, le=5)
    toe_decrease_rounds: int = Field(default=2, ge=1, le=4)
    cuff_rounds: int = Field(default=3, ge=1, le=14)
    strap_note: str = ""


class ProfileStation(BaseModel):
    """自由截面雕塑的关键截面控制点（连续变径 + 偏心加减针 + 拱背高矮针 + 同圈对冲 V+A + 局部引返行）。"""
    round_index: int = Field(ge=1, description="目标圈号（从 1 开始）")
    target_stitches: int = Field(ge=6, le=240, description="该圈目标针数")
    arch_bias: float = Field(
        default=0.0,
        ge=-1.0,
        le=1.0,
        description="拱弧偏置：+0.2~+1.0=脊背高针/腹部低针拱背下弯；-0.2~-1.0=下颌/腹部高针抬头；0=等高",
    )
    shaping_zone: str = Field(
        default="even",
        description="加减针集中方位：even(均匀错位) | top(顶部/脊背) | belly(底部/腹部) | front(前侧) | back(后侧) | sides(左右两侧) | outer(外侧)",
    )
    bend_pairs: int = Field(
        default=0,
        ge=0,
        le=6,
        description="同圈零和对冲塑形组数：在 bend_dir 侧排 k 组 V，正对面排 k 组 A，总针数不变却形成膝盖/脚踝/飞节折角",
    )
    bend_dir: str = Field(
        default="front",
        description="同圈 V+A 或局部引返行的外弯鼓出方位：front | back | left | right | top | belly",
    )
    short_rows: int = Field(
        default=0,
        ge=0,
        le=6,
        description="在该圈后插入的局部往返引返行数（只在 bend_dir 侧局部多钩半行，适合 45°~90° 大弯折且不漏棉）",
    )
    short_row_frac: float = Field(
        default=0.50,
        ge=0.30,
        le=0.75,
        description="局部引返行宽度占整圈针数的比例",
    )
    shaping_angle_frac: Optional[float] = Field(
        default=None,
        ge=0.0,
        lt=1.0,
        description="精确方位落针：该圈加/减针集中的真实方位角（整圈分数 0=右 0.25=前/顶 0.5=左 0.75=后/腹），优先级高于 shaping_zone",
    )
    shaping_spread: float = Field(
        default=0.35,
        ge=0.08,
        le=1.0,
        description="精确方位落针的扇区宽度（占整圈比例），对应真实鼓包/凹陷的角宽",
    )
    bend_angle_frac: Optional[float] = Field(
        default=None,
        ge=0.0,
        lt=1.0,
        description="同圈 V+A / 引返行的精确外弯方位角（整圈分数），优先级高于 bend_dir",
    )
    color: Optional[str] = None
    loop_mode: str = Field(default="BOTH", description="BOTH | BLO | FLO")
    note: str = ""


class FreeformSculptSpec(BaseModel):
    """非圆柱自由截面雕塑规范（用于拱背小动物、解剖腿/躯干、弯曲尾巴等高精度廓形还原）。"""
    stations: list[ProfileStation] = Field(default_factory=list)
    arch_axis: str = Field(
        default="top",
        description="主轴方位：top(1/4圈处，适用于水平卧姿旋转 -pi/2) | front(1/2圈处，适用于竖直站姿)",
    )
    use_joined_rounds: bool = Field(
        default=True,
        description="默认启用引拔起立对齐，避免螺旋偏移导致关节/拱背方位歪斜",
    )
    mirror_lr: bool = Field(
        default=False,
        description="True=自动左右镜像翻转每圈针序（左腿/左肢一键镜像生成对称右腿/右肢）",
    )
    enforce_readability: bool = Field(
        default=True,
        description="True=启用尺度分辨率与可钩性护栏（小针数自动降级过度碎针，优先输出清晰好数针的图解）",
    )
    stagger_phase: bool = Field(
        default=True,
        description="True=均匀(even)加减针圈沿前后轴镜像成对错峰，奇数余针居中，避免加减针叠在同一条竖线上形成棱线/鼓包",
    )


class MultiBranchSpec(BaseModel):
    """通用 N 分叉合并原语（2 顶爱心、双腿并身、五指手掌、鹿角、仙人掌分叉、章鱼等）。"""
    branch_count: int = Field(default=2, ge=2, le=8)
    branch_stitches: int = Field(default=12, ge=6, le=60)
    bridge_chains: int = Field(default=2, ge=0, le=10)
    post_merge_rounds: int = Field(default=8, ge=2, le=40)
    end_stitches: int = Field(default=6, ge=6, le=120)
    taper_mode: str = Field(default="heart_point", description="heart_point(尖底收口) | straight(直筒) | waist(收腰躯干)")
    branch_label: str = Field(default="分支小管")


class FlatContourSpec(BaseModel):
    """任意 2D 轮廓往返片原语（树叶、花瓣、羽毛、蝴蝶翅膀、云朵、领子、发片）。"""
    row_widths: list[int] = Field(default_factory=list, description="每行目标针数序列，例如 [2, 4, 6, 8, 8, 6, 4, 2]")
    stitch_type: str = Field(default="X", description="基础针法：X | T | F")
    add_border_round: bool = Field(default=True, description="是否在末尾追加一圈锁边/平滑轮廓圈")


class PolyhedronBoxSpec(BaseModel):
    """棱角多面体 / 方盒 / 多角星原语（定点转角 W 加针 + BLO 立体折棱）。"""
    sides: int = Field(default=4, ge=3, le=8, description="边数：3=三角锥, 4=方盒/书包/吐司, 5=五角星, 6=六边形")
    base_rounds: int = Field(default=4, ge=2, le=16, description="底面由中心向外转角加针圈数")
    wall_rounds: int = Field(default=6, ge=0, le=30, description="BLO 立边后的侧壁高度圈数（0=纯平面多边形/星星）")
    corner_op: str = Field(default="W", description="转角加针法：W(3针入1针尖角) | V(圆润转角)")
    closed_top: bool = Field(default=False, description="是否顶部对称转角收口成封闭方盒/抱枕")


class RolledRibbonSpec(BaseModel):
    """一维螺旋 / 波浪卷绕带原语（卷绕立体玫瑰花、螺旋卷发、藤蔓、荷叶边飘带）。"""
    base_chain: int = Field(default=30, ge=8, le=160)
    style: str = Field(default="rose_petal", description="rose_petal(卷绕玫瑰) | spiral_curl(螺旋卷发/藤蔓) | ruffle_wave(荷叶边波浪带)")
    petal_stitch: str = Field(default="F", description="花瓣/波浪主针法：X | T | F")
    petal_density: int = Field(default=3, ge=2, le=6, description="每针扩针密度（2=微卷, 3=标准螺旋/花瓣, 5=密波浪）")


class PartProfile(BaseModel):
    open_back_rows: int = Field(default=0, ge=0)
    foundation_chains: Optional[int] = None
    oval_base: Optional[dict[str, Any]] = None
    branch_join: Optional[dict[str, Any]] = None
    shape: ShapePrimitive
    target_height_cm: float = Field(gt=0.5)
    max_diameter_cm: float = Field(gt=0.4)
    start_method: str = Field(default="MR", description="MR(环形起针) | CH(锁针起针)")
    oval_chain: Optional[int] = Field(default=None, ge=2, le=59, description="闭合椭圆底绕钩锁针长度")
    oval_aspect_ratio: float = Field(default=1.0, ge=1.0, le=10.0, description="椭圆长轴/短轴比例")
    closed_start: bool = True
    mesh_shell_mode: Optional[str] = None
    open_arc_span_rad: Optional[float] = Field(default=None, ge=2.82, le=5.82)
    start_stitches: int = Field(default=6, ge=4, le=120)
    closed_end: bool = Field(default=True, description="结尾是否收口")
    intentional_ruffle: bool = Field(default=False, description="显式声明荷叶边或波浪扩针")
    open_vessel: bool = Field(default=False, description="末圈为刻意保留的容器开口")
    open_end_diameter_cm: Optional[float] = Field(default=None, description="开口端目标直径(cm)")
    joined_rounds: bool = Field(default=False, description="False=螺旋钩织, True=每圈引拔起立")
    primary_color: str = "奶白色"
    primary_hex: str = "#F7F1E3"
    secondary_colors: list[str] = Field(default_factory=list)
    keyframes: list[ContourKeyframe] = Field(default_factory=list)
    # 3D 预览默认相对坐标与旋转（单位 cm / 弧度）
    position_3d: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_3d: tuple[float, float, float] = (0.0, 0.0, 0.0)
    stretch_allowance: float = Field(default=1.18, ge=1.0, le=1.6, description="毛线横向弹性系数")
    # v2 高级原语扩展配置（均为可选，向后兼容）
    hair_wig: Optional[HairWigSpec] = None
    joined_tubes: Optional[JoinedTubesSpec] = None
    asymmetric_directives: list[AsymmetricDirective] = Field(default_factory=list)
    raglan_top: Optional[RaglanTopSpec] = None
    pleated_skirt: Optional[PleatedSkirtSpec] = None
    shoe_boot: Optional[ShoeBootSpec] = None
    # v4 自由截面雕塑配置
    freeform_sculpt: Optional[FreeformSculptSpec] = None
    # v5 物理世界 5 大拓扑积木扩展配置（可选，向后兼容）
    multi_branch: Optional[MultiBranchSpec] = None
    flat_contour: Optional[FlatContourSpec] = None
    polyhedron_box: Optional[PolyhedronBoxSpec] = None
    rolled_ribbon: Optional[RolledRibbonSpec] = None


class CraftReference(BaseModel):
    primitive_id: str
    title: str
    source_ref: str
    applicable_conditions: str
    differences: str
    adopted_notes: str
    match_score: float = Field(default=0.0, ge=0.0, le=1.0)


class DesignAssumption(BaseModel):
    id: str
    part_id: str
    description: str
    risk_level: str = Field(default="medium", description="low | medium | high")
    verification_hint: str = ""
    resolved: bool = False


class StitchOperation(BaseModel):
    op: str = Field(description="X, V, A, T, TV, TA, F, FV, FA, W, M, CH, SL, SKIP")
    count: int = Field(default=1, ge=1)
    loop_mode: str = Field(default="BOTH", description="BOTH | BLO | FLO")
    color: Optional[str] = None


class RoundSpec(BaseModel):
    shaping_zone: Optional[Literal["front", "back"]] = None
    joined_inputs: int = Field(default=0, ge=0, description="Additional live stitches incorporated from branch parts")
    round_num: int = Field(ge=1)
    is_row: bool = False
    loop_mode: str = "BOTH"
    color: str = "奶白色"
    operations: list[StitchOperation] = Field(default_factory=list)
    repeat_count: int = Field(default=1, ge=1)
    stitches_in_consumed: int = Field(ge=0)
    stitches_out: int = Field(ge=0)
    staggered: bool = False
    instruction_cn: str = ""
    instruction_us: str = ""
    exposes_unused_loops: Optional[str] = Field(
        default=None, description="使用 BLO 时暴露 FLO(外半针), 使用 FLO 时暴露 BLO(内半针)"
    )
    note: str = ""


class FlattenTopConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    enabled: bool = True
    transition_rounds: int = Field(default=3, ge=1, le=8, alias="transitionRounds")
    seam_closed: bool = Field(default=True, alias="seamClosed")
    fold_axis: Literal["x", "z"] = Field(default="x", alias="foldAxis")
    thickness_ratio: float = Field(default=0.34, ge=0.2, le=0.6, alias="thicknessRatio")


class PartPattern(BaseModel):
    flatten_top: bool | FlattenTopConfig | None = Field(default=None, validation_alias=AliasChoices("flatten_top", "flattenTop"), serialization_alias="flattenTop")
    part_id: str
    name: str
    category: PartCategory
    quantity: int = Field(default=1, ge=1, le=20)
    removable: bool = False
    symmetry_pair: Optional[str] = None
    description: str = ""
    profile: PartProfile
    craft_references: list[CraftReference] = Field(default_factory=list)
    assumptions: list[DesignAssumption] = Field(default_factory=list)
    rounds: list[RoundSpec] = Field(default_factory=list)
    estimated_yarn_grams: float = 0.0
    finish_off: str = "断线留长线头用于缝合"
    stuffing_note: str = ""
    wire_note: str = Field(default="", description="内置定型铝丝/骨架规格与走向说明")
    sculpt_thread_note: str = Field(default="", description="牵引拉线塑形点位（眼窝/脸颊/脚趾/臀线等后整理工艺）")


class ClearanceRule(BaseModel):
    opening_part_id: str
    opening_round: int = Field(ge=1)
    pass_through_part_id: str
    min_stretch_ratio: float = Field(default=1.05, ge=1.0, le=1.5)
    has_opening_closure: bool = Field(
        default=False, description="是否有纽扣/系带/后背开口以绕过紧领口约束"
    )


class AssemblyStep(BaseModel):
    join_style: Literal["flat_double", "sleeve_wrap", "full_rim"] = "flat_double"
    target_round: Optional[int] = Field(default=None, ge=1)
    stitch_range: Optional[tuple[int, int]] = None
    semantic_zone: Optional[str] = None
    join_stitches: Optional[int] = Field(default=None, ge=1, le=24)
    conform_strength: Optional[float] = Field(default=None, ge=0, le=1)
    clearance_cm: Optional[float] = Field(default=None, ge=0, le=2)
    attach_end: Literal["first", "last"] = "last"
    step_num: int = Field(ge=1)
    source_part_id: str
    target_part_id: str
    source_anchor: str
    target_anchor: str
    uses_exposed_loops: Optional[str] = Field(
        default=None, description="如 body.R6.FLO，用于校验 BLO/FLO 针位占用"
    )
    method: str
    removable_action: Optional[str] = None
    depends_on_steps: list[int] = Field(default_factory=list)
    clearance_rule: Optional[ClearanceRule] = None
    instruction: str
    # 可选 3D 空间缝合精确控制参数（用于 XPBD 装配器与标准 .cro3d 导出）
    anchor_mode: Optional[str] = Field(
        default=None, description="top_to_bottom | ring_to_ring | ring_to_surface | garment | torus_overlay"
    )
    tilt_deg: Optional[float] = Field(default=None, description="曲面缝合倾角(度)，负值自然下垂")
    roll_deg: Optional[float] = Field(default=None, description="曲面缝合滚转角(度)")
    offset_cm: Optional[float] = Field(default=None, description="沿法线/轴向嵌入深度(cm)")
    leg_slot: Optional[str] = Field(default=None, description="连体裆部腿孔槽位: left | right")
    flip_child: Optional[bool] = Field(default=None, description="ring_to_ring 时是否翻转子部件")
    wear_offset_y: Optional[float] = Field(default=None, description="娃衣穿戴相对父部件顶部的垂直偏移(cm)")


class ValidationIssue(BaseModel):
    code: str
    severity: Severity
    part_id: Optional[str] = None
    round_num: Optional[int] = None
    assembly_step: Optional[int] = None
    message: str
    suggestion: str = ""
    source: str = Field(default="linter", description="linter | ai_review")


class ValidationReport(BaseModel):
    passed: bool = False
    error_count: int = 0
    warning_count: int = 0
    issues: list[ValidationIssue] = Field(default_factory=list)
    ai_review_notes: list[str] = Field(default_factory=list)
    checked_at: str = Field(default_factory=utc_now_iso)


class RevisionLog(BaseModel):
    version: int
    stage: str
    timestamp: str = Field(default_factory=utc_now_iso)
    actor: str = Field(default="system", description="system | ai | human")
    summary: str
    changes: list[str] = Field(default_factory=list)


class TestCrochetFeedback(BaseModel):
    id: str
    submitted_at: str = Field(default_factory=utc_now_iso)
    tester_name: str = "内部试钩员"
    actual_yarn: str = "四股牛奶棉"
    actual_hook_mm: float = 2.0
    measured_height_cm: Optional[float] = None
    part_measurements: dict[str, float] = Field(default_factory=dict)
    fit_and_wear_notes: str = ""
    stability_notes: str = ""
    appearance_notes: str = ""
    requested_adjustments: list[str] = Field(default_factory=list)
    photos: list[str] = Field(default_factory=list)


class PatternSpec(BaseModel):
    order_id: str
    version: int = 1
    stage: WorkflowStage = WorkflowStage.CREATED
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    gauge: GaugeConfig = Field(default_factory=GaugeConfig)
    brief: DesignBrief
    decisions: list[DesignDecision] = Field(default_factory=list)
    parts: list[PartPattern] = Field(default_factory=list)
    assembly: list[AssemblyStep] = Field(default_factory=list)
    validation: Optional[ValidationReport] = None
    revisions: list[RevisionLog] = Field(default_factory=list)
    test_feedbacks: list[TestCrochetFeedback] = Field(default_factory=list)
    verified_at: Optional[str] = None
    exported_files: list[str] = Field(default_factory=list)
    base_preset_id: Optional[str] = None
    body_metrics: Optional[BodyMetrics] = None
    anchor_map: Optional[AnchorMap] = None


# --- API Request / Response Payloads ---

class CreateOrderRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    raw_description: str = Field(min_length=5)
    target_height_cm: float = Field(default=18.0, gt=3.0, le=100.0)
    yarn_preset: Optional[str] = Field(default="4ply_milk_cotton")
    yarn_name: Optional[str] = None
    hook_size_mm: Optional[float] = None
    stitches_per_cm: Optional[float] = None
    rows_per_cm: Optional[float] = None
    removable_parts: list[str] = Field(default_factory=list)
    notation: NotationSystem = NotationSystem.CN_LETTER
    reference_images: list[str] = Field(default_factory=list)


class Gate1DecisionRequest(BaseModel):
    approved: bool = True
    selected_options: dict[str, str] = Field(default_factory=dict, description="topic -> option_id")
    revision_notes: str = ""
    updated_removable_parts: Optional[list[str]] = None
    updated_target_height_cm: Optional[float] = None


class Gate2DecisionRequest(BaseModel):
    approved: bool = True
    revision_notes: str = ""
    resolved_assumption_ids: list[str] = Field(default_factory=list)


class SubmitFeedbackRequest(BaseModel):
    tester_name: str = "内部试钩员"
    actual_yarn: str = "四股牛奶棉"
    actual_hook_mm: float = 2.0
    measured_height_cm: Optional[float] = None
    part_measurements: dict[str, float] = Field(default_factory=dict)
    fit_and_wear_notes: str = ""
    stability_notes: str = ""
    appearance_notes: str = ""
    requested_adjustments: list[str] = Field(default_factory=list)
    part_scale_overrides: dict[str, float] = Field(
        default_factory=dict, description="局部部件直径/松紧缩放系数，例如 {'beanie_hat': 1.12}"
    )
    mark_verified: bool = False


class BlueprintImportRequest(BaseModel):
    """Agent-Brain 直连导入蓝图请求：由外部 AI（如 Antigravity）提供结构化规划，本地引擎负责算针与校验。"""
    order_id: Optional[str] = Field(default=None, description="若传入已有 order_id 则作为新版本修订更新")
    gauge: GaugeConfig = Field(default_factory=GaugeConfig)
    brief: DesignBrief
    decisions: list[DesignDecision] = Field(default_factory=list)
    parts: list[PartPattern] = Field(min_length=1)
    assembly: list[AssemblyStep] = Field(default_factory=list)
    regenerate_rounds: bool = Field(default=True, description="是否用 stitch_math 确定性重算所有未手工锁定部件的逐圈针法")
    auto_fix_lint: bool = Field(default=True, description="是否自动尝试修复可安全修复的 Linter 报错")
    target_stage: WorkflowStage = Field(default=WorkflowStage.CHECKED_AWAITING_GATE2)
    actor: str = Field(default="agent_brain")
    summary: str = Field(default="通过 Agent 大脑直连导入定制打版蓝图")
    base_preset_id: Optional[str] = Field(default=None, description="可选素体预设 ID（用于 BodyMetrics/AnchorMap 与 body_hash 追踪）")


class UpdateRoundRequest(BaseModel):
    """工作台前端单圈人工微调请求。"""
    expression: Optional[str] = Field(
        default=None, description="可选简写表达式，如 '(2X, V)*6' 或 '3X, 3V, 3X'，会自动解析为 operations 并重算进出针"
    )
    color: Optional[str] = None
    loop_mode: Optional[str] = Field(default=None, description="BOTH | BLO | FLO")
    note: Optional[str] = None
    instruction_cn: Optional[str] = None
    instruction_us: Optional[str] = None
