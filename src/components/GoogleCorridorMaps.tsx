import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AdvancedMarker,
  ColorScheme,
  InfoWindow,
  Map as GoogleMap,
  Pin,
  useAdvancedMarkerRef,
  useMap,
  useMapsLibrary,
} from '@vis.gl/react-google-maps';
import type {
  AlternativeRoute,
  CCTVCameraRecord,
  CCTVCongestionLevel,
  CorridorGraphPayload,
  RoadClass,
  SampleNode,
  SampleRoadSegment,
  SimulatedLinkMetric,
  TimelineVehicleDot,
} from '../types/traffic';
import { getSimLinkColor, getSimLinkPriority, selectGoogleOverlaySegments } from '../utils/networkStats';

export type GoogleBaseMapType = 'roadmap' | 'hybrid' | 'satellite' | 'terrain';
export type MapEngineMode = 'google' | 'leaflet';

const ROAD_COLORS: Record<RoadClass, string> = {
  bridge: '#0891B2',
  highway: '#0284C7',
  arterial: '#059669',
  connector: '#64748B',
};

const ROAD_WEIGHTS: Record<RoadClass, number> = {
  bridge: 5,
  highway: 3.5,
  arterial: 2.5,
  connector: 1.75,
};

const GoogleTrafficLayer: React.FC<{ enabled: boolean }> = ({ enabled }) => {
  const map = useMap();
  const mapsLib = useMapsLibrary('maps');
  const layerRef = useRef<google.maps.TrafficLayer | null>(null);

  useEffect(() => {
    if (!map || !mapsLib) return;
    if (!layerRef.current) {
      layerRef.current = new mapsLib.TrafficLayer({ autoRefresh: true });
    }
    layerRef.current.setMap(enabled ? map : null);
    return () => {
      layerRef.current?.setMap(null);
    };
  }, [map, mapsLib, enabled]);

  return null;
};

interface SegmentInfoAnchor {
  segment: SampleRoadSegment;
  position: google.maps.LatLngLiteral;
}

const GoogleNetworkPolylines: React.FC<{
  segments: SampleRoadSegment[];
  selectedSegmentId: string | null;
  highlightedRoute: AlternativeRoute | null;
  onSelectSegment: (segment: SampleRoadSegment) => void;
  onOpenSegmentInfo: (info: SegmentInfoAnchor | null) => void;
}> = ({
  segments,
  selectedSegmentId,
  highlightedRoute,
  onSelectSegment,
  onOpenSegmentInfo,
}) => {
  const map = useMap();
  const mapsLib = useMapsLibrary('maps');
  const polylinesRef = useRef<google.maps.Polyline[]>([]);
  const routePolylineRef = useRef<google.maps.Polyline | null>(null);
  const selectRef = useRef(onSelectSegment);
  const infoRef = useRef(onOpenSegmentInfo);

  useEffect(() => {
    selectRef.current = onSelectSegment;
  }, [onSelectSegment]);

  useEffect(() => {
    infoRef.current = onOpenSegmentInfo;
  }, [onOpenSegmentInfo]);

  const prioritizedSegments = useMemo(
    () => selectGoogleOverlaySegments(segments, selectedSegmentId, 650),
    [segments, selectedSegmentId]
  );

  useEffect(() => {
    for (const p of polylinesRef.current) {
      window.google?.maps?.event?.clearInstanceListeners(p);
      p.setMap(null);
    }
    polylinesRef.current = [];

    if (!map || !mapsLib) return;

    const created: google.maps.Polyline[] = [];
    for (const seg of prioritizedSegments) {
      if (seg.coordinates.length < 2) continue;
      const isSelected = seg.id === selectedSegmentId;
      const baseWeight = ROAD_WEIGHTS[seg.road_class];
      const polyline = new mapsLib.Polyline({
        map,
        path: seg.coordinates.map(([lat, lng]) => ({ lat, lng })),
        strokeColor: isSelected ? '#F59E0B' : ROAD_COLORS[seg.road_class],
        strokeWeight: isSelected ? baseWeight + 3 : baseWeight,
        strokeOpacity: isSelected ? 1 : seg.road_class === 'connector' ? 0.55 : 0.85,
        zIndex: isSelected ? 40 : seg.is_bridge ? 25 : 10,
        clickable: true,
      });

      polyline.addListener('click', (ev: google.maps.PolyMouseEvent) => {
        selectRef.current(seg);
        const mid = seg.coordinates[Math.floor(seg.coordinates.length / 2)];
        const pos = ev.latLng
          ? { lat: ev.latLng.lat(), lng: ev.latLng.lng() }
          : { lat: mid[0], lng: mid[1] };
        infoRef.current({ segment: seg, position: pos });
      });

      created.push(polyline);
    }

    polylinesRef.current = created;
    return () => {
      for (const p of polylinesRef.current) {
        window.google?.maps?.event?.clearInstanceListeners(p);
        p.setMap(null);
      }
      polylinesRef.current = [];
    };
  }, [map, mapsLib, prioritizedSegments, selectedSegmentId]);

  useEffect(() => {
    if (routePolylineRef.current) {
      routePolylineRef.current.setMap(null);
      routePolylineRef.current = null;
    }
    if (!map || !mapsLib || !highlightedRoute || highlightedRoute.coordinates.length < 2) {
      return;
    }

    routePolylineRef.current = new mapsLib.Polyline({
      map,
      path: highlightedRoute.coordinates.map(([lat, lng]) => ({ lat, lng })),
      strokeColor: '#F59E0B',
      strokeWeight: 6,
      strokeOpacity: 0.95,
      zIndex: 50,
    });

    return () => {
      routePolylineRef.current?.setMap(null);
      routePolylineRef.current = null;
    };
  }, [map, mapsLib, highlightedRoute]);

  return null;
};

