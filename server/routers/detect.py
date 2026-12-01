import os
import uuid
from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool

from automation import execute_autonomous_reporting_pipeline
from ml.inference import run_detection
from ml.model_loader import get_model_status

router = APIRouter(prefix="/api", tags=["detection"])

ALLOWED_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/tiff", "image/bmp", "application/octet-stream"}


@router.get("/model-status")
def model_status():
    """Returns real loaded model metadata, shapes, and load state."""
    return get_model_status()


@router.post("/detect-spill")
async def detect_spill(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    coverage_area_km2: float = 100.0,
):
    if file.content_type and file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {file.content_type}")

    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Empty file")

    try:
        result = await run_in_threadpool(run_detection, image_bytes, coverage_area_km2)
    except Exception as exc:  # noqa: BLE001 - surface model errors to the client for the demo
        raise HTTPException(status_code=500, detail=f"Inference failed: {exc}") from exc

    # Autonomous Threshold Verification
    min_confidence_pct = float(os.getenv("AUTO_REPORT_MIN_CONFIDENCE", "0.80")) * 100.0
    min_area_km2 = float(os.getenv("AUTO_REPORT_MIN_AREA_KM2", "5.0"))

    confidence = float(result.get("confidence", 0.0))
    area_km2 = float(result.get("areaKm2", 0.0))
    spill_detected = bool(result.get("spillDetected", False))

    auto_reported = False
    incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
    base_url = str(request.base_url).rstrip("/")
    report_download_url = f"{base_url}/reports/{incident_id}.pdf"
    dispatch_status = "idle"

    if spill_detected and confidence >= min_confidence_pct and area_km2 >= min_area_km2:
        auto_reported = True
        dispatch_status = "queued_for_autonomous_dispatch"

        # Trigger autonomous PDF generation, email report, and webhook alert asynchronously
        background_tasks.add_task(
            execute_autonomous_reporting_pipeline,
            incident_id=incident_id,
            confidence=confidence,
            area_km2=area_km2,
            overlay_png_b64=result.get("overlayPngBase64"),
            image_type=result.get("imageType", "SAR Radar / Satellite"),
            original_size=result.get("originalSize"),
            coordinates="1.264°N, 103.820°E",
            base_url=base_url,
        )

    # Attach autonomous reporting metadata to payload
    result.update({
        "auto_reported": auto_reported,
        "incident_id": incident_id if auto_reported else None,
        "report_download_url": report_download_url if auto_reported else None,
        "dispatch_status": dispatch_status,
        "severity": "CRITICAL" if (area_km2 >= 10.0 or confidence >= 90.0) else "HIGH" if auto_reported else "NONE",
        "coordinates": "1.264°N, 103.820°E",
    })

    return result
