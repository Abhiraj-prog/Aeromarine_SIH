import base64
import math
import random
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import rasterio
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from rasterio.transform import from_bounds

from automation import REPORTS_DIR, execute_autonomous_reporting_pipeline
from db import broadcaster, purge_demo_incidents, save_incident
from ml.georef import extract_georef_metadata, project_contours_to_geojson
from ml.inference import run_detection
from routers.vessels import VESSELS_DATA
from services.ais_harvester import attribute_suspect_vessels

router = APIRouter(prefix="/api", tags=["demo"])

INCOMING_SAR_DIR = Path(__file__).resolve().parent.parent / "incoming_sar"
INCOMING_SAR_DIR.mkdir(parents=True, exist_ok=True)

OIL_TYPES = [
    "Heavy Fuel Oil (HFO)",
    "Crude Oil",
    "Marine Gas Oil",
    "Bilge Slurry",
]

ARCHETYPES = [
    "linear_bilge",
    "wind_feathered",
    "multi_patch",
    "radial_bloom",
]


class SimulateSpillRequest(BaseModel):
    vessel_name: str = "MT Rogue Horizon"
    mmsi: str = "419908712"
    lat: float = 18.92
    lon: float = 72.72
    heading: float = 135.0
    scenario_name: str = "arabian_sea"
    seed: Optional[int] = None


def _upsert_demo_vessel(req: SimulateSpillRequest) -> dict:
    """Register or update the demo tanker in VESSELS_DATA with a route leading to (lat, lon)."""
    heading_rad = math.radians(req.heading)
    dlat_step = -math.cos(heading_rad) * 0.015
    dlon_step = -math.sin(heading_rad) * 0.015
    route = [
        [round(req.lat + dlat_step * 3, 5), round(req.lon + dlon_step * 3, 5)],
        [round(req.lat + dlat_step * 2, 5), round(req.lon + dlon_step * 2, 5)],
        [round(req.lat + dlat_step * 1, 5), round(req.lon + dlon_step * 1, 5)],
        [round(req.lat, 5), round(req.lon, 5)],
    ]
    vessel_id = f"AIS-{req.mmsi}"
    now_iso = datetime.now(timezone.utc).isoformat()
    demo_vessel = {
        "id": vessel_id,
        "name": req.vessel_name,
        "type": "ship",
        "vesselType": "Oil Tanker",
        "mmsi": req.mmsi,
        "imo": "9876543",
        "callsign": "VTRH",
        "flag": "India",
        "lat": req.lat,
        "lon": req.lon,
        "heading": req.heading,
        "course": req.heading,
        "speed": 13.4,
        "status": "alert",
        "destination": "JNPT Mumbai",
        "origin": "Fujairah",
        "lastUpdated": now_iso,
        "route": route,
    }

    for idx, existing in enumerate(VESSELS_DATA):
        if existing.get("id") == vessel_id or existing.get("mmsi") == req.mmsi:
            VESSELS_DATA[idx] = {**existing, **demo_vessel}
            return VESSELS_DATA[idx]

    VESSELS_DATA.insert(0, demo_vessel)
    return demo_vessel


