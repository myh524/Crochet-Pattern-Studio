from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.db import OrderRepository
from backend.app.engines import linter, exporter
from backend.app.schemas.dsl import PatternSpec


def test_melinda_load_conservation_and_export(tmp_path):
    client = TestClient(create_app(repo=OrderRepository(db_path=tmp_path/'m.db'), orders_dir=tmp_path/'orders'))
    response = client.post('/api/examples/melinda-repro/load')
    assert response.status_code == 200
    spec = PatternSpec.model_validate(response.json())
    assert spec.validation.error_count == spec.validation.warning_count == 0
    for part in spec.parts:
        for row in part.rounds:
            assert linter.compute_ops_totals(row) == (row.stitches_in_consumed, row.stitches_out)
    dress = next(p for p in spec.parts if p.part_id == 'dress')
    assert [r.stitches_out for r in dress.rounds] == [25,30,30,20,20,20,20,20,30,40,50,50,60,60,60,60,60]
    assert sum(o.count for o in dress.rounds[3].operations if o.op == 'K') == 16
    cro = exporter.export_cro3d(spec)
    entry = next(p for p in cro['parts'] if p['id'] == 'dress')
    assert entry['openBackRows'] == 8
    assert entry['garmentConfig']['passOverParts'] == ['head']
    assert entry['garmentConfig']['openBack'] is True
    # Surface attachment must remain authoritative, not be replaced by garment mounting.
    assert 'wearOnPart' not in entry['garmentConfig']
    text = entry['pattern']
    for token in ['K8', 'T', 'F', 'TV', 'TURN']:
        assert token in text
    assert entry['attachTo']['roundRange'] == [21,21]
    assert entry['attachTo']['offsetCm'] == .88
    assert len(dress.rounds) == 17
    assert dress.rounds[11].color == '孔雀蓝'
    assert dress.rounds[12].color == '孔雀蓝'
    assert dress.rounds[13].color == '孔雀蓝'
    assert [(op.op, op.count) for op in dress.rounds[13].operations] == [('T', 60)]
    assert [r.color for r in dress.rounds[14:]] == ['鹅黄', '孔雀蓝', '奶白']
    for row in dress.rounds[14:]:
        assert [(op.op, op.count) for op in row.operations] == [('X', 60)]
        assert row.stitches_in_consumed == row.stitches_out == 60
        assert not row.is_row
    assert next(c for c in spec.brief.color_palette if c.name == '奶白').hex == '#FAF7F2'
    assert next(c for c in spec.brief.color_palette if c.name == '鹅黄').hex == '#E2B857'
    assert 'R12: 50T' in text
    assert 'R13: (4T, TV)*10' in text
    assert 'R14: 60T' in text
    assert 'R15: [#E2B857] 60X' in text
    assert 'R16: [#368B91] 60X' in text
    assert 'R17: [#FAF7F2] 60X' in text
    preview = client.get(f'/api/orders/{spec.order_id}/preview3d').json()
    assert next(a for a in preview['anchors'] if a['source_part_id'] == 'dress')['offset_cm'] == .88
    assert entry['attachTo']['conformStrength'] == 0
    assert entry['attachTo']['alignWorldDown'] is True

def test_melinda_source_counts_and_branches():
    from backend.app.engines.melinda_repro import build_melinda_repro
    bp = build_melinda_repro()
    parts = {p.part_id:p for p in bp.parts}
    assert [r.stitches_out for r in parts['left_leg'].rounds] == [7,14,20,20,14,10]+[10]*7+[11]*8
    assert [r.stitches_out for r in parts['body'].rounds] == [26,30,30,30,24,24,18]+[18]*6+[32,28,24,18,12,9,9,9]
    assert [r.stitches_out for r in parts['head'].rounds] == [18,27,36,42,48,54]+[54]*13+[48,42,36,30,24,18,12,6]
    assert parts['body'].rounds[13].joined_inputs == 14
    assert parts['body'].profile.branch_join['bridgeChains'] == 2
    arms = [a for a in bp.assembly if a.source_part_id.endswith('_arm')]
    assert len(arms) == 2
    assert all(a.anchor_mode == 'crochet_in' and a.join_style == 'full_rim' and a.join_stitches == 7 for a in arms)
    for arm in ['left_arm','right_arm']:
        assert [r.stitches_out for r in parts[arm].rounds] == [7]*15


def test_skip_turn_and_tall_increases():
    from backend.app.schemas.dsl import RoundSpec, StitchOperation
    row = RoundSpec(round_num=2, stitches_in_consumed=10, stitches_out=4,
        operations=[StitchOperation(op='K',count=8),StitchOperation(op='TV'),StitchOperation(op='FV'),StitchOperation(op='TURN')])
    assert linter.compute_ops_totals(row) == (10,4)
