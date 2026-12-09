"""Read-only review of a fixed mesh corpus; never creates or replaces orders."""
from pathlib import Path

from backend.app.config import WORKSPACE_DIR
from backend.app.engines import mesh_slicer, exporter
from backend.app.schemas.dsl import PatternSpec, DesignBrief, GaugeConfig


EXAMPLES = (
    ('gourd.obj', '葫芦 · 对称收放', '对称形体与错位加减针'),
    ('oval_bag.obj', '椭圆包 · 长条平底', 'CH 绕链闭底与 BLO 立壁'),
    ('snout.obj', '吻部 · 单侧凸起', '48 扇区定向加减针'),
    ('waist.obj', '台座 · 平底收腰', '平面轮廓圈与肩部折角'),
    ('needle_fail.obj', '负例 · 超细针刺', '最小闭环尺度不足'),
    ('thin_fail.obj', '负例 · 超薄截面', '薄片应改用片钩'),
    ('overhang_fail.obj', '负例 · 陡峭悬挑', '过陡收放需平滑或拆件'),
    ('gourd_vase_demo.glb', '原样例 · 葫芦瓶', '二进制 GLB 切片'),
    ('plush_boot_demo.glb', '原样例 · 毛绒短靴', '非对称鞋头与锁针底'),
    ('snout_bump_demo.obj', '原样例 · 吻部', '单侧塑形与中心漂移'),
    ('open_cup_beanie.obj','敞口杯帽 · 底闭顶开','自动保留顶部敞口'),
    ('open_tube_skirt.obj','喇叭筒裙 · 双端开口','CH 环起 · 顶底均敞口'),
    ('open_oval_basket.obj','椭圆篮 · 底闭顶开','原生椭圆底 + 顶部敞口'),
    ('open_back_vest.obj','后开襟背心 · C形弧壳','往返行 · 保留纵向后开缝'),
    ('broken_open_shell_fail.obj','负例 · 侧壁破洞','随机漏洞不是规范敞口'),
)


def example_path(filename: str) -> Path:
    if filename not in {item[0] for item in EXAMPLES}:
        raise KeyError(filename)
    folder = 'demo_output' if filename.endswith('_demo.glb') or filename == 'snout_bump_demo.obj' else 'mesh_cases'
    path = WORKSPACE_DIR/folder/filename
    if not path.is_file():
        raise KeyError(filename)
    return path


def review(filename: str) -> dict:
    path = example_path(filename)
    data = path.read_bytes()
    gauge = GaugeConfig(target_height_cm=10)
    result = mesh_slicer.slice_mesh_to_crochet_part(data, filename, gauge, target_height_cm=10)
    part = result['part']
    spec = PatternSpec(order_id='builtin_mesh_review', brief=DesignBrief(title=filename, raw_description='典型样例拟合审阅'), gauge=gauge, parts=[part])
    return {
        'filename': filename,
        'target_height_cm': 10,
        'preflight': mesh_slicer.preflight_mesh(data, filename, gauge, target_height_cm=10),
        'fit': {k: v for k, v in result.items() if k != 'part'},
        'project': exporter.export_cro3d(spec),
        'summary': {
            'start_method': part.profile.start_method,
            'oval_chain': part.profile.oval_chain,
            'closed_start': part.profile.closed_start,
            'closed_end': part.profile.closed_end,
            'shell_mode': part.profile.mesh_shell_mode,
            'open_arc_span_rad': part.profile.open_arc_span_rad,
            'blo_rounds': [r.round_num for r in part.rounds if r.loop_mode == 'BLO'],
            'rounds': [{'round': r.round_num, 'instruction': r.instruction_cn, 'stitches': r.stitches_out,'is_row':r.is_row} for r in part.rounds],
        },
    }
