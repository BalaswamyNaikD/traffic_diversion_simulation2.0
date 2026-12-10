import React from 'react';
import { CheckCircle2, Navigation, RotateCcw } from 'lucide-react';
import type {
  AlternativeRoute,
  RoadFilterClass,
  SampleNetworkPayload,
  SampleNode,
  SampleRoadSegment,
} from '../types/traffic';
import { summarizeSegments } from '../utils/networkStats';
import { ScenarioControlPanel } from './ScenarioControlPanel';
import { SegmentInspectorPanel } from './SegmentInspectorPanel';
import { TrafficMap } from './TrafficMap';

export interface RoadNetworkViewProps {
  network: SampleNetworkPayload | null;
  filteredSegments: SampleRoadSegment[];
  filteredNodes: SampleNode[];
  roadFilter: RoadFilterClass;
  searchQuery: string;
  showJunctions: boolean;
  showLabels: boolean;
  selectedSegment: SampleRoadSegment | null;
  selectedNode: SampleNode | null;
  highlightedRoute: AlternativeRoute | null;
  isUpdatingVerification: boolean;
  onChangeRoadFilter: (filter: RoadFilterClass) => void;
  onChangeSearchQuery: (query: string) => void;
  onToggleJunctions: () => void;
  onToggleLabels: () => void;
  onResetFilters: () => void;
  onSelectSegment: (segment: SampleRoadSegment) => void;
  onSelectNode: (node: SampleNode) => void;
  onClearSelection: () => void;
  onSelectRoute: (route: AlternativeRoute | null) => void;
  onVerifyAsGammonBridge: (segmentId: string | null) => void;
}

