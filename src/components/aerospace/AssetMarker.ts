import L from "leaflet";
import type { MaritimeAsset } from "../../types/maritime";
import { getShipImageForAsset } from "./shipIcons";

function escapeAttr(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function createMaritimeDivIcon(asset: MaritimeAsset, isSelected: boolean, currentZoom?: number): L.DivIcon {
  const heading = ((asset.heading % 360) + 360) % 360;
  const isLiveFeed =
    (asset.id.startsWith("AIS-") && !asset.id.startsWith("AIS-REG-")) ||
    asset.id.startsWith("GFW-");

  // At global/continental zoom (<= 4), render sleek 10px directional chevron markers
  if (!isSelected && currentZoom !== undefined && currentZoom <= 4) {
    const color =
      asset.status === "warning"
        ? "#ef4444"
        : asset.vesselType === "Tanker" || asset.vesselType === "LNG"
        ? "#f59e0b"
        : asset.vesselType === "Container"
        ? "#38bdf8"
        : "#34d399";
    const dotColor = isLiveFeed ? "#22c55e" : "#ef4444";
    const dotGlow = isLiveFeed ? "rgba(34,197,94,0.95)" : "rgba(239,68,68,0.95)";
    const statusDot = `<span style="position:absolute;top:-2px;right:-2px;width:5px;height:5px;border-radius:9999px;background:${dotColor};border:1px solid #0f172a;box-shadow:0 0 4px ${dotGlow};"></span>`;
    return L.divIcon({
      className: "aerospace-marker-div",
      iconSize: [10, 10],
      iconAnchor: [5, 5],
      html: `<div style="position:relative;width:10px;height:10px;display:flex;align-items:center;justify-content:center;filter:drop-shadow(0 1px 2px rgba(0,0,0,0.8));"><svg width="10" height="10" viewBox="0 0 16 16" style="transform:rotate(${heading}deg);"><path d="M8 1L13 14L8 11L3 14L8 1Z" fill="${color}" stroke="#0f172a" stroke-width="1"/></svg>${statusDot}</div>`,
    });
  }

  const zoomScale = currentZoom && currentZoom >= 6 ? 1.15 : 1;
  const width = Math.round((isSelected ? 58 : 44) * zoomScale);
  const height = Math.round((isSelected ? 40 : 30) * zoomScale);
  const shipSrc = getShipImageForAsset(asset);
  const showLabel = isSelected;

  // Keep isometric ship sprites upright: flip horizontally for westbound headings (180..360 deg)
  // and apply subtle pitch alignment so ships track along their routes cleanly.
  const isWestbound = heading > 180;
  const tiltDeg = isWestbound
    ? Math.round((heading - 235) * 0.22)
    : Math.round((heading - 125) * 0.22);
  const imgTransform = isWestbound
    ? `rotate(${tiltDeg}deg) scaleX(-1)`
    : `rotate(${tiltDeg}deg)`;

  const dropShadow = isSelected
    ? "drop-shadow(0 0 8px rgba(255, 255, 255, 0.9)) drop-shadow(0 3px 6px rgba(0, 0, 0, 0.7))"
    : asset.status === "warning"
    ? "drop-shadow(0 0 6px rgba(245, 158, 11, 0.85)) drop-shadow(0 2px 5px rgba(0, 0, 0, 0.65))"
    : "drop-shadow(0 2px 5px rgba(0, 0, 0, 0.65))";

  const dotColor = isLiveFeed ? "#22c55e" : "#ef4444";
  const dotGlow = isLiveFeed ? "rgba(34,197,94,0.95)" : "rgba(239,68,68,0.95)";
  const dotTitle = isLiveFeed ? "Live AIS / GFW Feed" : "Simulated Vessel";
  const statusBadge = `<span title="${dotTitle}" style="position:absolute;top:0;right:0;width:8px;height:8px;border-radius:9999px;background:${dotColor};border:1.5px solid #0f172a;box-shadow:0 0 6px ${dotGlow};z-index:2;"></span>`;

  return L.divIcon({
    className: "aerospace-marker-div",
    iconSize: [width, height],
    iconAnchor: [width / 2, height / 2],
    html: `<div class="aerospace-marker-wrapper relative flex flex-col items-center justify-center" style="width:${width}px;height:${height}px">${statusBadge}<img src="${shipSrc}" alt="${escapeAttr(asset.name)}" draggable="false" style="width:${width}px;height:${height}px;object-fit:contain;transform:${imgTransform};filter:${dropShadow};transition:transform 0.4s ease;" />${showLabel ? `<div class="absolute top-full mt-1.5 whitespace-nowrap rounded bg-[var(--map-ui-bg)] border border-[var(--border-strong)] px-1.5 py-0.5 text-[9.5px] font-mono text-[var(--text-primary)] shadow-md"><span class="font-semibold">${escapeAttr(asset.name)}</span><span class="text-[var(--text-muted)] ml-1">[${asset.speed} kts · ${asset.heading}°]</span></div>` : ""}</div>`
  });
}
