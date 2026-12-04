import L from "leaflet";
import type { AerospaceAsset } from "../../types/aerospace";

const VESSEL_COLOR = "#94a3b8";
const VESSEL_COLOR_SELECTED = "#f8fafc";

export function renderAssetRoutes(
  layerGroup: L.LayerGroup,
  assets: AerospaceAsset[],
  selectedAssetId: string | null,
  showAllRoutes: boolean = true
) {
  layerGroup.clearLayers();

  assets.forEach((asset) => {
    const isSelected = asset.id === selectedAssetId;
    if (!showAllRoutes && !isSelected) return;

    const baseColor = isSelected ? VESSEL_COLOR_SELECTED : VESSEL_COLOR;

    // Exclusively render real recorded live AIS coordinates (length >= 2)
    const rawPoints =
      asset.positions && asset.positions.length >= 2
        ? asset.positions
        : asset.routeCoordinates && asset.routeCoordinates.length >= 2
        ? asset.routeCoordinates.map((c, idx) => ({ lat: c.lat, lng: c.lng, timestamp: String(idx) }))
        : [];

    if (rawPoints.length < 2) return;

    const sortedPositions = [...rawPoints]
      .filter((p) => typeof p.lat === "number" && typeof p.lng === "number" && !isNaN(p.lat) && !isNaN(p.lng))
      .sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime());

    const uniquePoints: [number, number][] = [];
    for (const p of sortedPositions) {
      if (
        uniquePoints.length === 0 ||
        Math.abs(uniquePoints[uniquePoints.length - 1][0] - p.lat) > 0.0001 ||
        Math.abs(uniquePoints[uniquePoints.length - 1][1] - p.lng) > 0.0001
      ) {
        uniquePoints.push([p.lat, p.lng]);
      }
    }

    if (uniquePoints.length >= 2) {
      L.polyline(uniquePoints, {
        color: baseColor,
        weight: isSelected ? 3.5 : 1.8,
        opacity: isSelected ? 0.95 : 0.65,
        className: isSelected ? "aerospace-route-selected" : "aerospace-route-completed",
      }).addTo(layerGroup);
    }
  });
}
