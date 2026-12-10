import React, { useState } from 'react';
import { Download, FileCheck2, ShieldAlert } from 'lucide-react';
import type {
  GAOptimizationResult,
  IncidentConfigPayload,
  SimulationParameters,
  ThreeWayComparisonResult,
} from '../types/traffic';

export interface PoliceBriefingViewProps {
  parameters: SimulationParameters;
  incidents: IncidentConfigPayload[];
  gaResult: GAOptimizationResult | null;
  comparison: ThreeWayComparisonResult | null;
}

export const PoliceBriefingView: React.FC<PoliceBriefingViewProps> = ({
  parameters,
  incidents,
  gaResult,
  comparison,
}) => {
  const [scenarioName, setScenarioName] = useState(
    'Gammon Bridge (NH-16) Closure — GA Traffic Diversion Briefing'
  );
  const [oneWayPlan, setOneWayPlan] = useState(
    'Maintain strict single-lane metering on Road-cum-Rail Bridge; prohibit multi-axle freight through Main Market Road (Gokavaram–Kotipalli).'
  );
  const [officerNotes, setOfficerNotes] = useState(
    'Deploy traffic police marshals at Kovvur NH-16 Interchange, Kovvur Town, Dowleswaram Barrage West/East gates, and Diwancheruvu Flyover prior to barricade setup.'
  );
  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadStatus, setDownloadStatus] = useState<string | null>(null);

  const odAllocations =
    gaResult?.best_plan.od_allocations ?? comparison?.ga_summary.od_allocations ?? [];

  const handleDownloadPdf = async () => {
    setIsDownloading(true);
    setDownloadStatus(null);
    try {
      const response = await fetch('/api/briefing/pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scenario_name: scenarioName,
          parameters,
          incidents,
          comparison,
          ga_result: gaResult,
          one_way_plan: oneWayPlan,
          officer_notes: officerNotes,
        }),
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'godavari_police_briefing.pdf';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setDownloadStatus(
        `Generated ReportLab PDF (${Math.round(blob.size / 1024)} KB) — godavari_police_briefing.pdf`
      );
    } catch (err) {
      setDownloadStatus(
        `PDF generation failed: ${err instanceof Error ? err.message : 'Unknown error'}`
      );
    } finally {
      setIsDownloading(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="rounded-lg border border-slate-200 bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900">
              Police Traffic Management Briefing (ReportLab PDF Export)
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Generates a printable operational briefing containing incident details, schematic
              corridor diversion map, OD allocation percentages, control points, and simulation disclaimers.
            </p>
          </div>
          <button
            type="button"
            onClick={handleDownloadPdf}
            disabled={isDownloading}
            className="inline-flex items-center gap-2 rounded-md bg-emerald-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-700 disabled:opacity-60 whitespace-nowrap shrink-0"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {isDownloading ? 'Generating PDF...' : 'Download Police Briefing PDF'}
          </button>
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <label className="block space-y-1 text-xs md:col-span-2">
            <span className="font-medium text-slate-700">Briefing Title</span>
            <input
              type="text"
              value={scenarioName}
              onChange={(e) => setScenarioName(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
            />
          </label>
          <label className="block space-y-1 text-xs">
            <span className="font-medium text-slate-700">Temporary One-Way &amp; Freight Restrictions</span>
            <textarea
              rows={3}
              value={oneWayPlan}
              onChange={(e) => setOneWayPlan(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
            />
          </label>
          <label className="block space-y-1 text-xs">
            <span className="font-medium text-slate-700">Field Marshal Implementation Notes</span>
            <textarea
              rows={3}
              value={officerNotes}
              onChange={(e) => setOfficerNotes(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
            />
          </label>
        </div>

        {downloadStatus && (
          <div className="mt-4 flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
            <FileCheck2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{downloadStatus}</span>
          </div>
        )}
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-4 text-xs">
        <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-900">
          <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-amber-600" aria-hidden="true" />
          <div>
            <strong>Simulation Planning Disclaimer:</strong> All travel times, queue estimates, and
            diversion splits in the exported PDF come directly from UXsim and the Genetic Algorithm
            using synthetic demand tables and cached OpenStreetMap links. No official police order
            or real-time sensor reading is implied.
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <div className="rounded border border-slate-200 bg-slate-50 p-3.5">
            <div className="font-semibold text-slate-900">Included Briefing Sections</div>
            <ul className="mt-2 list-disc space-y-1 pl-4 text-slate-700">
              <li>Rajamahendravaram Study Area &amp; Synthetic Demand Parameters</li>
              <li>Incident Inventory &amp; Closed Bridges ({incidents.length || 1} active)</li>
              <li>Vector Geographical Diversion Map (Closed Red / GA Routes Amber)</li>
              <li>OD Diversion Allocations ({odAllocations.length} corridor pairs)</li>
              <li>3-Way Baseline vs. Closure vs. GA Comparison Table</li>
              <li>Police Control Points, Emergency Corridors &amp; Model Assumptions</li>
            </ul>
          </div>

          <div className="rounded border border-slate-200 bg-slate-50 p-3.5">
            <div className="font-semibold text-slate-900">Active Data Grounding Status</div>
            <dl className="mt-2 space-y-1.5 font-mono">
              <div className="flex justify-between">
                <dt className="font-sans text-slate-600">Horizon / Demand</dt>
                <dd className="text-sky-700">
                  {parameters.duration_min}m · {parameters.day_type} ({parameters.time_period})
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="font-sans text-slate-600">GA Optimization Plan</dt>
                <dd className={odAllocations.length > 0 ? 'text-emerald-700' : 'text-amber-700'}>
                  {odAllocations.length > 0 ? `${odAllocations.length} OD Plans Attached` : 'Not Run Yet'}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="font-sans text-slate-600">3-Way Comparison Table</dt>
                <dd className={comparison ? 'text-emerald-700' : 'text-amber-700'}>
                  {comparison ? 'Attached' : 'Run Stage 6 First (Optional)'}
                </dd>
              </div>
            </dl>
          </div>
        </div>
      </div>
    </div>
  );
};
