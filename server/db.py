"""
SQLite Persistence (aiosqlite + SQLAlchemy) & Real-Time SSE Broadcaster.
Stores detected oil-spill incidents, GeoJSON polygons, and vessel tracks
so they survive server restarts, and broadcasts live events over SSE.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Float, Integer, String, Text, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DB_PATH = Path(__file__).resolve().parent / "aeromarine.db"
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH.as_posix()}"

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class IncidentRecord(Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    area_km2: Mapped[float] = mapped_column(Float, default=0.0)
    severity: Mapped[str] = mapped_column(String(32), default="HIGH")
    coordinates: Mapped[str] = mapped_column(String(128), default="")
    bounds_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    center_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    geojson_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    sar_preview_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    suspect_vessels_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.incident_id,
            "incident_id": self.incident_id,
            "confidence": self.confidence,
            "areaKm2": self.area_km2,
            "severity": self.severity,
            "coordinates": self.coordinates,
            "bounds": json.loads(self.bounds_json) if self.bounds_json else None,
            "center": json.loads(self.center_json) if self.center_json else None,
            "geojson": json.loads(self.geojson_json) if self.geojson_json else None,
            "sarPreviewUrl": self.sar_preview_url,
            "suspectVessels": json.loads(self.suspect_vessels_json) if self.suspect_vessels_json else [],
            "timestamp": self.created_at.isoformat() if self.created_at else None,
        }


class VesselTrackRecord(Base):
    __tablename__ = "vessel_tracks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vessel_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    mmsi: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(128))
    routes_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class VesselEnrichmentRecord(Base):
    __tablename__ = "vessel_enrichment_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mmsi: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def save_incident(
    incident_id: str,
    confidence: float,
    area_km2: float,
    severity: str,
    coordinates: str,
    bounds: list[list[float]] | None = None,
    center: list[float] | None = None,
    geojson: dict[str, Any] | None = None,
    sar_preview_url: str | None = None,
    suspect_vessels: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        existing = await session.scalar(
            select(IncidentRecord).where(IncidentRecord.incident_id == incident_id)
        )
        if existing is None:
            record = IncidentRecord(
                incident_id=incident_id,
                confidence=confidence,
                area_km2=area_km2,
                severity=severity,
                coordinates=coordinates,
                bounds_json=json.dumps(bounds) if bounds is not None else None,
                center_json=json.dumps(center) if center is not None else None,
                geojson_json=json.dumps(geojson) if geojson is not None else None,
                sar_preview_url=sar_preview_url,
                suspect_vessels_json=json.dumps(suspect_vessels or []),
            )
            session.add(record)
        else:
            existing.confidence = confidence
            existing.area_km2 = area_km2
            existing.severity = severity
            existing.coordinates = coordinates
            existing.bounds_json = json.dumps(bounds) if bounds is not None else None
            existing.center_json = json.dumps(center) if center is not None else None
            existing.geojson_json = json.dumps(geojson) if geojson is not None else None
            existing.sar_preview_url = sar_preview_url
            existing.suspect_vessels_json = json.dumps(suspect_vessels or [])
            record = existing

        await session.commit()
        await session.refresh(record)
        return record.to_dict()


async def list_persisted_incidents() -> list[dict[str, Any]]:
    async with AsyncSessionLocal() as session:
        rows = (
            await session.scalars(
                select(IncidentRecord).order_by(IncidentRecord.created_at.desc())
            )
        ).all()
        return [r.to_dict() for r in rows]


async def get_cached_enrichment(mmsi: str) -> dict[str, Any] | None:
    try:
        async with AsyncSessionLocal() as session:
            row = (
                await session.execute(
                    select(VesselEnrichmentRecord).where(VesselEnrichmentRecord.mmsi == mmsi)
                )
            ).scalar_one_or_none()
            if row:
                return json.loads(row.payload_json)
    except Exception:
        return None
    return None


async def save_cached_enrichment(mmsi: str, payload: dict[str, Any]) -> None:
    try:
        async with AsyncSessionLocal() as session:
            existing = (
                await session.execute(
                    select(VesselEnrichmentRecord).where(VesselEnrichmentRecord.mmsi == mmsi)
                )
            ).scalar_one_or_none()
            if existing:
                existing.payload_json = json.dumps(payload)
                existing.updated_at = datetime.now(timezone.utc)
            else:
                session.add(VesselEnrichmentRecord(mmsi=mmsi, payload_json=json.dumps(payload)))
            await session.commit()
    except Exception:
        pass


async def purge_seeded_vessel_tracks() -> None:
    """Remove any legacy seeded or synthetic corridor vessel tracks from SQLite on startup."""
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(VesselTrackRecord).where(
                    or_(
                        VesselTrackRecord.vessel_id.like("SHP-%"),
                        VesselTrackRecord.vessel_id.like("AIS-GLB-%"),
                        VesselTrackRecord.vessel_id.like("GL%"),
                    )
                )
            )
            await session.commit()
    except Exception:
        pass


async def purge_demo_incidents() -> int:
    """Delete all temporary OS-DEMO-* simulated spill records from SQLite."""
    try:
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                delete(IncidentRecord).where(IncidentRecord.incident_id.like("OS-DEMO-%"))
            )
            await session.commit()
            return int(res.rowcount or 0)
    except Exception:
        return 0


async def persist_vessel_tracks(vessels: list[dict[str, Any]]) -> None:
    try:
        async with AsyncSessionLocal() as session:
            for v in vessels[:80]:
                vid = str(v.get("id") or v.get("mmsi") or "")
                if not vid:
                    continue
                mmsi = str(v.get("mmsi") or "")
                name = str(v.get("name") or vid)
                routes_json = json.dumps(v.get("route_history") or v.get("routes") or [])
                existing = (
                    await session.execute(
                        select(VesselTrackRecord).where(VesselTrackRecord.vessel_id == vid)
                    )
                ).scalar_one_or_none()
                if existing:
                    existing.routes_json = routes_json
                    existing.updated_at = datetime.now(timezone.utc)
                else:
                    session.add(
                        VesselTrackRecord(
                            vessel_id=vid,
                            mmsi=mmsi,
                            name=name,
                            routes_json=routes_json,
                        )
                    )
            await session.commit()
    except Exception:
        pass


async def purge_seeded_vessel_tracks() -> None:
    """Remove any legacy seeded or synthetic corridor vessel tracks from SQLite on startup."""
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(VesselTrackRecord).where(
                    or_(
                        VesselTrackRecord.vessel_id.like("SHP-%"),
                        VesselTrackRecord.vessel_id.like("AIS-GLB-%"),
                        VesselTrackRecord.vessel_id.like("GL%"),
                    )
                )
            )
            await session.commit()
    except Exception:
        pass


async def purge_demo_incidents() -> int:
    """Delete all temporary OS-DEMO-* simulated spill records from SQLite."""
    try:
        async with AsyncSessionLocal() as session:
            res = await session.execute(
                delete(IncidentRecord).where(IncidentRecord.incident_id.like("OS-DEMO-%"))
            )
            await session.commit()
            return int(res.rowcount or 0)
    except Exception:
        return 0


class SSEBroadcaster:
    """In-memory async pub/sub for Server-Sent Events."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    async def publish(self, event: str, data: dict[str, Any]) -> None:
        message = {"event": event, "data": json.dumps(data)}
        for q in list(self._subscribers):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                self._subscribers.discard(q)


broadcaster = SSEBroadcaster()