def _build_slick_mask(
    size: int,
    heading: float,
    archetype: str,
    py_rng: random.Random,
) -> Tuple[np.ndarray, int, int]:
    """Build a randomized binary oil slick mask for the chosen archetype."""
    mask = np.zeros((size, size), dtype=np.uint8)
    heading_rad = math.radians(heading)
    hx = math.sin(heading_rad)
    hy = -math.cos(heading_rad)
    perp_x = -hy
    perp_y = hx

    ship_x = int(size * 0.5 + hx * py_rng.randint(18, 36))
    ship_y = int(size * 0.5 + hy * py_rng.randint(18, 36))

    if archetype == "linear_bilge":
        pts: List[Tuple[int, int]] = []
        length = py_rng.uniform(95.0, 140.0)
        amp = py_rng.uniform(8.0, 22.0) * py_rng.choice([-1, 1])
        freq = py_rng.uniform(1.0, 2.2)
        base_w = py_rng.randint(12, 20)
        for i in range(18):
            t = i / 17.0
            dist = 5 + t * length
            curve = math.sin(t * math.pi * freq) * amp
            px = int(round(ship_x - hx * dist + perp_x * curve))
            py = int(round(ship_y - hy * dist + perp_y * curve))
            pts.append((px, py))
        for i in range(len(pts) - 1):
            w = max(3, int(base_w * (1.0 - 0.55 * (i / len(pts)))))
            cv2.line(mask, pts[i], pts[i + 1], 255, thickness=w)

    elif archetype == "wind_feathered":
        wind_angle = heading_rad + py_rng.uniform(-0.8, 0.8)
        wx = -math.sin(wind_angle)
        wy = math.cos(wind_angle)
        n_pts = 28
        poly_pts = []
        cx = ship_x - hx * 35
        cy = ship_y - hy * 35
        rx = py_rng.uniform(30.0, 52.0)
        ry = py_rng.uniform(16.0, 30.0)
        phase = py_rng.uniform(0, 6.28)
        for i in range(n_pts):
            ang = (2 * math.pi * i) / n_pts
            wobble = 1.0 + 0.25 * math.sin(3 * ang + phase) + 0.14 * math.cos(5 * ang - phase)
            lx = math.cos(ang) * rx * wobble
            ly = math.sin(ang) * ry * wobble
            px = int(round(cx + lx * wx - ly * wy))
            py = int(round(cy + lx * wy + ly * wx))
            poly_pts.append([px, py])
        cv2.fillPoly(mask, [np.array(poly_pts, dtype=np.int32)], 255)
        # Add feathered tendrils
        for _ in range(py_rng.randint(2, 4)):
            tx = int(cx + py_rng.uniform(-30, 30))
            ty = int(cy + py_rng.uniform(-30, 30))
            ex = int(tx + wx * py_rng.uniform(25, 50))
            ey = int(ty + wy * py_rng.uniform(25, 50))
            cv2.line(mask, (tx, ty), (ex, ey), 255, thickness=py_rng.randint(4, 9))

    elif archetype == "multi_patch":
        # Primary core
        cx = int(ship_x - hx * 28)
        cy = int(ship_y - hy * 28)
        cv2.ellipse(
            mask,
            (cx, cy),
            (py_rng.randint(18, 30), py_rng.randint(10, 18)),
            heading,
            0,
            360,
            255,
            -1,
        )
        # 2-3 detached drift patches
        for k in range(py_rng.randint(2, 3)):
            dist = 42 + k * py_rng.uniform(22, 34)
            drift = py_rng.uniform(-22, 22)
            px = int(round(ship_x - hx * dist + perp_x * drift))
            py = int(round(ship_y - hy * dist + perp_y * drift))
            cv2.ellipse(
                mask,
                (px, py),
                (py_rng.randint(10, 22), py_rng.randint(7, 15)),
                heading + py_rng.uniform(-35, 35),
                0,
                360,
                255,
                -1,
            )

    else:  # radial_bloom
        cx = int(ship_x - hx * 20)
        cy = int(ship_y - hy * 20)
        n_pts = 32
        base_r = py_rng.uniform(24.0, 42.0)
        phase = py_rng.uniform(0, 6.28)
        lobes = py_rng.randint(3, 6)
        poly_pts = []
        for i in range(n_pts):
            ang = (2 * math.pi * i) / n_pts
            r = base_r * (1.0 + 0.28 * math.sin(lobes * ang + phase) + 0.15 * math.cos(2 * ang))
            px = int(round(cx + math.cos(ang) * r))
            py = int(round(cy + math.sin(ang) * r))
            poly_pts.append([px, py])
        cv2.fillPoly(mask, [np.array(poly_pts, dtype=np.int32)], 255)

    return mask, ship_x, ship_y


