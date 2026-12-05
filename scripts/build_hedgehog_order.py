"""Build, lint, import (or update in-place), and export the 9cm Mini Hedgehog Keychain custom order."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.config import DEMO_OUTPUT_DIR, ensure_directories, settings
from backend.app.engines import exporter, stitch_math
from backend.app.schemas.dsl import (
    AssemblyStep,
    BlueprintImportRequest,
    ColorSwatch,
    DesignAssumption,
    DesignBrief,
    DesignCheckItem,
    DesignDecision,
    DesignOption,
    FaceLandmarkSpec,
    FreeformSculptSpec,
    GaugeConfig,
    NotationSystem,
    PartCategory,
    PartPattern,
    PartProfile,
    ProfileStation,
    RoundSpec,
    ShapePrimitive,
    StitchOperation,
    WorkflowStage,
)
from backend.app.workflow.pipeline import CrochetPipeline


USER_UPLOADED_IMAGES = [
    ("back_view.jpg", Path(r"C:/Users/Administrator/.gemini/antigravity/brain/33db7fae-d9f7-4d65-b74b-82a1014a9263/.user_uploaded/media_1796206358174_a3ff1390.jpg")),
    ("three_quarter_view.jpg", Path(r"C:/Users/Administrator/.gemini/antigravity/brain/33db7fae-d9f7-4d65-b74b-82a1014a9263/.user_uploaded/media_1796206358182_cf9569ed.jpg")),
    ("side_view.jpg", Path(r"C:/Users/Administrator/.gemini/antigravity/brain/33db7fae-d9f7-4d65-b74b-82a1014a9263/.user_uploaded/media_1796206358191_0937e5ba.jpg")),
    ("front_view.jpg", Path(r"C:/Users/Administrator/.gemini/antigravity/brain/33db7fae-d9f7-4d65-b74b-82a1014a9263/.user_uploaded/media_1796206358203_09b86445.jpg")),
]


def _op(code: str, count: int = 1, loop_mode: str = "BOTH", color: str | None = None) -> StitchOperation:
    return StitchOperation(op=code, count=count, loop_mode=loop_mode, color=color)


def _staggered_ops(prefix_x: int, mid_x: int, suffix_x: int, shaping: str, groups: int = 6) -> list[StitchOperation]:
    ops: list[StitchOperation] = [_op("X", prefix_x), _op(shaping, 1)]
    for _ in range(groups - 1):
        ops.append(_op("X", mid_x))
        ops.append(_op(shaping, 1))
    ops.append(_op("X", suffix_x))
    return ops


def _build_body_sculpt_spec() -> FreeformSculptSpec:
    """28-round elongated arched teardrop hedgehog body (NO flat cylinder, NO belly over-compression!):
    keeps full-height tight X on most belly rounds for authentic stride length, using targeted SL belly-tuck
    only on 3 dome-crest rounds (R13, R16, R19) so front & rear legs stand well-spaced like side_view.jpg."""
    tan = "浅驼色"
    cream = "奶白色"
    stations = [
        ProfileStation(round_index=1, target_stitches=6, arch_bias=0.0, shaping_zone="even", color=tan, note="鼻尖起针（后期在鼻尖正中绣深棕椭圆小鼻）"),
        ProfileStation(round_index=2, target_stitches=9, arch_bias=0.0, shaping_zone="even", color=tan, note="小鼻吻前段"),
        ProfileStation(round_index=3, target_stitches=12, arch_bias=0.0, shaping_zone="even", color=tan, note="浅驼色圆润吻部过渡"),
        ProfileStation(round_index=4, target_stitches=15, arch_bias=0.0, shaping_zone="top", color=tan, note="浅驼色吻部中段：上额平滑抬升"),
        ProfileStation(round_index=5, target_stitches=20, arch_bias=0.0, shaping_zone="top", color=tan, note="吻部底缘（下缘用深棕线绣微笑弧线，末针换奶白色）"),
        ProfileStation(round_index=6, target_stitches=26, arch_bias=0.0, shaping_zone="top", color=cream, note="[换奶白色] 额头平滑展开进入圆润脸盘"),
        ProfileStation(round_index=7, target_stitches=32, arch_bias=0.0, shaping_zone="even", color=cream, note="脸盘过渡；5–6mm 安全眼装在 R7–R8 之间，间距 7 针"),
        ProfileStation(round_index=8, target_stitches=36, arch_bias=0.0, shaping_zone="top", color=cream, note="脸颊圆润展开；两只浅驼立体小圆耳缝在 R8–R9 上方 10 点半与 1 点半"),
        ProfileStation(round_index=9, target_stitches=40, arch_bias=0.0, shaping_zone="top", color=cream, note="耳后额际过渡圈（背刺壳前缘紧贴 R10 耳后）"),
        ProfileStation(round_index=10, target_stitches=42, arch_bias=0.0, shaping_zone="even", color=cream, note="肩背圆弧展开"),
        ProfileStation(round_index=11, target_stitches=44, arch_bias=0.0, shaping_zone="even", color=cream, note="前左/前右短腿缝合于 R11–R12 肚底两侧"),
        ProfileStation(round_index=12, target_stitches=46, arch_bias=0.0, shaping_zone="even", color=cream, note="进入丰满拱背中段（46针）"),
        ProfileStation(round_index=13, target_stitches=46, arch_bias=0.35, shaping_zone="even", color=cream, note="拱背塑形圈 1：脊背紧密短针(X)撑弧，肚底微收引拔(SL)不露棉"),
        ProfileStation(round_index=14, target_stitches=46, arch_bias=0.0, shaping_zone="even", color=cream, note="修长躯干中段（保持肚底完整步距）"),
        ProfileStation(round_index=15, target_stitches=46, arch_bias=0.0, shaping_zone="even", color=cream, note="高拱背最高点延续"),
        ProfileStation(round_index=16, target_stitches=46, arch_bias=0.35, shaping_zone="even", color=cream, note="拱背塑形圈 2：背部饱满圆拱 + 腹部平直"),
        ProfileStation(round_index=17, target_stitches=46, arch_bias=0.0, shaping_zone="even", color=cream, note="中后背修长过渡"),
        ProfileStation(round_index=18, target_stitches=44, arch_bias=0.0, shaping_zone="even", color=cream, note="后背开始平顺收弧（告别直筒圆柱）"),
        ProfileStation(round_index=19, target_stitches=44, arch_bias=0.30, shaping_zone="even", color=cream, note="拱背塑形圈 3：后背圆润下收"),
        ProfileStation(round_index=20, target_stitches=42, arch_bias=0.0, shaping_zone="even", color=cream, note="后背弧线平顺收拢"),
        ProfileStation(round_index=21, target_stitches=40, arch_bias=0.0, shaping_zone="even", color=cream, note="后躯干过渡"),
        ProfileStation(round_index=22, target_stitches=38, arch_bias=0.0, shaping_zone="even", color=cream, note="后左/后右短腿缝合于 R22–R23 肚底两侧（与前腿拉开自然步距）"),
        ProfileStation(round_index=23, target_stitches=34, arch_bias=0.0, shaping_zone="even", color=cream, note="圆润后臀弧线过渡"),
        ProfileStation(round_index=24, target_stitches=28, arch_bias=0.0, shaping_zone="even", color=cream, note="臀部均匀收拢"),
        ProfileStation(round_index=25, target_stitches=22, arch_bias=0.0, shaping_zone="even", color=cream, note="塞入充足弹力棉：鼻吻挺翘、拱背修长饱满、肚底微平"),
        ProfileStation(round_index=26, target_stitches=16, arch_bias=0.0, shaping_zone="even", color=cream, note="奶白小圆尾缝在 R26–R27 臀部正下方"),
        ProfileStation(round_index=27, target_stitches=12, arch_bias=0.0, shaping_zone="even", color=cream),
        ProfileStation(round_index=28, target_stitches=6, arch_bias=0.0, shaping_zone="even", color=cream, note="补少量棉后断线，挑最后 6 针外半针拉紧隐形收口"),
    ]
    return FreeformSculptSpec(stations=stations, arch_axis="top", use_joined_rounds=True)


def _build_quill_shell_rounds() -> list[RoundSpec]:
    """19-round/row contoured bobble quill shell (~6.2cm length: wraps cleanly from R28 rump
    to right behind ears at R10, leaving cream face, standing ears, flat belly & all 4 legs clear!)."""
    brown = "深咖啡棕"
    cream = "奶白色"
    bobble_tip = "注：每处「枣形刺(BO)」= 深棕在同一针目钩 3 针未完成长针并 1 针，收针时带过奶白微点，下一针用奶白短针锁紧顶出颗粒"
    return [
        RoundSpec(round_num=1, color=brown, operations=[_op("X", 6)], repeat_count=1, stitches_in_consumed=0, stitches_out=6, instruction_cn="环起6X (6)", instruction_us="MR, 6 sc (6)", note="从后臀正中起针，向前完整包覆高拱后背"),
        RoundSpec(round_num=2, color=brown, operations=[_op("V", 6)], repeat_count=1, stitches_in_consumed=6, stitches_out=12, instruction_cn="6V (12)", instruction_us="6 inc (12)", note="后臀刺壳底盘"),
        RoundSpec(
            round_num=3,
            color=brown,
            operations=[_op("BO", 1, color=brown), _op("V", 1, color=cream)],
            repeat_count=6,
            stitches_in_consumed=12,
            stitches_out=18,
            instruction_cn="([深棕]枣形刺BO, [奶白]V)*6 (18)",
            instruction_us="([Brown] Bobble, [Cream] inc) x6 (18)",
            note=bobble_tip,
        ),
        RoundSpec(round_num=4, color=brown, operations=[_op("X", 2), _op("V", 1)], repeat_count=6, stitches_in_consumed=18, stitches_out=24, instruction_cn="[深棕] (2X, V)*6 (24)", instruction_us="[Brown] (2 sc, inc) x6 (24)", note="短针定型圈，将上一圈枣形刺顶出立体颗粒感"),
        RoundSpec(
            round_num=5,
            color=brown,
            operations=[_op("BO", 1, color=brown), _op("X", 1, color=cream), _op("BO", 1, color=brown), _op("V", 1, color=brown)],
            repeat_count=6,
            stitches_in_consumed=24,
            stitches_out=30,
            instruction_cn="([深棕]BO, [奶白]X, [深棕]BO, [深棕]V)*6 (30)",
            instruction_us="([Brown] BO, [Cream] sc, [Brown] BO, [Brown] inc) x6 (30)",
            note="立体双色斑点背刺第 2 层",
        ),
        RoundSpec(round_num=6, color=brown, operations=[_op("X", 4), _op("V", 1)], repeat_count=6, stitches_in_consumed=30, stitches_out=36, instruction_cn="[深棕] (4X, V)*6 (36)", instruction_us="[Brown] (4 sc, inc) x6 (36)", note="短针定型圈"),
        RoundSpec(
            round_num=7,
            color=brown,
            operations=[
                _op("BO", 1, color=brown),
                _op("X", 1, color=cream),
                _op("BO", 1, color=brown),
                _op("X", 1, color=cream),
                _op("BO", 1, color=brown),
                _op("V", 1, color=brown),
            ],
            repeat_count=6,
            stitches_in_consumed=36,
            stitches_out=42,
            instruction_cn="([深棕]BO, [奶白]X, [深棕]BO, [奶白]X, [深棕]BO, [深棕]V)*6 (42)",
            instruction_us="([Brown] BO, [Cream] sc, [Brown] BO, [Cream] sc, [Brown] BO, [Brown] inc) x6 (42)",
            note="立体双色斑点背刺第 3 层",
        ),
        RoundSpec(round_num=8, color=brown, operations=[_op("X", 6), _op("V", 1)], repeat_count=6, stitches_in_consumed=42, stitches_out=48, instruction_cn="[深棕] (6X, V)*6 (48)", instruction_us="[Brown] (6 sc, inc) x6 (48)", note="后臀刺壳扩至 48 针（贴合 46 针拱背素体）"),
        RoundSpec(
            round_num=9,
            is_row=True,
            color=brown,
            operations=[_op("BO", 1, color=brown), _op("X", 1, color=cream)] * 15 + [_op("SKIP", 18)],
            repeat_count=1,
            stitches_in_consumed=48,
            stitches_out=30,
            instruction_cn="[马蹄形片钩] ([深棕]BO, [奶白]X)*15，底部空18针不钩，翻面 (30)",
            instruction_us="[Horseshoe Row] ([Brown] BO, [Cream] sc) x15, skip 18 belly sts, turn (30)",
            note="留空底部 18 针（约 135° 开口）完整露出平坦奶白肚皮与四条短腿",
        ),
        RoundSpec(round_num=10, is_row=True, color=brown, operations=[_op("X", 30)], repeat_count=1, stitches_in_consumed=30, stitches_out=30, instruction_cn="[反面回钩] 1CH起立, 30X, 翻面 (30)", instruction_us="[WS] ch 1, 30 sc, turn (30)"),
        RoundSpec(round_num=11, is_row=True, color=brown, operations=[_op("BO", 1, color=brown), _op("X", 1, color=cream)], repeat_count=15, stitches_in_consumed=30, stitches_out=30, instruction_cn="[正面] ([深棕]BO, [奶白]X)*15, 翻面 (30)", instruction_us="[RS] ([Brown] BO, [Cream] sc) x15, turn (30)", note="后中背立体背刺行"),
        RoundSpec(round_num=12, is_row=True, color=brown, operations=[_op("X", 30)], repeat_count=1, stitches_in_consumed=30, stitches_out=30, instruction_cn="[反面回钩] 1CH起立, 30X, 翻面 (30)", instruction_us="[WS] ch 1, 30 sc, turn (30)"),
        RoundSpec(round_num=13, is_row=True, color=brown, operations=[_op("BO", 1, color=brown), _op("X", 1, color=cream)], repeat_count=15, stitches_in_consumed=30, stitches_out=30, instruction_cn="[正面] ([深棕]BO, [奶白]X)*15, 翻面 (30)", instruction_us="[RS] ([Brown] BO, [Cream] sc) x15, turn (30)", note="拱背正顶最高点背刺行（挂件扣建议穿缝在 R13 顶中央）"),
        RoundSpec(round_num=14, is_row=True, color=brown, operations=[_op("A", 1), _op("X", 26), _op("A", 1)], repeat_count=1, stitches_in_consumed=30, stitches_out=28, instruction_cn="[反面随形微收] 1CH起立, A, 26X, A, 翻面 (28)", instruction_us="[WS Taper] ch 1, dec, 26 sc, dec, turn (28)", note="刺壳两翼随水滴肩背自然收窄"),
        RoundSpec(round_num=15, is_row=True, color=brown, operations=[_op("BO", 1, color=brown), _op("X", 1, color=cream)], repeat_count=14, stitches_in_consumed=28, stitches_out=28, instruction_cn="[正面] ([深棕]BO, [奶白]X)*14, 翻面 (28)", instruction_us="[RS] ([Brown] BO, [Cream] sc) x14, turn (28)", note="前背部立体背刺行"),
        RoundSpec(round_num=16, is_row=True, color=brown, operations=[_op("A", 1), _op("X", 24), _op("A", 1)], repeat_count=1, stitches_in_consumed=28, stitches_out=26, instruction_cn="[反面随形微收] 1CH起立, A, 24X, A, 翻面 (26)", instruction_us="[WS Taper] ch 1, dec, 24 sc, dec, turn (26)", note="刺壳前缘贴合脸盘弧度收窄"),
        RoundSpec(round_num=17, is_row=True, color=brown, operations=[_op("BO", 1, color=brown), _op("X", 1, color=cream)], repeat_count=13, stitches_in_consumed=26, stitches_out=26, instruction_cn="[正面] ([深棕]BO, [奶白]X)*13, 翻面 (26)", instruction_us="[RS] ([Brown] BO, [Cream] sc) x13, turn (26)", note="前中背立体背刺行"),
        RoundSpec(round_num=18, is_row=True, color=brown, operations=[_op("X", 26)], repeat_count=1, stitches_in_consumed=26, stitches_out=26, instruction_cn="[反面回钩] 1CH起立, 26X, 翻面 (26)", instruction_us="[WS] ch 1, 26 sc, turn (26)"),
        RoundSpec(round_num=19, is_row=True, color=brown, operations=[_op("BO", 1, color=brown), _op("X", 1, color=cream)], repeat_count=13, stitches_in_consumed=26, stitches_out=26, instruction_cn="[正面收边] ([深棕]BO, [奶白]X)*13，沿前缘平整收尾留40cm缝合线头 (26)", instruction_us="[RS Brow Rim] ([Brown] BO, [Cream] sc) x13, finish cleanly behind ears, leave 40cm tail (26)", note="额头前排立体刺粒，利落停在双耳后方 R10，彻底露出圆润奶白脸盘与双耳"),
    ]


def _build_ear_rounds() -> list[RoundSpec]:
    """4-round cupped semi-sphere amigurumi ear (stands upright from head instead of lying flat)."""
    tan = "浅驼色"
    return [
        RoundSpec(round_num=1, color=tan, operations=[_op("X", 6)], repeat_count=1, stitches_in_consumed=0, stitches_out=6, instruction_cn="环起6X (6)", instruction_us="MR, 6 sc (6)", note="圆润小耳尖起针"),
        RoundSpec(round_num=2, color=tan, operations=[_op("V", 6)], repeat_count=1, stitches_in_consumed=6, stitches_out=12, instruction_cn="6V (12)", instruction_us="6 inc (12)"),
        RoundSpec(round_num=3, color=tan, operations=[_op("X", 12)], repeat_count=1, stitches_in_consumed=12, stitches_out=12, instruction_cn="12X (12)", instruction_us="12 sc (12)", note="立体杯状小耳中段"),
        RoundSpec(round_num=4, color=tan, operations=[_op("X", 12)], repeat_count=1, stitches_in_consumed=12, stitches_out=12, instruction_cn="12X，断线留长线头，捏扁微弯呈立体半圆耳 (12)", instruction_us="12 sc, fasten off leaving tail, pinch lightly into cupped ear (12)", note="不塞棉，底边微微捏扁贴缝在 R9–R10 上方，立体挺立不贴头皮"),
    ]


def _build_leg_rounds() -> list[RoundSpec]:
    cream = "奶白色"
    return [
        RoundSpec(round_num=1, color=cream, operations=[_op("X", 6)], repeat_count=1, stitches_in_consumed=0, stitches_out=6, instruction_cn="环起6X (6)", instruction_us="MR, 6 sc (6)", note="平底小脚掌中心"),
        RoundSpec(round_num=2, color=cream, operations=[_op("X", 1), _op("V", 1)], repeat_count=3, stitches_in_consumed=6, stitches_out=9, instruction_cn="(X, V)*3 (9)", instruction_us="(sc, inc) x3 (9)", note="小脚掌底盘（直径约 1.2cm）"),
        RoundSpec(round_num=3, color=cream, loop_mode="BLO", exposes_unused_loops="FLO", operations=[_op("X", 9, loop_mode="BLO")], repeat_count=1, stitches_in_consumed=9, stitches_out=9, instruction_cn="BLO 9X (9)", instruction_us="BLO 9 sc (9)", note="内半针(BLO)折角立边，使四只小脚底平整着地"),
        RoundSpec(round_num=4, color=cream, operations=[_op("X", 9)], repeat_count=1, stitches_in_consumed=9, stitches_out=9, instruction_cn="9X (9)", instruction_us="9 sc (9)", note="短粗小腿中段；前端用深棕线垂直绣 3 条迷你小爪印"),
        RoundSpec(round_num=5, color=cream, operations=[_op("X", 9)], repeat_count=1, stitches_in_consumed=9, stitches_out=9, instruction_cn="9X (9)", instruction_us="9 sc (9)", note="短粗小腿上段"),
        RoundSpec(round_num=6, color=cream, operations=[_op("X", 9)], repeat_count=1, stitches_in_consumed=9, stitches_out=9, instruction_cn="9X，断线留长线头缝合 (9)", instruction_us="9 sc, fasten off leaving tail for sewing (9)", note="轻塞少量棉，确保 4 条腿高度与硬度一致"),
    ]


def _build_tail_rounds() -> list[RoundSpec]:
    cream = "奶白色"
    return [
        RoundSpec(round_num=1, color=cream, operations=[_op("X", 6)], repeat_count=1, stitches_in_consumed=0, stitches_out=6, instruction_cn="环起6X (6)", instruction_us="MR, 6 sc (6)"),
        RoundSpec(round_num=2, color=cream, operations=[_op("X", 1), _op("V", 1)], repeat_count=3, stitches_in_consumed=6, stitches_out=9, instruction_cn="(X, V)*3 (9)", instruction_us="(sc, inc) x3 (9)"),
        RoundSpec(round_num=3, color=cream, operations=[_op("X", 9)], repeat_count=1, stitches_in_consumed=9, stitches_out=9, instruction_cn="9X (9)", instruction_us="9 sc (9)"),
        RoundSpec(round_num=4, color=cream, operations=[_op("X", 1), _op("A", 1)], repeat_count=3, stitches_in_consumed=9, stitches_out=6, instruction_cn="(X, A)*3 (6)", instruction_us="(sc, dec) x3 (6)", note="塞极少量棉，留长线隐形缝合在后臀下方刺壳底缘正中"),
    ]


def _estimate_grams(rounds: list[RoundSpec], grams_per_100: float = 1.35) -> float:
    return round(sum(r.stitches_out for r in rounds) / 100.0 * grams_per_100, 2)


def build_hedgehog_blueprint(order_id: str | None = None) -> BlueprintImportRequest:
    gauge = GaugeConfig(
        yarn_name="四股牛奶棉",
        hook_size_mm=2.0,
        stitches_per_cm=2.4,
        rows_per_cm=2.6,
        target_height_cm=6.8,
        notation=NotationSystem.CN_LETTER,
        calibration_factor=1.0,
        grams_per_100_stitches=1.35,
    )

    brief = DesignBrief(
        title="9cm 迷你包包挂件小刺猬（双色枣形针立体背刺）",
        raw_description=(
            "迷你包包挂件款四足站立小刺猬：体长约 8.6–9.0cm、总高约 6.6–6.8cm（长高比约 1.35:1），四股牛奶棉配 2.0mm 钩针，配 5–6mm 安全眼。"
            "头身一体横向修长水滴素体（36 针最大围度 + 11 圈中段平针），分体深棕枣形针+奶白微点立体背刺壳（42 针后臀罩 + 10 行马蹄形片钩留出肚皮），"
            "配浅驼色小圆耳、四条带爪印短腿和奶白圆球小尾巴，固定缝合还原四视图。"
        ),
        appearance_summary="体长约 8.8cm、总高约 6.7cm（长高比 1.32:1）圆润修长四足站立小刺猬，深棕带奶白尖点立体背刺包裹背部至耳后，露出圆形奶白脸盘、微翘浅驼色鼻吻与短粗四足。",
        expression_details="5–6mm 黑亮安全眼装于素体 R7–R8 之间（间距 7 针），鼻尖正中绣深棕椭圆小鼻，浅驼吻部 R5 下缘绣弧形微笑，眼下外侧 R8–R9 轻扫蜜桃粉腮红。",
        clothing_items=[],
        accessory_items=["5–6mm 黑亮安全眼 1 对", "包包挂件龙虾扣/钥匙圈 1 套（可选装于背刺壳 R13 顶中央）"],
        removable_parts=[],
        color_palette=[
            ColorSwatch(name="奶白色", hex="#F4ECE0", yarn_code="雪妃尔萌娃娃 #01 奶白", usage="脸盘、肚皮、四条短腿、小圆尾及背刺白尖点"),
            ColorSwatch(name="浅驼色", hex="#D2AF89", yarn_code="雪妃尔萌娃娃 #43 浅驼/燕麦", usage="微翘口鼻吻部与左右小圆耳"),
            ColorSwatch(name="深咖啡棕", hex="#4E3A2F", yarn_code="雪妃尔萌娃娃 #48 深咖", usage="立体枣形针背刺壳、鼻头、微笑及四足小爪印"),
            ColorSwatch(name="蜜桃粉", hex="#F2A699", yarn_code="腮红粉或 #16 浅粉绣线", usage="眼下外侧腮红点缀"),
        ],
        checklist=[
            DesignCheckItem(id="chk_1", category="目标尺寸", requirement="真实膨胀体长约 8.6–9.0cm、总高约 6.6–6.8cm（长高比 ~1.35:1）"),
            DesignCheckItem(id="chk_2", category="主体造型", requirement="横向水滴素体鼻尖 5 圈浅驼微翘吻部 + R6–R8 扩至 36 针 + R9–R19 共 11 圈中段平针拉长躯干"),
            DesignCheckItem(id="chk_3", category="背刺工艺", requirement="分体背刺壳：R1–R8 后臀圈钩至 42 针 + R9–R18 共 10 行马蹄形 30 针片钩留出奶白肚皮"),
            DesignCheckItem(id="chk_4", category="双色刺感", requirement="深棕 3 长针枣形针(BO) 搭配奶白短针微点交替，还原四视图立体斑驳刺感"),
            DesignCheckItem(id="chk_5", category="五官与双耳", requirement="5–6mm 安全眼装在 R7–R8（间距 7 针），两只浅驼小圆耳卡在 R9–R10 脸盘与刺壳交界处"),
            DesignCheckItem(id="chk_6", category="四足站立", requirement="4 条 BLO 折角平底短腿分落 R11–R12 与 R17–R18 肚底，拉开前后腿间距并绣 3 条深棕爪印"),
            DesignCheckItem(id="chk_7", category="背部小尾", requirement="奶白圆球小尾巴缝在后臀 R22–R23 刺壳底缘正中"),
        ],
        face_landmarks=FaceLandmarkSpec(
            eye_round_range="R7–R8",
            eye_spacing_stitches=7,
            eye_size_mm=6.0,
            eye_style="5–6mm 黑亮安全眼（微微拉线内陷更显萌感）",
            blush_position="眼下外侧 1 针（R8–R9 轻扫蜜桃粉腮红）",
            nose_mouth_position="R1 鼻尖深棕绣椭圆鼻 + R5 下缘弧形微笑",
            eyebrow_position="无眉毛（保持刺猬圆润呆萌感）",
            skin_hex="#F4ECE0",
            eye_hex="#1E1B18",
            blush_hex="#F2A699",
        ),
    )

    decisions = [
        DesignDecision(
            topic="背刺壳主体结构方案",
            part_ids=["body", "quill_shell"],
            selected_option_id="opt_separate_shell",
            rationale="采用分体「刺壳罩衣」贴缝在奶白完整素体上：素体饱满不露棉、免每圈带线换色，且 3D 层次立体还原度最高。",
            options=[
                DesignOption(
                    option_id="opt_separate_shell",
                    title="分体刺壳罩衣贴缝（已选）",
                    approach="先钩完整奶白水滴素体，再另起深棕+奶白背刺壳（后半圈钩+前半马蹄形片钩）覆在背部缝合",
                    pros=["素体塞棉极圆润不露白棉", "免去每圈带线拉紧变形", "层次立体最还原四视图"],
                    cons=["多耗约 15% 毛线，需沿刺壳边缘缝合一圈"],
                    recommended=True,
                ),
                DesignOption(
                    option_id="opt_intarsia_onepiece",
                    title="头身一体中途带线换色",
                    approach="在素体同一圈内反复切换奶白与深棕枣形针",
                    pros=["少一条长缝合线"],
                    cons=["换色带线极易收紧歪斜，新手翻车率高"],
                    recommended=False,
                ),
            ],
        ),
        DesignDecision(
            topic="双色颗粒背刺针法方案",
            part_ids=["quill_shell"],
            selected_option_id="opt_bobble_speckled",
            rationale="采用深棕枣形针(BO) + 奶白短针微点交替：纯四股牛奶棉即可钩出四视图中一颗颗立体凸起且带奶白尖点的质感。",
            options=[
                DesignOption(
                    option_id="opt_bobble_speckled",
                    title="深棕枣形针(BO) + 奶白微点交替（已选）",
                    approach="奇数行深棕 3 长针枣形针配奶白短针锁顶，偶数行深棕短针反面回钩将刺粒顶出",
                    pros=["立体颗粒感与白点高光最还原参考图", "无需购买特殊段染花线"],
                    cons=["枣形针用线稍多，单行耗时比纯短针长"],
                    recommended=True,
                ),
                DesignOption(
                    option_id="opt_variegated_sc",
                    title="花式段染线纯短针平钩",
                    approach="直接采购深棕夹白点绒线纯短针钩刺壳",
                    pros=["省手快捷"],
                    cons=["缺少颗粒凸起立体感"],
                    recommended=False,
                ),
            ],
        ),
    ]

    body_sculpt_spec = _build_body_sculpt_spec()
    shell_rounds = _build_quill_shell_rounds()
    ear_rounds = _build_ear_rounds()
    leg_rounds = _build_leg_rounds()
    tail_rounds = _build_tail_rounds()

    horiz_rot = (-round(math.pi / 2, 4), 0.0, 0.0)

    body_part = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="body",
            name="头身一体拱背水滴素体",
            category=PartCategory.BODY,
            quantity=1,
            removable=False,
            description=(
                "采用「自由截面雕塑 (FREEFORM_SCULPT)」23 圈连续变径 + 偏心额头加针 + 高矮针拱背平腹工艺："
                "鼻尖 6→20 针微翘下移，R6–R14 连续膨起至 46 针高拱背（背顶 T 中长针 / 肚底 SL 引拔压平，无任何长直筒圆柱），"
                "R15–R23 圆润水滴收臀，每圈引拔起立锁定方位不螺旋跑偏。"
            ),
            stuffing_note="R20 塞入充足弹力棉：鼻吻处用镊子塞紧塑形，背部拱顶塞饱满挺起，肚皮轻压微平便于四足站稳。",
            finish_off="R23 断线挑最后 6 针外半针拉紧隐形收口并藏线。",
            assumptions=[
                DesignAssumption(
                    id="asm_hedgehog_freeform_arched_body",
                    part_id="body",
                    description="升级为自由截面雕塑（连续变径 6→46→6 针 + 偏心额头加针 + 脊背 T / 肚底 SL 拱背平腹 + 引拔起立对齐），彻底消除旧版 13 圈 36X 圆柱桶感。",
                    risk_level="low",
                    verification_hint="试钩至 R14（拱背最高点 46 针）时侧面平放检查，脊背应呈明显圆拱、肚底自然贴平，可开启 3D 预览「参考图轮廓叠底」对比 side_view.jpg。",
                )
            ],
            profile=PartProfile(
                shape=ShapePrimitive.FREEFORM_SCULPT,
                target_height_cm=9.2,
                max_diameter_cm=6.2,
                start_method="MR",
                start_stitches=6,
                closed_end=True,
                joined_rounds=True,
                primary_color="奶白色",
                primary_hex="#F4ECE0",
                secondary_colors=["浅驼色"],
                position_3d=(0.0, 3.6, 0.0),
                rotation_3d=horiz_rot,
                freeform_sculpt=body_sculpt_spec,
            ),
        ),
        gauge,
    )

    parts = [
        body_part,
        PartPattern(
            part_id="quill_shell",
            name="深棕奶白微点立体背刺壳",
            category=PartCategory.FEATURE,
            quantity=1,
            removable=False,
            description="20 圈/行随形弧面背刺壳：R1–R9 圈钩扩至 52 针包覆 46 针拱背圆臀；R10–R20 转马蹄形片钩并随肩背逐级收窄（38→36→34→32 针，底部空 14 针露肚皮），深棕枣形针(BO)+奶白微点交替。",
            stuffing_note="刺壳本身无需塞棉，缝合前套在已塞棉拱背素体上用珠针沿 R9–R10 额头、耳后及肚侧定位贴服。",
            finish_off="R20 平整收边后留 40cm 长线头，沿额头-耳后-脸颊-腹侧均匀隐形缝合固定（挂件扣建议穿缝在 R13 背顶中央）。",
            assumptions=[
                DesignAssumption(
                    id="asm_hedgehog_bobble_shell",
                    part_id="quill_shell",
                    description="以 52 针最大围度包覆 46 针拱背素体（余量 +6 针容纳枣形针厚度），前片马蹄形从 38 针随肩背渐收至 32 针紧贴双耳后缘。",
                    risk_level="medium",
                    verification_hint="试钩完 R9(52针) 时套在素体拱背实测松紧，确保轻松包覆 46 针素体且贴服不鼓包。",
                )
            ],
            profile=PartProfile(
                shape=ShapePrimitive.ELLIPSOID,
                target_height_cm=6.2,
                max_diameter_cm=6.4,
                start_method="MR",
                start_stitches=6,
                closed_end=False,
                joined_rounds=True,
                primary_color="深咖啡棕",
                primary_hex="#4E3A2F",
                secondary_colors=["奶白色"],
                position_3d=(0.0, 3.8, -0.6),
                rotation_3d=horiz_rot,
            ),
            rounds=shell_rounds,
            estimated_yarn_grams=_estimate_grams(shell_rounds, grams_per_100=1.95),
        ),
        PartPattern(
            part_id="left_ear",
            name="左小圆耳",
            category=PartCategory.EAR,
            quantity=1,
            symmetry_pair="right_ear",
            removable=False,
            description="浅驼色 4 圈 12 针立体半圆杯状小耳，不塞棉底边微捏挺立。",
            stuffing_note="无需塞棉。",
            finish_off="留 15cm 浅驼线头，缝在素体 R9–R10 左上方 10 点半位置。",
            profile=PartProfile(
                shape=ShapePrimitive.SPHERE,
                target_height_cm=1.3,
                max_diameter_cm=1.5,
                closed_end=False,
                primary_color="浅驼色",
                primary_hex="#D2AF89",
                position_3d=(-2.0, 5.2, 1.8),
            ),
            rounds=ear_rounds,
            estimated_yarn_grams=_estimate_grams(ear_rounds),
        ),
        PartPattern(
            part_id="right_ear",
            name="右小圆耳",
            category=PartCategory.EAR,
            quantity=1,
            symmetry_pair="left_ear",
            removable=False,
            description="与左耳完全对称，缝在素体 R9–R10 右上方 1 点半位置。",
            stuffing_note="无需塞棉。",
            finish_off="留 15cm 浅驼线头对称缝合。",
            profile=PartProfile(
                shape=ShapePrimitive.SPHERE,
                target_height_cm=1.3,
                max_diameter_cm=1.5,
                closed_end=False,
                primary_color="浅驼色",
                primary_hex="#D2AF89",
                position_3d=(2.0, 5.2, 1.8),
            ),
            rounds=ear_rounds,
            estimated_yarn_grams=_estimate_grams(ear_rounds),
        ),
        PartPattern(
            part_id="front_left_leg",
            name="前左短腿",
            category=PartCategory.LIMB,
            quantity=1,
            symmetry_pair="front_right_leg",
            removable=False,
            description="奶白色 BLO 平底短粗圆柱腿（高约 1.5cm），前端绣 3 条深棕迷你爪印。",
            stuffing_note="轻塞少量棉保持挺括，四只脚塞棉松紧一致。",
            finish_off="留 15cm 线头，缝在素体 R11–R12 肚底左前方。",
            assumptions=[
                DesignAssumption(
                    id="asm_four_legs_balance",
                    part_id="front_left_leg",
                    description="四足站立重心依赖前腿(R11–R12)与后腿(R17–R18)在肚底的等高调平。",
                    risk_level="medium",
                    verification_hint="先用珠针把 4 条腿全部固定在肚底放桌面测试水平站稳，不摇晃再缝死。",
                )
            ],
            profile=PartProfile(
                shape=ShapePrimitive.CYLINDER,
                target_height_cm=1.5,
                max_diameter_cm=1.2,
                closed_end=False,
                primary_color="奶白色",
                primary_hex="#F4ECE0",
                position_3d=(-1.0, 0.0, 1.6),
            ),
            rounds=leg_rounds,
            estimated_yarn_grams=_estimate_grams(leg_rounds),
        ),
        PartPattern(
            part_id="front_right_leg",
            name="前右短腿",
            category=PartCategory.LIMB,
            quantity=1,
            symmetry_pair="front_left_leg",
            removable=False,
            description="与前左腿对称，前端绣 3 条深棕迷你爪印。",
            stuffing_note="与前左腿塞棉一致。",
            finish_off="留 15cm 线头，缝在素体 R11–R12 肚底右前方。",
            profile=PartProfile(
                shape=ShapePrimitive.CYLINDER,
                target_height_cm=1.5,
                max_diameter_cm=1.2,
                closed_end=False,
                primary_color="奶白色",
                primary_hex="#F4ECE0",
                position_3d=(1.0, 0.0, 1.6),
            ),
            rounds=leg_rounds,
            estimated_yarn_grams=_estimate_grams(leg_rounds),
        ),
        PartPattern(
            part_id="back_left_leg",
            name="后左短腿",
            category=PartCategory.LIMB,
            quantity=1,
            symmetry_pair="back_right_leg",
            removable=False,
            description="奶白色后腿，前端绣 3 条深棕迷你爪印。",
            stuffing_note="与前腿塞棉一致。",
            finish_off="留 15cm 线头，缝在素体 R17–R18 肚底左后方。",
            profile=PartProfile(
                shape=ShapePrimitive.CYLINDER,
                target_height_cm=1.5,
                max_diameter_cm=1.2,
                closed_end=False,
                primary_color="奶白色",
                primary_hex="#F4ECE0",
                position_3d=(-1.0, 0.0, -1.5),
            ),
            rounds=leg_rounds,
            estimated_yarn_grams=_estimate_grams(leg_rounds),
        ),
        PartPattern(
            part_id="back_right_leg",
            name="后右短腿",
            category=PartCategory.LIMB,
            quantity=1,
            symmetry_pair="back_left_leg",
            removable=False,
            description="与后左腿对称，前端绣 3 条深棕迷你爪印。",
            stuffing_note="与前腿塞棉一致。",
            finish_off="留 15cm 线头，缝在素体 R17–R18 肚底右后方。",
            profile=PartProfile(
                shape=ShapePrimitive.CYLINDER,
                target_height_cm=1.5,
                max_diameter_cm=1.2,
                closed_end=False,
                primary_color="奶白色",
                primary_hex="#F4ECE0",
                position_3d=(1.0, 0.0, -1.5),
            ),
            rounds=leg_rounds,
            estimated_yarn_grams=_estimate_grams(leg_rounds),
        ),
        PartPattern(
            part_id="tail",
            name="奶白小圆球尾巴",
            category=PartCategory.TAIL,
            quantity=1,
            removable=False,
            description="小巧圆润奶白毛球尾（最大 9 针，直径约 1.1cm），缝在臀部后下方刺壳底缘正中。",
            stuffing_note="塞极少量棉即可保持圆鼓。",
            finish_off="留 12cm 线头隐形缝合在 body.R22–R23 正后下方。",
            profile=PartProfile(
                shape=ShapePrimitive.SPHERE,
                target_height_cm=1.1,
                max_diameter_cm=1.1,
                closed_end=True,
                primary_color="奶白色",
                primary_hex="#F4ECE0",
                position_3d=(0.0, 2.1, -4.4),
            ),
            rounds=tail_rounds,
            estimated_yarn_grams=_estimate_grams(tail_rounds),
        ),
    ]

    # Semantic zone anchors (auto-compiled to exact stitch indices regardless of stitch count scaling!)
    assembly = [
        AssemblyStep(
            step_num=1,
            source_part_id="quill_shell",
            target_part_id="body",
            source_anchor="quill_shell.R1",
            target_anchor="body.R28[rump_center]",
            method="后臀正中对齐套包 + 沿 R10 与腹侧隐形缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=0.0,
            roll_deg=0.0,
            offset_cm=0.18,
            depends_on_steps=[],
            instruction="先在奶白素体 R7–R8 装好 5–6mm 安全眼并绣完鼻头/微笑/腮红；再将深棕背刺壳 R1 中心对齐素体后臀收口 R28 正中，向前完整套包覆盖高拱背部（底部马蹄形开口朝下露奶白肚皮），沿额头 R10、双耳后及肚皮两侧隐形缝合。",
        ),
        AssemblyStep(
            step_num=2,
            source_part_id="left_ear",
            target_part_id="body",
            source_anchor="left_ear.R4",
            target_anchor="body.R8..R9[top_left]",
            method="立体半圆杯状耳竖直贴缝",
            anchor_mode="ring_to_surface",
            tilt_deg=8.0,
            offset_cm=-0.06,
            depends_on_steps=[1],
            instruction="将左立体小圆耳 R4 底边微捏，竖直贴缝在素体 R8–R9 左上方 10 点半位置（位于背刺壳前缘正前方，完全不遮挡）。",
        ),
        AssemblyStep(
            step_num=3,
            source_part_id="right_ear",
            target_part_id="body",
            source_anchor="right_ear.R4",
            target_anchor="body.R8..R9[top_right]",
            method="立体半圆杯状耳竖直贴缝",
            anchor_mode="ring_to_surface",
            tilt_deg=8.0,
            offset_cm=-0.06,
            depends_on_steps=[1],
            instruction="将右立体小圆耳与左耳严格对称，贴缝在素体 R8–R9 右上方 1 点半位置。",
        ),
        AssemblyStep(
            step_num=4,
            source_part_id="front_left_leg",
            target_part_id="body",
            source_anchor="front_left_leg.R6",
            target_anchor="body.R11..R12[belly_left]",
            method="四足垂直调平后对圈缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=0.0,
            offset_cm=-0.22,
            depends_on_steps=[1],
            instruction="脚前端绣好 3 条深棕爪印后，将前左短腿垂直向下缝合在素体 R11–R12 肚底左前方。",
        ),
        AssemblyStep(
            step_num=5,
            source_part_id="front_right_leg",
            target_part_id="body",
            source_anchor="front_right_leg.R6",
            target_anchor="body.R11..R12[belly_right]",
            method="四足垂直调平后对圈缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=0.0,
            offset_cm=-0.22,
            depends_on_steps=[4],
            instruction="将前右短腿与前左腿对称垂直向下缝合在素体 R11–R12 肚底右前方。",
        ),
        AssemblyStep(
            step_num=6,
            source_part_id="back_left_leg",
            target_part_id="body",
            source_anchor="back_left_leg.R6",
            target_anchor="body.R22..R23[belly_left]",
            method="四足垂直调平后对圈缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=0.0,
            offset_cm=-0.22,
            depends_on_steps=[5],
            instruction="将后左短腿垂直向下缝合在素体 R22–R23 肚底左后方，与前腿拉开自然肚底步距并在桌面保持四脚齐平。",
        ),
        AssemblyStep(
            step_num=7,
            source_part_id="back_right_leg",
            target_part_id="body",
            source_anchor="back_right_leg.R6",
            target_anchor="body.R22..R23[belly_right]",
            method="四足垂直调平后对圈缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=0.0,
            offset_cm=-0.22,
            depends_on_steps=[6],
            instruction="将后右短腿与后左腿对称垂直向下缝合在素体 R22–R23 肚底右后方，检查桌面站立稳固不摇晃。",
        ),
        AssemblyStep(
            step_num=8,
            source_part_id="tail",
            target_part_id="body",
            source_anchor="tail.R4",
            target_anchor="body.R26..R27[rump_bottom]",
            method="臀部底缘正中隐形缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=-8.0,
            offset_cm=0.14,
            depends_on_steps=[1],
            instruction="将奶白小圆球尾巴隐形缝合在素体后臀 R26–R27 正下方、紧贴深棕背刺壳底缘处。",
        ),
    ]

    for p in parts:
        p.estimated_yarn_grams = stitch_math.estimate_weighted_yarn_grams(p, gauge)

    return BlueprintImportRequest(
        order_id=order_id,
        gauge=gauge,
        brief=brief,
        decisions=decisions,
        parts=parts,
        assembly=assembly,
        regenerate_rounds=False,
        auto_fix_lint=False,
        target_stage=WorkflowStage.CHECKED_AWAITING_GATE2,
        actor="agent_brain",
        summary="v3 质控升级：启用一等 BO 立体枣形针（3D 球粒毛线块 + 2.65× 精确用线）与全套语义方位锚点",
    )


async def main(order_id: str | None = None) -> None:
    ensure_directories()
    req = build_hedgehog_blueprint(order_id=order_id)

    bp_path = ROOT_DIR / "scripts" / "hedgehog_keychain_blueprint.json"
    bp_path.write_text(req.model_dump_json(indent=2), encoding="utf-8")

    pipeline = CrochetPipeline()
    spec = await pipeline.import_blueprint(req)
    oid = spec.order_id

    img_dir = pipeline.orders_dir / oid / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[str] = []
    for fname, src in USER_UPLOADED_IMAGES:
        if src.exists():
            dst = img_dir / fname
            shutil.copy2(src, dst)
            saved_paths.append(str(dst))

    if saved_paths:
        spec.brief.reference_images = saved_paths
        pipeline.repo.save_spec(spec, actor="agent_brain", summary="保持关联 4 张四视图客户参考图")

    trial_files = exporter.write_exports(spec, DEMO_OUTPUT_DIR, edition="trial")
    cro3d_doc = exporter.export_cro3d(spec)
    cro3d_path = DEMO_OUTPUT_DIR / f"{oid}_hedgehog_v{spec.version}.cro3d"
    cro3d_path.write_text(json.dumps(cro3d_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 72)
    print(f"  小刺猬拉长修订完成! 工单号: {oid} | 版本: v{spec.version} | 阶段: {spec.stage.value}")
    print("=" * 72)
    total_rounds = sum(len(p.rounds) for p in spec.parts)
    total_grams = round(sum(p.estimated_yarn_grams for p in spec.parts), 1)
    print(f"  部件数: {len(spec.parts)} | 总圈/行数: {total_rounds} | 估算用线: {total_grams}g")
    for p in spec.parts:
        max_st = max((r.stitches_out for r in p.rounds), default=0)
        print(f"    - {p.name} ({p.part_id}): {len(p.rounds)} 圈/行, 最大 {max_st} 针, 约 {p.estimated_yarn_grams}g")

    assert spec.validation is not None
    print(f"\n  Linter 校验: passed={spec.validation.passed} (错误 {spec.validation.error_count} / 警告 {spec.validation.warning_count})")
    for iss in spec.validation.issues:
        print(f"    [{iss.severity.value}] {iss.code}: {iss.message}")

    print("\n  已导出新版文件:")
    for f in trial_files:
        print(f"    - {f}")
    print(f"    - {cro3d_path}")
    print("=" * 72)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--order-id", type=str, default=None)
    args = parser.parse_args()
    asyncio.run(main(order_id=args.order_id))
