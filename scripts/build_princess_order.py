"""Build, lint, import (or update in-place), and export the 18cm Fairy-Tale Princess Doll order."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.config import DEMO_OUTPUT_DIR, ensure_directories
from backend.app.engines import exporter, stitch_math
from backend.app.schemas.dsl import (
    AssemblyStep,
    BlueprintImportRequest,
    ColorSwatch,
    ContourKeyframe,
    DesignAssumption,
    DesignBrief,
    DesignCheckItem,
    DesignDecision,
    DesignOption,
    DollFitSpec,
    FaceLandmarkSpec,
    FreeformSculptSpec,
    GaugeConfig,
    HairStrandGroup,
    HairWigSpec,
    JoinedTubesSpec,
    NotationSystem,
    PartCategory,
    PartPattern,
    PartProfile,
    PleatedSkirtSpec,
    ProfileStation,
    RaglanTopSpec,
    ShapePrimitive,
    ShoeBootSpec,
    WorkflowStage,
)
from backend.app.workflow.pipeline import CrochetPipeline


def build_princess_blueprint(order_id: str | None = None) -> BlueprintImportRequest:
    gauge = GaugeConfig(
        yarn_name="四股牛奶棉",
        hook_size_mm=2.0,
        stitches_per_cm=2.4,
        rows_per_cm=2.6,
        target_height_cm=18.0,
        notation=NotationSystem.CN_LETTER,
        calibration_factor=1.0,
        grams_per_100_stitches=1.35,
    )

    brief = DesignBrief(
        title="18cm 樱花粉童话小公主（素体+蓬蓬裙+金发+小皮鞋）",
        raw_description=(
            "18cm Q 版比例童话小公主钩织人偶：含完整浅肤色四肢与双腿连体素体、蜂蜜金齐刘海披肩卷发假发帽与小皇冠、"
            "可穿脱后开襟樱花粉公主上衣与双倍放量蕾丝边蓬蓬大摆裙、以及一对可穿脱玫瑰粉玛丽珍小皮鞋。"
        ),
        appearance_summary="成品总高约 18cm（头身比约 1:1.65）甜美 Q 版小公主：圆润浅肤色素体配蜂蜜金假发帽、左右公主长卷发与金色小皇冠，身穿樱花粉后开襟上衣与大摆百褶蓬蓬裙，脚穿玫瑰粉玛丽珍小皮鞋。",
        expression_details="8mm 亮黑安全眼装于头部 R11–R12（间距 8 针），眼下外侧 R12–R13 扫淡粉腮红，R12 中央浅粉短线绣微笑小嘴。",
        clothing_items=["樱花粉后开襟公主上衣", "樱花粉蕾丝边蓬蓬大摆裙"],
        accessory_items=["玫瑰粉玛丽珍小皮鞋 1 对", "金色迷你皇冠 1 顶", "8mm 黑亮安全眼 1 对"],
        removable_parts=["公主上衣", "蓬蓬大摆裙", "玛丽珍小皮鞋"],
        color_palette=[
            ColorSwatch(name="浅肤色", hex="#FDE8D7", yarn_code="雪妃尔萌娃娃 #04 肉粉肤", usage="头部、连体躯干、双臂与双腿"),
            ColorSwatch(name="焦糖金", hex="#C88A3B", yarn_code="雪妃尔萌娃娃 #43 焦糖金棕", usage="公主假发帽底、齐刘海及披肩长卷发"),
            ColorSwatch(name="樱花粉", hex="#F4A7B9", yarn_code="雪妃尔萌娃娃 #16 樱花粉", usage="公主蓬蓬裙上衣与A字大摆公主裙"),
            ColorSwatch(name="奶白色", hex="#FFF8F0", yarn_code="雪妃尔萌娃娃 #01 奶白", usage="中筒袜、裙摆花边点缀"),
            ColorSwatch(name="玫瑰粉", hex="#D96B8A", yarn_code="雪妃尔萌娃娃 #19 玫粉", usage="玛丽珍小皮鞋与鞋绊"),
            ColorSwatch(name="鎏金黄", hex="#FFD54F", yarn_code="雪妃尔萌娃娃 #34 亮金黄", usage="头顶迷你小皇冠"),
        ],
        checklist=[
            DesignCheckItem(id="pchk_1", category="素体比例", requirement="18cm Q版头身比（头围48针约6.4cm，腰围24针，双腿12针锁针连体）"),
            DesignCheckItem(id="pchk_2", category="头发结构", requirement="蜂蜜金假发帽底(54针包覆48针头) + 分组齐刘海/披肩长发片 + 迷你金皇冠"),
            DesignCheckItem(id="pchk_3", category="公主裙装", requirement="可穿脱后开襟插肩上衣 + 2.2倍放量长针大摆百褶蓬蓬裙"),
            DesignCheckItem(id="pchk_4", category="小皮鞋", requirement="椭圆底 + BLO立边 + 鞋头减针塑形玛丽珍小皮鞋，贴合12针小脚"),
        ],
        face_landmarks=FaceLandmarkSpec(
            eye_round_range="R11–R12",
            eye_spacing_stitches=8,
            eye_size_mm=8.0,
            eye_style="8mm 黑亮安全眼（拉线微内陷）",
            blush_position="眼下外侧 1 针（R12–R13 轻扫樱花粉腮红）",
            nose_mouth_position="R12 正中浅粉线横绣 2 针甜美小嘴",
            eyebrow_position="R9 蜂蜜金细线斜绣柔和弯眉",
            skin_hex="#FDE8D7",
            eye_hex="#231F20",
            blush_hex="#F4A7B9",
        ),
        doll_fit=DollFitSpec(
            doll_preset="18cm_q_doll",
            doll_label="18cm Q版定制素体",
            head_circ_cm=20.0,
            neck_circ_cm=5.0,
            chest_circ_cm=11.0,
            waist_circ_cm=10.0,
            hip_circ_cm=12.5,
            fit_notes="上衣与蓬蓬裙均采用后开襟设计，无需套过宽头围即可轻松穿脱。",
        ),
    )

    decisions = [
        DesignDecision(
            topic="公主裙结构拆分方案",
            part_ids=["dress_bodice", "princess_skirt"],
            selected_option_id="opt_two_piece_gown",
            rationale="采用「后开襟插肩上衣 + 高腰大摆百褶裙」组合：穿脱顺畅、腰线收束利落、裙摆 2.2 倍放量呈现饱满公主大裙摆。",
            options=[
                DesignOption(
                    option_id="opt_two_piece_gown",
                    title="后开襟上衣 + 大摆蓬蓬裙（已选）",
                    approach="分别利用 RAGLAN_TOP 与 PLEATED_SKIRT 原语生成可穿脱两件式礼服",
                    pros=["腰线清晰挺括", "穿脱不卡头", "裙摆自然蓬起"],
                    cons=["需分别缝一颗后背暗扣"],
                    recommended=True,
                ),
            ],
        )
    ]

    # 1. Head (Q-version plump sphere, 48 st max, 25 rounds -> true spherical 6.0 x 6.4 cm!)
    head = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="head",
            name="Q版圆润头部",
            category=PartCategory.HEAD,
            quantity=1,
            removable=False,
            description="浅肤色 48 针最大围度、25 圈饱满正圆 Q 版头（按真实弧长补足中段 11 圈平针避免扁头），底口收至 12 针与躯干脖颈无缝对接。",
            stuffing_note="R20 塞满高弹力棉，脸颊处撑圆，脖颈口预留支撑棉或定型棒。",
            finish_off="留 25cm 浅肤色线头与躯干 R15 脖口对针缝合。",
            profile=PartProfile(
                shape=ShapePrimitive.SPHERE,
                target_height_cm=6.2,
                max_diameter_cm=6.4,
                start_method="MR",
                start_stitches=6,
                closed_end=False,
                open_end_diameter_cm=1.6,
                primary_color="浅肤色",
                primary_hex="#FDE8D7",
                position_3d=(0.0, 12.2, 0.0),
                keyframes=[
                    ContourKeyframe(round_index=1, target_stitches=6, note="头顶环起"),
                    ContourKeyframe(round_index=8, target_stitches=48, note="头围加针完成(48针)"),
                    ContourKeyframe(round_index=19, target_stitches=48, note="饱满正圆脸部平钩段(R13-R14装8mm安全眼)"),
                    ContourKeyframe(round_index=23, target_stitches=24, note="下颌圆润收拢"),
                    ContourKeyframe(round_index=25, target_stitches=12, note="脖口12针收尾"),
                ],
            ),
        ),
        gauge,
    )

    # 2. Body (two-leg joined torso, 14 st sculpted thighs + 2CH crotch bridge -> 32 st hip -> cinched waist -> 12 st neck)
    body = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="body",
            name="双腿连体解剖躯干素体",
            category=PartCategory.BODY,
            quantity=1,
            removable=False,
            description="双腿 14 针经 2CH 裆部桥接连体合并（32针饱满臀围），逐圈收出纤细公主腰与 12 针脖颈。",
            stuffing_note="臀部与胸廓塞棉饱满挺拔，腰部略减 15% 棉花突出腰线，脖颈处务必塞紧防歪头。",
            wire_note="1.2mm 定型铝丝从腰腹直穿入脖颈与头部中心，保持 18cm 人偶挺拔站姿。",
            sculpt_thread_note="臀部下缘中央垂直轻拉 1 道 2mm 牵引线，强化自然臀线。",
            finish_off="R15 收至 12 针断线，与头部底口无缝缝合。",
            profile=PartProfile(
                shape=ShapePrimitive.JOINED_TUBES,
                target_height_cm=6.0,
                max_diameter_cm=4.2,
                start_method="CH",
                start_stitches=32,
                closed_end=False,
                open_end_diameter_cm=1.6,
                primary_color="浅肤色",
                primary_hex="#FDE8D7",
                position_3d=(0.0, 5.5, 0.0),
                joined_tubes=JoinedTubesSpec(
                    leg_end_stitches=14,
                    bridge_chains=2,
                    upper_rounds=14,
                    waist_taper_stitches=12,
                ),
            ),
        ),
        gauge,
    )

    # 3. Left & Right Anatomical Legs (FREEFORM_SCULPT: BLO sole -> slim 10-st ankle -> contoured 12-st calf -> V+A knee -> 14-st thigh, true L/R mirrored!)
    left_leg = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="left_leg",
            name="左腿（解剖精细版）",
            category=PartCategory.LIMB,
            quantity=1,
            symmetry_pair="right_leg",
            removable=False,
            description="非圆柱解剖腿：奶白中筒袜（脚掌BLO折棱 → 10针细脚踝 → 后侧微鼓12针小腿肚）+ 浅肤色前V后A膝盖微曲 → 14针外侧圆润大腿。",
            stuffing_note="脚掌与小腿肚塞棉扎实，脚踝适度偏软以保留收细曲线，大腿饱满塞棉。",
            wire_note="1.2mm 定型铝丝 18cm 对折穿入双腿至臀部，支撑细脚踝站立与膝盖自然微弯。",
            sculpt_thread_note="可选在膝窝后侧内轻拉 1 针隐藏牵引线强化腿部曲线。",
            finish_off="R14 不断线直接与右腿经 2CH 裆部桥接合并。",
            profile=PartProfile(
                shape=ShapePrimitive.FREEFORM_SCULPT,
                target_height_cm=5.4,
                max_diameter_cm=1.9,
                start_method="MR",
                start_stitches=6,
                closed_end=False,
                open_end_diameter_cm=1.9,
                joined_rounds=True,
                primary_color="奶白色",
                primary_hex="#FFF8F0",
                secondary_colors=["浅肤色"],
                position_3d=(-1.1, 0.0, 0.0),
                freeform_sculpt=FreeformSculptSpec(
                    stations=[
                        ProfileStation(round_index=1, target_stitches=6, color="奶白色", note="小脚底环起"),
                        ProfileStation(round_index=2, target_stitches=12, color="奶白色", note="椭圆小脚掌展开12针"),
                        ProfileStation(round_index=3, target_stitches=12, loop_mode="BLO", color="奶白色", note="BLO立边塑出平底脚掌棱线"),
                        ProfileStation(round_index=5, target_stitches=10, shaping_zone="front", color="奶白色", note="前侧收针勾勒脚背与10针纤细脚踝"),
                        ProfileStation(round_index=8, target_stitches=12, shaping_zone="back", color="奶白色", note="后侧偏心加针塑造饱满12针小腿肚(中筒袜段)"),
                        ProfileStation(round_index=9, target_stitches=12, bend_pairs=1, bend_dir="front", color="浅肤色", note="[换浅肤色] 膝盖同圈对冲塑形(前V微凸/后A膝窝收折)"),
                        ProfileStation(round_index=12, target_stitches=14, shaping_zone="outer", color="浅肤色", note="大腿外侧圆润渐粗至14针"),
                        ProfileStation(round_index=14, target_stitches=14, color="浅肤色", note="腿顶14针接入连体躯干"),
                    ],
                    arch_axis="front",
                    use_joined_rounds=True,
                    mirror_lr=False,
                    enforce_readability=True,
                ),
            ),
        ),
        gauge,
    )
    right_leg = stitch_math.mirror_part_pattern(left_leg, new_part_id="right_leg", new_name="右腿（左右镜像精细版）")
    right_leg.symmetry_pair = "left_leg"

    # 4. Left & Right Sculpted Arms (contoured hand -> slim 8-st wrist -> soft 10-st upper arm, L/R mirrored!)
    left_arm = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="left_arm",
            name="左臂（精细手腕版）",
            category=PartCategory.LIMB,
            quantity=1,
            symmetry_pair="right_arm",
            removable=False,
            description="圆润9针小手掌 → 8针纤细手腕 → 柔和10针上臂过渡，缝于肩侧自然垂落。",
            stuffing_note="小手掌轻塞棉，上臂少塞棉让双臂自然贴身下垂不僵硬。",
            wire_note="可选穿入 0.8mm 细铝丝方便微调公主手势。",
            finish_off="留 15cm 线头对折缝合于躯干肩侧。",
            profile=PartProfile(
                shape=ShapePrimitive.FREEFORM_SCULPT,
                target_height_cm=4.0,
                max_diameter_cm=1.3,
                start_method="MR",
                start_stitches=6,
                closed_end=False,
                open_end_diameter_cm=1.1,
                joined_rounds=True,
                primary_color="浅肤色",
                primary_hex="#FDE8D7",
                position_3d=(-2.3, 8.2, 0.0),
                freeform_sculpt=FreeformSculptSpec(
                    stations=[
                        ProfileStation(round_index=1, target_stitches=6, note="小手掌环起"),
                        ProfileStation(round_index=2, target_stitches=9, note="小手掌展开9针"),
                        ProfileStation(round_index=4, target_stitches=8, note="收出8针纤细手腕"),
                        ProfileStation(round_index=9, target_stitches=10, note="柔和圆润上臂"),
                        ProfileStation(round_index=11, target_stitches=8, note="肩部微收贴合肩线"),
                    ],
                    arch_axis="front",
                    use_joined_rounds=True,
                    mirror_lr=False,
                    enforce_readability=True,
                ),
            ),
        ),
        gauge,
    )
    right_arm = stitch_math.mirror_part_pattern(left_arm, new_part_id="right_arm", new_name="右臂（左右镜像精细版）")
    right_arm.symmetry_pair = "left_arm"

    # 5. Caramel-Gold Princess Hair Wig (54 st cap covering 48 st head, exact 54-st strand base!)
    hair_wig = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="hair_wig",
            name="焦糖金公主假发帽与长卷发",
            category=PartCategory.ACCESSORY,
            quantity=1,
            removable=False,
            description="焦糖金 54 针大帽底紧密包覆 48 针圆头，帽缘围绕钩织齐刘海、双鬓及披肩波浪长卷发片（54 针精确对齐）。",
            stuffing_note="无需塞棉，发片可轻度喷水蒸汽定型呈现柔和波浪。",
            finish_off="用珠针将帽顶正中对齐头部 R1 定位，沿发际线隐形点缝固定。",
            profile=PartProfile(
                shape=ShapePrimitive.HAIR_WIG,
                target_height_cm=6.8,
                max_diameter_cm=7.2,
                start_method="MR",
                start_stitches=6,
                closed_end=False,
                primary_color="焦糖金",
                primary_hex="#C88A3B",
                position_3d=(0.0, 12.6, 0.0),
                hair_wig=HairWigSpec(
                    cap_max_stitches=54,
                    cap_rounds_after_inc=7,
                    strand_groups=[
                        HairStrandGroup(group_name="甜美齐刘海", strand_count=8, chain_length=8, stitch_pattern="X_T", base_stitches_per_strand=1, note="眉上齐刘海自然垂落"),
                        HairStrandGroup(group_name="修饰脸型双鬓", strand_count=4, chain_length=16, stitch_pattern="X_T_F", base_stitches_per_strand=2, note="左右各2片贴合脸颊"),
                        HairStrandGroup(group_name="公主波浪披肩长发", strand_count=19, chain_length=26, stitch_pattern="CURL_V", base_stitches_per_strand=2, note="2针短针加针卷曲工艺打造公主大波浪"),
                    ],
                ),
            ),
        ),
        gauge,
    )

    # 6. Twin Side Hair Curls & Back Flowing Hair (3D sculpted princess curls draping gracefully DOWNWARD!)
    def _make_curl(pid: str, name: str, pair: str, x_pos: float) -> PartPattern:
        return stitch_math.generate_part_rounds(
            PartPattern(
                part_id=pid,
                name=name,
                category=PartCategory.ACCESSORY,
                quantity=1,
                symmetry_pair=pair,
                removable=False,
                description="焦糖金立体公主侧卷发束（自然垂落肩前，修饰正面与侧面公主发型）。",
                stuffing_note="不塞棉，轻搓呈自然螺旋卷度。",
                finish_off="缝合于假发帽左右耳侧边缘自然下垂。",
                profile=PartProfile(
                    shape=ShapePrimitive.CONE,
                    target_height_cm=5.4,
                    max_diameter_cm=1.8,
                    start_method="MR",
                    start_stitches=6,
                    closed_end=False,
                    open_end_diameter_cm=1.4,
                    primary_color="焦糖金",
                    primary_hex="#C88A3B",
                    position_3d=(x_pos, 10.5, 0.3),
                    keyframes=[
                        ContourKeyframe(round_index=1, target_stitches=6, note="卷发尖端起针"),
                        ContourKeyframe(round_index=4, target_stitches=12, note="饱满发束中段"),
                        ContourKeyframe(round_index=12, target_stitches=12, note="自然下垂卷发束"),
                        ContourKeyframe(round_index=14, target_stitches=9, note="发根收拢贴合假发帽"),
                    ],
                ),
            ),
            gauge,
        )

    left_hair_curl = _make_curl("left_hair_curl", "左公主披肩卷发束", "right_hair_curl", -3.4)
    right_hair_curl = _make_curl("right_hair_curl", "右公主披肩卷发束", "left_hair_curl", 3.4)

    back_hair_cape = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="back_hair_cape",
            name="后脑中披肩长发",
            category=PartCategory.ACCESSORY,
            quantity=1,
            removable=False,
            description="焦糖金后脑正中披肩长发，与左右后发束共同覆盖后脑勺并垂落至后背，呈现丰盈公主长发。",
            stuffing_note="无需塞棉。",
            finish_off="缝合固定在假发帽后缘正中。",
            profile=PartProfile(
                shape=ShapePrimitive.CONE,
                target_height_cm=6.2,
                max_diameter_cm=3.8,
                start_method="MR",
                start_stitches=6,
                closed_end=False,
                open_end_diameter_cm=2.6,
                primary_color="焦糖金",
                primary_hex="#C88A3B",
                position_3d=(0.0, 9.8, -3.2),
                keyframes=[
                    ContourKeyframe(round_index=1, target_stitches=6, note="后发发梢收尖"),
                    ContourKeyframe(round_index=4, target_stitches=20, note="后发宽幅发帘展开"),
                    ContourKeyframe(round_index=13, target_stitches=24, note="丰盈后脑披肩发段"),
                    ContourKeyframe(round_index=15, target_stitches=18, note="后发根收拢贴合假发后缘"),
                ],
            ),
        ),
        gauge,
    )

    back_left_hair = _make_curl("back_left_hair", "后左披肩长卷发", "back_right_hair", -1.8)
    back_right_hair = _make_curl("back_right_hair", "后右披肩长卷发", "back_left_hair", 1.8)

    # 7. Bright Royal Golden Mini Crown (high contrast #FFD54F atop caramel-gold hair!)
    crown = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="crown",
            name="鎏金迷你公主皇冠",
            category=PartCategory.ACCESSORY,
            quantity=1,
            removable=False,
            description="亮鎏金黄迷你小皇冠（底部 18 针圆环 + 挺括中长针冠身 + 外扩长针冠尖花边），高对比度点缀于焦糖金发顶。",
            stuffing_note="无需塞棉，拉紧针目保持挺立。",
            finish_off="缝合固定在假发帽顶部正中。",
            profile=PartProfile(
                shape=ShapePrimitive.GARMENT_TUBE,
                target_height_cm=2.2,
                max_diameter_cm=2.8,
                start_method="CH",
                start_stitches=18,
                closed_end=False,
                open_end_diameter_cm=3.2,
                primary_color="鎏金黄",
                primary_hex="#FFD54F",
                position_3d=(0.0, 16.5, 0.0),
                keyframes=[
                    ContourKeyframe(round_index=1, target_stitches=18, note="皇冠底圈起针"),
                    ContourKeyframe(round_index=2, target_stitches=18, note="底圈短针加固"),
                    ContourKeyframe(round_index=3, target_stitches=20, stitch_type="T", note="中长针升高冠壁"),
                    ContourKeyframe(round_index=4, target_stitches=24, stitch_type="T", note="冠身微张轮廓"),
                    ContourKeyframe(round_index=5, target_stitches=28, stitch_type="F", note="外扩高耸冠尖花边"),
                ],
            ),
        ),
        gauge,
    )

    # 8. Removable Princess Dress Bodice (RAGLAN_TOP, open_back=True, Sakura Pink)
    dress_bodice = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="dress_bodice",
            name="樱花粉后开襟公主上衣",
            category=PartCategory.CLOTHES,
            quantity=1,
            removable=True,
            description="自上而下后开襟插肩公主上衣，樱花粉配后背暗扣，轻松穿脱不卡头。",
            stuffing_note="服饰部件无需塞棉。",
            finish_off="后背开襟缝 1 颗 4mm 迷你珍珠暗扣。",
            profile=PartProfile(
                shape=ShapePrimitive.RAGLAN_TOP,
                target_height_cm=3.2,
                max_diameter_cm=4.2,
                start_method="CH",
                start_stitches=16,
                closed_end=False,
                primary_color="樱花粉",
                primary_hex="#F4A7B9",
                position_3d=(0.0, 9.0, 0.0),
                raglan_top=RaglanTopSpec(
                    neck_stitches=16,
                    open_back=True,
                    yoke_increase_rounds=3,
                    sleeve_split_chains=2,
                    body_rounds=4,
                    sleeve_rounds=0,
                ),
            ),
        ),
        gauge,
    )

    # 9. Removable Princess Ballgown Skirt (PLEATED_SKIRT with progressive_a_line=True -> graceful bell silhouette!)
    princess_skirt = stitch_math.generate_part_rounds(
        PartPattern(
            part_id="princess_skirt",
            name="樱花粉A字大摆蓬蓬公主裙",
            category=PartCategory.CLOTHES,
            quantity=1,
            removable=True,
            description="高腰 26 针起针、逐圈渐进 A 字外扩至 58 针的钟形公主大摆裙，裙摆停在脚踝上方恰露出奶白中筒袜与玫瑰粉玛丽珍小皮鞋。",
            stuffing_note="无需塞棉，逐圈渐进放量自然撑出优雅 A 字公主裙廓形。",
            finish_off="腰部后开襟缝小暗扣，末圈换奶白色钩贝壳花边收尾。",
            profile=PartProfile(
                shape=ShapePrimitive.PLEATED_SKIRT,
                target_height_cm=4.6,
                max_diameter_cm=7.8,
                start_method="CH",
                start_stitches=26,
                closed_end=False,
                primary_color="樱花粉",
                primary_hex="#F4A7B9",
                secondary_colors=["奶白色"],
                position_3d=(0.0, 5.2, 0.0),
                pleated_skirt=PleatedSkirtSpec(
                    waist_stitches=26,
                    open_back=True,
                    pleat_multiplier=2.2,
                    skirt_rounds=6,
                    hem_stitch="T",
                    add_ruffle_edge=True,
                    progressive_a_line=True,
                ),
            ),
        ),
        gauge,
    )
    # Give the scalloped bottom hem (last 2 rounds) a crisp, visibly distinct cream lace trim!
    if len(princess_skirt.rounds) >= 2:
        princess_skirt.rounds[-2].color = "奶白色"
        princess_skirt.rounds[-1].color = "奶白色"

    # 10. Removable Mary-Jane Princess Shoes (SHOE_BOOT, Rose Pink)
    def _make_shoe(pid: str, name: str, pair: str, x_pos: float) -> PartPattern:
        return stitch_math.generate_part_rounds(
            PartPattern(
                part_id=pid,
                name=name,
                category=PartCategory.ACCESSORY,
                quantity=1,
                symmetry_pair=pair,
                removable=True,
                description="玫瑰粉玛丽珍小皮鞋：椭圆鞋底 + BLO 折角立边 + 鞋头集中减针收弧，可直接套穿在 12 针小脚上。",
                stuffing_note="无需塞棉。",
                finish_off="断线藏线，可在脚背加钩 5CH 一字玛丽珍搭扣带。",
                profile=PartProfile(
                    shape=ShapePrimitive.SHOE_BOOT,
                    target_height_cm=1.8,
                    max_diameter_cm=2.2,
                    start_method="CH",
                    start_stitches=10,
                    closed_end=False,
                    primary_color="玫瑰粉",
                    primary_hex="#D96B8A",
                    position_3d=(x_pos, 0.0, 0.0),
                    shoe_boot=ShoeBootSpec(
                        sole_chain=4,
                        sole_rounds=2,
                        toe_decrease_rounds=2,
                        cuff_rounds=2,
                        strap_note="脚背可加钩 5CH 玛丽珍一字搭扣带",
                    ),
                ),
            ),
            gauge,
        )

    left_shoe = _make_shoe("left_shoe", "左玛丽珍小皮鞋", "right_shoe", -1.1)
    right_shoe = _make_shoe("right_shoe", "右玛丽珍小皮鞋", "left_shoe", 1.1)

    parts = [
        body,
        head,
        left_leg,
        right_leg,
        left_arm,
        right_arm,
        hair_wig,
        left_hair_curl,
        right_hair_curl,
        back_hair_cape,
        back_left_hair,
        back_right_hair,
        crown,
        dress_bodice,
        princess_skirt,
        left_shoe,
        right_shoe,
    ]
    for p in parts:
        p.estimated_yarn_grams = stitch_math.estimate_weighted_yarn_grams(p, gauge)

    assembly = [
        AssemblyStep(
            step_num=1,
            source_part_id="left_leg",
            target_part_id="body",
            source_anchor="left_leg.R14",
            target_anchor="body.R1",
            method="双腿锁针桥接连体合并（左腿槽，脚掌朝下）",
            anchor_mode="ring_to_ring",
            leg_slot="left",
            flip_child=False,
            offset_cm=0.06,
            depends_on_steps=[],
            instruction="左腿钩至 R14(14针大腿) 正向接入连体躯干左侧腿口，脚掌平稳着地。",
        ),
        AssemblyStep(
            step_num=2,
            source_part_id="right_leg",
            target_part_id="body",
            source_anchor="right_leg.R14",
            target_anchor="body.R1",
            method="双腿锁针桥接连体合并（右腿槽，脚掌朝下）",
            anchor_mode="ring_to_ring",
            leg_slot="right",
            flip_child=False,
            offset_cm=0.06,
            depends_on_steps=[1],
            instruction="右腿钩至 R14(14针大腿) 经 2CH 裆部桥接与左腿连体合并。",
        ),
        AssemblyStep(
            step_num=3,
            source_part_id="head",
            target_part_id="body",
            source_anchor="head.R25",
            target_anchor="body.R15",
            method="脖颈 12 针对针隐形缝合",
            anchor_mode="top_to_bottom",
            offset_cm=-0.30,
            depends_on_steps=[1, 2],
            instruction="头部塞满棉并在 R13–R14 装好 8mm 安全眼后，底口 12 针与躯干脖颈 12 针逐针对缝。",
        ),
        AssemblyStep(
            step_num=4,
            source_part_id="left_arm",
            target_part_id="body",
            source_anchor="left_arm.R11",
            target_anchor="body.R12..R13[shoulder_left]",
            method="肩侧对称贴缝自然下垂",
            anchor_mode="ring_to_surface",
            tilt_deg=-62.0,
            offset_cm=-0.16,
            depends_on_steps=[3],
            instruction="左臂顶端微扁，贴缝在躯干 R12–R13 左侧肩部自然向下垂落。",
        ),
        AssemblyStep(
            step_num=5,
            source_part_id="right_arm",
            target_part_id="body",
            source_anchor="right_arm.R11",
            target_anchor="body.R12..R13[shoulder_right]",
            method="肩侧对称贴缝自然下垂",
            anchor_mode="ring_to_surface",
            tilt_deg=-62.0,
            offset_cm=-0.16,
            depends_on_steps=[4],
            instruction="右臂对称贴缝在躯干 R12–R13 右侧肩部自然下垂。",
        ),
        AssemblyStep(
            step_num=6,
            source_part_id="hair_wig",
            target_part_id="head",
            source_anchor="hair_wig.R16",
            target_anchor="head.R13",
            method="假发帽套头沿发际线隐形固定",
            anchor_mode="ring_to_ring",
            flip_child=True,
            offset_cm=0.55,
            depends_on_steps=[3],
            instruction="焦糖金假发帽完整包覆圆头顶部与后脑，帽缘对齐 R13 额际上方，齐刘海自然垂于眉上，隐形点缝固定。",
        ),
        AssemblyStep(
            step_num=7,
            source_part_id="left_hair_curl",
            target_part_id="head",
            source_anchor="left_hair_curl.R14",
            target_anchor="head.R12..R13[left]",
            method="双侧公主长卷发自然下垂缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=-74.0,
            offset_cm=-0.10,
            depends_on_steps=[6],
            instruction="将左公主长卷发束缝于左侧鬓角下方自然垂落至肩前。",
        ),
        AssemblyStep(
            step_num=8,
            source_part_id="right_hair_curl",
            target_part_id="head",
            source_anchor="right_hair_curl.R14",
            target_anchor="head.R12..R13[right]",
            method="双侧公主长卷发自然下垂缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=-74.0,
            offset_cm=-0.10,
            depends_on_steps=[6],
            instruction="将右公主长卷发束对称缝于右侧鬓角下方自然垂落。",
        ),
        AssemblyStep(
            step_num=9,
            source_part_id="back_hair_cape",
            target_part_id="head",
            source_anchor="back_hair_cape.R15",
            target_anchor="head.R12..R13[back_center]",
            method="后脑中发帘自然垂落缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=-78.0,
            offset_cm=-0.12,
            depends_on_steps=[6],
            instruction="将后脑正中长发帘缝合在假发帽后缘正中，覆盖后脑勺并自然垂落。",
        ),
        AssemblyStep(
            step_num=10,
            source_part_id="back_left_hair",
            target_part_id="head",
            source_anchor="back_left_hair.R14",
            target_anchor="head.R12..R13[back_left]",
            method="后左披肩卷发缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=-76.0,
            offset_cm=-0.10,
            depends_on_steps=[9],
            instruction="将后左长卷发束缝在后脑左后侧，与中发帘无缝衔接。",
        ),
        AssemblyStep(
            step_num=11,
            source_part_id="back_right_hair",
            target_part_id="head",
            source_anchor="back_right_hair.R14",
            target_anchor="head.R12..R13[back_right]",
            method="后右披肩卷发缝合",
            anchor_mode="ring_to_surface",
            tilt_deg=-76.0,
            offset_cm=-0.10,
            depends_on_steps=[9],
            instruction="将后右长卷发束对称缝在后脑右后侧，呈现丰盈公主披肩长发。",
        ),
        AssemblyStep(
            step_num=12,
            source_part_id="crown",
            target_part_id="hair_wig",
            source_anchor="crown.R1",
            target_anchor="hair_wig.R2",
            method="头顶中心固定亮金小皇冠",
            anchor_mode="top_to_bottom",
            offset_cm=-0.18,
            depends_on_steps=[6],
            instruction="将鎏金迷你小皇冠隐形缝合在焦糖金假发帽顶部正中。",
        ),
        AssemblyStep(
            step_num=13,
            source_part_id="dress_bodice",
            target_part_id="body",
            source_anchor="dress_bodice.R1",
            target_anchor="body.R14",
            method="后开襟穿戴并扣合后背珍珠暗扣",
            removable_action="解开后背暗扣即可轻松穿脱",
            wear_offset_y=-0.05,
            depends_on_steps=[5],
            instruction="将樱花粉后开襟公主上衣从正面穿于躯干肩胸处，扣合后背暗扣。",
        ),
        AssemblyStep(
            step_num=14,
            source_part_id="princess_skirt",
            target_part_id="body",
            source_anchor="princess_skirt.R1",
            target_anchor="body.R8",
            method="高腰后开襟围裹扣合",
            removable_action="解开腰部后暗扣即可轻松穿脱",
            wear_offset_y=-2.45,
            depends_on_steps=[13],
            instruction="将樱花粉 A 字大摆蓬蓬裙系于高腰 R8 处，与上衣无缝衔接，奶白蕾丝下摆恰露出中筒袜与玫瑰粉小皮鞋。",
        ),
        AssemblyStep(
            step_num=15,
            source_part_id="left_shoe",
            target_part_id="left_leg",
            source_anchor="left_shoe.R1",
            target_anchor="left_leg.R1",
            method="直接套穿于左脚掌",
            anchor_mode="ring_to_ring",
            removable_action="可直接穿脱更换鞋款",
            offset_cm=-0.12,
            depends_on_steps=[1],
            instruction="将玫瑰粉左玛丽珍小皮鞋套穿在左小脚掌上。",
        ),
        AssemblyStep(
            step_num=16,
            source_part_id="right_shoe",
            target_part_id="right_leg",
            source_anchor="right_shoe.R1",
            target_anchor="right_leg.R1",
            method="直接套穿于右脚掌",
            anchor_mode="ring_to_ring",
            removable_action="可直接穿脱更换鞋款",
            offset_cm=-0.12,
            depends_on_steps=[2],
            instruction="将玫瑰粉右玛丽珍小皮鞋套穿在右小脚掌上。",
        ),
    ]

    return BlueprintImportRequest(
        order_id=order_id,
        gauge=gauge,
        brief=brief,
        design_decisions=decisions,
        parts=parts,
        assembly=assembly,
        target_stage=WorkflowStage.CHECKED_AWAITING_GATE2,
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Build & import 18cm Princess Doll custom order")
    parser.add_argument("--order-id", default=None, help="Existing order_id to update in-place")
    args = parser.parse_args()

    ensure_directories()
    req = build_princess_blueprint(order_id=args.order_id)

    bp_path = ROOT_DIR / "scripts" / "princess_doll_blueprint.json"
    bp_path.write_text(json.dumps(req.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")

    pipeline = CrochetPipeline()
    spec = await pipeline.import_blueprint(req)

    DEMO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    md_path = DEMO_OUTPUT_DIR / f"{spec.order_id}_v{spec.version}_trial.md"
    html_path = DEMO_OUTPUT_DIR / f"{spec.order_id}_v{spec.version}_trial.html"
    cro3d_path = DEMO_OUTPUT_DIR / f"{spec.order_id}_princess_v{spec.version}.cro3d"

    md_path.write_text(exporter.export_markdown(spec, edition="trial"), encoding="utf-8")
    html_path.write_text(exporter.export_html(spec, edition="trial"), encoding="utf-8")
    cro3d_path.write_text(json.dumps(exporter.export_cro3d(spec), ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 72)
    print(f"  公主小人偶建单完成! 工单号: {spec.order_id} | 版本: v{spec.version} | 阶段: {spec.stage.value}")
    print("=" * 72)
    total_rounds = sum(len(p.rounds) for p in spec.parts)
    total_grams = round(sum(p.estimated_yarn_grams * p.quantity for p in spec.parts), 1)
    print(f"  部件数: {len(spec.parts)} | 总圈/行数: {total_rounds} | 估算用线: {total_grams}g")
    for p in spec.parts:
        max_st = max((r.stitches_out for r in p.rounds), default=0)
        print(f"    - {p.name} ({p.part_id}): {len(p.rounds)} 圈/行, 最大 {max_st} 针, 约 {p.estimated_yarn_grams}g")
    v = spec.validation
    print(f"\n  Linter 校验: passed={v.passed if v else None} (错误 {v.error_count if v else 0} / 警告 {v.warning_count if v else 0})")
    if v and v.issues:
        for iss in v.issues:
            print(f"    [{iss.severity.value}] {iss.code} ({iss.part_id}): {iss.message}")
    print(f"\n  已导出文件:\n    - {md_path}\n    - {html_path}\n    - {cro3d_path}")
    print("=" * 72)


if __name__ == "__main__":
    asyncio.run(main())