export const RoadNetworkView: React.FC<RoadNetworkViewProps> = ({
  network,
  filteredSegments,
  filteredNodes,
  roadFilter,
  searchQuery,
  showJunctions,
  showLabels,
  selectedSegment,
  selectedNode,
  highlightedRoute,
  isUpdatingVerification,
  onChangeRoadFilter,
  onChangeSearchQuery,
  onToggleJunctions,
  onToggleLabels,
  onResetFilters,
  onSelectSegment,
  onSelectNode,
  onClearSelection,
  onSelectRoute,
  onVerifyAsGammonBridge,
}) => {
  if (!network) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
        Loading Rajamahendravaram road network dataset...
      </div>
    );
  }

  const filteredSummary = summarizeSegments(filteredSegments);
  const displayedTableSegments = filteredSegments.slice(0, 60);
  const verification = network.bridge_verification;
  const routes = network.alternative_routes ?? [];

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs text-slate-700">
        <span
          className={`font-semibold ${
            network.is_sample_data ? 'text-amber-700' : 'text-emerald-700'
          }`}
        >
          {network.is_sample_data ? 'DEMO DATA FALLBACK:' : 'OSMnx / NetworkX Active:'}
        </span>{' '}
        {network.disclaimer}
      </div>

      {/* Bridge Verification + Cross-River Alternative Routes */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="flex items-start justify-between gap-2 border-b border-slate-200 pb-3">
            <div>
              <h3 className="font-display text-sm font-semibold text-slate-900">
                Verified Godavari Bridge Connections
              </h3>
              <p className="text-xs text-slate-600">
                {verification?.verification_method ?? 'OSM tag verification'}
              </p>
            </div>
            {verification?.manual_override_segment_id && (
              <button
                type="button"
                disabled={isUpdatingVerification}
                onClick={() => onVerifyAsGammonBridge(null)}
                className="inline-flex items-center gap-1 text-xs font-medium text-sky-700 hover:text-sky-800 whitespace-nowrap shrink-0"
              >
                <RotateCcw className="h-3 w-3" aria-hidden="true" />
                Restore Auto-OSM
              </button>
            )}
          </div>

          <div className="mt-3 divide-y divide-slate-200">
            {(verification?.bridges ?? []).map((bridge) => (
              <div
                key={bridge.group_id}
                className="flex items-center justify-between gap-3 py-2.5 text-xs"
              >
                <div className="flex items-start gap-2">
                  <CheckCircle2
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-600"
                    aria-hidden="true"
                  />
                  <div>
                    <div className="font-medium text-slate-900">{bridge.name}</div>
                    <div className="text-slate-600">
                      {bridge.ref} · {bridge.segment_ids.length} OSM link(s) ·{' '}
                      <span className="font-mono tabular-nums">{bridge.total_length_km} km</span>
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    const target = network.segments.find((s) =>
                      bridge.segment_ids.includes(s.id)
                    );
                    if (target) onSelectSegment(target);
                  }}
                  className="rounded border border-slate-300 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100 whitespace-nowrap shrink-0"
                >
                  Inspect on Map
                </button>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="flex items-start justify-between gap-2 border-b border-slate-200 pb-3">
            <div>
              <h3 className="font-display text-sm font-semibold text-slate-900">
                NetworkX Cross-River Alternative Routes
              </h3>
              <p className="text-xs text-slate-600">
                Kovvur NH-16 Interchange to Diwancheruvu NH-16 · Click to highlight on map
              </p>
            </div>
            {highlightedRoute && (
              <button
                type="button"
                onClick={() => onSelectRoute(null)}
                className="text-xs font-medium text-slate-500 hover:text-slate-900 whitespace-nowrap shrink-0"
              >
                Hide Route
              </button>
            )}
          </div>

          <div className="mt-3 space-y-2">
            {routes.length === 0 ? (
              <div className="py-4 text-xs text-slate-500">
                Alternative routes unavailable in fallback mode.
              </div>
            ) : (
              routes.map((route) => {
                const isActive = highlightedRoute?.id === route.id;
                return (
                  <button
                    key={route.id}
                    type="button"
                    onClick={() => onSelectRoute(isActive ? null : route)}
                    className={`flex w-full items-center justify-between gap-3 rounded-md border px-3 py-2.5 text-left text-xs transition-colors ${
                      isActive
                        ? 'border-amber-300 bg-amber-50'
                        : 'border-slate-200 bg-slate-50 hover:bg-slate-100'
                    }`}
                  >
                    <div className="flex items-start gap-2.5">
                      <Navigation
                        className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                          isActive ? 'text-amber-600' : 'text-sky-600'
                        }`}
                        aria-hidden="true"
                      />
                      <div>
                        <div className="font-medium text-slate-900">{route.name}</div>
                        <div className="text-slate-600">
                          Crossing: {route.bridge_used} · {route.node_count} OSM nodes
                        </div>
                      </div>
                    </div>
                    <div className="text-right font-mono tabular-nums whitespace-nowrap shrink-0">
                      <div className="font-semibold text-slate-900">{route.length_km} km</div>
                      <div className="text-[11px] text-slate-500">{route.free_flow_min} min</div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <TrafficMap
            center={network.center}
            segments={filteredSegments}
            nodes={filteredNodes}
            selectedSegmentId={selectedSegment?.id ?? null}
            selectedNodeId={selectedNode?.id ?? null}
            highlightedRoute={highlightedRoute}
            isSampleData={network.is_sample_data}
            showJunctions={showJunctions}
            showLabels={showLabels}
            onSelectSegment={onSelectSegment}
            onSelectNode={onSelectNode}
          />
        </div>

        <div className="space-y-6">
          <ScenarioControlPanel
            roadFilter={roadFilter}
            searchQuery={searchQuery}
            showJunctions={showJunctions}
            showLabels={showLabels}
            filteredSummary={filteredSummary}
            onChangeRoadFilter={onChangeRoadFilter}
            onChangeSearchQuery={onChangeSearchQuery}
            onToggleJunctions={onToggleJunctions}
            onToggleLabels={onToggleLabels}
            onResetFilters={onResetFilters}
          />
          <SegmentInspectorPanel
            selectedSegment={selectedSegment}
            selectedNode={selectedNode}
            manualGammonSegmentId={verification?.manual_override_segment_id ?? null}
            isUpdatingVerification={isUpdatingVerification}
            onClearSelection={onClearSelection}
            onVerifyAsGammonBridge={onVerifyAsGammonBridge}
          />
        </div>
      </div>

      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
          <div>
            <h3 className="font-display text-sm font-semibold text-slate-900">
              Extracted OSM Road Segments
            </h3>
            <p className="text-xs text-slate-600">
              Showing {displayedTableSegments.length} of {filteredSegments.length} matching links (
              {network.segments.length.toLocaleString()} total in graph)
            </p>
          </div>
          <span className="font-mono text-xs text-slate-500 tabular-nums">
            {filteredSummary.totalLengthKm} km filtered
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <th className="px-4 py-2.5 font-medium">Segment Name</th>
                <th className="px-4 py-2.5 font-medium">Class</th>
                <th className="px-4 py-2.5 text-right font-medium">Length</th>
                <th className="px-4 py-2.5 text-right font-medium">Lanes</th>
                <th className="px-4 py-2.5 text-right font-medium">Speed</th>
                <th className="px-4 py-2.5 text-right font-medium">Travel Time</th>
                <th className="px-4 py-2.5 text-right font-medium">Capacity</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {displayedTableSegments.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    No road segments match your current filter.
                  </td>
                </tr>
              ) : (
                displayedTableSegments.map((seg) => {
                  const isSelected = selectedSegment?.id === seg.id;
                  return (
                    <tr
                      key={seg.id}
                      onClick={() => onSelectSegment(seg)}
                      className={`cursor-pointer transition-colors hover:bg-slate-50 ${
                        isSelected ? 'bg-sky-50' : ''
                      }`}
                    >
                      <td className="px-4 py-2.5 font-medium text-slate-900">{seg.name}</td>
                      <td className="px-4 py-2.5 text-slate-700">{seg.road_class}</td>
                      <td className="px-4 py-2.5 text-right font-mono text-slate-800 tabular-nums">
                        {seg.length_km} km
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono text-slate-800 tabular-nums">
                        {seg.lanes}
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono text-slate-800 tabular-nums">
                        {seg.assumed_speed_kmh} km/h
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono text-slate-800 tabular-nums">
                        {seg.travel_time_min !== undefined ? `${seg.travel_time_min} min` : '—'}
                      </td>
                      <td className="px-4 py-2.5 text-right font-mono text-slate-800 tabular-nums">
                        {seg.capacity_veh_hr.toLocaleString()} v/h
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
