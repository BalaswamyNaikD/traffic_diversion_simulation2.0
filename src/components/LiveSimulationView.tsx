import React, { useEffect, useMemo, useState } from 'react';
import {
  FastForward,
  Pause,
  Play,
  RotateCcw,
  SlidersHorizontal,
} from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type {
  CCTVCameraRecord,
  CorridorGraphPayload,
  DayType,
  IncidentConfigPayload,
  SimulationResult,
  TimePeriod,
} from '../types/traffic';
import { CorridorSimMap } from './CorridorSimMap';
import { StatCard } from './StatCard';

export interface LiveSimulationViewProps {
  corridor: CorridorGraphPayload | null;
  simulationResult: SimulationResult | null;
  activeIncidents: IncidentConfigPayload[];
  dayType: DayType;
  timePeriod: TimePeriod;
  demandScalePct: number;
  durationMin: number;
  isSimulating: boolean;
  simError: string | null;
  onChangeDayType: (d: DayType) => void;
  onChangeTimePeriod: (p: TimePeriod) => void;
  onChangeDemandScalePct: (v: number) => void;
  onChangeDurationMin: (v: number) => void;
  onRunSimulation: () => void;
  onProceedToIncidents: () => void;
  cctvCameras?: CCTVCameraRecord[];
  useCctvInSimulation?: boolean;
  onToggleUseCctv?: (next: boolean) => void;
}

