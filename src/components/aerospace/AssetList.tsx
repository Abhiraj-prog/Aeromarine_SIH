import { useState } from "react";
import {
  AlertTriangle,
  Radio,
  Ship,
} from "lucide-react";
import type { AerospaceAsset } from "../../types/aerospace";
import { getShipImageForAsset } from "./shipIcons";

interface AssetListProps {
  assets: AerospaceAsset[];
  selectedAssetId: string | null;
  onSelectAsset: (id: string) => void;
}

type FeedFilter = "all" | "live" | "simulated";

function getFeedInfo(id: string): { isLive: boolean; label: string } {
  if (id.startsWith("GFW-")) {
    return { isLive: true, label: "GFW SAT" };
  }
  if (id.startsWith("AIS-") && !id.startsWith("AIS-REG-")) {
    return { isLive: true, label: "LIVE AIS" };
  }
  return { isLive: false, label: "SIMULATED" };
}

export default function AssetList({
  assets,
  selectedAssetId,
  onSelectAsset,
}: AssetListProps) {
  const [feedFilter, setFeedFilter] = useState<FeedFilter>("all");

  if (assets.length === 0) {
    return (
      <div className="glass-panel rounded-xl p-8 text-center text-text-muted">
        <Ship size={28} className="mx-auto mb-2 text-[var(--text-muted)] animate-pulse" />
        <p className="text-[13px] font-medium text-text-primary">No waterships match your search/filter criteria</p>
        <p className="text-[11.5px] text-text-secondary mt-1">Try broadening your domain or status filters</p>
      </div>
    );
  }

  const liveCount = assets.filter((a) => getFeedInfo(a.id).isLive).length;
  const simCount = assets.length - liveCount;
  const visibleAssets =
    feedFilter === "all"
      ? assets
      : assets.filter((a) => (feedFilter === "live" ? getFeedInfo(a.id).isLive : !getFeedInfo(a.id).isLive));

  return (
    <div className="glass-panel overflow-hidden rounded-xl">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-4 py-3">
        <div className="flex items-center gap-2">
          <Radio size={16} className="text-[var(--text-primary)]" />
          <h3 className="text-[13px] font-semibold text-[var(--text-primary)]">Live Watership Directory</h3>
          <button
            type="button"
            onClick={() => setFeedFilter((prev) => (prev === "live" ? "all" : "live"))}
            title="Filter Live Ships (click again to show all)"
            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-mono transition-all cursor-pointer ${
              feedFilter === "live"
                ? "border-emerald-400 bg-emerald-500/25 text-emerald-300 ring-1 ring-emerald-400/50"
                : "border-emerald-500/30 bg-emerald-500/10 text-emerald-500 dark:text-emerald-400 hover:bg-emerald-500/20"
            }`}
          >
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
            {liveCount} Live
          </button>
          <button
            type="button"
            onClick={() => setFeedFilter((prev) => (prev === "simulated" ? "all" : "simulated"))}
            title="Filter Simulated Ships (click again to show all)"
            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-mono transition-all cursor-pointer ${
              feedFilter === "simulated"
                ? "border-red-400 bg-red-500/25 text-red-300 ring-1 ring-red-400/50"
                : "border-red-500/30 bg-red-500/10 text-red-500 dark:text-red-400 hover:bg-red-500/20"
            }`}
          >
            <span className="h-1.5 w-1.5 rounded-full bg-red-500" />
            {simCount} Simulated
          </button>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center rounded-lg border border-[var(--border)] bg-[var(--surface-hover)] p-0.5 text-[10.5px] font-medium">
            {(["all", "live", "simulated"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setFeedFilter(mode)}
                className={`rounded-md px-2 py-0.5 capitalize transition-colors ${
                  feedFilter === mode
                    ? "bg-[var(--card)] text-[var(--text-primary)] shadow-sm"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
          <span className="text-[11px] font-mono text-[var(--text-muted)]">
            Showing {visibleAssets.length} tracked entities
          </span>
        </div>
      </div>

      <div className="overflow-x-auto max-h-[380px] overflow-y-auto">
        <table className="w-full text-left text-[12px]">
          <thead className="sticky top-0 z-10 border-b border-[var(--border)] bg-[var(--surface-hover)] text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)] backdrop-blur-md">
            <tr>
              <th className="px-3 py-2.5">Asset / Callsign</th>
              <th className="px-3 py-2.5">Feed Source</th>
              <th className="px-3 py-2.5">Vessel Type</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5">Draft</th>
              <th className="px-3 py-2.5">Speed</th>
              <th className="px-3 py-2.5">Heading</th>
              <th className="px-3 py-2.5">Destination / Task</th>
              <th className="px-3 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]">
            {visibleAssets.map((asset) => {
              const isSelected = asset.id === selectedAssetId;
              const feed = getFeedInfo(asset.id);

              return (
                <tr
                  key={asset.id}
                  onClick={() => onSelectAsset(asset.id)}
                  className={`cursor-pointer transition-colors ${
                    isSelected
                      ? "bg-[var(--card)] text-[var(--text-primary)] shadow-[inset_3px_0_0_0_var(--text-primary)]"
                      : "hover:bg-[var(--surface-hover)] text-[var(--text-secondary)]"
                  }`}
                >
                  <td className="px-3 py-2.5">
                    <div className="flex items-center gap-2">
                      <span className="flex h-7 w-9 shrink-0 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--card)] p-0.5">
                        <img
                          src={getShipImageForAsset(asset)}
                          alt={asset.name}
                          className="h-full w-full object-contain"
                        />
                      </span>
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-[var(--text-primary)]">{asset.callsign}</span>
                          {asset.status === "warning" && (
                            <AlertTriangle size={12} className="text-amber-500" />
                          )}
                        </div>
                        <p className="truncate text-[10.5px] text-[var(--text-muted)]">{asset.name}</p>
                      </div>
                    </div>
                  </td>

                  <td className="px-3 py-2.5">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-mono font-semibold ${
                        feed.isLive
                          ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-500 dark:text-emerald-400"
                          : "border border-red-500/30 bg-red-500/10 text-red-500 dark:text-red-400"
                      }`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          feed.isLive ? "bg-emerald-500" : "bg-red-500"
                        }`}
                      />
                      {feed.label}
                    </span>
                  </td>

                  <td className="px-3 py-2.5 font-medium text-[11.5px]">
                    <span className="rounded bg-[var(--surface-hover)] border border-[var(--border)] px-2 py-0.5 text-[11px] font-mono text-[var(--text-primary)]">
                      {asset.vesselType || "Watership"}
                    </span>
                  </td>

                  <td className="px-3 py-2.5">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                        asset.status === "active"
                          ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-500 dark:text-emerald-400"
                          : asset.status === "warning"
                          ? "border border-amber-500/30 bg-amber-500/10 text-amber-500 dark:text-amber-400 animate-pulse"
                          : "border border-[var(--border)] bg-[var(--surface-hover)] text-[var(--text-muted)]"
                      }`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          asset.status === "active"
                            ? "bg-emerald-500"
                            : asset.status === "warning"
                            ? "bg-amber-500"
                            : "bg-[var(--text-muted)]"
                        }`}
                      />
                      {asset.status}
                    </span>
                  </td>

                  <td className="px-3 py-2.5 font-mono text-[11.5px] text-[var(--text-primary)]">
                    {`${asset.draftMeters || 11.5}m draft`}
                  </td>

                  <td className="px-3 py-2.5 font-mono text-[11.5px]">
                    {asset.speed} <span className="text-[10px] text-[var(--text-muted)]">{asset.speedUnit}</span>
                  </td>

                  <td className="px-3 py-2.5 font-mono text-[11.5px]">
                    {asset.heading}°
                  </td>

                  <td className="px-3 py-2.5 max-w-xs truncate text-[11.5px]">
                    {asset.destination}
                  </td>

                  <td className="px-3 py-2.5 text-right">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectAsset(asset.id);
                      }}
                      className="focus-ring rounded-lg border border-[var(--border)] bg-[var(--surface-hover)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--border-strong)] transition-colors"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