const GoogleJunctionMarker: React.FC<{
  node: SampleNode;
  isSelected: boolean;
  showLabel: boolean;
  onSelect: (node: SampleNode) => void;
}> = ({ node, isSelected, showLabel, onSelect }) => {
  const [markerRef, marker] = useAdvancedMarkerRef();
  const isBridge = node.node_type === 'bridge_approach';
  const isInterchange = node.node_type === 'highway_interchange';

  return (
    <>
      <AdvancedMarker
        ref={markerRef}
        position={{ lat: node.lat, lng: node.lng }}
        title={node.name}
        zIndex={isSelected ? 60 : isBridge ? 35 : 20}
        onClick={() => onSelect(node)}
      >
        <div className="flex flex-col items-center">
          <Pin
            background={
              isSelected
                ? '#F59E0B'
                : isBridge
                  ? '#0891B2'
                  : isInterchange
                    ? '#0284C7'
                    : '#1E293B'
            }
            borderColor={isSelected ? '#FDE68A' : isBridge ? '#22D3EE' : '#94A3B8'}
            glyphColor={isSelected ? '#0B1120' : '#E2E8F0'}
            scale={isSelected ? 0.95 : isBridge || isInterchange ? 0.78 : 0.65}
          />
          {showLabel && (
            <span className="mt-0.5 rounded bg-white/95 px-1.5 py-0.5 text-[10px] font-medium text-slate-900 shadow-sm border border-slate-300 whitespace-nowrap">
              {node.name}
            </span>
          )}
        </div>
      </AdvancedMarker>

      {isSelected && marker && (
        <InfoWindow anchor={marker} onCloseClick={() => onSelect(node)}>
          <div className="min-w-[180px] space-y-1 text-xs text-slate-900">
            <div className="font-semibold">{node.name}</div>
            <div className="text-slate-600">
              {node.corridor} · Degree {node.degree ?? '—'}
            </div>
            <div className="font-mono text-[11px] text-slate-700">
              {node.lat.toFixed(5)}, {node.lng.toFixed(5)}
            </div>
          </div>
        </InfoWindow>
      )}
    </>
  );
};

export interface GoogleTrafficMapProps {
  center: { lat: number; lng: number; zoom: number };
  segments: SampleRoadSegment[];
  nodes: SampleNode[];
  selectedSegmentId: string | null;
  selectedNodeId: string | null;
  highlightedRoute?: AlternativeRoute | null;
  showJunctions: boolean;
  showLabels: boolean;
  cctvCameras?: CCTVCameraRecord[];
  mapTypeId: GoogleBaseMapType;
  showLiveTraffic: boolean;
  onSelectSegment: (segment: SampleRoadSegment) => void;
  onSelectNode: (node: SampleNode) => void;
}

