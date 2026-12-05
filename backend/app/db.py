"""SQLite persistence layer using SQLModel for orders, version snapshots, and audit logs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from sqlmodel import Field, Session, SQLModel, create_engine, select

from backend.app.config import DB_PATH, ensure_directories
from backend.app.schemas.dsl import PatternSpec, utc_now_iso


class OrderRecord(SQLModel, table=True):
    order_id: str = Field(primary_key=True)
    title: str
    stage: str
    version: int = 1
    spec_json: str
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class VersionSnapshot(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    order_id: str = Field(index=True)
    version: int
    stage: str
    actor: str = "system"
    summary: str = ""
    spec_json: str
    created_at: str = Field(default_factory=utc_now_iso)


_engine = None


def get_engine(db_path: Optional[Path] = None):
    global _engine
    if db_path is not None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)
        return engine
    if _engine is None:
        ensure_directories()
        _engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(_engine)
    return _engine


class OrderRepository:
    def __init__(self, db_path: Optional[Path] = None):
        self.engine = get_engine(db_path)

    def save_spec(self, spec: PatternSpec, actor: str = "system", summary: str = "") -> PatternSpec:
        spec.updated_at = utc_now_iso()
        payload = spec.model_dump_json(indent=2)
        with Session(self.engine) as session:
            existing = session.get(OrderRecord, spec.order_id)
            if existing:
                existing.title = spec.brief.title
                existing.stage = spec.stage.value
                existing.version = spec.version
                existing.spec_json = payload
                existing.updated_at = spec.updated_at
                session.add(existing)
            else:
                record = OrderRecord(
                    order_id=spec.order_id,
                    title=spec.brief.title,
                    stage=spec.stage.value,
                    version=spec.version,
                    spec_json=payload,
                    created_at=spec.created_at,
                    updated_at=spec.updated_at,
                )
                session.add(record)

            snapshot = VersionSnapshot(
                order_id=spec.order_id,
                version=spec.version,
                stage=spec.stage.value,
                actor=actor,
                summary=summary or f"Stage -> {spec.stage.value}",
                spec_json=payload,
            )
            session.add(snapshot)
            session.commit()
        return spec

    def get_spec(self, order_id: str) -> Optional[PatternSpec]:
        with Session(self.engine) as session:
            rec = session.get(OrderRecord, order_id)
            if not rec:
                return None
            return PatternSpec.model_validate_json(rec.spec_json)

    def list_orders(self) -> list[dict]:
        with Session(self.engine) as session:
            stmt = select(OrderRecord).order_by(OrderRecord.updated_at.desc())
            records = session.exec(stmt).all()
            results = []
            for rec in records:
                data = json.loads(rec.spec_json)
                results.append(
                    {
                        "order_id": rec.order_id,
                        "title": rec.title,
                        "stage": rec.stage,
                        "version": rec.version,
                        "target_height_cm": data.get("gauge", {}).get("target_height_cm", 18.0),
                        "yarn_name": data.get("gauge", {}).get("yarn_name", ""),
                        "part_count": len(data.get("parts", [])),
                        "verified_at": data.get("verified_at"),
                        "created_at": rec.created_at,
                        "updated_at": rec.updated_at,
                    }
                )
            return results

    def list_snapshots(self, order_id: str) -> list[dict]:
        with Session(self.engine) as session:
            stmt = (
                select(VersionSnapshot)
                .where(VersionSnapshot.order_id == order_id)
                .order_by(VersionSnapshot.id.asc())
            )
            snaps = session.exec(stmt).all()
            return [
                {
                    "id": s.id,
                    "version": s.version,
                    "stage": s.stage,
                    "actor": s.actor,
                    "summary": s.summary,
                    "created_at": s.created_at,
                }
                for s in snaps
            ]

    def get_snapshot_spec(self, order_id: str, snapshot_id: int) -> Optional[PatternSpec]:
        with Session(self.engine) as session:
            snap = session.get(VersionSnapshot, snapshot_id)
            if not snap or snap.order_id != order_id:
                return None
            return PatternSpec.model_validate_json(snap.spec_json)

    def delete_order(self, order_id: str) -> bool:
        with Session(self.engine) as session:
            rec = session.get(OrderRecord, order_id)
            if not rec:
                return False
            snaps = session.exec(
                select(VersionSnapshot).where(VersionSnapshot.order_id == order_id)
            ).all()
            for s in snaps:
                session.delete(s)
            session.delete(rec)
            session.commit()
            return True