export const LiveSimulationView: React.FC<LiveSimulationViewProps> = ({
  corridor,
  simulationResult,
  activeIncidents,
  dayType,
  timePeriod,
  demandScalePct,
  durationMin,
  isSimulating,
  simError,
  onChangeDayType,
  onChangeTimePeriod,
  onChangeDemandScalePct,
  onChangeDurationMin,
  onRunSimulation,
  onProceedToIncidents,
  cctvCameras = [],
  useCctvInSimulation = false,
  onToggleUseCctv,
}) => {
  const [frameIndex, setFrameIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState<1 | 2 | 4>(2);

  const timeline = simulationResult?.timeline ?? [];

  useEffect(() => {
    if (timeline.length > 0) {
      setFrameIndex(Math.min(Math.floor(timeline.length * 0.25), timeline.length - 1));
      setIsPlaying(true);
    } else {
      setFrameIndex(0);
      setIsPlaying(false);
    }
  }, [simulationResult]);

  useEffect(() => {
    if (!isPlaying || timeline.length <= 1) return;
    const intervalMs = Math.max(120, Math.round(700 / playbackSpeed));
    const timer = window.setInterval(() => {
      setFrameIndex((prev) => {
        if (prev >= timeline.length - 1) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [isPlaying, playbackSpeed, timeline.length]);

  const currentFrame = timeline[frameIndex] ?? null;

  const sortedLinks = useMemo(() => {
    if (!simulationResult) return [];
    return [...simulationResult.link_metrics]
      .filter((l) => l.traffic_volume > 0 || l.status !== 'open')
      .sort((a, b) => b.queue_length_m - a.queue_length_m || b.traffic_volume - a.traffic_volume)
      .slice(0, 12);
  }, [simulationResult]);

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-slate-200 bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900">
              UXsim Synthetic Traffic Demand &amp; Simulation Controls
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Configure Rajamahendravaram demand profile and execute time-stepped kinematic wave simulation.
              {activeIncidents.length > 0
                ? ` Currently applying ${activeIncidents.length} active incident restriction(s).`
                : ' Baseline open-bridge network.'}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onRunSimulation}
              disabled={isSimulating}
              className="inline-flex items-center gap-2 rounded-md bg-sky-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-sky-700 disabled:opacity-60 whitespace-nowrap shrink-0"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {isSimulating ? 'Running UXsim...' : 'Run Baseline / Active Simulation'}
            </button>
            <button
              type="button"
              onClick={onProceedToIncidents}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100 whitespace-nowrap shrink-0"
            >
              Configure Bridge Closures
            </button>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block space-y-1.5 text-xs">
            <span className="font-medium text-slate-700">Day Type (Synthetic Profile)</span>
            <select
              value={dayType}
              onChange={(e) => onChangeDayType(e.target.value as DayType)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
            >
              <option value="weekday">Weekday (1.0x)</option>
              <option value="weekend">Weekend (0.85x)</option>
              <option value="public_holiday">Public Holiday (0.75x)</option>
              <option value="festival">Godavari Pushkaram / Festival (1.45x)</option>
              <option value="special_event">Special Event Surge (1.30x)</option>
            </select>
          </label>

          <label className="block space-y-1.5 text-xs">
            <span className="font-medium text-slate-700">Time Period</span>
            <select
              value={timePeriod}
              onChange={(e) => onChangeTimePeriod(e.target.value as TimePeriod)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
            >
              <option value="morning">Morning Peak (1.15x)</option>
              <option value="afternoon">Afternoon Off-Peak (0.90x)</option>
              <option value="evening">Evening Peak (1.25x)</option>
              <option value="night">Night Corridor (0.55x)</option>
            </select>
          </label>

          <label className="block space-y-1.5 text-xs">
            <span className="font-medium text-slate-700">Demand Surge Scale</span>
            <select
              value={demandScalePct}
              onChange={(e) => onChangeDemandScalePct(Number(e.target.value))}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
            >
              <option value={0}>Base Synthetic Demand (+0%)</option>
              <option value={20}>Elevated Demand (+20%)</option>
              <option value={40}>Heavy Peak Surge (+40%)</option>
              <option value={60}>Extreme Peak (+60%)</option>
            </select>
          </label>

          <label className="block space-y-1.5 text-xs">
            <span className="font-medium text-slate-700">Simulation Horizon</span>
            <select
              value={durationMin}
              onChange={(e) => onChangeDurationMin(Number(e.target.value))}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-sky-500 focus:outline-none"
            >
              <option value={45}>45 Minutes</option>
              <option value={60}>60 Minutes (Standard)</option>
              <option value={75}>75 Minutes (Clearance Tail)</option>
              <option value={90}>90 Minutes</option>
            </select>
          </label>
        </div>

        {onToggleUseCctv && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-3 text-xs">
            <label className="inline-flex cursor-pointer items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={useCctvInSimulation}
                onChange={(e) => onToggleUseCctv(e.target.checked)}
                className="rounded border-slate-300 bg-white accent-sky-600"
              />
              <span>Use Fresh CCTV Observations (Link-to-OD Calibration with Synthetic Fallback)</span>
            </label>
            <span className="font-mono text-[11px] text-sky-700">
              Data Source:{' '}
              {simulationResult?.data_source_summary
                ? `${simulationResult.data_source_summary.primary_demand_source} (${simulationResult.data_source_summary.cctv_measured_links.length} CCTV link(s), ${simulationResult.data_source_summary.od_estimated_count} OD_ESTIMATED, ${simulationResult.data_source_summary.synthetic_fallback_count} SYNTHETIC_FALLBACK)`
                : useCctvInSimulation
                  ? 'CCTV_MEASURED / OD_ESTIMATED (when available) + SYNTHETIC_FALLBACK'
                  : 'SYNTHETIC_FALLBACK'}
            </span>
          </div>
        )}

        {simError && (
          <div className="mt-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
            Simulation failed: {simError}
          </div>
        )}
      </div>

      {simulationResult ? (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Simulated Vehicles"
              value={`${simulationResult.metrics.completed_vehicles.toLocaleString()} / ${simulationResult.metrics.total_demand_vehicles.toLocaleString()}`}
              sourceNote={`UXsim (${simulationResult.demand_source.replace(/_/g, ' ')}) · ${simulationResult.metrics.unserved_vehicles} unserved`}
              tone="cyan"
            />
            <StatCard
              label="Average Travel Time"
              value={`${simulationResult.metrics.avg_travel_time_min} min`}
              sourceNote={`Avg delay: ${simulationResult.metrics.avg_delay_min} min · Total: ${simulationResult.metrics.total_delay_veh_hr} veh-hr`}
              tone="default"
            />
            <StatCard
              label="Congestion Level"
              value={simulationResult.metrics.congestion_level}
              sourceNote={`Throughput: ${simulationResult.metrics.throughput_veh_hr.toLocaleString()} veh/hr`}
              tone={
                simulationResult.metrics.congestion_level === 'Free Flow'
                  ? 'emerald'
                  : simulationResult.metrics.congestion_level === 'Severe'
                    ? 'amber'
                    : 'cyan'
              }
            />
            <StatCard
              label="Maximum Queue Length"
              value={`${simulationResult.metrics.max_queue_length_m.toLocaleString()} m`}
              sourceNote={`Peak queued: ${simulationResult.metrics.max_queue_vehicles} veh · ${simulationResult.parameters.runtime_ms ?? 0} ms`}
              tone={simulationResult.metrics.max_queue_length_m > 400 ? 'amber' : 'emerald'}
            />
          </div>

          <div className="rounded-lg border border-slate-200 bg-white px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setIsPlaying((p) => !p)}
                  disabled={timeline.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 whitespace-nowrap shrink-0"
                >
                  {isPlaying ? (
                    <>
                      <Pause className="h-3.5 w-3.5 text-amber-600" aria-hidden="true" />
                      Pause
                    </>
                  ) : (
                    <>
                      <Play className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                      {frameIndex >= timeline.length - 1 ? 'Replay' : 'Resume'}
                    </>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setIsPlaying(false);
                    setFrameIndex(0);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 whitespace-nowrap shrink-0"
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  Reset
                </button>
                <button
                  type="button"
                  onClick={() => setPlaybackSpeed((s) => (s === 1 ? 2 : s === 2 ? 4 : 1))}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs text-sky-700 hover:bg-slate-100 whitespace-nowrap shrink-0"
                >
                  <FastForward className="h-3.5 w-3.5" aria-hidden="true" />
                  {playbackSpeed}x Speed
                </button>
              </div>

              <div className="flex flex-1 items-center gap-3 min-w-[220px] max-w-md">
                <label htmlFor="sim-time-scrubber" className="text-xs text-slate-600 whitespace-nowrap">
                  Sim Time:
                </label>
                <input
                  id="sim-time-scrubber"
                  type="range"
                  min={0}
                  max={Math.max(0, timeline.length - 1)}
                  value={frameIndex}
                  onChange={(e) => {
                    setIsPlaying(false);
                    setFrameIndex(Number(e.target.value));
                  }}
                  className="w-full accent-sky-600"
                />
                <span className="font-mono text-xs text-slate-900 tabular-nums whitespace-nowrap">
                  {currentFrame ? `${currentFrame.t_min} min` : '0 min'}
                </span>
              </div>

              {currentFrame && (
                <div className="flex items-center gap-4 font-mono text-xs text-slate-700 tabular-nums">
                  <span>Running: {currentFrame.running_vehicles}</span>
                  <span>Completed: {currentFrame.completed_vehicles}</span>
                  <span className="text-sky-700 font-medium">Avg Speed: {currentFrame.avg_speed_kmh} km/h</span>
                </div>
              )}
            </div>
          </div>

          <div className="grid gap-6 xl:grid-cols-3">
            <div className="xl:col-span-2">
              <CorridorSimMap
                title="Live UXsim Corridor Traffic Playback"
                subtitle={simulationResult.disclaimer}
                corridor={corridor}
                linkMetrics={simulationResult.link_metrics}
                closedLinkIds={simulationResult.availability.closed_link_ids}
                cctvCameras={cctvCameras}
              />
            </div>

            <div className="flex flex-col rounded-lg border border-slate-200 bg-white p-4">
              <div className="border-b border-slate-200 pb-3">
                <h3 className="font-display text-sm font-semibold text-slate-900">
                  Time-Series Flow &amp; Speed (UXsim)
                </h3>
                <p className="text-xs text-slate-600">
                  Simulated active vehicles &amp; network mean speed every 60s
                </p>
              </div>
              <div className="mt-4 h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={timeline} margin={{ top: 5, right: 12, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke="#E2E8F0" strokeDasharray="3 3" />
                    <XAxis dataKey="t_min" stroke="#475569" fontSize={11} unit="m" />
                    <YAxis yAxisId="left" stroke="#475569" fontSize={11} />
                    <YAxis yAxisId="right" orientation="right" stroke="#0891B2" fontSize={11} />
                    <RechartsTooltip
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderColor: '#CBD5E1',
                        borderRadius: '8px',
                        fontSize: '12px',
                        color: '#0F172A',
                        boxShadow: '0 4px 12px rgba(15, 23, 42, 0.08)',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Line
                      yAxisId="left"
                      type="monotone"
                      dataKey="running_vehicles"
                      name="Active Vehicles"
                      stroke="#0284C7"
                      strokeWidth={2}
                      dot={false}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="avg_speed_kmh"
                      name="Avg Speed (km/h)"
                      stroke="#059669"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              <div className="mt-4 border-t border-slate-200 pt-3">
                <div className="text-xs font-medium text-slate-800">
                  Injected OD Demand ({simulationResult.demand_source})
                </div>
                <div className="mt-2 max-h-[145px] overflow-y-auto space-y-1.5 text-xs">
                  {simulationResult.demands.map((d) => (
                    <div
                      key={d.id}
                      className="flex items-center justify-between gap-2 border-b border-slate-200 pb-1"
                    >
                      <span className="truncate text-slate-700">{d.name}</span>
                      <span className="flex items-center gap-1.5 font-mono tabular-nums shrink-0">
                        <span
                          className={`rounded px-1 py-0.5 text-[9px] ${
                            d.demand_source === 'OD_ESTIMATED'
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                              : 'bg-slate-100 text-slate-600'
                          }`}
                        >
                          {d.demand_source ?? 'SYNTHETIC_FALLBACK'}
                        </span>
                        <span className="text-sky-700">
                          {d.total_vehicles_window} veh ({d.flow_veh_hr}/hr)
                        </span>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-5">
            <h3 className="font-display text-sm font-semibold text-slate-900">
              Corridor Link Performance (UXsim Output)
            </h3>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-600">
                    <th className="py-2 pr-4">Corridor Link</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4 text-right">Volume (veh)</th>
                    <th className="py-2 pr-4 text-right">Avg Time (min)</th>
                    <th className="py-2 pr-4 text-right">Delay Ratio</th>
                    <th className="py-2 pr-4 text-right">Peak Queue (m)</th>
                    <th className="py-2 text-right">Utilization</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 font-mono tabular-nums">
                  {sortedLinks.map((lm) => (
                    <tr key={lm.id} className="hover:bg-slate-50">
                      <td className="py-2 pr-4 font-sans text-slate-900">{lm.name}</td>
                      <td className="py-2 pr-4">
                        <span
                          className={
                            lm.status === 'closed'
                              ? 'text-red-700 font-medium'
                              : lm.status === 'restricted'
                                ? 'text-amber-700 font-medium'
                                : 'text-emerald-700 font-medium'
                          }
                        >
                          {lm.status}
                        </span>
                      </td>
                      <td className="py-2 pr-4 text-right text-slate-800">{lm.traffic_volume}</td>
                      <td className="py-2 pr-4 text-right text-slate-800">
                        {lm.avg_travel_time_min}
                      </td>
                      <td
                        className={`py-2 pr-4 text-right ${
                          lm.delay_ratio >= 1.3
                            ? 'text-red-700 font-medium'
                            : lm.delay_ratio >= 1.08
                              ? 'text-amber-700 font-medium'
                              : 'text-slate-700'
                        }`}
                      >
                        {lm.delay_ratio.toFixed(2)}x
                      </td>
                      <td className="py-2 pr-4 text-right text-slate-800">
                        {lm.queue_length_m.toLocaleString()} m
                      </td>
                      <td className="py-2 text-right text-sky-700">{lm.utilization_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : (
        <div className="flex flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-16 text-center">
          <SlidersHorizontal className="h-8 w-8 text-sky-600" aria-hidden="true" />
          <h3 className="mt-3 font-display text-sm font-semibold text-slate-900">
            Ready to Simulate Rajamahendravaram Corridor Traffic
          </h3>
          <p className="mt-1 max-w-md text-xs text-slate-600">
            Click &ldquo;Run Baseline / Active Simulation&rdquo; above to execute the UXsim kinematic wave model
            and inspect real-time vehicle movements across the three Godavari bridges.
          </p>
        </div>
      )}
    </div>
  );
};
