from fastapi.testclient import TestClient
from backend.app.db import OrderRepository
from backend.app.main import create_app


def test_builtin_mesh_review_api(tmp_path):
    client = TestClient(create_app(repo=OrderRepository(db_path=tmp_path/'test.db'), orders_dir=tmp_path/'orders'))
    assert client.get('/mesh-preview').status_code == 200
    assert '"three": "/vendor/three/three.module.js"' in client.get('/mesh-preview').text
    examples = client.get('/api/mesh/examples').json()['examples']
    assert len(examples) == 15
    for example in examples:
        name = example['filename']
        assert client.get(f'/api/mesh/examples/{name}/model').status_code == 200
        data = client.get(f'/api/mesh/examples/{name}/fit').json()
        assert len(data['preflight']['checks']) == 6
        assert data['fit']['lint_errors'] == 0
        assert len(data['project']['parts']) == 1
        assert data['summary']['rounds']
        assert data['summary']['start_method'] in ('MR','CH')
    assert client.get('/api/mesh/examples/missing.obj/model').status_code == 404
