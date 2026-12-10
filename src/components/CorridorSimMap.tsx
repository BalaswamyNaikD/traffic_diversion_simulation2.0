import React, { useEffect, useMemo, useState } from 'react';
import {
  CircleMarker,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
} from 'react-leaflet';
import type {
  CCTVCameraRecord,
  CCTVCongestionLevel,
  CorridorGraphPayload,
  SimulatedLinkMetric,
  TimelineVehicleDot,
} from '../types/traffic';
import { getSimLinkColor, getSimLinkPriority } from '../utils/networkStats';
import {
  type GoogleBaseMapType,
  GoogleCorridorSimMap,
  type MapEngineMode,
  MapEngineControls,
} from './GoogleCorridorMaps';

export interface HighlightedDiversionOverlay {
  id: string;
  label: string;
  sharePct: number;
  coordinates: [number, number][];
  color?: string;
}

export interface CorridorSimMapProps {
  title: string;
  subtitle: string;
  corridor: CorridorGraphPayload | null;
  linkMetrics?: SimulatedLinkMetric[];
  closedLinkIds?: string[];
  vehicleDots?: TimelineVehicleDot[];
  diversionRoutes?: HighlightedDiversionOverlay[];
  cctvCameras?: CCTVCameraRecord[];
  selectedCorridorPair?: string | null;
  onSelectLink?: (linkId: string, corridorPair: string, bridgeGroup: string | null, name: string) => void;
  heightClass?: string;
}

const CCTV_CONGESTION_COLORS: Record<CCTVCongestionLevel, string> = {
  Free: '#10B981',
  Moderate: '#F59E0B',
  High: '#F97316',
  Severe: '#EF4444',
  Unavailable: '#A855F7',
};

const MapResizer: React.FC = () => {
  const map = useMap();
  useEffect(() => {
    map.invalidateSize();
  }, [map]);
  return null;
};

