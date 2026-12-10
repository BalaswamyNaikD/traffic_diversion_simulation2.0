export type NavSection =
  | 'overview'
  | 'cctv'
  | 'simulation'
  | 'network'
  | 'incidents'
  | 'optimizer'
  | 'comparison'
  | 'briefing'
  | 'settings';

export type RoadClass = 'bridge' | 'highway' | 'arterial' | 'connector';
export type RoadFilterClass = 'all' | RoadClass;

export type DayType = 'weekday' | 'weekend' | 'public_holiday' | 'festival' | 'special_event';
export type TimePeriod = 'morning' | 'afternoon' | 'evening' | 'night';
export type IncidentType = 'full_closure' | 'lane_closure' | 'one_way';
export type TargetType = 'bridge_group' | 'corridor_pair' | 'link_id';

export interface BackendHealth {
  status: string;
  service: string;
  stage: number;
  python_version: string;
  uptime_seconds: number;
  timestamp_utc: string;
  capabilities: {
    sample_network: boolean;
    osmnx_network: boolean;
    uxsim_simulation: boolean;
    ga_optimizer: boolean;
    pdf_briefing: boolean;
    cctv_analytics?: boolean;
  };
}

export interface SampleNode {
  id: string;
  osm_node_id?: number;
  name: string;
  node_type: 'junction' | 'bridge_approach' | 'highway_interchange';
  lat: number;
  lng: number;
  corridor: string;
  degree?: number;
  is_sample_data: boolean;
}

export interface SampleRoadSegment {
  id: string;
  osm_id?: string;
  name: string;
  ref?: string;
  highway_tag?: string;
  road_class: RoadClass;
  from_node: string;
  to_node: string;
  length_km: number;
  length_m?: number;
  lanes: number;
  assumed_speed_kmh: number;
  speed_source?: string;
  travel_time_min?: number;
  capacity_veh_hr: number;
  oneway?: boolean;
  status: 'open' | 'restricted' | 'closed';
  is_bridge: boolean;
  bridge_group?: string | null;
  is_sample_data: boolean;
  notes: string;
  coordinates: [number, number][];
}

export interface BridgeSummaryItem {
  group_id: string;
  name: string;
  verified_by_osm: boolean;
  segment_ids: string[];
  total_length_km: number;
  lanes: number;
  ref: string;
}

export interface BridgeVerification {
  gammon_bridge_verified: boolean;
  verification_method: string;
  manual_override_segment_id: string | null;
  bridges: BridgeSummaryItem[];
}

export interface AlternativeRoute {
  id: string;
  name: string;
  bridge_used: string;
  role: 'primary' | 'diversion_primary' | 'diversion_secondary';
  length_km: number;
  free_flow_min: number;
  node_count: number;
  coordinates: [number, number][];
}

export interface RoadClassBreakdown {
  road_class: string;
  segments: number;
  length_km: number;
  avg_capacity_veh_hr: number;
}

export interface SampleNetworkPayload {
  data_source: string;
  is_sample_data: boolean;
  disclaimer: string;
  center: {
    lat: number;
    lng: number;
    zoom: number;
  };
  summary: {
    total_length_km: number;
    bridge_count: number;
    bridge_segments_count?: number;
    junction_count: number;
    graph_node_count?: number;
    graph_edge_count?: number;
    segment_count: number;
    active_incidents: number;
  };
  bridge_verification?: BridgeVerification;
  alternative_routes?: AlternativeRoute[];
  road_class_breakdown: RoadClassBreakdown[];
  nodes: SampleNode[];
  segments: SampleRoadSegment[];
}

export interface OverviewPayload {
  stage: number;
  data_mode: string;
  is_sample_data: boolean;
  gammon_bridge_verified?: boolean;
  network_metrics: {
    total_road_length_km: number;
    mapped_bridges: number;
    junctions: number;
    active_incidents: number;
    segment_count: number;
  };
  simulation_metrics: {
    simulation_ready: boolean;
    pending_stage: number;
    simulated_vehicle_count: number | null;
    avg_travel_time_min: number | null;
    congestion_level: string;
    max_queue_length_m: number | null;
    note: string;
  };
  road_class_breakdown: RoadClassBreakdown[];
  progress_summary: {
    current_stage: number;
    current_stage_name: string;
    completed_count: number;
    total_stages: number;
  };
}