const GOOGLE_CCTV_COLORS: Record<CCTVCongestionLevel, string> = {
  Free: '#10B981',
  Moderate: '#F59E0B',
  High: '#F97316',
  Severe: '#EF4444',
  Unavailable: '#A855F7',
};

const GoogleCCTVCameraMarker: React.FC<{
  camera: CCTVCameraRecord;
  isOpen: boolean;
  onToggle: (cameraId: string) => void;
}> = ({ camera, isOpen, onToggle }) => {
  const [markerRef, marker] = useAdvancedMarkerRef();
  if (!camera.map_position) return null;
  const level: CCTVCongestionLevel = camera.latest_analytics?.congestion_level ?? 'Unavailable';
  const bg = GOOGLE_CCTV_COLORS[level];

  return (
    <>
      <AdvancedMarker
        ref={markerRef}
        position={camera.map_position}
        title={`${camera.camera_name} (${level})`}
        zIndex={70}
        onClick={() => onToggle(camera.camera_id)}
      >
        <div className="flex flex-col items-center">
          <Pin background={bg} borderColor="#FFFFFF" glyphColor="#FFFFFF" scale={0.9} />
          <span className="mt-0.5 rounded bg-white/95 px-1.5 py-0.5 font-mono text-[9px] font-semibold text-slate-900 shadow-sm border border-slate-300 whitespace-nowrap">
            {camera.camera_id.toUpperCase()} · {level}
          </span>
        </div>
      </AdvancedMarker>

      {isOpen && marker && (
        <InfoWindow anchor={marker} onCloseClick={() => onToggle(camera.camera_id)}>
          <div className="min-w-[205px] space-y-1 text-xs text-slate-900">
            <div className="font-semibold">{camera.camera_name}</div>
            <div className="font-mono text-[11px] text-sky-700">Link: {camera.link_id}</div>
            <div className="text-slate-700">
              Status: {camera.status} · Congestion: <strong>{level}</strong>
            </div>
            <div className="font-mono text-[11px] text-slate-800">
              Est. Hourly:{' '}
              {camera.latest_analytics?.estimated_hourly_flow !== null &&
              camera.latest_analytics?.estimated_hourly_flow !== undefined
                ? `${camera.latest_analytics.estimated_hourly_flow} veh/hr`
                : 'Not available'}
            </div>
          </div>
        </InfoWindow>
      )}
    </>
  );
};

export const GoogleTrafficMap: React.FC<GoogleTrafficMapProps> = ({
  center,
  segments,
  nodes,
  selectedSegmentId,
  selectedNodeId,
  highlightedRoute = null,
  showJunctions,
  showLabels,
  cctvCameras = [],
  mapTypeId,
  showLiveTraffic,
  onSelectSegment,
  onSelectNode,
}) => {
  const [segmentInfo, setSegmentInfo] = useState<SegmentInfoAnchor | null>(null);
  const [activeCctvId, setActiveCctvId] = useState<string | null>(null);

  const visibleNodes = useMemo(() => {
    if (!showJunctions) return [];
    return nodes.slice(0, 40);
  }, [nodes, showJunctions]);

  const handleSelectSegmentWithInfo = useCallback(
    (seg: SampleRoadSegment) => {
      onSelectSegment(seg);
    },
    [onSelectSegment]
  );

  return (
    <GoogleMap
      defaultCenter={{ lat: center.lat, lng: center.lng }}
      defaultZoom={center.zoom}
      mapId="DEMO_MAP_ID"
      colorScheme={ColorScheme.LIGHT}
      mapTypeId={mapTypeId}
      gestureHandling="greedy"
      mapTypeControl={false}
      streetViewControl={true}
      fullscreenControl={true}
      zoomControl={true}
      internalUsageAttributionIds={['gmp_mcp_codeassist_v1_aistudio']}
      style={{ width: '100%', height: '100%' }}
    >
      <GoogleTrafficLayer enabled={showLiveTraffic} />

      <GoogleNetworkPolylines
        segments={segments}
        selectedSegmentId={selectedSegmentId}
        highlightedRoute={highlightedRoute}
        onSelectSegment={handleSelectSegmentWithInfo}
        onOpenSegmentInfo={setSegmentInfo}
      />

      {visibleNodes.map((node) => (
        <GoogleJunctionMarker
          key={node.id}
          node={node}
          isSelected={node.id === selectedNodeId}
          showLabel={showLabels}
          onSelect={onSelectNode}
        />
      ))}

      {cctvCameras.map((cam) => (
        <GoogleCCTVCameraMarker
          key={`g-cctv-${cam.camera_id}`}
          camera={cam}
          isOpen={activeCctvId === cam.camera_id}
          onToggle={(id) => setActiveCctvId((prev) => (prev === id ? null : id))}
        />
      ))}

      {segmentInfo && (
        <InfoWindow
          position={segmentInfo.position}
          onCloseClick={() => setSegmentInfo(null)}
        >
          <div className="min-w-[205px] space-y-1 text-xs text-slate-900">
            <div className="font-semibold">{segmentInfo.segment.name}</div>
            <div className="text-slate-600">
              {segmentInfo.segment.road_class.toUpperCase()} · {segmentInfo.segment.lanes} lanes ·{' '}
              {segmentInfo.segment.length_km} km
            </div>
            <div className="text-slate-700">
              Speed: {segmentInfo.segment.assumed_speed_kmh} km/h · Cap:{' '}
              {segmentInfo.segment.capacity_veh_hr.toLocaleString()} veh/hr
            </div>
          </div>
        </InfoWindow>
      )}
    </GoogleMap>
  );
};

