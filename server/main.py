import asyncio
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

_SERVER_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _SERVER_DIR.parent
load_dotenv(_ROOT_DIR / ".env", override=False)
load_dotenv(_SERVER_DIR / ".env", override=True)

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from automation import REPORTS_DIR
from db import broadcaster, init_db, persist_vessel_tracks, purge_demo_incidents, purge_seeded_vessel_tracks, save_incident
from ml.georef import extract_georef_metadata, project_contours_to_geojson, save_sar_preview
from ml.inference import run_detection
from ml.model_loader import load_model_on_startup
from routers import demo, detect, incidents, vessels
from routers.vessels import VESSELS_DATA
from services.ais_harvester import (
    advance_global_vessels,
    attribute_suspect_vessels,
    fetch_ais_vessels,
    get_source_counts,
)
from services.sar_harvester import INCOMING_SAR_DIR, sync_sentinel1_scenes


async def _ais_sync_loop():
    """Advance global vessels every 10 seconds, persist to SQLite, and broadcast SSE updates."""
    while True:
        try:
            vessels = await fetch_ais_vessels()
            advance_global_vessels(vessels, dt_seconds=10.0)
            await persist_vessel_tracks(vessels)
            await broadcaster.publish("vessels_updated", {"type": "vessels_updated", "count": len(vessels)})
        except Exception as exc:
            print(f"Warning: AIS sync failed: {exc}")
        await asyncio.sleep(10)


async def _sar_sync_loop():
    """Periodically sync recent Sentinel-1 SAR scenes in the background."""
    while True:
        await asyncio.sleep(1800)  # every 30 minutes
        try:
            await run_in_threadpool(sync_sentinel1_scenes)
        except Exception as exc:
            print(f"Warning: Background SAR sync failed: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await purge_seeded_vessel_tracks()
    await purge_demo_incidents()

    # Load model in background thread so server starts and binds port immediately
    def _bg_load():
        try:
            load_model_on_startup()
            print("Background model loading completed successfully.")
        except Exception as exc:
            print(f"Warning: Startup model loading encountered: {exc}")

    threading.Thread(target=_bg_load, daemon=True).start()
    ais_task = asyncio.create_task(_ais_sync_loop())
    sync_task = asyncio.create_task(_sar_sync_loop())
    try:
        yield
    finally:
        ais_task.cancel()
        sync_task.cancel()


app = FastAPI(title="AeroMarine AI Backend", version="0.1.0", lifespan=lifespan)

# CORS stays permissive for local dev
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1|\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}):\d+",
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(incidents.router)
app.include_router(detect.router)
app.include_router(vessels.router)
app.include_router(demo.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "aeromarine-ai-backend", "sources": get_source_counts()}


@app.post("/api/sat/sync")
async def sat_sync(request: Request):
    """
    Trigger an on-demand Sentinel-1 SAR scene sync from Planetary Computer,
    immediately run georeferenced detection + SAR preview rendering, and
    broadcast the result over SSE.
    """
    sync_result = await run_in_threadpool(sync_sentinel1_scenes)

    # Pick the newest .tif in incoming_sar (newly downloaded or most recent cached)
    tif_files = sorted(INCOMING_SAR_DIR.glob("*.tif"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not tif_files:
        return sync_result

    latest_tif = tif_files[0]
    image_bytes = await run_in_threadpool(latest_tif.read_bytes)
    georef = await run_in_threadpool(extract_georef_metadata, image_bytes)
    coverage_km2 = georef["total_area_km2"] if georef else 100.0

    det = await run_in_threadpool(run_detection, image_bytes, coverage_km2)
    spill_detected = bool(det.get("spillDetected", False))
    confidence = float(det.get("confidence", 0.0))
    area_km2 = float(det.get("areaKm2", 0.0))

    bounds = georef["bounds"] if georef else None
    center = georef["center"] if georef else None
    geojson = project_contours_to_geojson(det.get("polygons", []), georef) if (georef and spill_detected) else None
    coords_str = f"{center[0]:.3f}°N, {center[1]:.3f}°E" if center else "18.925°N, 72.725°E"

    base_url = str(request.base_url).rstrip("/")
    preview_id = latest_tif.stem[:32]
    preview_name = await run_in_threadpool(save_sar_preview, image_bytes, preview_id, REPORTS_DIR)
    sar_preview_url = f"{base_url}/reports/{preview_name}" if preview_name else None

    suspect_vessels = attribute_suspect_vessels(geojson, VESSELS_DATA) if geojson else []
    severity = "CRITICAL" if (area_km2 >= 10.0 or confidence >= 90.0) else "HIGH" if spill_detected else "NONE"
    incident_id = f"SAT-{preview_id[:12].upper()}"

    if spill_detected:
        await save_incident(
            incident_id=incident_id,
            confidence=confidence,
            area_km2=area_km2,
            severity=severity,
            coordinates=coords_str,
            bounds=bounds,
            center=center,
            geojson=geojson,
            sar_preview_url=sar_preview_url,
            suspect_vessels=suspect_vessels,
        )

    payload = {
        **sync_result,
        **det,
        "incident_id": incident_id if spill_detected else None,
        "severity": severity,
        "coordinates": coords_str,
        "bounds": bounds,
        "center": center,
        "geojson": geojson,
        "sarPreviewUrl": sar_preview_url,
        "suspectVessels": suspect_vessels,
        "sceneFile": latest_tif.name,
    }
    await broadcaster.publish("spill_detected", payload)
    return payload


@app.get("/api/stream")
async def stream_events(request: Request):
    """Server-Sent Events stream for real-time oil-spill detections."""
    queue = broadcaster.subscribe()

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield msg
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
        finally:
            broadcaster.unsubscribe(queue)

    return EventSourceResponse(event_generator())


# Mount generated reports directory for static PDF downloads
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/reports", StaticFiles(directory=str(REPORTS_DIR)), name="reports")

# Serve the built frontend (npm run build -> ../dist) from this same server,
# so the whole app is reachable from a single host:port. API routes above are
# registered first and always take priority over this catch-all.
DIST_DIR = Path(__file__).resolve().parent.parent / "dist"
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="frontend")
