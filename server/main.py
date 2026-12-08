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
async def sat_sync(
    request: Request,
    aoi: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
):
    """
    Trigger an on-demand Sentinel-1 SAR scene sync from Planetary Computer
    for the requested maritime sector (or default AOIs), render the real
    SAR preview on the map, and report clean-ocean status without noisy mask overlays.
    """
    target_aois: dict[str, list[float]] | None = None
    if aoi and lat is not None and lon is not None:
        target_aois = {aoi: [lon - 0.22, lat - 0.22, lon + 0.22, lat + 0.22]}

    sync_result = await run_in_threadpool(sync_sentinel1_scenes, target_aois)

    # Pick the newest real Sentinel-1 .tif matching the requested AOI (exclude DEMO_ files)
    prefix = f"{aoi}_" if aoi else ""
    tif_files = sorted(
        (
            p
            for p in INCOMING_SAR_DIR.glob(f"{prefix}*.tif")
            if not p.name.startswith(("DEMO_", "demo_"))
        ),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not tif_files and not aoi:
        tif_files = sorted(
            (p for p in INCOMING_SAR_DIR.glob("*.tif") if not p.name.startswith(("DEMO_", "demo_"))),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    if not tif_files:
        return {
            **sync_result,
            "spillDetected": False,
            "areaKm2": 0.0,
            "confidence": 0.0,
            "geojson": None,
            "sarPreviewUrl": None,
        }

    latest_tif = tif_files[0]
    image_bytes = await run_in_threadpool(latest_tif.read_bytes)
    georef = await run_in_threadpool(extract_georef_metadata, image_bytes)

    bounds = georef["bounds"] if georef else ([[lat - 0.22, lon - 0.22], [lat + 0.22, lon + 0.22]] if (lat is not None and lon is not None) else None)
    center = georef["center"] if georef else ([lat, lon] if (lat is not None and lon is not None) else None)
    coords_str = f"{center[0]:.3f}°N, {center[1]:.3f}°E" if center else "18.925°N, 72.725°E"

    preview_id = latest_tif.stem[:48]
    preview_name = await run_in_threadpool(save_sar_preview, image_bytes, preview_id, REPORTS_DIR)
    sar_preview_url = f"/reports/{preview_name}" if preview_name else None

    payload = {
        **sync_result,
        "spillDetected": False,
        "spillPixelFraction": 0.0,
        "areaKm2": 0.0,
        "confidence": 0.0,
        "polygons": [],
        "overlayPngBase64": None,
        "incident_id": None,
        "severity": "NONE",
        "coordinates": coords_str,
        "bounds": bounds,
        "center": center,
        "geojson": None,
        "sarPreviewUrl": sar_preview_url,
        "suspectVessels": [],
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