interface SimLinkInfoAnchor {
  name: string;
  roadClass: string;
  lengthKm: string;
  lanes: number;
  capacityVehHr: number;
  freeFlowSpeedKmh: number;
  metric?: SimulatedLinkMetric;
  cctvCamera?: CCTVCameraRecord;
  position: google.maps.LatLngLiteral;
}

export interface GoogleDiversionOverlay {
  id: string;
  label: string;
  sharePct: number;
  coordinates: [number, number][];
  color?: string;
}

const GoogleSimOverlays: React.FC<{
  corridor: CorridorGraphPayload | null;
  linkMetrics: SimulatedLinkMetric[];
  closedLinkIds: string[];
  vehicleDots: TimelineVehicleDot[];
  diversionRoutes: GoogleDiversionOverlay[];
  cctvCameras: CCTVCameraRecord[];
  selectedCorridorPair: string | null;
  onSelectLink?: (
    linkId: string,
    corridorPair: string,
    bridgeGroup: string | null,
    name: string
  ) => void;
  onOpenLinkInfo: (info: SimLinkInfoAnchor | null) => void;
}> = ({
  corridor,
  linkMetrics,
  closedLinkIds,
  vehicleDots,
  diversionRoutes,
  cctvCameras,
  selectedCorridorPair,
  onSelectLink,
  onOpenLinkInfo,
}) => {
  const map = useMap();
  const mapsLib = useMapsLibrary('maps');
  const linkPolylinesRef = useRef<google.maps.Polyline[]>([]);
  const routePolylinesRef = useRef<google.maps.Polyline[]>([]);
  const selectLinkRef = useRef(onSelectLink);
  const openInfoRef = useRef(onOpenLinkInfo);

  useEffect(() => {
    selectLinkRef.current = onSelectLink;
  }, [onSelectLink]);

  useEffect(() => {
    openInfoRef.current = onOpenLinkInfo;
  }, [onOpenLinkInfo]);

  const metricLookup = useMemo(() => {
    const table: Record<string, SimulatedLinkMetric> = {};
    for (const m of linkMetrics) {
      table[m.id] = m;
    }
    return table;
  }, [linkMetrics]);

  const closedLookup = useMemo(() => {
    const table: Record<string, true> = {};
    for (const id of closedLinkIds) {
      table[id] = true;
    }
    return table;
  }, [closedLinkIds]);

  const cctvByLinkLookup = useMemo(() => {
    const table: Record<string, CCTVCameraRecord> = {};
    for (const cam of cctvCameras) {
      if (cam.mapping_valid) {
        table[cam.link_id] = cam;
      }
    }
    return table;
  }, [cctvCameras]);

  useEffect(() => {
    for (const p of linkPolylinesRef.current) {
      window.google?.maps?.event?.clearInstanceListeners(p);
      p.setMap(null);
    }
    linkPolylinesRef.current = [];

    if (!map || !mapsLib || !corridor) return;

    const ordered = [...corridor.links].sort((a, b) => {
      const aCam = cctvByLinkLookup[a.id];
      const bCam = cctvByLinkLookup[b.id];
      const aPrio = getSimLinkPriority(
        metricLookup[a.id],
        Boolean(closedLookup[a.id]),
        aCam?.has_fresh_observations ? aCam.latest_analytics?.congestion_level : undefined,
        selectedCorridorPair === a.corridor_pair
      );
      const bPrio = getSimLinkPriority(
        metricLookup[b.id],
        Boolean(closedLookup[b.id]),
        bCam?.has_fresh_observations ? bCam.latest_analytics?.congestion_level : undefined,
        selectedCorridorPair === b.corridor_pair
      );
      return aPrio - bPrio;
    });

    const created: google.maps.Polyline[] = [];
    for (const link of ordered) {
      if (link.coordinates.length < 2) continue;
      const metric = metricLookup[link.id];
      const cctvCam = cctvByLinkLookup[link.id];
      const cctvCongestion = cctvCam?.latest_analytics?.congestion_level;
      const isClosed = Boolean(closedLookup[link.id]) || metric?.status === 'closed';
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
          : cctvCam &&
              cctvCam.has_fresh_observations &&
              cctvCongestion &&
              cctvCongestion !== 'Unavailable'
            ? GOOGLE_CCTV_COLORS[cctvCongestion]
            : metric
              ? getSimLinkColor(metric)
              : link.is_bridge
                ? '#0891B2'
                : '#0284C7';

      const weight = isSelected ? 6 : link.is_bridge || isClosed || Boolean(cctvCam) || priority >= 20 ? 4.5 : 3.5;
      const polyline = new mapsLib.Polyline({
        map,
        path: link.coordinates.map(([lat, lng]) => ({ lat, lng })),
        strokeColor: color,
        strokeWeight: weight,
        strokeOpacity: isClosed ? 0.95 : priority === 10 ? 0.82 : 0.92,
        zIndex: 10 + priority,
        clickable: true,
        icons: isClosed
          ? [
              {
                icon: {
                  path: 'M 0,-1 0,1',
                  strokeOpacity: 1,
                  scale: 3,
                },
                offset: '0',
                repeat: '14px',
              },
            ]
          : undefined,
      });

      polyline.addListener('click', (ev: google.maps.PolyMouseEvent) => {
        if (selectLinkRef.current) {
          selectLinkRef.current(
            link.id,
            link.corridor_pair,
            link.bridge_group,
            link.base_name
          );
        }
        const mid = link.coordinates[Math.floor(link.coordinates.length / 2)];
        const pos = ev.latLng
          ? { lat: ev.latLng.lat(), lng: ev.latLng.lng() }
          : { lat: mid[0], lng: mid[1] };
        openInfoRef.current({
          name: link.name,
          roadClass: link.road_class,
          lengthKm: (link.length_m / 1000).toFixed(2),
          lanes: link.lanes,
          capacityVehHr: link.capacity_veh_hr,
          freeFlowSpeedKmh: link.free_flow_speed_kmh,
          metric,
          cctvCamera: cctvCam,
          position: pos,
        });
      });

      created.push(polyline);
    }

    linkPolylinesRef.current = created;
    return () => {
      for (const p of linkPolylinesRef.current) {
        window.google?.maps?.event?.clearInstanceListeners(p);
        p.setMap(null);
      }
      linkPolylinesRef.current = [];
    };
  }, [map, mapsLib, corridor, metricLookup, closedLookup, cctvByLinkLookup, selectedCorridorPair]);

  useEffect(() => {
    for (const p of routePolylinesRef.current) {
      p.setMap(null);
    }
    routePolylinesRef.current = [];

    if (!map || !mapsLib || diversionRoutes.length === 0) return;

    const created: google.maps.Polyline[] = [];
    diversionRoutes.forEach((route, idx) => {
      if (route.coordinates.length < 2) return;
      const polyline = new mapsLib.Polyline({
        map,
        path: route.coordinates.map(([lat, lng]) => ({ lat, lng })),
        strokeColor: route.color ?? (idx === 0 ? '#10B981' : '#F59E0B'),
        strokeWeight: 5.5,
        strokeOpacity: 0.94,
        zIndex: 55,
      });
      created.push(polyline);
    });

    routePolylinesRef.current = created;
    return () => {
      for (const p of routePolylinesRef.current) {
        p.setMap(null);
      }
      routePolylinesRef.current = [];
    };
  }, [map, mapsLib, diversionRoutes]);

  return null;
};

