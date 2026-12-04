"""
GeoTIFF Georeferencing & WGS84 Polygon Projection.
Extracts CRS, affine transform, WGS84 bounds, and Ground Sample Distance (GSD)
from GeoTIFF uploads, and projects normalized [0, 1] spill contours into
WGS84 GeoJSON FeatureCollections.
"""
from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from pyproj import CRS, Transformer
from rasterio.io import MemoryFile


def extract_georef_metadata(image_bytes: bytes) -> dict[str, Any] | None:
    """
    Inspect image_bytes with rasterio. If it is a georeferenced GeoTIFF with a valid CRS,
    return bounds [[south, west], [north, east]], center [lat, lng], total_area_km2,
    and transform metadata. Returns None for non-georeferenced PNG/JPEG uploads.
    """
    try:
        with MemoryFile(image_bytes) as memfile:
            with memfile.open() as dataset:
                if dataset.crs is None:
                    return None

                width = dataset.width
                height = dataset.height
                transform = dataset.transform
                crs = CRS.from_user_input(dataset.crs)
                transformer = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)

                # Transform 4 image corners to WGS84 (lon, lat)
                corners_px = [(0, 0), (width, 0), (width, height), (0, height)]
                lons: list[float] = []
                lats: list[float] = []
                for px, py in corners_px:
                    x_nat, y_nat = transform * (px, py)
                    lon, lat = transformer.transform(x_nat, y_nat)
                    lons.append(float(lon))
                    lats.append(float(lat))

                south, north = min(lats), max(lats)
                west, east = min(lons), max(lons)
                center_lat = (south + north) / 2.0
                center_lng = (west + east) / 2.0

                # Compute true Ground Sample Distance (GSD) area
                if crs.is_projected:
                    pixel_area_m2 = abs(transform.a * transform.e - transform.b * transform.d)
                    total_area_km2 = (pixel_area_m2 * width * height) / 1_000_000.0
                else:
                    # Geographic CRS (degrees)
                    deg_lat_km = 111.32
                    deg_lng_km = 111.32 * max(0.01, math.cos(math.radians(center_lat)))
                    width_km = abs(east - west) * deg_lng_km
                    height_km = abs(north - south) * deg_lat_km
                    total_area_km2 = width_km * height_km

                return {
                    "crs": crs.to_string(),
                    "transform": transform,
                    "width": width,
                    "height": height,
                    "bounds": [[round(south, 6), round(west, 6)], [round(north, 6), round(east, 6)]],
                    "center": [round(center_lat, 6), round(center_lng, 6)],
                    "total_area_km2": round(total_area_km2, 4),
                }
    except Exception:
        return None


def project_contours_to_geojson(
    polygons: list[list[list[float]]],
    georef: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert normalized [0, 1] contours into a WGS84 GeoJSON FeatureCollection.
    """
    crs = CRS.from_user_input(georef["crs"])
    transformer = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    transform = georef["transform"]
    width = georef["width"]
    height = georef["height"]

    features: list[dict[str, Any]] = []
    for idx, poly in enumerate(polygons):
        if len(poly) < 3:
            continue
        ring: list[list[float]] = []
        for pt in poly:
            px = float(pt[0]) * width
            py = float(pt[1]) * height
            x_nat, y_nat = transform * (px, py)
            lon, lat = transformer.transform(x_nat, y_nat)
            ring.append([round(float(lon), 6), round(float(lat), 6)])

        if ring and ring[0] != ring[-1]:
            ring.append(ring[0])

        features.append(
            {
                "type": "Feature",
                "properties": {"id": idx, "class": "oil_spill"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [ring],
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def save_sar_preview(image_bytes: bytes, preview_id: str, reports_dir: Path) -> str | None:
    """
    Render image_bytes (GeoTIFF or standard image) to a normalized 8-bit PNG
    in reports_dir so Leaflet L.imageOverlay can display it.
    Returns the filename (e.g., '<preview_id>_sar.png') or None on failure.
    """
    reports_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"{preview_id}_sar.png"
    out_path = reports_dir / out_name

    try:
        with MemoryFile(image_bytes) as memfile:
            with memfile.open() as dataset:
                band = dataset.read(1).astype(np.float32)
                valid = band[np.isfinite(band)]
                if valid.size > 0:
                    p2, p98 = np.percentile(valid, (2, 98))
                    if p98 > p2:
                        norm = np.clip((band - p2) / (p98 - p2), 0.0, 1.0)
                    else:
                        norm = np.zeros_like(band)
                else:
                    norm = np.zeros_like(band)
                img = Image.fromarray((norm * 255).astype(np.uint8), mode="L").convert("RGB")
                img.save(out_path, format="PNG")
                return out_name
    except Exception:
        try:
            img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
            img.save(out_path, format="PNG")
            return out_name
        except Exception:
            return None