export const CorridorSimMap: React.FC<CorridorSimMapProps> = ({
  title,
  subtitle,
  corridor,
  linkMetrics = [],
  closedLinkIds = [],
  vehicleDots = [],
  diversionRoutes = [],
  cctvCameras = [],
  selectedCorridorPair = null,
  onSelectLink,
  heightClass = 'h-[450px]',
}) => {
  const hasGoogleMapsKey = Boolean(
    (import.meta.env.VITE_GOOGLE_MAPS_API_KEY as string | undefined)?.trim()
  );
  const [engine, setEngine] = useState<MapEngineMode>(hasGoogleMapsKey ? 'google' : 'leaflet');
  const [googleMapType, setGoogleMapType] = useState<GoogleBaseMapType>('roadmap');
  const [showLiveTraffic, setShowLiveTraffic] = useState<boolean>(false);

  const metricMap = useMemo(() => {
    const map = new Map<string, SimulatedLinkMetric>();
    for (const m of linkMetrics) {
      map.set(m.id, m);
    }
    return map;
  }, [linkMetrics]);

  const cctvByLinkMap = useMemo(() => {
    const map = new Map<string, CCTVCameraRecord>();
    for (const cam of cctvCameras) {
      if (cam.mapping_valid) {
        map.set(cam.link_id, cam);
      }
    }
    return map;
  }, [cctvCameras]);

  const closedSet = useMemo(() => new Set(closedLinkIds), [closedLinkIds]);

  const orderedLinks = useMemo(() => {
    if (!corridor) return [];
    return [...corridor.links].sort((a, b) => {
      const aCam = cctvByLinkMap.get(a.id);
      const bCam = cctvByLinkMap.get(b.id);
      const aPrio = getSimLinkPriority(
        metricMap.get(a.id),
        closedSet.has(a.id),
        aCam?.has_fresh_observations ? aCam.latest_analytics?.congestion_level : undefined,
        selectedCorridorPair === a.corridor_pair
      );
      const bPrio = getSimLinkPriority(
        metricMap.get(b.id),
        closedSet.has(b.id),
        bCam?.has_fresh_observations ? bCam.latest_analytics?.congestion_level : undefined,
        selectedCorridorPair === b.corridor_pair
      );
      return aPrio - bPrio;
    });
  }, [corridor, closedSet, metricMap, cctvByLinkMap, selectedCorridorPair]);

  return (
    <div
      data-testid="corridor-sim-map"
      className="flex flex-col overflow-hidden rounded-lg border border-slate-200 bg-white"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="font-display text-sm font-semibold text-slate-900">{title}</h2>
          <p className="text-xs text-slate-600">{subtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-700">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3.5 bg-emerald-500" aria-hidden="true" />
            Free Flow
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3.5 bg-amber-500" aria-hidden="true" />
            Moderate
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3.5 bg-orange-500" aria-hidden="true" />
            Heavy / Queue
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3.5 bg-red-500" aria-hidden="true" />
            Severe / Closed
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3.5 bg-slate-600" aria-hidden="true" />
            Idle
          </span>
          {cctvCameras.length > 0 && (
            <span className="inline-flex items-center gap-1.5 text-purple-700">
              <span className="h-2.5 w-2.5 rounded-full border border-white bg-purple-600 shadow-xs" aria-hidden="true" />
              CCTV Cameras ({cctvCameras.length})
            </span>
          )}
        </div>
      </div>

      <MapEngineControls
        hasGoogleMapsKey={hasGoogleMapsKey}
        engine={engine}
        googleMapType={googleMapType}
        showLiveTraffic={showLiveTraffic}
        onChangeEngine={setEngine}
        onChangeGoogleMapType={setGoogleMapType}
        onToggleLiveTraffic={() => setShowLiveTraffic((prev) => !prev)}
      />

      <div className={`relative w-full ${heightClass}`}>
        {engine === 'google' && hasGoogleMapsKey ? (
          <GoogleCorridorSimMap
            corridor={corridor}
            linkMetrics={linkMetrics}
            closedLinkIds={closedLinkIds}
            vehicleDots={vehicleDots}
            diversionRoutes={diversionRoutes}
            cctvCameras={cctvCameras}
            selectedCorridorPair={selectedCorridorPair}
            mapTypeId={googleMapType}
            showLiveTraffic={showLiveTraffic}
            onSelectLink={onSelectLink}
          />
        ) : (
          <MapContainer
            center={[16.993, 81.768]}
            zoom={12}
            preferCanvas={true}
            scrollWheelZoom={true}
            className="h-full w-full"
          >
            <MapResizer />
            <TileLayer
              attribution='&copy; Esri, HERE, Garmin, OpenStreetMap contributors'
              url="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"
            />

          {orderedLinks.map((link) => {
            const metric = metricMap.get(link.id);
            const cctvCam = cctvByLinkMap.get(link.id);
            const cctvCongestion = cctvCam?.latest_analytics?.congestion_level;
            const isClosed = closedSet.has(link.id) || metric?.status === 'closed';
            const isSelected = selectedCorridorPair === link.corridor_pair;
            const priority = getSimLinkPriority(
              metric,
              isClosed,
              cctvCam?.has_fresh_observations ? cctvCongestion : undefined,
              isSelected
            );
            const color = isSelected
              ? '#F59E0B'
              : isClosed
                ? '#EF4444'
                : cctvCam && cctvCam.has_fresh_observations && cctvCongestion && cctvCongestion !== 'Unavailable'
                  ? CCTV_CONGESTION_COLORS[cctvCongestion]
                  : metric
                    ? getSimLinkColor(metric)
                    : link.is_bridge
                      ? '#0891B2'
                      : '#0284C7';

            const weight = isSelected ? 6 : link.is_bridge || isClosed || Boolean(cctvCam) || priority >= 20 ? 4.5 : 3.5;

            return (
              <Polyline
                key={link.id}
                positions={link.coordinates}
                pathOptions={{
                  color,
                  weight,
                  opacity: isClosed ? 0.95 : priority === 10 ? 0.8 : 0.9,
                  dashArray: isClosed ? '7 6' : undefined,
                }}
                eventHandlers={
                  onSelectLink
                    ? {
                        click: () =>
                          onSelectLink(
                            link.id,
                            link.corridor_pair,
                            link.bridge_group,
                            link.base_name
                          ),
                      }
                    : undefined
                }
              >
                <Popup>
                  <div className="min-w-[205px] space-y-1 text-xs">
                    <div className="font-semibold text-slate-900">{link.name}</div>
                    <div className="text-slate-600">
                      {link.road_class.toUpperCase()} · {(link.length_m / 1000).toFixed(2)} km ·{' '}
                      {link.lanes} lane(s)/dir
                    </div>
                    {metric ? (
                      <div className="space-y-0.5 text-slate-800 font-mono text-[11px]">
                        <div>
                          Status: {metric.status.toUpperCase()} · Vol: {metric.traffic_volume} veh
                        </div>
                        <div>
                          Queue: {metric.queue_length_m} m ({metric.peak_queue_vehicles} veh)
                        </div>
                        <div>
                          Delay ratio: {metric.delay_ratio}x · Util: {metric.utilization_pct}%
                        </div>
                      </div>
                    ) : (
                      <div className="text-slate-700">
                        Capacity: {link.capacity_veh_hr.toLocaleString()} veh/hr ·{' '}
                        {link.free_flow_speed_kmh} km/h
                      </div>
                    )}
                  </div>
                </Popup>
              </Polyline>
            );
          })}

          {diversionRoutes.map((route, idx) => (
            <Polyline
              key={route.id}
              positions={route.coordinates}
              pathOptions={{
                color: route.color ?? (idx === 0 ? '#10B981' : '#F59E0B'),
                weight: 5,
                opacity: 0.92,
              }}
            >
              <Popup>
                <div className="space-y-1 text-xs">
                  <div className="font-semibold text-emerald-700">{route.label}</div>
                  <div className="font-mono text-slate-800">GA Allocation: {route.sharePct}%</div>
                </div>
              </Popup>
            </Polyline>
          ))}

          {corridor?.nodes.map((node) => (
            <CircleMarker
              key={node.id}
              center={[node.lat, node.lng]}
              radius={node.node_type === 'highway_interchange' ? 5.5 : 4.5}
              pathOptions={{
                color: node.node_type === 'bridge_approach' ? '#0891B2' : '#475569',
                weight: 1.5,
                fillColor: '#FFFFFF',
                fillOpacity: 0.95,
              }}
            >
              <Tooltip direction="top" offset={[0, -4]}>
                {node.name}
              </Tooltip>
            </CircleMarker>
          ))}

          {cctvCameras.map((cam) => {
            if (!cam.map_position) return null;
            const level: CCTVCongestionLevel = cam.latest_analytics?.congestion_level ?? 'Unavailable';
            const fillColor = CCTV_CONGESTION_COLORS[level];
            return (
              <CircleMarker
                key={`cctv-${cam.camera_id}`}
                center={[cam.map_position.lat, cam.map_position.lng]}
                radius={8}
                pathOptions={{
                  color: '#FFFFFF',
                  weight: 2,
                  fillColor,
                  fillOpacity: 0.95,
                }}
              >
                <Tooltip direction="top" offset={[0, -6]}>
                  {cam.camera_name} · {level}
                </Tooltip>
                <Popup>
                  <div className="min-w-[215px] space-y-1 text-xs">
                    <div className="font-semibold text-slate-900">{cam.camera_name}</div>
                    <div className="font-mono text-[11px] text-sky-700">
                      Link: {cam.link_id} ({cam.traffic_direction.replace(/_/g, ' ')})
                    </div>
                    <div className="text-slate-700">
                      Status: <span className="capitalize font-medium">{cam.status}</span> · Congestion:{' '}
                      <span className="font-semibold">{level}</span>
                    </div>
                    <div className="font-mono text-[11px] text-slate-800">
                      Flow:{' '}
                      {cam.latest_analytics?.vehicles_per_min !== null &&
                      cam.latest_analytics?.vehicles_per_min !== undefined
                        ? `${cam.latest_analytics.vehicles_per_min} veh/min`
                        : 'Not available'}{' '}
                      · Est. Hr:{' '}
                      {cam.latest_analytics?.estimated_hourly_flow !== null &&
                      cam.latest_analytics?.estimated_hourly_flow !== undefined
                        ? `${cam.latest_analytics.estimated_hourly_flow} veh/hr`
                        : 'Not available'}
                    </div>
                  </div>
                </Popup>
              </CircleMarker>
            );
          })}
          </MapContainer>
        )}
      </div>
    </div>
  );
};
