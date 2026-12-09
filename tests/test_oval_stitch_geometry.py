from pathlib import Path

import pytest

from backend.app.engines import mesh_slicer, stitch_math


def test_fixed_chain_offset_ellipse_schedule():
    plan = stitch_math.plan_oval_foundation(4.0, 2.25, 1/2.4, 1/2.6)
    assert plan['chain_count'] == 9
    assert plan['round_count'] == 6
    assert plan['stitches'][0] == 20
    assert all(4 <= b-a <= 7 for a,b in zip(plan['stitches'],plan['stitches'][1:]))
    assert plan['stitches'][-1] == 48
    for axes in plan['semiaxes_cm']:
        assert axes[0]-axes[1] == pytest.approx(1.75)
    assert plan['semiaxes_cm'][-1] == pytest.approx([4.0,2.25])


@pytest.mark.parametrize('path',[
    Path('workspace/mesh_cases/open_oval_basket.obj'),
    Path('workspace/mesh_cases/oval_bag.obj'),
    Path('workspace/demo_output/plush_boot_demo.glb'),
])
def test_compiled_foundation_keeps_geometric_counts(path):
    result=mesh_slicer.slice_mesh_to_crochet_part(path.read_bytes(),path.name,target_height_cm=10)
    plan=result['fit_report']['oval_foundation']
    part=result['part']
    if plan is None:
        # The boot has a rounded toe, not a planar sole. Do not invent N flat rows.
        geometry=result['fit_report']['oval_start_geometry']
        assert not geometry['planar']
        assert part.profile.oval_chain == max(2,min(59,round(2*(geometry['major_semiaxis_cm']-geometry['minor_semiaxis_cm'])/geometry['stitch_width_cm'])+1))
        assert part.rounds[0].stitches_out == 2*part.profile.oval_chain+2
        assert all(b.stitches_out-a.stitches_out<=6 for a,b in zip(part.rounds[:3],part.rounds[1:4]))
        assert result['lint_errors']==0
        return
    assert plan['chain_count'] == max(2, min(59, round(2*(plan['major_semiaxis_cm']-plan['minor_semiaxis_cm'])/plan['stitch_width_cm'])+1))
    assert part.profile.oval_chain == plan['chain_count']
    assert part.rounds[0].stitches_out == 2*plan['chain_count']+2
    assert [r.stitches_out for r in part.rounds[:plan['round_count']]] == plan['stitches']
    assert all(s.shaping_zone=='sides' for s in part.profile.freeform_sculpt.stations[1:plan['round_count']])
    assert part.profile.oval_aspect_ratio == pytest.approx(plan['major_semiaxis_cm']/plan['minor_semiaxis_cm'])
    assert result['lint_errors'] == 0
