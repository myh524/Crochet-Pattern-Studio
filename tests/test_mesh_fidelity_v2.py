import math
from pathlib import Path

from backend.app.engines import mesh_slicer, exporter
from backend.app.engines import stitch_math
from backend.app.schemas.dsl import PatternSpec, DesignBrief, GaugeConfig
from scripts.generate_crochet_mesh_cases import CASES, build_obj
from backend.app.db import OrderRepository
from backend.app.main import create_app


def test_native_oval_contract_and_axis():
    part = mesh_slicer.slice_mesh_to_crochet_part(build_obj(CASES['oval_bag']), 'oval.obj', target_height_cm=10)['part']
    spec = PatternSpec(order_id='oval',brief=DesignBrief(title='oval',raw_description='oval'),gauge=GaugeConfig(),parts=[part])
    entry = exporter.export_cro3d(spec)['parts'][0]
    # L=2(A-B)=3.5cm; k=round(L/(1.06/2.4))+1=9.
    assert entry['ovalBase']['chainCount'] == 9
    assert abs(entry['ovalBase']['aspectRatio'] - 3.2/1.8) < .02
    assert abs(abs(entry['baseRotation'][1])-math.pi/2) < .001


def test_native_oval_pipeline_preview_payload(tmp_path):
    part = mesh_slicer.slice_mesh_to_crochet_part(build_obj(CASES['oval_bag']), 'oval.obj', target_height_cm=10)['part']
    spec = PatternSpec(order_id='oval',brief=DesignBrief(title='oval',raw_description='oval'),gauge=GaugeConfig(),parts=[part])
    repo = OrderRepository(db_path=tmp_path/'test.db')
    repo.save_spec(spec)
    pipeline = create_app(repo=repo,orders_dir=tmp_path/'orders').state.pipeline
    payload = pipeline.get_preview_3d_data('oval')
    assert payload['parts'][0]['ovalBase'] == exporter.export_cro3d(spec)['parts'][0]['ovalBase']


def test_planar_contours_share_the_axial_row_budget():
    result = mesh_slicer.slice_mesh_to_crochet_part(build_obj(CASES['oval_bag']), 'oval.obj', target_height_cm=10)
    # Preserve six measured foundation rows instead of blurring them into walls.
    assert len(result['part'].rounds) <= 32
    assert result['fit_report']['axial_budget_removed_rows'] >= 3
    assert result['lint_errors'] == 0


def test_directional_shaping_can_translate_and_grow_without_losing_stitches():
    ops, repeat, _ = stitch_math._build_opposing_va_ops(24,1,'front','front','BOTH',next_st=28)
    assert stitch_math.compute_operations_io(ops, repeat) == (24,28)
    assert sum(o.count for o in ops if o.op=='V') == 5
    assert sum(o.count for o in ops if o.op=='A') == 1


def test_transport_decrease_and_crowded_fallback_conserve():
    for previous,target in [(24,20),(12,22),(12,6),(24,24),(8,12)]:
        ops,repeat,_=stitch_math._build_opposing_va_ops(previous,2,'front','front','BOTH',next_st=target)
        assert stitch_math.compute_operations_io(ops,repeat) == (previous,target)


def test_oval_centroid_transport_reserves_meridional_rows():
    path = Path('workspace/demo_output/plush_boot_demo.glb')
    result = mesh_slicer.slice_mesh_to_crochet_part(path.read_bytes(),path.name,target_height_cm=10)
    assert result['fit_report']['anisotropic_transport_reserve_rows'] >= 1
    assert result['fit_report']['centroid_transport_rounds'] >= 2
    assert result['fit_report']['short_row_rounds'] == 0
    assert result['lint_errors'] == 0
