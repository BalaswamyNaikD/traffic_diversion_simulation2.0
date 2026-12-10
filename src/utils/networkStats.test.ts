import test from 'node:test';
import assert from 'node:assert/strict';
import {
  filterConnectedNodes,
  filterSegments,
  formatDeltaLabel,
  formatMetric,
  getSimLinkColor,
  getSimLinkPriority,
  selectGoogleOverlaySegments,
  summarizeSegments,
  verifyAllocationConservation,
} from './networkStats';
import type { SampleNode, SampleRoadSegment } from '../types/traffic';

const SAMPLE_NODES: SampleNode[] = [
  {
    id: 'N1',
    name: 'Kovvur',
    node_type: 'highway_interchange',
    lat: 17.03,
    lng: 81.7,
    corridor: 'NH-16',
    is_sample_data: true,
  },
  {
    id: 'N2',
    name: 'Diwancheruvu',
    node_type: 'highway_interchange',
    lat: 17.04,
    lng: 81.83,
    corridor: 'NH-16',
    is_sample_data: true,
  },
  {
    id: 'N3',
    name: 'Kotipalli',
    node_type: 'junction',
    lat: 16.99,
    lng: 81.78,
    corridor: 'Urban',
    is_sample_data: true,
  },
];

const SAMPLE_SEGMENTS: SampleRoadSegment[] = [
  {
    id: 'S1',
    name: 'Gammon Bridge',
    road_class: 'bridge',
    from_node: 'N1',
    to_node: 'N2',
    length_km: 4.1,
    lanes: 4,
    assumed_speed_kmh: 65,
    capacity_veh_hr: 3600,
    status: 'open',
    is_bridge: true,
    is_sample_data: true,
    notes: 'Primary NH-16 bridge',
    coordinates: [
      [17.03, 81.7],
      [17.04, 81.83],
    ],
  },
  {
    id: 'S2',
    name: 'Kotipalli Link',
    road_class: 'arterial',
    from_node: 'N2',
    to_node: 'N3',
    length_km: 5.5,
    lanes: 2,
    assumed_speed_kmh: 40,
    capacity_veh_hr: 1800,
    status: 'open',
    is_bridge: false,
    is_sample_data: true,
    notes: 'Urban connector',
    coordinates: [
      [17.04, 81.83],
      [16.99, 81.78],
    ],
  },
];

test('filterSegments filters by road class and search text', () => {
  assert.equal(filterSegments(SAMPLE_SEGMENTS, 'all', '').length, 2);
  assert.equal(filterSegments(SAMPLE_SEGMENTS, 'bridge', '').length, 1);
  assert.equal(filterSegments(SAMPLE_SEGMENTS, 'all', 'kotipalli').length, 1);
});

test('filterConnectedNodes narrows nodes to visible filtered segments', () => {
  const bridges = filterSegments(SAMPLE_SEGMENTS, 'bridge', '');
  const visibleNodes = filterConnectedNodes(SAMPLE_NODES, bridges, 'bridge');
  assert.deepEqual(
    visibleNodes.map((n) => n.id),
    ['N1', 'N2']
  );
});

test('summarizeSegments computes accurate length, bridges, capacity, and speed averages', () => {
  const summary = summarizeSegments(SAMPLE_SEGMENTS);
  assert.equal(summary.segmentCount, 2);
  assert.equal(summary.totalLengthKm, 9.6);
  assert.equal(summary.bridgeCount, 1);
  assert.equal(summary.totalCapacityVehHr, 5400);
  assert.equal(summary.avgSpeedKmh, 53);
});

test('formatMetric returns clean unit strings or fallback labels for null values', () => {
  assert.equal(formatMetric(null, 'veh', 'Pending Stage 3'), 'Pending Stage 3');
  assert.equal(formatMetric(14.8, 'min', 'Pending Stage 3'), '14.8 min');
});

