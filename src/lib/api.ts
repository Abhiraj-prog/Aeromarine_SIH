// Empty string = same-origin relative requests. Used when the backend serves
// the built frontend itself (single host/port). Override with
// VITE_API_BASE_URL at build time to point at a separately-hosted backend.
export const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export interface SuspectVessel {
  id: string;
  name: string;
  mmsi: string;
  imo?: string;
  vesselType?: string;
  flag?: string;
  latitude: number;
  longitude: number;
  heading: number;
  distanceKm: number;
  headingAlignment: number;
  attributionScore: number;
}

export interface SpillDetectionResult {
  spillDetected: boolean;
  spillPixelFraction: number;
  areaKm2: number;
  confidence: number;
  imageType?: string;
  enhancementApplied?: string;
  polygons: [number, number][][];
  overlayPngBase64: string;
  originalSize: { width: number; height: number };
  modelInputSize: number;
  auto_reported?: boolean;
  incident_id?: string | null;
  report_download_url?: string | null;
  dispatch_status?: string;
  severity?: string;
  coordinates?: string;
  bounds?: [[number, number], [number, number]] | null;
  center?: [number, number] | null;
  geojson?: GeoJSON.FeatureCollection | null;
  sarPreviewUrl?: string | null;
  suspectVessels?: SuspectVessel[];
  isDemo?: boolean;
}

export async function detectSpill(file: File, coverageAreaKm2 = 100): Promise<SpillDetectionResult> {
  const form = new FormData();
  form.append("file", file);

  const res = await fetch(
    `${API_BASE}/api/detect-spill?coverage_area_km2=${encodeURIComponent(coverageAreaKm2)}`,
    { method: "POST", body: form }
  );

  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail ?? `Detection failed (${res.status})`);
  }

  return res.json();
}

export interface ModelStatus {
  model_name: string;
  model_path: string;
  loaded: boolean;
  input_shape: (number | null)[];
  output_shape: (number | null)[];
  input_dtype: string;
  output_dtype: string;
  keras_version?: string;
  layers_count: number;
  error?: string | null;
}

export async function getModelStatus(): Promise<ModelStatus | null> {
  try {
    const res = await fetch(`${API_BASE}/api/model-status`, { signal: AbortSignal.timeout(3000) });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export async function checkBackendHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/api/health`, { signal: AbortSignal.timeout(2500) });
    return res.ok;
  } catch {
    return false;
  }
}

export interface SatSyncResult {
  status: string;
  synced_files: string[];
  checked_aois: string[];
  errors: string[];
}

export async function syncLiveSatellite(params?: {
  aoi?: string;
  lat?: number;
  lon?: number;
}): Promise<SatSyncResult & Partial<SpillDetectionResult>> {
  const qs = new URLSearchParams();
  if (params?.aoi) qs.set("aoi", params.aoi);
  if (params?.lat !== undefined) qs.set("lat", String(params.lat));
  if (params?.lon !== undefined) qs.set("lon", String(params.lon));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const res = await fetch(`${API_BASE}/api/sat/sync${suffix}`, { method: "POST" });
  if (!res.ok) {
    throw new Error(`Satellite sync failed (${res.status})`);
  }
  return res.json();
}

export interface SimulateSpillPayload {
  vessel_name?: string;
  mmsi?: string;
  lat?: number;
  lon?: number;
  heading?: number;
  scenario_name?: string;
  seed?: number;
}

export interface SimulateSpillResponse extends Partial<SpillDetectionResult> {
  auto_reported?: boolean;
  pdfGenerated?: boolean;
  emailSent?: boolean;
  webhookSent?: boolean;
  dispatchStatus?: string;
  dispatchError?: string | null;
  reportUrl?: string;
  report_download_url?: string;
  dispatch_status?: string;
  incident?: Record<string, unknown>;
}

export async function simulateSpillDemo(payload?: SimulateSpillPayload): Promise<SimulateSpillResponse> {
  const res = await fetch(`${API_BASE}/api/demo/simulate-spill`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload ?? {}),
  });
  if (!res.ok) {
    throw new Error(`Spill demo simulation failed (${res.status})`);
  }
  return res.json();
}

export async function cleanupDemoSpills(): Promise<void> {
  try {
    await fetch(`${API_BASE}/api/demo/cleanup`, { method: "DELETE" });
  } catch {
    // ignore cleanup failure if backend offline
  }
}
