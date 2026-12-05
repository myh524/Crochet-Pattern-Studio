"""Craft Topology Decomposition Advisor (钩织结构拆件决策库).

Maps arbitrary physical-world crochet briefs onto the 5 universal crochet topological families:
1. FREEFORM_SCULPT (curved tubes, arched animals, anatomical limbs/torsos, fruits)
2. MULTI_BRANCH (generic N-branch merge/split: hearts, 5-finger hands, antlers, cactus, octopus)
3. FLAT_CONTOUR & POLYHEDRON_BOX (2D leaves/wings/petals/collars & cornered boxes/houses/stars)
4. OPEN_ARC / TORUS (quill domes, hoods, donuts, wreaths, shells, open baskets)
5. ROLLED_RIBBON (rolled 3D roses, spiral curls, vines, ruffle trims, BO relief textures)
"""
from __future__ import annotations

from typing import Any


DECOMPOSITION_PATTERNS: list[dict[str, Any]] = [
    {
        "id": "human_doll_dressed",
        "title": "穿衣人偶 / 动漫 Q 版 / 公主娃体",
        "keywords": ["人偶", "公主", "少女", "娃娃", "素体", "娃衣", "doll", "princess", "anime", "裙", "假发"],
        "topology_families": ["freeform_sculpt", "joined_tubes", "raglan_top", "pleated_skirt", "hair_wig", "shoe_boot"],
        "part_tree": [
            "素体头部（圆润下颌 + 眼窝牵引拉线）",
            "精细解剖躯干（翘臀/收腰/胸廓/溜肩/脖颈）",
            "左右镜像解剖双腿（脚掌BLO棱线/细踝/小腿肚/前V后A膝盖/大腿 + 铝丝）",
            "左右镜像双臂（细手腕/柔和上臂）",
            "可穿脱服饰（后开襟上衣 + 渐进A字裙 + 玛丽珍小鞋）",
            "贴头皮球面假发帽 + 垂落卷发/配饰",
        ],
        "craft_rules": [
            "优先采用后开襟上衣免套头，彻底避免 Q 版大头卡领口。",
            "身高 >= 16cm 时禁用直筒圆柱腿，改用解剖精细曲线 + 左右镜像。",
            "脸部立体感优先靠眼窝牵引拉线 + 安全眼/刺绣，不靠堆砌琐碎针法。",
        ],
    },
    {
        "id": "quadruped_animal_horizontal",
        "title": "横趴四足小动物（刺猬/柯基/小猫/小狗/卡皮巴拉）",
        "keywords": ["刺猬", "小狗", "柯基", "小猫", "卡皮巴拉", "小猪", "狐狸", "小熊", "四足", "趴", "hedgehog", "corgi", "cat", "dog"],
        "topology_families": ["freeform_sculpt", "open_arc_shell", "flat_contour"],
        "part_tree": [
            "横卧一体头身素体（FREEFORM_SCULPT：吻部微翘 + 拱背短针 + 3~4圈腹部SL平腹）",
            "可选独立外壳/背毛（如刺猬马蹄形敞口 BO 背刺壳，避免整圈复杂换色）",
            "4 条肚皮垂直落地腿（小尺寸用脚底BLO+2段微收；中大尺寸后腿加前A后V曲肘折角）",
            "碗状/扁片小耳朵 + 独立小尾巴",
        ],
        "craft_rules": [
            "当背部纹理与脸部/肚皮截然不同（如刺猬背刺、乌龟壳、毛领）时，拆成独立敞口壳体比整圈换色好钩 5 倍且不露底。",
            "腹部平腹 SL 仅在脊背最拱 3~4 圈使用，切忌连用 8+ 圈导致前后腿间距被拉短。",
            "四足全部绑定世界竖直朝下 + 四脚共面找地，杜绝外八与后腿悬空。",
        ],
    },
    {
        "id": "branched_organic",
        "title": "分叉连体结构（爱心/仙人掌/鹿角/章鱼/五指手）",
        "keywords": ["爱心", "心形", "仙人掌", "鹿角", "章鱼", "手掌", "五指", "树枝", "珊瑚", "heart", "cactus", "octopus", "antler"],
        "topology_families": ["multi_branch", "freeform_sculpt"],
        "part_tree": [
            "N 个独立分支顶帽（各自先钩到对接圈数并断线/保留最后一支）",
            "MULTI_BRANCH 锁针桥接合并圈 + 主干渐进收拢（如爱心双顶合并尖底、五指并手掌）",
        ],
        "craft_rules": [
            "分叉处桥接锁针（bridge_chains）通常取 0~2 针：爱心/手掌用 0~1 针防留洞，双腿裤裆用 2~3 针留足跨距。",
            "合并后第一圈务必在桥接缝隙处收紧线头，防止塞棉露白。",
        ],
    },
    {
        "id": "cornered_box_or_star",
        "title": "棱角方盒 / 建筑 / 器物 / 多角星（小书包/吐司/房子/相机/星星）",
        "keywords": ["方盒", "书包", "包包", "吐司", "房子", "相机", "抱枕", "星星", "五角星", "方块", "box", "bag", "house", "star", "cube"],
        "topology_families": ["polyhedron_box", "flat_contour"],
        "part_tree": [
            "POLYHEDRON_BOX 主体（N 角定点 W 加针成清晰棱角 + BLO 立壁折棱 + 可选对称收顶）",
            "FLAT_CONTOUR 拼片附件（翻盖、口袋、屋檐、背带、窗户贴片）",
        ],
        "craft_rules": [
            "需要清晰 90° 硬朗棱角时务必在转角用 W（3针入1针）且立壁首圈用 BLO 内半针。",
            "大尺寸方盒内置薄定型网格片/纸板比拼命塞棉更能保持方正不鼓包。",
        ],
    },
    {
        "id": "botanical_floral_wing",
        "title": "花卉植物 / 翅膀 / 装饰花带（玫瑰/树叶/蝴蝶翅膀/荷叶边/藤蔓）",
        "keywords": ["玫瑰", "花", "花瓣", "树叶", "叶子", "蝴蝶", "翅膀", "藤蔓", "荷叶边", "云朵", "rose", "flower", "leaf", "wing", "ribbon"],
        "topology_families": ["rolled_ribbon", "flat_contour", "freeform_sculpt"],
        "part_tree": [
            "ROLLED_RIBBON 花冠/藤蔓/荷叶边（锁针基链 + 扇贝花瓣或高倍扩针自然盘卷）",
            "FLAT_CONTOUR 叶片/翅膀（按宽窄轮廓往返片钩 + 外缘短针锁边定型）",
            "包铝丝花茎/花托（细管状包裹 1.0mm 定型铁丝）",
        ],
        "craft_rules": [
            "立体玫瑰与荷叶边用长带卷绕成型最自然高效，无需硬拼几十个独立单片花瓣。",
            "叶片与蝴蝶翅膀在包边圈夹入细铜丝/定型丝，可随意弯折出灵动姿态。",
        ],
    },
    {
        "id": "ring_torus_basket",
        "title": "环状体与敞口壳（甜甜圈/泳圈/花环/贝壳/小篮子/耳机套）",
        "keywords": ["甜甜圈", "泳圈", "花环", "贝壳", "篮子", "耳机", "头盔", "兜帽", "donut", "wreath", "basket", "shell", "hood"],
        "topology_families": ["open_arc_shell", "torus", "freeform_sculpt"],
        "part_tree": [
            "中空环体或敞口壳体主体（环起/锁针起环 + 均匀加减塑造环截面或马蹄形开口）",
            "表层淋面/装饰边（滴落花边或浮雕滚边）",
        ],
        "craft_rules": [
            "甜甜圈/花环等双面闭合环，收尾留 25cm 长线边塞棉边对缝内环最平整。",
            "敞口壳与兜帽用马蹄形往返行保持边缘平整，最后沿开口整圈钩 1 圈短针/倒钩短针防卷边。",
        ],
    },
]


