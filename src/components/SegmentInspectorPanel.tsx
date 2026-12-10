import React from 'react';
import { Check, MapPin, Route } from 'lucide-react';
import type { SampleNode, SampleRoadSegment } from '../types/traffic';

export interface SegmentInspectorPanelProps {
  selectedSegment: SampleRoadSegment | null;
  selectedNode: SampleNode | null;
  manualGammonSegmentId?: string | null;
  isUpdatingVerification?: boolean;
  onClearSelection: () => void;
  onVerifyAsGammonBridge?: (segmentId: string) => void;
}

export const SegmentInspectorPanel: React.FC<SegmentInspectorPanelProps> = ({
  selectedSegment,
  selectedNode,
  manualGammonSegmentId = null,
  isUpdatingVerification = false,
  onClearSelection,
  onVerifyAsGammonBridge,
}) => {
  const isManualMatch =
    selectedSegment !== null && manualGammonSegmentId === selectedSegment.id;

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-3">
        <div className="flex items-center gap-2">
          {selectedSegment ? (
            <Route className="h-4 w-4 text-sky-600" aria-hidden="true" />
          ) : (
            <MapPin className="h-4 w-4 text-cyan-600" aria-hidden="true" />
          )}
          <h3 className="font-display text-sm font-semibold text-slate-900">
            Network Element Inspector
          </h3>
        </div>
        {(selectedSegment || selectedNode) && (
          <button
            type="button"
            onClick={onClearSelection}
            className="text-xs font-medium text-slate-500 transition-colors hover:text-slate-900 whitespace-nowrap shrink-0"
          >
            Clear selection
          </button>
        )}
      </div>

      {selectedSegment ? (
        <div className="mt-3 space-y-3">
          <div>
            <div className="text-sm font-semibold text-slate-900">{selectedSegment.name}</div>
            <div className="mt-0.5 text-xs text-slate-600">
              {selectedSegment.id} · {selectedSegment.road_class} ·{' '}
              {selectedSegment.is_sample_data ? 'Demo Data' : 'OSMnx / NetworkX'}
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 border-y border-slate-200 py-3 text-xs">
            <div>
              <dt className="text-slate-500">Length</dt>
              <dd className="mt-0.5 font-mono font-medium text-slate-900 tabular-nums">
                {selectedSegment.length_km} km
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Free-Flow Time</dt>
              <dd className="mt-0.5 font-mono font-medium text-slate-900 tabular-nums">
                {selectedSegment.travel_time_min !== undefined
                  ? `${selectedSegment.travel_time_min} min`
                  : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Speed</dt>
              <dd className="mt-0.5 font-mono font-medium text-slate-900 tabular-nums">
                {selectedSegment.assumed_speed_kmh} km/h
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Lanes / Capacity</dt>
              <dd className="mt-0.5 font-mono font-medium text-slate-900 tabular-nums">
                {selectedSegment.lanes}L · {selectedSegment.capacity_veh_hr.toLocaleString()} v/h
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Speed Basis</dt>
              <dd className="mt-0.5 text-slate-800">
                {selectedSegment.speed_source === 'osm_maxspeed'
                  ? 'OSM maxspeed'
                  : 'Assumed by class'}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Directionality</dt>
              <dd className="mt-0.5 text-slate-800">
                {selectedSegment.oneway ? 'One-way' : 'Two-way'}
              </dd>
            </div>
          </dl>

          <p className="text-xs leading-relaxed text-slate-600">{selectedSegment.notes}</p>

          {onVerifyAsGammonBridge && (
            <button
              type="button"
              disabled={isUpdatingVerification || isManualMatch}
              onClick={() => onVerifyAsGammonBridge(selectedSegment.id)}
              className="inline-flex w-full items-center justify-center gap-2 rounded-md border border-slate-300 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 transition-colors hover:bg-slate-100 disabled:opacity-60"
            >
              <Check className="h-3.5 w-3.5 text-cyan-600" aria-hidden="true" />
              {isManualMatch
                ? 'Assigned as Target Gammon Bridge'
                : 'Verify / Assign as Target Bridge'}
            </button>
          )}
        </div>
      ) : selectedNode ? (
        <div className="mt-3 space-y-3">
          <div>
            <div className="text-sm font-semibold text-slate-900">{selectedNode.name}</div>
            <div className="mt-0.5 text-xs text-slate-600">
              OSM Node {selectedNode.id} · {selectedNode.corridor}
            </div>
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 border-y border-slate-200 py-3 text-xs">
            <div>
              <dt className="text-slate-500">Junction Type</dt>
              <dd className="mt-0.5 font-medium text-slate-800">
                {selectedNode.node_type.replace('_', ' ')}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Graph Degree</dt>
              <dd className="mt-0.5 font-mono text-slate-800 tabular-nums">
                {selectedNode.degree ?? '—'}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-slate-500">Coordinates</dt>
              <dd className="mt-0.5 font-mono text-slate-800 tabular-nums">
                {selectedNode.lat.toFixed(6)}, {selectedNode.lng.toFixed(6)}
              </dd>
            </div>
          </dl>
        </div>
      ) : (
        <div className="py-8 text-center text-xs text-slate-500">
          Select any road segment, bridge, or junction on the map or table to inspect its OSM and NetworkX attributes.
        </div>
      )}
    </div>
  );
};
