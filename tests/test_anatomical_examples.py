from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.db import OrderRepository
from backend.app.engines.anatomical_presets import build_anatomical_doll_parts, compute_body_proportion_report
from backend.app.schemas.dsl import PatternSpec
from backend.app.engines import linter


def test_builtin_anatomical_examples(tmp_path):
    client = TestClient(create_app(repo=OrderRepository(db_path=tmp_path / 'examples.db'), orders_dir=tmp_path / 'orders'))
    response = client.get('/api/examples/anatomical-dolls')
    assert response.status_code == 200
    examples = response.json()['examples']
    assert len(examples) == 3
    for meta in examples:
        loaded = client.post('/api/examples/anatomical-dolls/' + meta['id'] + '/load')
        assert loaded.status_code == 200
        spec = loaded.json()
        assert spec['validation']['error_count'] == 0
        assert len(spec['parts']) == 6
        assert len(spec['assembly']) == 5
        profiles = {p['part_id']: p['profile'] for p in spec['parts']}
        assert profiles['left_leg']['oval_base']['chainCount'] >= 4
        assert profiles['body']['branch_join']['branches'] == ['right_leg', 'left_leg']
        bridge = profiles['body']['branch_join']['bridgeChains']
        legs = [p for p in spec['parts'] if p['part_id'].endswith('_leg')]
        body = next(p for p in spec['parts'] if p['part_id'] == 'body')
        assert body['rounds'][0]['stitches_out'] == sum(p['rounds'][-1]['stitches_out'] for p in legs) + 2*bridge
        arms = [a for a in spec['assembly'] if a['source_part_id'].endswith('_arm')]
        assert all(a['anchor_mode'] == 'crochet_in' for a in arms)
        parsed = PatternSpec.model_validate(spec)
        assert parsed.gauge.target_height_cm == meta['target_height_cm']
        assert linter.validate_pattern(parsed).error_count == 0
        assert parsed.validation.warning_count == 0
        preview = client.get(f"/api/orders/{spec['order_id']}/preview3d").json()
        pp = {p['part_id']: p for p in preview['parts']}
        assert pp['body']['branchJoin'] == profiles['body']['branch_join']
        assert pp['left_leg']['ovalBase'] == profiles['left_leg']['oval_base']
        canonical = build_anatomical_doll_parts(meta['id'], parsed.gauge)
        assert [p.rounds for p in parsed.parts] == [p.rounds for p in canonical]
        metrics = compute_body_proportion_report(parsed.parts, parsed.gauge)['metrics']
        assert metrics['ankle_to_thigh_ratio'] < .85
        assert metrics['waist_to_hip_ratio'] < .85
        oid = spec['order_id']
        again = client.post('/api/examples/anatomical-dolls/' + meta['id'] + '/load').json()
        assert again['order_id'] != oid
        assert again['parts'] == spec['parts']
        for fmt in ['md', 'html']:
            exported = client.get(f'/api/orders/{oid}/export', params={'fmt': fmt})
            assert exported.status_code == 200
            for part in spec['parts']:
                assert part['name'] in exported.text
            if fmt == 'html':
                assert '@page { size: A4' in exported.text
        cro = client.get(f'/api/orders/{oid}/export-cro3d')
        assert cro.status_code == 200
        assert cro.json()['version'] == '1.0.0'
        assert cro.json()['stats']['partCount'] == 6
        cp = {p['id']: p for p in cro.json()['parts']}
        assert cp['body']['branchJoin'] == profiles['body']['branch_join']
        assert cp['left_leg']['ovalBase'] == profiles['left_leg']['oval_base']
        assert cp['left_arm']['attachTo']['anchorMode'] == 'crochet_in'
        assert cro.json()['stats']['dimensionsCm']['height'] == meta['target_height_cm']
        blueprint = client.get(f'/api/orders/{oid}/blueprint').json()
        blueprint.pop('order_id')
        reimported = client.post('/api/orders/import-blueprint', json=blueprint).json()
        assert reimported['validation']['error_count'] == 0
        assert [p['rounds'] for p in reimported['parts']] == [p['rounds'] for p in spec['parts']]
    assert client.post('/api/examples/anatomical-dolls/missing/load').status_code == 404
