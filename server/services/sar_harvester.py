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

import planetary_computer
import pystac_client
import rasterio
from pyproj import Transformer
from rasterio.windows import from_bounds

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
INCOMING_SAR_DIR = Path(__file__).resolve().parent.parent / "incoming_sar"

DEFAULT_AOIS: dict[str, list[float]] = {
    "mumbai_offshore": [72.50, 18.70, 72.95, 19.15],
    "malacca_strait": [103.50, 1.05, 104.05, 1.40],
}


def sync_sentinel1_scenes(
    aois: dict[str, list[float]] | None = None,
    days_back: int = 14,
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
                max_items=1,
            )
            items = list(search.items())
            if not items:
                continue

            item = items[0]
            vv_asset = item.assets.get("vv") or item.assets.get("VV")
            if vv_asset is None:
                continue

            out_path = INCOMING_SAR_DIR / f"{aoi_name}_{item.id}.tif"
            if out_path.exists():
                continue

            with rasterio.open(vv_asset.href) as src:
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
                win_transform = src.window_transform(window)
                profile = src.profile.copy()
                profile.update(
                    {
                        "driver": "GTiff",
                        "height": data.shape[0],
                        "width": data.shape[1],
                        "transform": win_transform,
                        "count": 1,
                    }
                )
                with rasterio.open(out_path, "w", **profile) as dst:
                    dst.write(data, 1)

            synced_files.append(out_path.name)
        except Exception as exc:
            errors.append(f"{aoi_name}: {exc}")

    return {
        "status": "ok" if not errors else "partial",
        "synced_files": synced_files,
        "checked_aois": list(target_aois.keys()),
        "errors": errors,
    }