export interface GoogleCorridorSimMapProps {
  corridor: CorridorGraphPayload | null;
  linkMetrics: SimulatedLinkMetric[];
  closedLinkIds: string[];
  vehicleDots: TimelineVehicleDot[];
  diversionRoutes: GoogleDiversionOverlay[];
  cctvCameras?: CCTVCameraRecord[];
  selectedCorridorPair: string | null;
  mapTypeId: GoogleBaseMapType;
  showLiveTraffic: boolean;
  onSelectLink?: (
    linkId: string,
    corridorPair: string,
    bridgeGroup: string | null,
    name: string
  ) => void;
}

export const GoogleCorridorSimMap: React.FC<GoogleCorridorSimMapProps> = ({
  corridor,
  linkMetrics,
  closedLinkIds,
  vehicleDots,
  diversionRoutes,
  cctvCameras = [],
  selectedCorridorPair,
  mapTypeId,
  showLiveTraffic,
  onSelectLink,
}) => {
  const [linkInfo, setLinkInfo] = useState<SimLinkInfoAnchor | null>(null);
  const [activeNodeId, setActiveNodeId] = useState<string | null>(null);
  const [activeCctvId, setActiveCctvId] = useState<string | null>(null);

  return (
    <GoogleMap
      defaultCenter={{ lat: 16.993, lng: 81.768 }}
      defaultZoom={12}
      mapId="DEMO_MAP_ID"
      colorScheme={ColorScheme.LIGHT}
      mapTypeId={mapTypeId}
      gestureHandling="greedy"
      mapTypeControl={false}
      streetViewControl={true}
      fullscreenControl={true}
      zoomControl={true}
      internalUsageAttributionIds={['gmp_mcp_codeassist_v1_aistudio']}
      style={{ width: '100%', height: '100%' }}
    >
      <GoogleTrafficLayer enabled={showLiveTraffic} />

      <GoogleSimOverlays
        corridor={corridor}
        linkMetrics={linkMetrics}
        closedLinkIds={closedLinkIds}
        vehicleDots={vehicleDots}
        diversionRoutes={diversionRoutes}
        cctvCameras={cctvCameras}
        selectedCorridorPair={selectedCorridorPair}
        onSelectLink={onSelectLink}
        onOpenLinkInfo={setLinkInfo}
      />

      {corridor?.nodes.map((node) => (
        <GoogleJunctionMarker
          key={node.id}
          node={{
            id: node.id,
            name: node.name,
            node_type:
              node.node_type === 'bridge_approach'
                ? 'bridge_approach'
                : node.node_type === 'highway_interchange'
                  ? 'highway_interchange'
                  : 'junction',
            lat: node.lat,
            lng: node.lng,
            corridor: node.corridor,
            is_sample_data: false,
          }}
          isSelected={activeNodeId === node.id}
          showLabel={false}
          onSelect={(clicked) =>
            setActiveNodeId((prev) => (prev === clicked.id ? null : clicked.id))
          }
        />
      ))}

      {cctvCameras.map((cam) => (
        <GoogleCCTVCameraMarker
          key={`gsim-cctv-${cam.camera_id}`}
          camera={cam}
          isOpen={activeCctvId === cam.camera_id}
          onToggle={(id) => setActiveCctvId((prev) => (prev === id ? null : id))}
        />
      ))}

      {linkInfo && (
        <InfoWindow position={linkInfo.position} onCloseClick={() => setLinkInfo(null)}>
          <div className="min-w-[205px] space-y-1 text-xs text-slate-900">
            <div className="font-semibold">{linkInfo.name}</div>
            <div className="text-slate-600">
              {linkInfo.roadClass.toUpperCase()} · {linkInfo.lengthKm} km · {linkInfo.lanes} lane(s)/dir
            </div>
            {linkInfo.metric ? (
              <div className="space-y-0.5 font-mono text-[11px] text-slate-800">
                <div>
                  Status: {linkInfo.metric.status.toUpperCase()} · Vol: {linkInfo.metric.traffic_volume} veh
                </div>
                <div>
                  Queue: {linkInfo.metric.queue_length_m} m ({linkInfo.metric.peak_queue_vehicles} veh)
                </div>
                <div>
                  Delay: {linkInfo.metric.delay_ratio}x · Util: {linkInfo.metric.utilization_pct}%
                </div>
              </div>
            ) : (
              <div className="text-slate-700">
                Capacity: {linkInfo.capacityVehHr.toLocaleString()} veh/hr ·{' '}
                {linkInfo.freeFlowSpeedKmh} km/h
              </div>
            )}
            {linkInfo.cctvCamera?.has_fresh_observations && linkInfo.cctvCamera.latest_analytics && (
              <div className="border-t border-slate-200 pt-1 font-mono text-[11px] text-purple-800">
                CCTV ({linkInfo.cctvCamera.camera_id.toUpperCase()}):{' '}
                {linkInfo.cctvCamera.latest_analytics.congestion_level} ·{' '}
                {linkInfo.cctvCamera.latest_analytics.estimated_hourly_flow ?? '—'} veh/hr
              </div>
            )}
          </div>
        </InfoWindow>
      )}
    </GoogleMap>
  );
};

