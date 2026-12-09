"""Worktree setup must snapshot WAL databases and never overwrite local orders."""
import json
import sqlite3
from pathlib import Path

from scripts.setup_worktree import initialize


def test_seed_wal_orders_attachments_and_sdk(tmp_path):
    root, target = tmp_path/'main', tmp_path/'branch'
    (root/'workspace/orders/demo/images').mkdir(parents=True)
    (root/'workspace/orders/demo/images/photo.png').write_bytes(b'image')
    sdk = root.parent/'crochet-3d-preview/src'
    (sdk/'viewport').mkdir(parents=True)
    (sdk/'viewport/Viewport3D.js').write_text('// sdk')
    (root/'.env').write_text('LLM_MODE=mock\n')
    db = sqlite3.connect(root/'workspace/studio.db')
    db.execute('pragma journal_mode=WAL')
    db.execute('create table orderrecord (order_id text, spec_json text)')
    reference = str(root/'workspace/orders/demo/images/photo.png')
    db.execute('insert into orderrecord values (?, ?)', ('demo', json.dumps({'reference_images':[reference]})))
    db.commit()
    initialize(root, target)
    with sqlite3.connect(target/'workspace/studio.db') as snapshot:
        spec = json.loads(snapshot.execute('select spec_json from orderrecord').fetchone()[0])
    assert spec['reference_images'] == [str(target/'workspace/orders/demo/images/photo.png')]
    assert (target/'workspace/orders/demo/images/photo.png').read_bytes() == b'image'
    assert 'CROCHET_3D_PREVIEW_SRC_DIR=' in (target/'.env').read_text()
    (target/'workspace/orders/demo/images/photo.png').write_bytes(b'local change')
    initialize(root, target)
    assert (target/'workspace/orders/demo/images/photo.png').read_bytes() == b'local change'
    db.close()


def test_existing_database_is_never_replaced(tmp_path):
    root, target = tmp_path/'main', tmp_path/'branch'
    (root/'workspace').mkdir(parents=True)
    (target/'workspace').mkdir(parents=True)
    (root.parent/'crochet-3d-preview/src/viewport').mkdir(parents=True)
    (root.parent/'crochet-3d-preview/src/viewport/Viewport3D.js').write_text('// sdk')
    (target/'workspace/studio.db').write_bytes(b'keep existing')
    initialize(root, target)
    assert (target/'workspace/studio.db').read_bytes() == b'keep existing'