export interface StageStatusItem {
  stage_number: number;
  name: string;
  status: 'completed' | 'completed_pending_approval' | 'in_progress' | 'pending';
  summary: string;
  deliverables: string[];
}

export interface DevelopmentProgressPayload {
  current_stage: number;
  current_stage_name: string;
  completed_stages: number[];
  current_task: string;
  pending_tasks: string[];
  errors_and_fixes: {
    id: string;
    issue: string;
    resolution: string;
    status: string;
  }[];
  testing_status: Record<string, string>;
  preview_available: boolean;
  last_updated_utc: string;
  stages: StageStatusItem[];
}

// --- Stages 3–7 Types ---

export interface CorridorNode {
  id: string;
  name: string;
  node_type: string;
  lat: number;
  lng: number;
  x_m: number;
  y_m: number;
  corridor: string;
  osm_node_id?: number | null;
}

export interface CorridorLink {
  id: string;
  corridor_pair: string;
  direction: string;
  start_node: string;
  end_node: string;
  name: string;
  base_name: string;
  road_class: RoadClass;
  length_m: number;
  lanes: number;
  free_flow_speed_kmh: number;
  free_flow_speed_mps: number;
  capacity_veh_hr: number;
  bridge_group: string | null;
  is_bridge: boolean;
  emergency_corridor: boolean;
  pedestrian_sensitive: boolean;
  coordinates: [number, number][];
}

export interface CorridorGraphPayload {
  source: string;
  nodes: CorridorNode[];
  links: CorridorLink[];
}

export interface IncidentConfigPayload {
  id: string;
  target_type: TargetType;
  target_id: string;
  incident_type: IncidentType;
  lanes_closed: number;
  allowed_direction: string;
  start_min: number;
  duration_min: number | null;
  description: string;
}

export interface SimulationParameters {
  duration_min: number;
  day_type: DayType;
  time_period: TimePeriod;
  demand_scale_pct: number;
  deltan?: number;
  runtime_ms?: number;
}

export interface SimulationMetrics {
  total_demand_vehicles: number;
  completed_vehicles: number;
  unserved_vehicles: number;
  avg_travel_time_min: number;
  avg_delay_min: number;
  total_delay_veh_hr: number;
  throughput_veh_hr: number;
  max_queue_vehicles: number;
  max_queue_length_m: number;
  avg_utilization_pct: number;
  congestion_level: string;
}

export interface SimulatedLinkMetric {
  id: string;
  name: string;
  road_class: RoadClass;
  bridge_group: string | null;
  status: 'open' | 'restricted' | 'closed';
  traffic_volume: number;
  vehicles_remain: number;
  peak_queue_vehicles: number;
  queue_length_m: number;
  avg_travel_time_min: number;
  free_travel_time_min: number;
  delay_ratio: number;
  utilization_pct: number;
  emergency_corridor: boolean;
  pedestrian_sensitive: boolean;
  cctv_observation?: CCTVLinkObservation | null;
  coordinates: [number, number][];
}

export interface TimelineVehicleDot {
  lat: number;
  lng: number;
  link_id: string;
  speed_kmh: number;
  state: 'moving' | 'queued';
}

export interface TimelineFrame {
  t_sec: number;
  t_min: number;
  running_vehicles: number;
  waiting_vehicles: number;
  completed_vehicles: number;
  avg_speed_kmh: number;
  link_loads: Record<string, number>;
  vehicles: TimelineVehicleDot[];
}

export interface AvailabilityAnalysis {
  closed_link_ids: string[];
  restricted_links: Record<string, { lanes: number; speed_mps: number; notes: string[] }>;
  disconnected_od_pairs: { od_id: string; name: string; origin: string; dest: string }[];
  inaccessible_nodes: { id: string; name: string }[];
  is_fully_connected: boolean;
}