export interface MapEngineControlsProps {
  hasGoogleMapsKey: boolean;
  engine: MapEngineMode;
  googleMapType: GoogleBaseMapType;
  showLiveTraffic: boolean;
  onChangeEngine: (engine: MapEngineMode) => void;
  onChangeGoogleMapType: (type: GoogleBaseMapType) => void;
  onToggleLiveTraffic: () => void;
}

const GOOGLE_STYLE_OPTIONS: { id: GoogleBaseMapType; label: string }[] = [
  { id: 'roadmap', label: 'Map' },
  { id: 'hybrid', label: 'Hybrid' },
  { id: 'satellite', label: 'Satellite' },
  { id: 'terrain', label: 'Terrain' },
];

export const MapEngineControls: React.FC<MapEngineControlsProps> = ({
  hasGoogleMapsKey,
  engine,
  googleMapType,
  showLiveTraffic,
  onChangeEngine,
  onChangeGoogleMapType,
  onToggleLiveTraffic,
}) => {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2 text-[11px]">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-slate-600">Base Map:</span>
        <div className="inline-flex overflow-hidden rounded-md border border-slate-300 bg-white">
          <button
            type="button"
            disabled={!hasGoogleMapsKey}
            onClick={() => onChangeEngine('google')}
            className={`px-2.5 py-1 font-medium transition-colors ${
              engine === 'google'
                ? 'bg-sky-600 text-white'
                : 'text-slate-700 hover:bg-slate-100 disabled:opacity-45'
            }`}
          >
            Google Maps (Live)
          </button>
          <button
            type="button"
            onClick={() => onChangeEngine('leaflet')}
            className={`border-l border-slate-300 px-2.5 py-1 font-medium transition-colors ${
              engine === 'leaflet'
                ? 'bg-sky-600 text-white'
                : 'text-slate-700 hover:bg-slate-100'
            }`}
          >
            OSM Vector
          </button>
        </div>
      </div>

      {engine === 'google' && hasGoogleMapsKey && (
        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex overflow-hidden rounded-md border border-slate-300 bg-white"
            role="group"
            aria-label="Google Maps view mode"
          >
            {GOOGLE_STYLE_OPTIONS.map((opt, idx) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => onChangeGoogleMapType(opt.id)}
                className={`px-2.5 py-1 font-medium transition-colors ${
                  idx > 0 ? 'border-l border-slate-300' : ''
                } ${
                  googleMapType === opt.id
                    ? 'bg-emerald-600 text-white'
                    : 'text-slate-700 hover:bg-slate-100'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={onToggleLiveTraffic}
            aria-pressed={showLiveTraffic}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 font-medium transition-colors ${
              showLiveTraffic
                ? 'border-emerald-300 bg-emerald-50 text-emerald-700'
                : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-100'
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                showLiveTraffic ? 'bg-emerald-500' : 'bg-slate-400'
              }`}
              aria-hidden="true"
            />
            Real-Time Google Traffic
          </button>
        </div>
      )}
    </div>
  );
};