def recommend_craft_decomposition(description: str, target_height_cm: float = 15.0) -> dict[str, Any]:
    """Recommend the optimal crochet structural decomposition & topological families for any brief."""
    text = (description or "").lower()
    scored: list[tuple[int, dict[str, Any]]] = []
    for pat in DECOMPOSITION_PATTERNS:
        hits = sum(1 for kw in pat["keywords"] if kw.lower() in text)
        scored.append((hits, pat))
    scored.sort(key=lambda item: item[0], reverse=True)

    best_hits, best = scored[0]
    resolution_tier = (
        "mini（极小件 <10cm：单部件 6~10 针，优先清晰 BLO 棱线与简洁变径，禁止过度碎 V+A）"
        if target_height_cm < 10.5
        else (
            "medium（中号 11~20cm：单部件 10~15 针，适合解剖粗细起伏、单组 V+A 关节与局部引返）"
            if target_height_cm <= 21.0
            else "large（大号 >21cm：单部件 14~24 针，完整支持双组膝/肘关节、精细腰臀与丰富浮雕肌理）"
        )
    )

    if best_hits == 0:
        return {
            "matched_pattern_id": "custom_hybrid",
            "title": "通用自定义异形组合方案",
            "confidence": 0.5,
            "recommended_topologies": ["freeform_sculpt", "flat_contour", "multi_branch"],
            "part_tree": [
                "主轮廓体：用 FREEFORM_SCULPT（骨架弯曲 + 沿线截面粗细 + 同圈 V+A / 局部引返）还原核心形态",
                "分支突出件：有分叉用 MULTI_BRANCH，有扁平片翼/贴片用 FLAT_CONTOUR，有硬朗棱角用 POLYHEDRON_BOX",
                "表面花纹与小饰件：用 ROLLED_RIBBON / BO 枣形针 + 后整理牵引拉线与铝丝定型",
            ],
            "craft_rules": [
                "建议导入外部 .glb 3D 参考壳作透明套壳对照，先敲定拆件结构，再逐件微调截面曲线。",
                "遵循可钩性简洁约束：仅在轮廓改善显著的部位加入偏心/引返，避免整件变成难数针的碎片。",
            ],
            "resolution_tier": resolution_tier,
        }

    return {
        "matched_pattern_id": best["id"],
        "title": best["title"],
        "confidence": min(0.98, round(0.65 + 0.12 * best_hits, 2)),
        "recommended_topologies": best["topology_families"],
        "part_tree": best["part_tree"],
        "craft_rules": best["craft_rules"],
        "resolution_tier": resolution_tier,
    }