export type TrafficDataSourceLabel = 'CCTV_MEASURED' | 'OD_ESTIMATED' | 'SYNTHETIC_FALLBACK';

export interface DataSourceSummary {
  primary_demand_source: TrafficDataSourceLabel;
  cctv_measured_links: string[];
  od_estimated_count: number;
  synthetic_fallback_count: number;
  overlap_deduplicated: boolean;
  snapshot_utc: string | null;
  calibration_method: string;
}

export interface DemandRow {
  id: string;
  name: string;
  origin: string;
  dest: string;
  base_flow_hr: number;
  synthetic_flow_hr?: number;
  calibration_factor?: number;
  demand_source?: TrafficDataSourceLabel;
  calibrated_from_links?: string[];
  calibrated_from_cameras?: string[];
  flow_veh_hr: number;
  flow_veh_sec: number;
  total_vehicles_window: number;
}

export interface SimulationResult {
  simulator: string;
  demand_source: string;
  data_source_summary?: DataSourceSummary | null;
  disclaimer: string;
  parameters: SimulationParameters;
  availability: AvailabilityAnalysis;
  metrics: SimulationMetrics;
  demands: DemandRow[];
  link_metrics: SimulatedLinkMetric[];
  timeline: TimelineFrame[];
}

export interface GAOptionsPayload {
  population_size: number;
  generations: number;
  mutation_rate: number;
  crossover_rate: number;
  elite_count: number;
  k_routes: number;
  weight_travel_time: number;
  weight_delay: number;
  weight_queue: number;
  weight_overload: number;
  weight_unmet: number;
  weight_emergency: number;
  avoid_pedestrian_zones: boolean;
  protect_emergency_corridors: boolean;
}

export interface GARouteAllocationEntry {
  route_id: string;
  share_pct: number;
  assigned_vehicles: number;
  length_km: number;
  free_flow_min: number;
  bridges_crossed: string;
  link_ids: string[];
  uses_pedestrian_zone: boolean;
  emergency_friendly: boolean;
  coordinates: [number, number][];
}

export interface GAODAllocation {
  od_id: string;
  od_name: string;
  total_vehicles: number;
  routes: GARouteAllocationEntry[];
}

export interface GACandidatePlan {
  rank: number;
  label: string;
  fitness_cost: number;
  cost_breakdown: Record<string, number>;
  metrics: SimulationMetrics;
  od_allocations: GAODAllocation[];
}

export interface GAConvergencePoint {
  generation: number;
  best_cost: number;
  mean_cost: number;
  best_avg_travel_time_min: number;
  best_total_delay_veh_hr: number;
  best_max_queue_m: number;
}

export interface GAOptimizationResult {
  algorithm: string;
  simulator: string;
  demand_source?: string;
  data_source_summary?: DataSourceSummary | null;
  disclaimer: string;
  ga_parameters: Record<string, unknown>;
  execution_stats: {
    execution_time_sec: number;
    uxsim_evaluations: number;
    cache_hits: number;
    initial_best_cost: number;
    final_best_cost: number;
    fitness_improvement_pct: number;
  };
  availability: string[];
  disconnected_od_pairs: { od_id: string; name: string; origin: string; dest: string }[];
  unmet_demand_ods: { od_id: string; name: string; demand_vehicles: number; reason: string }[];
  convergence_history: GAConvergencePoint[];
  best_plan: {
    fitness_cost: number;
    cost_breakdown: Record<string, number>;
    od_allocations: GAODAllocation[];
  };
  alternative_plans: GACandidatePlan[];
  unoptimized_closure_metrics: SimulationMetrics;
  optimized_simulation: SimulationResult;
  improvements_vs_unoptimized: {
    travel_time_reduction_pct: number;
    delay_reduction_pct: number;
    queue_reduction_pct: number;
    throughput_gain_pct: number;
    unserved_reduction_pct: number;
  };
}

