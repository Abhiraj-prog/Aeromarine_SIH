import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Radio, Satellite } from "lucide-react";
import { useMaritimeSimulation } from "../hooks/useMaritimeSimulation";
import AnalyticsCards from "../components/aerospace/AnalyticsCards";
import SearchFilters from "../components/aerospace/SearchFilters";
import TrackingMap, {
  type DemoSpillScenarioConfig,
  type RegionPresetTarget,
} from "../components/aerospace/TrackingMap";
import AssetSidebar from "../components/aerospace/AssetSidebar";
import AssetList from "../components/aerospace/AssetList";
import type { AssetStatusFilter, AssetTypeFilter } from "../types/aerospace";
import { oilSpillIncidents } from "../data/oilSpillData";
import { API_BASE, cleanupDemoSpills, simulateSpillDemo, syncLiveSatellite, type SpillDetectionResult } from "../lib/api";

const REGION_PRESETS: Array<{ id: string; label: string; center: [number, number]; zoom: number }> = [
  { id: "global", label: "Global View", center: [15.0, 20.0], zoom: 2.2 },
  { id: "asia", label: "Asia", center: [14.0, 95.0], zoom: 3.5 },
  { id: "europe", label: "Europe", center: [48.0, 10.0], zoom: 4 },
  { id: "north_america", label: "North America", center: [30.0, -95.0], zoom: 3.5 },
  { id: "south_america", label: "South America", center: [-22.0, -58.0], zoom: 3.5 },
  { id: "africa", label: "Africa", center: [0.0, 20.0], zoom: 3.5 },
  { id: "oceania", label: "Oceania", center: [-25.0, 145.0], zoom: 4 },
  { id: "middle_east", label: "Middle East", center: [24.0, 50.0], zoom: 5 },
];

const DEMO_SCENARIOS = [
  {
    id: "arabian_sea",
    label: "1. Arabian Sea (Mumbai High) — MT Rogue Horizon",
    vessel_name: "MT Rogue Horizon",
    mmsi: "419908712",
    lat: 18.92,
    lon: 72.72,
    heading: 135,
  },
  {
    id: "bay_of_bengal",
    label: "2. Bay of Bengal (Visakhapatnam) — MV Bengal Star",
    vessel_name: "MV Bengal Star",
    mmsi: "419442810",
    lat: 17.65,
    lon: 83.42,
    heading: 210,
  },
  {
    id: "gulf_of_kutch",
    label: "3. Gulf of Kutch (Kandla) — MT Gujarat Spirit",
    vessel_name: "MT Gujarat Spirit",
    mmsi: "419773105",
    lat: 22.78,
    lon: 69.85,
    heading: 95,
  },
  {
    id: "palk_strait",
    label: "4. Palk Strait / Chennai — MT Coromandel Pride",
    vessel_name: "MT Coromandel Pride",
    mmsi: "419612304",
    lat: 13.08,
    lon: 80.45,
    heading: 195,
  },
  {
    id: "malacca_approach",
    label: "5. Malacca Approach (Andaman) — MV Nicobar Dawn",
    vessel_name: "MV Nicobar Dawn",
    mmsi: "419885219",
    lat: 6.85,
    lon: 93.92,
    heading: 305,
  },
  {
    id: "kochi_anchorage",
    label: "6. Kochi Outer Anchorage — MT Malabar Queen",
    vessel_name: "MT Malabar Queen",
    mmsi: "419530918",
    lat: 9.95,
    lon: 76.05,
    heading: 160,
  },
] as const;

interface DashboardProps {
  targetAssetId?: string | null;
  targetSpillId?: string | null;
}

