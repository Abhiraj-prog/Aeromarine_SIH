import type { MaritimeAsset } from "../../types/maritime";
import ship1Img from "../../assets/ships/ship-1.png";
import ship2Img from "../../assets/ships/ship-2.png";
import ship3Img from "../../assets/ships/ship-3.png";

export const SHIP_IMAGES = [ship1Img, ship2Img, ship3Img] as const;

function hashAssetId(id: string): number {
  let hash = 0;
  for (let i = 0; i < id.length; i += 1) {
    hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  }
  return hash;
}

/**
 * Deterministically assigns one of the 3 isometric ship sprites to each vessel
 * based on vessel type and ID so all three ship variants appear across routes.
 */
export function getShipImageForAsset(
  asset: Pick<MaritimeAsset, "id" | "vesselType">
): string {
  switch (asset.vesselType) {
    case "Tanker":
      return ship1Img;
    case "Research Vessel":
    case "LNG":
      return ship2Img;
    case "Container":
      return ship3Img;
    default:
      return SHIP_IMAGES[hashAssetId(asset.id) % SHIP_IMAGES.length];
  }
}
