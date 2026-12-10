import React from 'react';
import { RefreshCw } from 'lucide-react';
import type { BackendHealth, SampleNetworkPayload } from '../types/traffic';

export interface SettingsViewProps {
  health: BackendHealth | null;
  healthLatencyMs: number | null;
  healthError: string | null;
  isCheckingHealth: boolean;
  network: SampleNetworkPayload | null;
  onRefreshHealth: () => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({
  health,
  healthLatencyMs,
  healthError,
  isCheckingHealth,
  network,
  onRefreshHealth,
}) => {
  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="rounded-lg border border-slate-200 bg-white p-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
          <div>
            <h2 className="font-display text-base font-semibold text-slate-900">
              FastAPI Backend Diagnostics
            </h2>
            <p className="text-xs text-slate-600">
              Live connection status via /api/health proxy to Uvicorn (port 8001)
            </p>
          </div>
          <button
            type="button"
            onClick={onRefreshHealth}
            disabled={isCheckingHealth}
            className="inline-flex items-center gap-2 rounded-md bg-sky-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-sky-700 disabled:opacity-60 whitespace-nowrap shrink-0"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${isCheckingHealth ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            {isCheckingHealth ? 'Checking...' : 'Test Backend Connection'}
          </button>
        </div>

        {healthError ? (
          <div className="mt-4 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-700">
            Connection check failed: {healthError}
          </div>
        ) : health ? (
          <div className="mt-4 grid gap-6 md:grid-cols-2">
            <dl className="space-y-3 text-xs">
              <div className="flex justify-between gap-4 border-b border-slate-200 pb-2">
                <dt className="text-slate-600">Service Status</dt>
                <dd className="font-mono font-medium text-emerald-700">{health.status}</dd>
              </div>
              <div className="flex justify-between gap-4 border-b border-slate-200 pb-2">
                <dt className="text-slate-600">Round-Trip Latency</dt>
                <dd className="font-mono text-slate-900 tabular-nums">
                  {healthLatencyMs !== null ? `${healthLatencyMs} ms` : '—'}
                </dd>
              </div>
              <div className="flex justify-between gap-4 border-b border-slate-200 pb-2">
                <dt className="text-slate-600">Python Runtime</dt>
                <dd className="font-mono text-slate-900">{health.python_version}</dd>
              </div>
              <div className="flex justify-between gap-4 border-b border-slate-200 pb-2">
                <dt className="text-slate-600">Backend Uptime</dt>
                <dd className="font-mono text-slate-900 tabular-nums">
                  {health.uptime_seconds} s
                </dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-slate-600">Active Stage</dt>
                <dd className="font-mono text-emerald-700">Stage {health.stage} (Complete)</dd>
              </div>
            </dl>

            <div>
              <div className="text-xs font-medium text-slate-700">Module Availability Matrix</div>
              <dl className="mt-3 space-y-2.5 text-xs">
                {Object.entries(health.capabilities).map(([key, enabled]) => (
                  <div
                    key={key}
                    className="flex items-center justify-between border-b border-slate-200 pb-2"
                  >
                    <dt className="text-slate-600">{key.replace(/_/g, ' ')}</dt>
                    <dd
                      className={`font-mono ${
                        enabled ? 'text-emerald-700' : 'text-slate-500'
                      }`}
                    >
                      {enabled ? 'Active' : 'Pending'}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          </div>
        ) : (
          <div className="mt-4 text-xs text-slate-500">Fetching backend diagnostics...</div>
        )}
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6">
        <h3 className="font-display text-sm font-semibold text-slate-900">
          Dataset Provenance &amp; Simulation Policy
        </h3>
        <p className="mt-2 text-xs leading-relaxed text-slate-700">
          Active dataset source:{' '}
          <span className="font-mono text-sky-700">
            {network?.data_source ?? 'OPENSTREETMAP_OSMNX'}
          </span>
          . Road geometry and bridge structures are extracted from OpenStreetMap via OSMnx and
          cached locally, rendered over live Google Maps Platform layers (Roadmap, Satellite,
          Hybrid, Terrain, and Real-Time TrafficLayer) with an optional OSM Vector toggle. Dynamic
          simulations execute on UXsim 1.15.1 using synthetic Rajamahendravaram demand tables,
          candidate diversions are evolved via a custom Genetic Algorithm in Python, and police
          traffic briefings are rendered using ReportLab.
        </p>
      </div>
    </div>
  );
};