test('getSimLinkColor distinguishes closed, congested, flowing, and idle links', () => {
  assert.equal(
    getSimLinkColor({ status: 'closed', delay_ratio: 0, queue_length_m: 0, traffic_volume: 0 }),
    '#EF4444'
  );
  assert.equal(
    getSimLinkColor({ status: 'open', delay_ratio: 1.45, queue_length_m: 900, traffic_volume: 700 }),
    '#F97316'
  );
  assert.equal(
    getSimLinkColor({ status: 'open', delay_ratio: 1.0, queue_length_m: 0, traffic_volume: 500 }),
    '#10B981'
  );
  assert.equal(
    getSimLinkColor({ status: 'open', delay_ratio: 1.0, queue_length_m: 0, traffic_volume: 0 }),
    '#475569'
  );
  assert.ok(
    getSimLinkPriority({ status: 'open', delay_ratio: 1.0, queue_length_m: 0, traffic_volume: 95 }, false) >
      getSimLinkPriority({ status: 'open', delay_ratio: 1.0, queue_length_m: 0, traffic_volume: 0 }, false)
  );
});

test('verifyAllocationConservation enforces 100% route share sum per OD pair', () => {
  assert.equal(
    verifyAllocationConservation([
      {
        od_id: 'OD_1',
        od_name: 'Kovvur -> Diwancheruvu',
        total_vehicles: 500,
        routes: [
          {
            route_id: 'R1',
            share_pct: 62.5,
            assigned_vehicles: 313,
            length_km: 22,
            free_flow_min: 31,
            bridges_crossed: 'RCR',
            link_ids: ['L1'],
            uses_pedestrian_zone: false,
            emergency_friendly: true,
            coordinates: [[17, 81.7]],
          },
          {
            route_id: 'R2',
            share_pct: 37.5,
            assigned_vehicles: 187,
            length_km: 32,
            free_flow_min: 40,
            bridges_crossed: 'Dowleswaram',
            link_ids: ['L2'],
            uses_pedestrian_zone: false,
            emergency_friendly: true,
            coordinates: [[17, 81.7]],
          },
        ],
      },
    ]),
    true
  );

  assert.equal(
    verifyAllocationConservation([
      {
        od_id: 'OD_1',
        od_name: 'Bad Sum',
        total_vehicles: 500,
        routes: [
          {
            route_id: 'R1',
            share_pct: 50,
            assigned_vehicles: 250,
            length_km: 22,
            free_flow_min: 31,
            bridges_crossed: 'RCR',
            link_ids: ['L1'],
            uses_pedestrian_zone: false,
            emergency_friendly: true,
            coordinates: [[17, 81.7]],
          },
        ],
      },
    ]),
    false
  );
});

test('formatDeltaLabel formats signed percentages and tones cleanly', () => {
  assert.equal(formatDeltaLabel(42.5, true).text, '+42.5%');
  assert.equal(formatDeltaLabel(42.5, true).toneClass, 'text-emerald-700');
  assert.equal(formatDeltaLabel(-12.3, true).text, '-12.3%');
});

test('selectGoogleOverlaySegments keeps bridges, highways, and selected segment within cap', () => {
  const extraConnector: SampleRoadSegment = {
    ...SAMPLE_SEGMENTS[1],
    id: 'C_SEL',
    name: 'Selected Connector',
    road_class: 'connector',
    is_bridge: false,
  };
  const secondConnector: SampleRoadSegment = {
    ...SAMPLE_SEGMENTS[1],
    id: 'C_OTHER',
    name: 'Other Connector',
    road_class: 'connector',
    is_bridge: false,
  };
  const picked = selectGoogleOverlaySegments(
    [secondConnector, SAMPLE_SEGMENTS[1], extraConnector, SAMPLE_SEGMENTS[0]],
    'C_SEL',
    3
  );
  assert.equal(picked.length, 3);
  assert.equal(picked.some((s) => s.id === 'S1'), true);
  assert.equal(picked.some((s) => s.id === 'C_SEL'), true);
});