def _generate_demo_geotiff_and_preview(
    incident_id: str,
    vessel_name: str,
    lat: float,
    lon: float,
    heading: float,
    area_km2: float,
    oil_type: str,
    archetype: str,
    seed_val: int,
) -> Tuple[Path, bytes, np.ndarray, str]:
    """
    Generate a 256x256 single-band GeoTIFF with EPSG:4326 bounds centered at (lat, lon)
    and a fresh 2-panel side-by-side preview PNG for the PDF report.
    """
    size = 256
    half_span = 0.04
    west, east = lon - half_span, lon + half_span
    south, north = lat - half_span, lat + half_span

    py_rng = random.Random(seed_val)
    np_rng = np.random.default_rng(seed_val)

    # Sea clutter background
    img = np_rng.normal(loc=140.0, scale=18.0, size=(size, size)).astype(np.float32)

    mask_bin, ship_x, ship_y = _build_slick_mask(size, heading, archetype, py_rng)
    mask_blur = cv2.GaussianBlur(mask_bin.astype(np.float32) / 255.0, (11, 11), 3.0)
    img = img * (1.0 - mask_blur * 0.85) + 25.0 * (mask_blur * 0.85)

    # Bright radar point for the ship
    cv2.circle(img, (ship_x, ship_y), 3, 252.0, -1)
    img_u8 = np.clip(img, 0, 255).astype(np.uint8)

    tif_path = INCOMING_SAR_DIR / f"DEMO_S1A_{incident_id}.tif"
    transform = from_bounds(west, south, east, north, size, size)
    with rasterio.open(
        tif_path,
        "w",
        driver="GTiff",
        height=size,
        width=size,
        count=1,
        dtype="uint8",
        crs="EPSG:4326",
        transform=transform,
    ) as dst:
        dst.write(img_u8, 1)

    # Build 2-panel visual figure: Left = Grayscale VV SAR, Right = U-Net Segmentation + Grid
    left_bgr = cv2.cvtColor(img_u8, cv2.COLOR_GRAY2BGR)
    right_bgr = left_bgr.copy()

    # Coordinate grid on right panel
    for g in range(32, size, 32):
        cv2.line(right_bgr, (g, 0), (g, size), (45, 65, 85), 1)
        cv2.line(right_bgr, (0, g), (size, g), (45, 65, 85), 1)

    # Magenta segmentation overlay & perimeter outline
    overlay = right_bgr.copy()
    overlay[mask_bin > 0] = (180, 30, 220)
    right_bgr = cv2.addWeighted(right_bgr, 0.55, overlay, 0.45, 0)
    contours, _ = cv2.findContours(mask_bin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(right_bgr, contours, -1, (0, 255, 255), 2)
    cv2.circle(right_bgr, (ship_x, ship_y), 4, (0, 80, 255), -1)

    # Labels
    cv2.putText(left_bgr, "Sentinel-1 VV SAR", (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 240, 255), 1)
    cv2.putText(right_bgr, f"U-Net Mask | {area_km2:.1f} km2", (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (100, 255, 220), 1)

    panel = np.hstack([left_bgr, right_bgr])
    # Footer bar with incident metadata
    footer = np.zeros((34, panel.shape[1], 3), dtype=np.uint8)
    footer[:] = (15, 23, 42)
    cv2.putText(
        footer,
        f"{incident_id} | {vessel_name} | {lat:.2f}N, {lon:.2f}E | {oil_type}",
        (10, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42,
        (203, 213, 225),
        1,
    )
    final_fig = np.vstack([panel, footer])

    preview_path = REPORTS_DIR / f"preview_{incident_id}.png"
    cv2.imwrite(str(preview_path), final_fig)
    _, png_buf = cv2.imencode(".png", final_fig)
    panel_b64 = base64.b64encode(png_buf.tobytes()).decode("ascii")

    return tif_path, tif_path.read_bytes(), mask_bin, panel_b64


@router.post("/demo/simulate-spill")
async def simulate_spill_demo(request: Request, payload: Optional[SimulateSpillRequest] = None):
    req = payload or SimulateSpillRequest()
    seed_val = req.seed if req.seed is not None else int(time.time() * 1000) ^ uuid.uuid4().int
    py_rng = random.Random(seed_val)

    incident_id = f"OS-DEMO-{int(time.time() * 1000) % 100000000}-{uuid.uuid4().hex[:4].upper()}"
    archetype = py_rng.choice(ARCHETYPES)
    oil_type = py_rng.choice(OIL_TYPES)
    area_km2 = round(py_rng.uniform(4.2, 28.5), 2)
    confidence = round(py_rng.uniform(86.0, 98.0), 1)
    estimated_volume_liters = int(area_km2 * py_rng.uniform(900.0, 2400.0))

    _, image_bytes, mask_bin, panel_b64 = await run_in_threadpool(
        _generate_demo_geotiff_and_preview,
        incident_id,
        req.vessel_name,
        req.lat,
        req.lon,
        req.heading,
        area_km2,
        oil_type,
        archetype,
        seed_val,
    )

    georef = await run_in_threadpool(extract_georef_metadata, image_bytes)
    effective_coverage_km2 = georef["total_area_km2"] if georef else 100.0

    # Run real U-Net inference pipeline
    result = await run_in_threadpool(run_detection, image_bytes, effective_coverage_km2)

    # Extract exact GeoJSON polygon from the generated slick mask so map & GeoTIFF match 100%
    mask_h, mask_w = mask_bin.shape[:2]
    contours, _ = cv2.findContours(mask_bin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    pixel_polygons: List[List[List[float]]] = []
    for cnt in contours:
        if len(cnt) >= 3:
            eps = 0.01 * cv2.arcLength(cnt, True)
            approx = cv2.approxPolyDP(cnt, eps, True)
            pixel_polygons.append(
                [[round(float(p[0][0]) / mask_w, 6), round(float(p[0][1]) / mask_h, 6)] for p in approx]
            )

    bounds = georef["bounds"] if georef else [[req.lat - 0.04, req.lon - 0.04], [req.lat + 0.04, req.lon + 0.04]]
    center = georef["center"] if georef else [req.lat, req.lon]
    geojson = project_contours_to_geojson(pixel_polygons, georef) if (georef and pixel_polygons) else None

    if not geojson or not geojson.get("features"):
        geojson = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"confidence": round(confidence / 100.0, 2), "areaKm2": area_km2},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [req.lon - 0.015, req.lat + 0.012],
                                [req.lon + 0.005, req.lat - 0.005],
                                [req.lon - 0.012, req.lat - 0.010],
                                [req.lon - 0.015, req.lat + 0.012],
                            ]
                        ],
                    },
                }
            ],
        }

    base_url = str(request.base_url).rstrip("/")
    pdf_filename = f"AeroMarine_Report_{incident_id}.pdf"
    report_path = f"/reports/{pdf_filename}"
    report_url = f"{base_url}{report_path}"
    sar_preview_path = f"/reports/preview_{incident_id}.png"
    sar_preview_url = f"{base_url}{sar_preview_path}"
    coords_str = f"{center[0]:.3f}°N, {center[1]:.3f}°E"

    suspect_vessels = attribute_suspect_vessels(geojson, VESSELS_DATA) if geojson else []
    if not suspect_vessels:
        suspect_vessels = [
            {
                "id": f"AIS-{req.mmsi}",
                "name": req.vessel_name,
                "mmsi": req.mmsi,
                "vesselType": "Oil Tanker",
                "lat": req.lat,
                "lon": req.lon,
                "latitude": req.lat,
                "longitude": req.lon,
                "distanceKm": 0.0,
            }
        ]

    severity = "CRITICAL" if (area_km2 >= 10.0 or confidence >= 90.0) else "HIGH"

    pipeline_res = await execute_autonomous_reporting_pipeline(
        incident_id=incident_id,
        confidence=confidence,
        area_km2=area_km2,
        overlay_png_b64=panel_b64,
        image_type=f"Sentinel-1 SAR ({archetype})",
        original_size={"width": 256, "height": 256},
        coordinates=coords_str,
        base_url=base_url,
        suspect_vessel=f"{req.vessel_name} (MMSI {req.mmsi})",
    )

    src_pdf = REPORTS_DIR / f"{incident_id}.pdf"
    dst_pdf = REPORTS_DIR / pdf_filename
    if src_pdf.exists() and not dst_pdf.exists():
        dst_pdf.write_bytes(src_pdf.read_bytes())

    incident_record: Dict[str, Any] = {
        "incident_id": incident_id,
        "confidence": confidence,
        "areaKm2": area_km2,
        "severity": severity,
        "coordinates": coords_str,
        "bounds": bounds,
        "center": center,
        "geojson": geojson,
        "sarPreviewUrl": sar_preview_path,
        "suspectVessels": suspect_vessels,
        "reportUrl": report_path,
        "oilType": oil_type,
        "estimatedVolumeLiters": estimated_volume_liters,
        "archetype": archetype,
        "isDemo": True,
    }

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

    await broadcaster.publish(
        "spill_detected",
        {
            **incident_record,
            "reportUrl": report_url,
        },
    )

    result.update(
        {
            "spillDetected": True,
            "confidence": confidence,
            "areaKm2": area_km2,
            "area_km2": area_km2,
            "oilType": oil_type,
            "estimatedVolumeLiters": estimated_volume_liters,
            "archetype": archetype,
            "auto_reported": True,
            "incident_id": incident_id,
            "reportUrl": report_path,
            "report_download_url": report_url,
            "pdfGenerated": pipeline_res.get("pdfGenerated", True),
            "emailSent": pipeline_res.get("emailSent", False),
            "webhookSent": pipeline_res.get("webhookSent", False),
            "dispatchStatus": pipeline_res.get("dispatchStatus", "PDF generated"),
            "dispatchError": pipeline_res.get("dispatchError"),
            "dispatch_status": "dispatched",
            "severity": severity,
            "coordinates": coords_str,
            "bounds": bounds,
            "center": center,
            "geojson": geojson,
            "sarPreviewUrl": sar_preview_path,
            "sar_preview_url": sar_preview_url,
            "suspectVessels": suspect_vessels,
            "incident": incident_record,
            "isDemo": True,
            "is_demo": True,
        }
    )
    return result


@router.delete("/demo/cleanup")
async def cleanup_demo_incidents():
    """Remove all temporary OS-DEMO-* incidents from SQLite while preserving generated PDFs."""
    deleted = await purge_demo_incidents()
    return {"status": "ok", "deleted": deleted}