export interface ComparisonScenarioItem {
  key: 'baseline' | 'unoptimized_closure' | 'ga_optimized';
  label: string;
  metrics: SimulationMetrics;
  congestion_distribution: {
    free: number;
    moderate: number;
    heavy: number;
    closed: number;
  };
}

export interface RoadComparisonRow {
  link_id: string;
  name: string;
  road_class: RoadClass;
  status_during_incident: string;
  baseline_volume: number;
  unoptimized_volume: number;
  optimized_volume: number;
  baseline_delay_ratio: number;
  unoptimized_delay_ratio: number;
  optimized_delay_ratio: number;
  unoptimized_queue_m: number;
  optimized_queue_m: number;
  unoptimized_util_pct: number;
  optimized_util_pct: number;
}

export interface ThreeWayComparisonResult {
  demand_source?: string;
  data_source_summary?: DataSourceSummary | null;
  disclaimer: string;
  parameters: SimulationParameters;
  scenarios: ComparisonScenarioItem[];
  improvements_vs_unoptimized: {
    travel_time_reduction_pct: number;
    delay_reduction_pct: number;
    queue_reduction_pct: number;
    throughput_gain_pct: number;
    unserved_reduction_pct: number;
  };
  ga_summary: {
    execution_stats: GAOptimizationResult['execution_stats'];
    convergence_history: GAConvergencePoint[];
    od_allocations: GAODAllocation[];
  };
  road_comparison: RoadComparisonRow[];
  incidents: {
    id: string;
    target_type: string;
    target_id: string;
    incident_type: string;
    description: string;
  }[];
}

export interface SavedScenarioRecord {
  id: string;
  name: string;
  notes: string;
  created_at_utc: string;
  parameters: Partial<SimulationParameters>;
  incidents: IncidentConfigPayload[];
  comparison: ThreeWayComparisonResult | null;
  ga_result: GAOptimizationResult | null;
}

// --- CCTV Integration & Traffic Analytics Types ---

export type CCTVCongestionLevel = 'Free' | 'Moderate' | 'High' | 'Severe' | 'Unavailable';

export interface CCTVTimingConfig {
  video_reading_mode: string;
  yolo_inference_fps: number;
  analytics_interval_sec: number;
  congestion_window_sec: number;
  dashboard_refresh_sec: number;
  main_simulation_interval_sec: number;
  ga_optimization_min_interval_sec: number;
  ga_optimization_max_interval_sec: number;
  historical_summary_interval_sec: number;
  stale_threshold_sec: number;
}

export interface CCTVCountingLine {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  direction: 'any' | 'positive' | 'negative';
}

export interface CCTVGeometryCalibration {
  calibrated: boolean;
  meters_per_pixel: number | null;
  calibrated_free_flow_speed_kmh: number | null;
  queue_zone_length_m: number | null;
}

export interface CCTVVehicleClassification {
  car: number;
  motorcycle: number;
  bus: number;
  truck: number;
  bicycle: number;
}

export interface CCTVAnalyticsSnapshot {
  camera_id: string;
  updated_at_utc: string;
  updated_epoch: number;
  window_sec: number;
  window_end_timeline_sec: number;
  unique_crossings_window: number | null;
  cumulative_unique_crossings: number | null;
  vehicle_classification_window: CCTVVehicleClassification | null;
  vehicle_classification_cumulative: CCTVVehicleClassification | null;
  vehicles_per_min: number | null;
  estimated_hourly_flow: number | null;
  estimated_hourly_flow_note: string;
  road_capacity_veh_hr: number | null;
  vc_ratio: number | null;
  road_occupancy_pct: number | null;
  speed_kmh: number | null;
  speed_ratio_to_free_flow: number | null;
  queue_length_m: number | null;
  congestion_level: CCTVCongestionLevel;
  raw_congestion_level: CCTVCongestionLevel;
  congestion_switched: boolean;
  pending_congestion_level: string | null;
  pending_consecutive_updates: number;
  available_metrics_count: number;
  classification_rule: string;
  metric_levels: Record<string, string>;
  threshold_note: string;
  analytics_updates_count: number;
}

