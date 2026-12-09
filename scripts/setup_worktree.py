"""Local Orca creation hook: isolated order snapshot, attachments, env and SDK.

Uses only the standard library. Never shares or replaces a worktree database.
Run with the source repository's existing Python environment.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile


def _rewrite_paths(value, source: Path, target: Path):
    if isinstance(value, dict):
        return {k: _rewrite_paths(v, source, target) for k, v in value.items()}
    if isinstance(value, list):
        return [_rewrite_paths(v, source, target) for v in value]
    if isinstance(value, str):
        # Web URLs and unrelated external files must remain unchanged.
        for old, new in ((str(source), str(target)),
                         (source.as_posix(), target.as_posix())):
            if value.startswith(old + '/') or value.startswith(old + '\\'):
                return new + value[len(old):]
    return value


def initialize(root: Path, worktree: Path, sdk_src: Path | None = None) -> None:
    root, worktree = root.resolve(), worktree.resolve()
    if root == worktree:
        raise ValueError('Source and destination must be different directories')
    if not root.is_dir():
        raise ValueError('Source repository does not exist')
    sdk = (sdk_src or root.parent/'crochet-3d-preview/src').resolve()
    if not (sdk/'viewport/Viewport3D.js').is_file():
        raise ValueError(f'3D SDK missing: {sdk}; specify --sdk-src')
    worktree.mkdir(parents=True, exist_ok=True)
    env = worktree/'.env'
    if not env.exists() and (root/'.env').is_file():
        shutil.copy2(root/'.env', env)
    lines = env.read_text(encoding='utf-8-sig').splitlines() if env.exists() else []
    sdk_keys = ('CROCHET_3D_PREVIEW_SRC_DIR', 'CROCHET_3D_PREVIEW_DIR')
    lines = [line for line in lines if line.split('=', 1)[0].strip() not in sdk_keys]
    # Write one authoritative SDK entry while preserving all other local values.
    lines.append(f'CROCHET_3D_PREVIEW_SRC_DIR="{sdk.as_posix()}"')
    env.write_text('\n'.join(lines)+'\n', encoding='utf-8')
    print(f'SDK configured: {sdk}')

    source_ws, target_ws = root/'workspace', worktree/'workspace'
    source_db, target_db = source_ws/'studio.db', target_ws/'studio.db'
    target_orders = target_ws/'orders'
    target_ws.mkdir(exist_ok=True)
    if target_db.exists():
        print('Existing worktree database retained; order initialization skipped.')
        return
    if target_orders.exists() and any(target_orders.iterdir()):
        raise ValueError('Destination attachments already exist without a database; refusing to mix datasets')
    if not source_db.is_file():
        print('Source database absent; app will create an empty database on first launch.')
        return

    # Stage inside the destination filesystem; do not publish a half-written DB.
    with tempfile.TemporaryDirectory(prefix='.order-seed-', dir=target_ws) as stage_dir:
        stage = Path(stage_dir)
        snapshot = stage/'studio.db'
        with closing(sqlite3.connect(source_db.as_uri()+'?mode=ro', uri=True)) as source:
            with closing(sqlite3.connect(snapshot)) as dest:
                source.backup(dest)
        if (source_ws/'orders').is_dir():
            shutil.copytree(source_ws/'orders', stage/'orders')
        else:
            (stage/'orders').mkdir()
        with closing(sqlite3.connect(snapshot)) as dest:
            tables = {row[0] for row in dest.execute("select name from sqlite_master where type='table'")}
            for table in ('orderrecord', 'versionsnapshot'):
                if table not in tables:
                    continue
                for rowid, payload in dest.execute(f'select rowid, spec_json from {table}').fetchall():
                    rewritten = _rewrite_paths(json.loads(payload), source_ws/'orders', target_orders)
                    dest.execute(f'update {table} set spec_json=? where rowid=?',
                                 (json.dumps(rewritten, ensure_ascii=False), rowid))
            dest.commit()
            if dest.execute('pragma integrity_check').fetchone()[0] != 'ok':
                raise ValueError('SQLite snapshot integrity check failed')
        # Existing empty orders directory is harmless; never replace a populated one.
        if target_orders.exists():
            target_orders.rmdir()
        (stage/'orders').rename(target_orders)
        snapshot.rename(target_db)
    print('Initialized independent worktree order database, history and attachments.')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default=os.environ.get('ORCA_ROOT_PATH'))
    parser.add_argument('--worktree', default=os.environ.get('ORCA_WORKTREE_PATH'))
    parser.add_argument('--sdk-src', type=Path)
    args = parser.parse_args()
    if not args.root or not args.worktree:
        parser.error('ORCA_ROOT_PATH and ORCA_WORKTREE_PATH (or --root/--worktree) are required')
    initialize(Path(args.root), Path(args.worktree), args.sdk_src)


if __name__ == '__main__':
    main()
