"""
Automated Free Sentinel-1 SAR Harvester.
Queries Microsoft Planetary Computer's STAC API for sentinel-1-grd (vv asset)
over configured maritime AOIs and downloads lightweight windowed GeoTIFF crops
into server/incoming_sar/ so watcher.py triggers detection automatically.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import planetary_computer
import pystac_client
import rasterio
from pyproj import Transformer
from rasterio.transform import from_bounds as transform_from_bounds, from_gcps
from rasterio.windows import Window, from_bounds

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
INCOMING_SAR_DIR = Path(__file__).resolve().parent.parent / "incoming_sar"

DEFAULT_AOIS: dict[str, list[float]] = {
    "mumbai_offshore": [72.50, 18.70, 72.95, 19.15],
    "malacca_strait": [103.50, 1.05, 104.05, 1.40],
}


def sync_sentinel1_scenes(
    aois: dict[str, list[float]] | None = None,
    days_back: int = 30,
) -> dict[str, Any]:
    """
    Query Planetary Computer STAC for recent Sentinel-1 GRD scenes and download
    windowed VV crops into server/incoming_sar/.
    """
    INCOMING_SAR_DIR.mkdir(parents=True, exist_ok=True)
    target_aois = aois or DEFAULT_AOIS

    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=days_back)
    date_range = f"{start_dt.strftime('%Y-%m-%d')}/{end_dt.strftime('%Y-%m-%d')}"

    synced_files: list[str] = []
    errors: list[str] = []

    try:
        catalog = pystac_client.Client.open(
            STAC_URL,
            modifier=planetary_computer.sign_inplace,
        )
    except Exception as exc:
        return {
            "status": "error",
            "synced_files": [],
            "checked_aois": list(target_aois.keys()),
            "errors": [f"STAC connection failed: {exc}"],
        }

    for aoi_name, bbox in target_aois.items():
        try:
            search = catalog.search(
                collections=["sentinel-1-grd"],
                bbox=bbox,
                datetime=date_range,
                max_items=5,
            )
            items = list(search.items())
            if not items:
                continue

            for item in items:
                vv_asset = item.assets.get("vv") or item.assets.get("VV")
                if vv_asset is None:
                    continue

                out_path = INCOMING_SAR_DIR / f"{aoi_name}_{item.id}.tif"
                if out_path.exists():
                    break

                with rasterio.open(vv_asset.href) as src:
                    gcps, gcp_crs = src.gcps
                    if src.crs is None and gcps:
                        gcp_transform = from_gcps(gcps)
                        inv = ~gcp_transform
                        c1, r1 = inv * (bbox[0], bbox[3])
                        c2, r2 = inv * (bbox[2], bbox[1])
                        col_min = max(0, int(min(c1, c2)))
                        col_max = min(src.width, int(max(c1, c2)))
                        row_min = max(0, int(min(r1, r2)))
                        row_max = min(src.height, int(max(r1, r2)))
                        if col_max <= col_min or row_max <= row_min:
                            continue
                        window = Window(col_min, row_min, col_max - col_min, row_max - row_min)
                        out_h, out_w = 512, 512
                        data = src.read(1, window=window, out_shape=(out_h, out_w))
                        win_transform = transform_from_bounds(bbox[0], bbox[1], bbox[2], bbox[3], out_w, out_h)
                        out_crs = gcp_crs or "EPSG:4326"
                    else:
                        if src.crs and str(src.crs) != "EPSG:4326":
                            transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                            minx, miny = transformer.transform(bbox[0], bbox[1])
                            maxx, maxy = transformer.transform(bbox[2], bbox[3])
                        else:
                            minx, miny, maxx, maxy = bbox

                        window = from_bounds(minx, miny, maxx, maxy, transform=src.transform)
                        window = window.round_offsets().round_lengths()
                        if window.width <= 0 or window.height <= 0:
                            continue
                        data = src.read(1, window=window)
                        out_h, out_w = data.shape[0], data.shape[1]
                        win_transform = src.window_transform(window)
                        out_crs = src.crs or "EPSG:4326"

                    # Skip partial-swath scenes where >15% of the crop is empty black nodata
                    if float((data > 0).mean()) < 0.85:
                        continue

                    # Convert Sentinel-1 SAR amplitude to log-dB scale before 2-98% uint8 stretch
                    # so calm ocean stays medium-gray instead of being crushed to black.
                    arr = np.log1p(np.maximum(data.astype(np.float32), 0.0))
                    valid = arr[data > 0]
                    if valid.size > 0:
                        p2, p98 = np.percentile(valid, [2.0, 98.0])
                        if p98 > p2:
                            arr = np.clip((arr - p2) / (p98 - p2) * 255.0, 0.0, 255.0)
                        else:
                            arr = np.clip(arr, 0.0, 255.0)
                    data_u8 = arr.astype(np.uint8)

                    profile = {
                        "driver": "GTiff",
                        "dtype": "uint8",
                        "crs": out_crs,
                        "height": out_h,
                        "width": out_w,
                        "transform": win_transform,
                        "count": 1,
                    }
                    with rasterio.open(out_path, "w", **profile) as dst:
                        dst.write(data_u8, 1)

                synced_files.append(out_path.name)
                break
        except Exception as exc:
            errors.append(f"{aoi_name}: {exc}")

    return {
        "status": "ok" if not errors else "partial",
        "synced_files": synced_files,
        "checked_aois": list(target_aois.keys()),
        "errors": errors,
    }
