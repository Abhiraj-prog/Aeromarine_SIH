import { useCallback, useEffect, useMemo, useState } from "react";
import type { MaritimeAsset, MaritimeKpiSummary } from "../types/maritime";
import { API_BASE } from "../lib/api";

export function useMaritimeSimulation() {
  const [assets, setAssets] = useState<MaritimeAsset[]>([]);
  const [isPlaying, setIsPlaying] = useState<boolean>(true);
  const [speed, setSpeed] = useState<number>(1);
  const [tickCount, setTickCount] = useState<number>(0);

  const fetchBackendVessels = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/vessels`);
      if (!res.ok) return;
      const data = await res.json();
      if (!Array.isArray(data)) return;

      setAssets(
        data.map((bv: Record<string, unknown>) => {
          const trackStart = String(bv.trackStart || "Live");
          const trackEnd = String(bv.trackEnd || "Live");
          return {
            ...(bv as unknown as MaritimeAsset),
            currentWaypointIndex: 0,
            routeProgress: 1,
            telemetry: {
              headingDeg: Number(bv.heading || 0),
              fuelOrBatteryPct: 88,
              signalStrengthDbm: -61,
              transponderCode: `AIS Class-A / MMSI ${bv.mmsi}`,
              systemHealth: "Optimal",
              cabinOrInternalTempC: 27,
              downlinkSpeedMbps: 22,
              speedKts: Number(bv.speed || 0),
            },
            missionInfo: {
              missionName: `${bv.name} Voyage`,
              agencyOrOperator: bv.flag ? `${bv.flag}` : "Live AIS Feed",
              classification: "Commercial",
              launchOrDepartureTime: trackStart,
              estimatedArrivalOrDecay: trackEnd,
              missionPhase: "Live AIS Tracking",
              payloadSummary: String(bv.dataSource || "Live AIS"),
            },
          };
        })
      );
      setTickCount((c) => c + 1);
    } catch {
      // Keep current state without falling back to offline seed data
    }
  }, []);

  useEffect(() => {
    fetchBackendVessels();
    const refreshTimer = setInterval(fetchBackendVessels, 15000);

    const es = new EventSource(`${API_BASE}/api/stream`);
    es.addEventListener("vessels_updated", () => {
      fetchBackendVessels();
    });

    return () => {
      clearInterval(refreshTimer);
      es.close();
    };
  }, [fetchBackendVessels]);

  const resetSimulation = useCallback(() => {
    fetchBackendVessels();
  }, [fetchBackendVessels]);

  const kpis: MaritimeKpiSummary = useMemo(() => {
    return {
      vessels: assets.filter((a) => a.type === "vessel").length,
      activeVessels: assets.filter((a) => a.status === "active").length,
      alerts: assets.filter((a) => a.status === "warning").length,
      activeOilSpills: 0,
    };
  }, [assets]);

  return {
    assets,
    isPlaying,
    setIsPlaying,
    speed,
    setSpeed,
    tickCount,
    stepSimulation: fetchBackendVessels,
    resetSimulation,
    kpis,
  };
}