export interface CCTVHistoricalSummary {
  bucket_start_utc: string;
  bucket_end_utc: string;
  sample_count: number;
  avg_estimated_hourly_flow: number | null;
  peak_estimated_hourly_flow: number | null;
  avg_vc_ratio: number | null;
  latest_congestion_level: CCTVCongestionLevel;
}

export interface CCTVCameraRecord {
  camera_id: string;
  camera_name: string;
  route_name: string;
  link_id: string;
  link_name: string | null;
  corridor_pair: string | null;
  bridge_group: string | null;
  traffic_direction: string;
  mapping_valid: boolean;
  mapping_error: string | null;
  map_position: { lat: number; lng: number } | null;
  source_type: 'mp4' | 'rtsp';
  has_video: boolean;
  video_preview_url: string | null;
  annotated_preview_url?: string | null;
  uploaded_filename: string | null;
  video_metadata: {
    width: number;
    height: number;
    fps: number;
    frame_count: number;
    duration_sec: number;
  } | null;
  counting_line: CCTVCountingLine;
  counting_line_auto_aligned?: boolean;
  roi_calibrated: boolean;
  roi_polygon: [number, number][] | null;
  geometry_calibration: CCTVGeometryCalibration;
  status: 'idle' | 'uploaded' | 'queued' | 'processing' | 'ready' | 'unavailable' | 'error';
  error_message: string | null;
  processing_progress_pct: number;
  processed_frames: number;
  last_processed_utc: string | null;
  observation_age_sec: number | null;
  is_stale: boolean;
  has_fresh_observations: boolean;
  data_source_label: 'CCTV_MEASURED' | 'UNAVAILABLE';
  road_capacity_veh_hr: number | null;
  latest_analytics: CCTVAnalyticsSnapshot | null;
  last_processing_summary: {
    processed_frames: number;
    unique_tracks_seen: number;
    unique_crossings: number;
    avg_detections_per_frame?: number;
    max_detections_in_frame?: number;
    annotated_frame_saved?: boolean;
    inference_fps: number;
    video_duration_processed_sec: number;
  } | null;
  historical_summaries: CCTVHistoricalSummary[];
}

export interface CCTVLinkObservation {
  link_id: string;
  link_name: string | null;
  camera_id: string;
  camera_name: string;
  route_name: string;
  traffic_direction: string;
  corridor_pair: string | null;
  data_source: 'CCTV_MEASURED';
  unique_crossings_60s: number | null;
  vehicles_per_min: number | null;
  estimated_hourly_flow: number | null;
  road_capacity_veh_hr: number | null;
  vc_ratio: number | null;
  road_occupancy_pct: number | null;
  speed_kmh: number | null;
  queue_length_m: number | null;
  congestion_level: CCTVCongestionLevel;
  updated_at_utc: string;
  updated_epoch: number;
  is_stale: boolean;
}

export interface CCTVNetworkSnapshot {
  snapshot_utc: string;
  snapshot_epoch: number;
  active_observed_links: number;
  link_observations: Record<string, CCTVLinkObservation>;
  overlap_deduplicated: boolean;
  overlap_deduplication_log: {
    corridor_pair: string;
    traffic_direction: string;
    kept_camera_id: string;
    deduplicated_camera_id: string;
  }[];
  excluded_cameras: { camera_id: string; reason: string }[];
}

export interface CCTVGraphLinkOption {
  id: string;
  name: string;
  direction: string;
  road_class: string;
  capacity_veh_hr: number;
  free_flow_speed_kmh: number;
  bridge_group: string | null;
}

export interface CCTVResultsPayload {
  timestamp_utc: string;
  timing_config: CCTVTimingConfig;
  cameras: CCTVCameraRecord[];
  network_snapshot: CCTVNetworkSnapshot;
  available_graph_links: CCTVGraphLinkOption[];
  ga_throttle: {
    min_interval_sec: number;
    max_interval_sec: number;
    seconds_since_last_run: number | null;
    recommended_to_run: boolean;
  };
}