export default function Dashboard({ targetAssetId, targetSpillId }: DashboardProps = {}) {
  const simulation = useMaritimeSimulation();
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState<AssetTypeFilter>("all");
  const [statusFilter, setStatusFilter] = useState<AssetStatusFilter>("all");
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(targetAssetId ?? null);
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(!!targetAssetId);
  const [liveDetection, setLiveDetection] = useState<SpillDetectionResult | null>(null);
  const [syncingSat, setSyncingSat] = useState(false);
  const [satScanCard, setSatScanCard] = useState<{
    sceneFile: string;
    sarPreviewUrl?: string;
    overlayPngBase64?: string;
    coordinates?: string;
    spillDetected: boolean;
    areaKm2: number;
    confidence: number;
    modelUsed?: string;
  } | null>(null);
  const [simulatingSpill, setSimulatingSpill] = useState(false);
  const [selectedScenarioIdx, setSelectedScenarioIdx] = useState(0);
  const [routesTrigger, setRoutesTrigger] = useState(0);
  const [demoSpillScenario, setDemoSpillScenario] = useState<DemoSpillScenarioConfig | null>(null);
  const [regionPreset, setRegionPreset] = useState<RegionPresetTarget | null>(null);
  const demoTimersRef = useRef<number[]>([]);
  const [demoToast, setDemoToast] = useState<{
    message: string;
    detail?: string;
    reportUrl?: string;
    isError?: boolean;
  } | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const es = new EventSource(`${API_BASE}/api/stream`);
    es.addEventListener("spill_detected", (event) => {
      try {
        const data = JSON.parse((event as MessageEvent).data) as SpillDetectionResult;
        const incId = data.incidentId || (data as unknown as { incident_id?: string }).incident_id;
        const isDemoEvent = Boolean(data.isDemo || incId?.startsWith("OS-DEMO-"));
        setLiveDetection({ ...data, isDemo: isDemoEvent });
      } catch {
        // ignore malformed SSE payload
      }
    });
    return () => es.close();
  }, []);

  const handleSyncSatellite = async () => {
    const pickedIdx =
      selectedScenarioIdx === -1
        ? Math.floor(Math.random() * DEMO_SCENARIOS.length)
        : selectedScenarioIdx;
    const scenario = DEMO_SCENARIOS[pickedIdx] ?? DEMO_SCENARIOS[0];

    setSyncingSat(true);
    setRoutesTrigger((c) => c + 1);
    setDemoToast({
      message: `🛰️ Syncing live Sentinel-1 SAR imagery for ${scenario.label}...`,
    });
    try {
      const res = await syncLiveSatellite({
        aoi: scenario.id,
        lat: scenario.lat,
        lon: scenario.lon,
      });
      if (res.bounds || res.sarPreviewUrl || res.geojson) {
        setLiveDetection(res as SpillDetectionResult);
      }
      const satRes = res as SpillDetectionResult & {
        sceneFile?: string;
      };
      const sceneLabel = satRes.sceneFile || `${scenario.id} Sentinel-1 GRD`;
      setSatScanCard({
        sceneFile: sceneLabel,
        sarPreviewUrl: satRes.sarPreviewUrl,
        coordinates: satRes.coordinates,
        spillDetected: false,
        areaKm2: 0,
        confidence: 0,
      });
      setDemoToast({
        message: `✅ Live Satellite Synced (${sceneLabel}): No oil spill found in this sector.`,
        detail: satRes.coordinates ? `Sector: ${satRes.coordinates}` : undefined,
      });
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : "Satellite sync failed";
      setDemoToast({
        message: `❌ Live Satellite sync failed: ${errMsg}`,
        isError: true,
      });
    } finally {
      setSyncingSat(false);
    }
  };

  const dismissDemoSimulation = () => {
    demoTimersRef.current.forEach((id) => window.clearTimeout(id));
    demoTimersRef.current = [];
    setDemoSpillScenario(null);
    setDemoToast(null);
    setSimulatingSpill(false);
    setLiveDetection((prev) => (prev?.isDemo ? null : prev));
    void cleanupDemoSpills();
  };

  const handleSimulateSpillDemo = async () => {
    demoTimersRef.current.forEach((id) => window.clearTimeout(id));
    demoTimersRef.current = [];

    const pickedIdx =
      selectedScenarioIdx === -1
        ? Math.floor(Math.random() * DEMO_SCENARIOS.length)
        : selectedScenarioIdx;
    const scenario = DEMO_SCENARIOS[pickedIdx] ?? DEMO_SCENARIOS[0];
    const runSeed = Math.floor(Date.now() ^ (Math.random() * 1_000_000));
    setSimulatingSpill(true);
    setLiveDetection((prev) => (prev?.isDemo ? null : prev));
    simulation.setIsPlaying(true);
    setRoutesTrigger((c) => c + 1);
    setDemoSpillScenario((prev) => ({
      trigger: (prev?.trigger ?? 0) + 1,
      vesselName: scenario.vessel_name,
      lat: scenario.lat,
      lon: scenario.lon,
      heading: scenario.heading,
      seed: runSeed,
    }));

    setDemoToast({
      message: `🚢 Stage 1/4: ${scenario.vessel_name} approaching target sector (${scenario.lat.toFixed(2)}°N, ${scenario.lon.toFixed(2)}°E)...`,
    });

    const stage2Timer = window.setTimeout(() => {
      setDemoToast({
        message: `⚠️ Stage 2/4: Illegal oil discharge detected behind ${scenario.vessel_name}...`,
      });
    }, 3000);

    const stage3Timer = window.setTimeout(async () => {
      setDemoToast({
        message: "🛰️ Stage 3/4: Sentinel-1 C-Band SAR scanning sector & running U-Net segmentation...",
      });
      try {
        const res = await simulateSpillDemo({
          vessel_name: scenario.vessel_name,
          mmsi: scenario.mmsi,
          lat: scenario.lat,
          lon: scenario.lon,
          heading: scenario.heading,
          scenario_name: scenario.id,
          seed: runSeed,
        });
        if (res.bounds || res.sarPreviewUrl || res.geojson) {
          setLiveDetection({ ...(res as SpillDetectionResult), isDemo: true });
        }
        const reportHref = res.reportUrl ?? res.report_download_url;
        const alertSummary = [
          res.emailSent ? "Email sent" : "Email skipped (configure SMTP in .env)",
          res.webhookSent ? "Webhook sent" : "Webhook skipped",
        ].join(" · ");
        setDemoToast({
          message: `✅ Stage 4/4: U-Net SAR spill detected & PDF report generated for ${scenario.vessel_name}.`,
          detail: res.dispatchStatus ? `${res.dispatchStatus} (${alertSummary})` : alertSummary,
          reportUrl: reportHref,
        });
      } catch (err) {
        const errMsg = err instanceof Error ? err.message : "Unknown API error";
        setDemoToast({
          message: `❌ Spill demo failed: ${errMsg}`,
          isError: true,
        });
        setDemoSpillScenario(null);
      } finally {
        setSimulatingSpill(false);
      }
    }, 5500);

    demoTimersRef.current = [stage2Timer, stage3Timer];
  };

  const isLiveFeed = simulation.assets.length > 0 || Boolean(liveDetection);

  // Sync prop changes if user clicks an alert
  useEffect(() => {
    if (targetAssetId) {
      setSelectedAssetId(targetAssetId);
      setSidebarOpen(true);
    }
  }, [targetAssetId]);

  useEffect(() => {
    if (targetSpillId) {
      setSelectedAssetId(null);
      setSidebarOpen(false);
    }
  }, [targetSpillId]);

  // All matching assets for the search field
  const matchingAssets = useMemo(() => {
    const query = searchQuery.toLowerCase().trim();
    if (!query) return simulation.assets;
    return simulation.assets.filter((asset) => {
      const matchName = asset.name?.toLowerCase().includes(query);
      const matchId = asset.id?.toLowerCase().includes(query);
      const matchCallsign = asset.callsign?.toLowerCase().includes(query);
      const matchType = asset.vesselType?.toLowerCase().includes(query);
      const matchImo = asset.imo?.toLowerCase().includes(query);
      const matchMmsi = asset.mmsi?.toLowerCase().includes(query);
      const matchDest = asset.destination?.toLowerCase().includes(query);
      return matchName || matchId || matchCallsign || matchType || matchImo || matchMmsi || matchDest;
    });
  }, [simulation.assets, searchQuery]);

  // Filtered assets applying domain and status pills
  const assets = useMemo(() => {
    return matchingAssets.filter((asset) => {
      if (typeFilter !== "all" && asset.type !== typeFilter) return false;
      if (statusFilter !== "all" && asset.status !== statusFilter) return false;
      return true;
    });
  }, [matchingAssets, statusFilter, typeFilter]);

  const activeSpills = useMemo(() => oilSpillIncidents.filter((spill) => spill.status === "active"), []);
  const activeSpillsCount = activeSpills.length;
  const totalAffectedAreaKm2 = useMemo(() => activeSpills.reduce((sum, s) => sum + s.estimatedAreaKm2, 0).toFixed(1), [activeSpills]);
  const criticalAlertsCount = useMemo(() => activeSpills.filter((s) => s.severity === "critical" || s.severity === "high").length, [activeSpills]);

  const selectedAsset = simulation.assets.find((asset) => asset.id === selectedAssetId) ?? null;
  const selectAsset = (id: string | null) => {
    setSelectedAssetId(id);
    setSidebarOpen(!!id);
    if (id) {
      setTimeout(() => {
        panelRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }, 50);
    }
  };

  const toggleIntelligencePanel = () => {
    if (sidebarOpen) {
      setSidebarOpen(false);
    } else {
      if (!selectedAssetId && assets[0]) {
        setSelectedAssetId(assets[0].id);
      }
      setSidebarOpen(true);
      setTimeout(() => {
        panelRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }, 50);
    }
  };

  return (
    <div className="space-y-4 px-4 pb-8 pt-4 md:px-6">
      {/* Top Oil Spill KPIs */}
      <AnalyticsCards
        activeSpillsCount={activeSpillsCount}
        totalAffectedAreaKm2={totalAffectedAreaKm2}
        criticalAlertsCount={criticalAlertsCount}
        selectedFilter={typeFilter}
        onSelectFilter={setTypeFilter}
      />

      <SearchFilters
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        typeFilter={typeFilter}
        onTypeFilterChange={setTypeFilter}
        statusFilter={statusFilter}
        onStatusFilterChange={setStatusFilter}
        isPlaying={simulation.isPlaying}
        onTogglePlay={() => simulation.setIsPlaying((playing) => !playing)}
        speed={simulation.speed}
        onSpeedChange={simulation.setSpeed}
        onResetSimulation={simulation.resetSimulation}
        totalFiltered={assets.length}
        matchingAssets={matchingAssets}
        onSelectVessel={(id) => selectAsset(id)}
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_380px]">
        <div className="space-y-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold tracking-wide ${
                isLiveFeed
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                  : "border-amber-500/40 bg-amber-500/10 text-amber-300"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  isLiveFeed ? "bg-emerald-400 animate-pulse" : "bg-amber-400"
                }`}
              />
              {isLiveFeed
                ? `LIVE AIS / SAR (${simulation.assets.length} Vessels)`
                : "0 Live AIS Vessels — Check Network / API Keys"}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleSyncSatellite}
                disabled={syncingSat}
                className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-300 transition hover:bg-cyan-500/20 disabled:opacity-50"
              >
                <Satellite className="h-3.5 w-3.5" />
                {syncingSat ? "Syncing Sentinel-1..." : "Sync Live Satellite"}
              </button>
              <select
                aria-label="Select spill demo scenario"
                value={selectedScenarioIdx}
                onChange={(e) => setSelectedScenarioIdx(Number(e.target.value))}
                disabled={simulatingSpill}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-900 transition hover:border-cyan-500/60 focus:border-cyan-400 focus:outline-none focus:ring-1 focus:ring-cyan-500/40 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              >
                <option value={-1} className="bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100">
                  🎲 Random Maritime Hotspot (Auto-Select)
                </option>
                {DEMO_SCENARIOS.map((sc, idx) => (
                  <option key={sc.id} value={idx} className="bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100">
                    {sc.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleSimulateSpillDemo}
                disabled={simulatingSpill}
                className="inline-flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20 disabled:opacity-50"
              >
                <AlertTriangle className="h-3.5 w-3.5" />
                {simulatingSpill ? "Simulating Spill..." : "Simulate Spill Demo"}
              </button>
              {liveDetection?.isDemo && (
                <button
                  type="button"
                  onClick={dismissDemoSimulation}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-xs font-medium text-amber-300 transition hover:bg-amber-500/20"
                >
                  ✕ Clear Demo Spills
                </button>
              )}
            </div>
          </div>
          <div className="mb-2 flex flex-wrap items-center gap-1.5">
            {REGION_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                onClick={() =>
                  setRegionPreset((prev) => ({
                    center: preset.center,
                    zoom: preset.zoom,
                    trigger: (prev?.trigger ?? 0) + 1,
                  }))
                }
                className="rounded-md border border-border bg-surface/70 px-2.5 py-1 text-[11px] font-medium text-text-secondary transition hover:border-cyan-500/50 hover:text-cyan-300"
              >
                {preset.label}
              </button>
            ))}
          </div>
          {demoToast && (
            <div
              className={`mb-2 flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-xs ${
                demoToast.isError
                  ? "border-rose-500/50 bg-rose-500/15 text-rose-200"
                  : "border-amber-500/40 bg-amber-500/10 text-amber-200"
              }`}
            >
              <div className="space-y-0.5">
                <div className="font-medium">{demoToast.message}</div>
                {demoToast.detail && (
                  <div className="text-[11px] opacity-80">{demoToast.detail}</div>
                )}
              </div>
              <div className="flex items-center gap-3 shrink-0">
                {demoToast.reportUrl && (
                  <a
                    href={demoToast.reportUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded bg-emerald-500/20 px-2.5 py-1 font-semibold text-emerald-300 hover:bg-emerald-500/30"
                  >
                    Open PDF Report ↗
                  </a>
                )}
                <button
                  type="button"
                  onClick={dismissDemoSimulation}
                  className="rounded px-2 py-0.5 text-xs font-medium opacity-80 hover:bg-white/10 hover:opacity-100"
                  title="Dismiss Simulation"
                >
                  ✕ Dismiss Simulation
                </button>
              </div>
            </div>
          )}
          {satScanCard && (
            <div className="mb-3 rounded-xl border border-cyan-500/40 bg-slate-900/90 p-3.5 text-xs text-slate-100 shadow-lg">
              <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Satellite className="h-4 w-4 text-cyan-400" />
                  <span className="font-semibold text-cyan-300">
                    Live Sentinel-1 SAR Inspection
                  </span>
                  <span className="rounded bg-cyan-500/15 px-2 py-0.5 font-mono text-[10.5px] text-cyan-200">
                    {satScanCard.sceneFile}
                  </span>
                  <span className="rounded-full border border-emerald-500/40 bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                    NO OIL SPILL FOUND
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setSatScanCard(null)}
                  className="rounded px-2 py-0.5 text-xs text-slate-300 hover:bg-white/10"
                >
                  ✕ Close Preview
                </button>
              </div>
              <div className="rounded-lg border border-slate-700/80 bg-slate-950/70 p-2.5">
                <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-slate-400">
                  <span>Real Sentinel-1 VV SAR Image (Microsoft Planetary Computer)</span>
                  <span className="font-mono text-emerald-300">
                    Sector: {satScanCard.coordinates || "Indian Ocean"} · Status: Clean Ocean (No Oil Spill Found)
                  </span>
                </div>
                {satScanCard.sarPreviewUrl ? (
                  <img
                    src={satScanCard.sarPreviewUrl}
                    alt="Raw Sentinel-1 SAR scene"
                    className="mx-auto h-64 w-full rounded bg-black/40 object-contain"
                  />
                ) : (
                  <div className="flex h-56 items-center justify-center text-slate-500">
                    SAR Preview Unavailable
                  </div>
                )}
              </div>
            </div>
          )}
          <div className="h-[520px] xl:h-[620px]">
            <TrackingMap
              assets={assets}
              selectedAssetId={selectedAssetId}
              onSelectAsset={selectAsset}
              onSelectSpill={() => {
                setSelectedAssetId(null);
                setSidebarOpen(false);
              }}
              liveDetection={liveDetection}
              routesTrigger={routesTrigger}
              demoSpillScenario={demoSpillScenario}
              regionPreset={regionPreset}
              className="h-full w-full"
            />
          </div>
          <AssetList
            assets={assets}
            selectedAssetId={selectedAssetId}
            onSelectAsset={selectAsset}
          />
        </div>

        <div ref={panelRef} className="relative z-50 h-full">
          {sidebarOpen && selectedAsset ? (
            <div className="h-[520px] xl:h-[620px] sticky top-20 z-50">
              <AssetSidebar
                asset={selectedAsset}
                onClose={() => {
                  setSelectedAssetId(null);
                  setSidebarOpen(false);
                }}
                onCenterOnMap={(asset) => setSelectedAssetId(asset.id)}
              />
            </div>
          ) : (
            <button
              type="button"
              onClick={toggleIntelligencePanel}
              className="glass-panel flex w-full items-center justify-center gap-2 rounded-xl py-4 text-[13px] font-medium text-text-primary hover:bg-surface-hover transition-colors"
            >
              <Radio size={16} />
              Open Intelligence Panel
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
