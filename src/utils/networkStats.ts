import type {
  GAODAllocation,
  RoadFilterClass,
  SampleNode,
  SampleRoadSegment,
  SimulatedLinkMetric,
} from '../types/traffic';

export interface FilteredSummary {
  segmentCount: number;
  totalLengthKm: number;
  bridgeCount: number;
  totalCapacityVehHr: number;
  avgSpeedKmh: number;
}

export function filterSegments(
  segments: SampleRoadSegment[],
  roadClass: RoadFilterClass,
  searchQuery: string = ''
): SampleRoadSegment[] {
  const normalizedQuery = searchQuery.trim().toLowerCase();
  return segments.filter((seg) => {
    const matchesClass = roadClass === 'all' || seg.road_class === roadClass;
    const matchesSearch =
      normalizedQuery === '' ||
      seg.name.toLowerCase().includes(normalizedQuery) ||
      seg.id.toLowerCase().includes(normalizedQuery) ||
      seg.notes.toLowerCase().includes(normalizedQuery);
    return matchesClass && matchesSearch;
  });
}

export function filterConnectedNodes(
  nodes: SampleNode[],
  visibleSegments: SampleRoadSegment[],
  roadClass: RoadFilterClass
): SampleNode[] {
  if (roadClass === 'all' && visibleSegments.length > 0) {
    return nodes;
  }
  const activeNodeIds = new Set<string>();
  for (const seg of visibleSegments) {
    activeNodeIds.add(seg.from_node);
    activeNodeIds.add(seg.to_node);
  }
  return nodes.filter((node) => activeNodeIds.has(node.id));
}

export function summarizeSegments(segments: SampleRoadSegment[]): FilteredSummary {
  if (segments.length === 0) {
    return {
      segmentCount: 0,
      totalLengthKm: 0,
      bridgeCount: 0,
      totalCapacityVehHr: 0,
      avgSpeedKmh: 0,
    };
  }

  let totalLength = 0;
  let bridgeCount = 0;
  let totalCapacity = 0;
  let speedSum = 0;

  for (const seg of segments) {
    totalLength += seg.length_km;
    if (seg.is_bridge) {
      bridgeCount += 1;
    }
    totalCapacity += seg.capacity_veh_hr;
    speedSum += seg.assumed_speed_kmh;
  }

  return {
    segmentCount: segments.length,
    totalLengthKm: Number(totalLength.toFixed(2)),
    bridgeCount,
    totalCapacityVehHr: totalCapacity,
    avgSpeedKmh: Math.round(speedSum / segments.length),
  };
}

export function formatMetric(
  value: number | null | undefined,
  unit: string,
  fallbackLabel: string = 'Pending Simulation'
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return fallbackLabel;
  }
  return `${value.toLocaleString('en-US')} ${unit}`.trim();
}

export function getSimLinkColor(link: Pick<SimulatedLinkMetric, 'status' | 'delay_ratio' | 'queue_length_m' | 'traffic_volume'>): string {
  if (link.status === 'closed') return '#EF4444';
  if (link.delay_ratio >= 1.75 || link.queue_length_m >= 1000) return '#EF4444';
  if (link.delay_ratio >= 1.32 || link.queue_length_m >= 500) return '#F97316';
  if (link.status === 'restricted' || link.delay_ratio >= 1.06 || link.queue_length_m >= 80) return '#F59E0B';
  if (link.traffic_volume > 0) return '#10B981';
  return '#475569';
}

export function getSimLinkPriority(
  link: Pick<SimulatedLinkMetric, 'status' | 'delay_ratio' | 'queue_length_m' | 'traffic_volume'> | undefined,
  isClosed: boolean,
  cctvLevel?: 'Free' | 'Moderate' | 'High' | 'Severe' | 'Unavailable',
  isSelected: boolean = false
): number {
  if (isSelected) return 70;
  if (isClosed || link?.status === 'closed') return 60;
  let score = 0;
  if (link) {
    if (link.delay_ratio >= 1.75 || link.queue_length_m >= 1000) score = 50;
    else if (link.delay_ratio >= 1.32 || link.queue_length_m >= 500) score = 40;
    else if (link.status === 'restricted' || link.delay_ratio >= 1.06 || link.queue_length_m >= 80) score = 30;
    else if (link.traffic_volume > 0) score = 20;
    else score = 10;
  }
  if (cctvLevel && cctvLevel !== 'Unavailable') {
    const cctvScore =
      cctvLevel === 'Severe' ? 55 : cctvLevel === 'High' ? 45 : cctvLevel === 'Moderate' ? 35 : 25;
    score = Math.max(score, cctvScore);
  }
  return score;
}

export function verifyAllocationConservation(allocations: GAODAllocation[]): boolean {
  if (allocations.length === 0) return false;
  return allocations.every((od) => {
    if (od.routes.length === 0) return false;
    const sum = od.routes.reduce((acc, r) => acc + r.share_pct, 0);
    return Math.abs(sum - 100.0) <= 0.5;
  });
}

export function formatDeltaLabel(value: number, positiveGood: boolean = true): {
  text: string;
  toneClass: string;
} {
  const sign = value > 0 ? '+' : '';
  const text = `${sign}${value.toFixed(1)}%`;
  const isFavorable = positiveGood ? value > 0.2 : value < -0.2;
  const isUnfavorable = positiveGood ? value < -0.2 : value > 0.2;
  const toneClass = isFavorable
    ? 'text-emerald-700'
    : isUnfavorable
      ? 'text-amber-700'
      : 'text-slate-600';
  return { text, toneClass };
}

const GOOGLE_PRIORITY: Record<SampleRoadSegment['road_class'], number> = {
  bridge: 0,
  highway: 1,
  arterial: 2,
  connector: 3,
};

export function selectGoogleOverlaySegments(
  segments: SampleRoadSegment[],
  selectedSegmentId: string | null = null,
  maxSegments: number = 650
): SampleRoadSegment[] {
  if (segments.length <= maxSegments) {
    return [...segments].sort((a, b) => GOOGLE_PRIORITY[b.road_class] - GOOGLE_PRIORITY[a.road_class]);
  }
  const prioritized = [...segments].sort((a, b) => {
    if (a.id === selectedSegmentId) return -1;
    if (b.id === selectedSegmentId) return 1;
    return GOOGLE_PRIORITY[a.road_class] - GOOGLE_PRIORITY[b.road_class];
  });
  return prioritized
    .slice(0, maxSegments)
    .sort((a, b) => GOOGLE_PRIORITY[b.road_class] - GOOGLE_PRIORITY[a.road_class]);
}

