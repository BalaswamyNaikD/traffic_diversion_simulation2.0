import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  FileText,
  GitBranch,
  LayoutDashboard,
  Map as MapIcon,
  Menu,
  Play,
  RefreshCw,
  Settings as SettingsIcon,
  Video,
  X,
} from 'lucide-react';
import { APIProvider } from '@vis.gl/react-google-maps';
import { CCTVMonitoringView } from './components/CCTVMonitoringView';
import { DevelopmentProgressPanel } from './components/DevelopmentProgressPanel';
import { DiversionOptimizerView } from './components/DiversionOptimizerView';
import { IncidentManagementView } from './components/IncidentManagementView';
import { LiveSimulationView } from './components/LiveSimulationView';
import { PoliceBriefingView } from './components/PoliceBriefingView';
import { RoadCapacityChart } from './components/RoadCapacityChart';
import { RoadNetworkView } from './components/RoadNetworkView';
import { ScenarioComparisonView } from './components/ScenarioComparisonView';
import { ScenarioControlPanel } from './components/ScenarioControlPanel';
import { SegmentInspectorPanel } from './components/SegmentInspectorPanel';
import { SettingsView } from './components/SettingsView';
import { StatCard } from './components/StatCard';
import { TrafficMap } from './components/TrafficMap';
import type {
  AlternativeRoute,
  AvailabilityAnalysis,
  BackendHealth,
  CCTVResultsPayload,
  CCTVTimingConfig,
  CorridorGraphPayload,
  DayType,
  DevelopmentProgressPayload,
  GAOptimizationResult,
  GAOptionsPayload,
  IncidentConfigPayload,
  NavSection,
  OverviewPayload,
  RoadFilterClass,
  SampleNetworkPayload,
  SampleNode,
  SampleRoadSegment,
  SavedScenarioRecord,
  SimulationResult,
  ThreeWayComparisonResult,
  TimePeriod,
} from './types/traffic';
import {
  filterConnectedNodes,
  filterSegments,
  formatMetric,
  summarizeSegments,
} from './utils/networkStats';

interface NavItemConfig {
  id: NavSection;
  label: string;
  stageTag?: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItemConfig[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'cctv', label: 'CCTV Analytics', stageTag: 'CV', icon: Video },
  { id: 'simulation', label: 'Live Simulation', stageTag: 'S3', icon: Activity },
  { id: 'network', label: 'Road Network', stageTag: 'S2', icon: MapIcon },
  { id: 'incidents', label: 'Incident Management', stageTag: 'S4', icon: AlertTriangle },
  { id: 'optimizer', label: 'Diversion Optimizer', stageTag: 'S5', icon: GitBranch },
  { id: 'comparison', label: 'Scenario Comparison', stageTag: 'S6', icon: BarChart3 },
  { id: 'briefing', label: 'Police Briefing', stageTag: 'S7', icon: FileText },
  { id: 'settings', label: 'Settings', icon: SettingsIcon },
];

const GOOGLE_MAPS_API_KEY =
  (import.meta.env.VITE_GOOGLE_MAPS_API_KEY as string | undefined)?.trim() ?? '';

export default function App() {
  const [activeSection, setActiveSection] = useState<NavSection>('overview');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [gmpQuotaExceeded, setGmpQuotaExceeded] = useState(false);

  const [health, setHealth] = useState<BackendHealth | null>(null);
  const [healthLatencyMs, setHealthLatencyMs] = useState<number | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [isCheckingHealth, setIsCheckingHealth] = useState(false);

  const [overview, setOverview] = useState<OverviewPayload | null>(null);
  const [network, setNetwork] = useState<SampleNetworkPayload | null>(null);
  const [corridor, setCorridor] = useState<CorridorGraphPayload | null>(null);
  const [progress, setProgress] = useState<DevelopmentProgressPayload | null>(null);
  const [dataError, setDataError] = useState<string | null>(null);
  const [isLoadingData, setIsLoadingData] = useState(true);
  const [isUpdatingVerification, setIsUpdatingVerification] = useState(false);

  // Stage 2 network filters
  const [roadFilter, setRoadFilter] = useState<RoadFilterClass>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [showJunctions, setShowJunctions] = useState(true);
  const [showLabels, setShowLabels] = useState(false);
  const [selectedSegment, setSelectedSegment] = useState<SampleRoadSegment | null>(null);
  const [selectedNode, setSelectedNode] = useState<SampleNode | null>(null);
  const [highlightedRoute, setHighlightedRoute] = useState<AlternativeRoute | null>(null);

  // Stages 3–7 shared simulation, incident, GA, and scenario state
  const [dayType, setDayType] = useState<DayType>('weekday');
  const [timePeriod, setTimePeriod] = useState<TimePeriod>('evening');
  const [demandScalePct, setDemandScalePct] = useState<number>(0);
  const [durationMin, setDurationMin] = useState<number>(60);

  const [activeIncidents, setActiveIncidents] = useState<IncidentConfigPayload[]>([]);
  const [availability, setAvailability] = useState<AvailabilityAnalysis | null>(null);
  const [baselineSim, setBaselineSim] = useState<SimulationResult | null>(null);
  const [liveSimResult, setLiveSimResult] = useState<SimulationResult | null>(null);
  const [incidentSim, setIncidentSim] = useState<SimulationResult | null>(null);
  const [isSimulating, setIsSimulating] = useState(false);
  const [simError, setSimError] = useState<string | null>(null);

  const [gaOptions, setGaOptions] = useState<GAOptionsPayload>({
    population_size: 10,
    generations: 8,
    mutation_rate: 0.28,
    crossover_rate: 0.8,
    elite_count: 2,
    k_routes: 3,
    weight_travel_time: 1.8,
    weight_delay: 1.6,
    weight_queue: 1.2,
    weight_overload: 1.5,
    weight_unmet: 4.0,
    weight_emergency: 0.8,
    avoid_pedestrian_zones: false,
    protect_emergency_corridors: true,
  });
  const [gaResult, setGaResult] = useState<GAOptimizationResult | null>(null);
  const [isOptimizing, setIsOptimizing] = useState(false);
  const [optimizerError, setOptimizerError] = useState<string | null>(null);

  const [comparison, setComparison] = useState<ThreeWayComparisonResult | null>(null);
  const [savedScenarios, setSavedScenarios] = useState<SavedScenarioRecord[]>([]);
  const [isComparing, setIsComparing] = useState(false);
  const [isSavingScenario, setIsSavingScenario] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);

  // CCTV ingestion, analytics & simulation integration state
  const [cctvResults, setCctvResults] = useState<CCTVResultsPayload | null>(null);
  const [isLoadingCctv, setIsLoadingCctv] = useState(false);
  const [cctvError, setCctvError] = useState<string | null>(null);
  const [useCctvInSimulation, setUseCctvInSimulation] = useState(true);
  const [autoRefreshCctv, setAutoRefreshCctv] = useState(true);
  const [autoSimRefresh, setAutoSimRefresh] = useState(false);

  const checkHealth = useCallback(async () => {
    setIsCheckingHealth(true);
    setHealthError(null);
    const start = performance.now();
    try {
      const response = await fetch('/api/health');
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = (await response.json()) as BackendHealth;
      setHealth(payload);
      setHealthLatencyMs(Math.round(performance.now() - start));
    } catch (err) {
      setHealth(null);
      setHealthLatencyMs(null);
      setHealthError(err instanceof Error ? err.message : 'Unable to reach FastAPI backend');
    } finally {
      setIsCheckingHealth(false);
    }
  }, []);

  const loadSavedScenarios = useCallback(async () => {
    try {
      const res = await fetch('/api/scenarios');
      if (res.ok) {
        const json = (await res.json()) as { scenarios: SavedScenarioRecord[] };
        setSavedScenarios(json.scenarios ?? []);
      }
    } catch {
      // ignore non-fatal initial list check
    }
  }, []);

  const loadDashboardData = useCallback(async () => {
    setIsLoadingData(true);
    setDataError(null);
    try {
      const [overviewRes, networkRes, progressRes, corridorRes] = await Promise.all([
        fetch('/api/overview'),
        fetch('/api/network/real'),
        fetch('/api/progress'),
        fetch('/api/corridor'),
      ]);
      if (!overviewRes.ok || !networkRes.ok || !progressRes.ok || !corridorRes.ok) {
        throw new Error('Backend returned an error while loading dashboard endpoints.');
      }
      const [overviewJson, networkJson, progressJson, corridorJson] = (await Promise.all([
        overviewRes.json(),
        networkRes.json(),
        progressRes.json(),
        corridorRes.json(),
      ])) as [
        OverviewPayload,
        SampleNetworkPayload,
        DevelopmentProgressPayload,
        CorridorGraphPayload,
      ];

      setOverview(overviewJson);
      setNetwork(networkJson);
      setProgress(progressJson);
      setCorridor(corridorJson);
    } catch (err) {
      setDataError(err instanceof Error ? err.message : 'Failed to load data from FastAPI backend.');
    } finally {
      setIsLoadingData(false);
    }
  }, []);

  const loadCctvResults = useCallback(async () => {
    setIsLoadingCctv(true);
    setCctvError(null);
    try {
      const res = await fetch('/api/cctv/results');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = (await res.json()) as CCTVResultsPayload;
      setCctvResults(json);
    } catch (err) {
      setCctvError(err instanceof Error ? err.message : 'Unable to load CCTV analytics');
    } finally {
      setIsLoadingCctv(false);
    }
  }, []);

  const handleUploadCctvFootage = useCallback(
    async (cameraId: string, file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      const res = await fetch(
        `/api/cctv/upload/${encodeURIComponent(cameraId)}?auto_process=true`,
        {
          method: 'POST',
          body: formData,
        }
      );
      if (!res.ok) {
        let msg = `Upload failed (HTTP ${res.status})`;
        try {
          const errJson = (await res.json()) as { detail?: string };
          if (errJson.detail) msg = errJson.detail;
        } catch {
          // ignore
        }
        throw new Error(msg);
      }
      await loadCctvResults();
    },
    [loadCctvResults]
  );

  const handleProcessCctvCamera = useCallback(
    async (cameraId: string) => {
      const res = await fetch(`/api/cctv/process/${encodeURIComponent(cameraId)}`, {
        method: 'POST',
      });
      if (!res.ok) {
        let msg = `Processing failed (HTTP ${res.status})`;
        try {
          const errJson = (await res.json()) as { detail?: string };
          if (errJson.detail) msg = errJson.detail;
        } catch {
          // ignore
        }
        throw new Error(msg);
      }
      await loadCctvResults();
    },
    [loadCctvResults]
  );

  const handleAutoAlignCctvLine = useCallback(
    async (cameraId: string) => {
      const res = await fetch(
        `/api/cctv/auto-align/${encodeURIComponent(cameraId)}?reprocess=true`,
        {
          method: 'POST',
        }
      );
      if (!res.ok) {
        let msg = `Auto-align failed (HTTP ${res.status})`;
        try {
          const errJson = (await res.json()) as { detail?: string };
          if (errJson.detail) msg = errJson.detail;
        } catch {
          // ignore
        }
        throw new Error(msg);
      }
      await loadCctvResults();
    },
    [loadCctvResults]
  );

  const handleUpdateCctvMapping = useCallback(
    async (cameraId: string, payload: Record<string, unknown>) => {
      const res = await fetch(`/api/cctv/mapping/${encodeURIComponent(cameraId)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        let msg = `Mapping update failed (HTTP ${res.status})`;
        try {
          const errJson = (await res.json()) as { detail?: string };
          if (errJson.detail) msg = errJson.detail;
        } catch {
          // ignore
        }
        setCctvError(msg);
        return;
      }
      await loadCctvResults();
    },
    [loadCctvResults]
  );

  const handleUpdateCctvTiming = useCallback(
    async (updates: Partial<CCTVTimingConfig>) => {
      const res = await fetch('/api/cctv/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updates),
      });
      if (res.ok) {
        await loadCctvResults();
      }
    },
    [loadCctvResults]
  );

  useEffect(() => {
    void checkHealth();
    void loadDashboardData();
    void loadSavedScenarios();
    void loadCctvResults();
  }, [checkHealth, loadDashboardData, loadSavedScenarios, loadCctvResults]);

  // Auto-recover if the Python backend is still warming up or bootstrapping after container wake
  useEffect(() => {
    if (health && overview && network && corridor) return;
    const retryTimer = window.setInterval(() => {
      void checkHealth();
      if (!overview || !network || !corridor) {
        void loadDashboardData();
        void loadSavedScenarios();
      }
      if (!cctvResults) {
        void loadCctvResults();
      }
    }, 3000);
    return () => window.clearInterval(retryTimer);
  }, [
    health,
    overview,
    network,
    corridor,
    cctvResults,
    checkHealth,
    loadDashboardData,
    loadSavedScenarios,
    loadCctvResults,
  ]);

  // Dashboard traffic-data refresh every 10s (or faster 2.5s while actively processing video)
  const hasProcessingCamera = Boolean(
    cctvResults?.cameras.some((c) => c.status === 'processing' || c.status === 'queued')
  );
  const cctvPollMs = hasProcessingCamera
    ? 2500
    : Math.max(5000, (cctvResults?.timing_config.dashboard_refresh_sec ?? 10) * 1000);

  useEffect(() => {
    if (!autoRefreshCctv) return;
    const timer = window.setInterval(() => {
      void loadCctvResults();
    }, cctvPollMs);
    return () => window.clearInterval(timer);
  }, [autoRefreshCctv, cctvPollMs, loadCctvResults]);

  useEffect(() => {
    const onQuotaExceeded = () => setGmpQuotaExceeded(true);
    window.addEventListener('gmp-quota-exceeded', onQuotaExceeded);
    return () => window.removeEventListener('gmp-quota-exceeded', onQuotaExceeded);
  }, []);

  const refreshOverviewOnly = useCallback(async () => {
    try {
      const res = await fetch('/api/overview');
      if (res.ok) {
        setOverview((await res.json()) as OverviewPayload);
      }
    } catch {
      // ignore
    }
  }, []);

  const handleRunSimulation = useCallback(
    async (incidentsOverride?: IncidentConfigPayload[], isIncidentImpact = false) => {
      const incidentsToUse = incidentsOverride ?? activeIncidents;
      setIsSimulating(true);
      setSimError(null);
      try {
        const res = await fetch('/api/simulation/run', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            duration_min: durationMin,
            day_type: dayType,
            time_period: timePeriod,
            demand_scale_pct: demandScalePct,
            deltan: 5,
            incidents: incidentsToUse,
            include_timeline: true,
            use_cctv_observations: useCctvInSimulation,
          }),
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        const simData = (await res.json()) as SimulationResult;
        setLiveSimResult(simData);
        setAvailability(simData.availability);
        if (incidentsToUse.length === 0) {
          setBaselineSim(simData);
        }
        if (isIncidentImpact || incidentsToUse.length > 0) {
          setIncidentSim(simData);
        }
        void refreshOverviewOnly();
      } catch (err) {
        setSimError(err instanceof Error ? err.message : 'UXsim execution failed');
      } finally {
        setIsSimulating(false);
      }
    },
    [
      activeIncidents,
      durationMin,
      dayType,
      timePeriod,
      demandScalePct,
      useCctvInSimulation,
      refreshOverviewOnly,
    ]
  );

  // Automatically synchronize live simulation whenever fresh CCTV observations arrive or update
  const lastSyncedCctvKeyRef = useRef<string>('');
  const activeCctvSyncKey = useMemo(() => {
    const obs = cctvResults?.network_snapshot?.link_observations;
    if (!obs) return '';
    return Object.entries(obs)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([lid, item]) => `${lid}:${item.updated_at_utc}:${item.estimated_hourly_flow}`)
      .join('|');
  }, [cctvResults]);

  useEffect(() => {
    if (!useCctvInSimulation || !activeCctvSyncKey || isSimulating) return;
    if (lastSyncedCctvKeyRef.current === activeCctvSyncKey) return;
    lastSyncedCctvKeyRef.current = activeCctvSyncKey;
    void handleRunSimulation();
  }, [useCctvInSimulation, activeCctvSyncKey, isSimulating, handleRunSimulation]);

  // Main traffic simulation periodic sync (default 1 minute) when enabled — never runs GA every 10s
  const mainSimIntervalMs = Math.max(
    30000,
    (cctvResults?.timing_config.main_simulation_interval_sec ?? 60) * 1000
  );
  useEffect(() => {
    if (!autoSimRefresh || isSimulating) return;
    const timer = window.setInterval(() => {
      void handleRunSimulation();
    }, mainSimIntervalMs);
    return () => window.clearInterval(timer);
  }, [autoSimRefresh, isSimulating, mainSimIntervalMs, handleRunSimulation]);

  const handleSetIncidents = useCallback(
    async (nextIncidents: IncidentConfigPayload[]) => {
      setActiveIncidents(nextIncidents);
      try {
        const res = await fetch('/api/incidents/analyze', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            duration_min: durationMin,
            day_type: dayType,
            time_period: timePeriod,
            demand_scale_pct: demandScalePct,
            incidents: nextIncidents,
          }),
        });
        if (res.ok) {
          setAvailability((await res.json()) as AvailabilityAnalysis);
        }
      } catch {
        // ignore quick connectivity check errors
      }
    },
    [durationMin, dayType, timePeriod, demandScalePct]
  );

  const handleRunOptimizer = useCallback(async () => {
    setIsOptimizing(true);
    setOptimizerError(null);
    const incidentsForOpt =
      activeIncidents.length > 0
        ? activeIncidents
        : [
            {
              id: 'INC-GAMMON-DEFAULT',
              target_type: 'bridge_group' as const,
              target_id: 'gammon_bridge',
              incident_type: 'full_closure' as const,
              lanes_closed: 2,
              allowed_direction: 'eastbound_or_forward',
              start_min: 0,
              duration_min: null,
              description: 'Gammon Bridge (NH-16) full closure',
            },
          ];
    if (activeIncidents.length === 0) {
      setActiveIncidents(incidentsForOpt);
    }

    try {
      const res = await fetch('/api/optimizer/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          simulation: {
            duration_min: durationMin,
            day_type: dayType,
            time_period: timePeriod,
            demand_scale_pct: demandScalePct,
            deltan: 5,
            incidents: incidentsForOpt,
            include_timeline: true,
            use_cctv_observations: useCctvInSimulation,
          },
          ga: gaOptions,
        }),
      });
      if (!res.ok) {
        const detail = await res.text();
        throw new Error(detail || `HTTP ${res.status}`);
      }
      const gaData = (await res.json()) as GAOptimizationResult;
      setGaResult(gaData);
      setLiveSimResult(gaData.optimized_simulation);
      void refreshOverviewOnly();
    } catch (err) {
      setOptimizerError(err instanceof Error ? err.message : 'Genetic Algorithm execution failed');
    } finally {
      setIsOptimizing(false);
    }
  }, [
    activeIncidents,
    durationMin,
    dayType,
    timePeriod,
    demandScalePct,
    useCctvInSimulation,
    gaOptions,
    refreshOverviewOnly,
  ]);

  const handleRunComparison = useCallback(async () => {
    setIsComparing(true);
    setCompareError(null);
    const incidentsForCmp =
      activeIncidents.length > 0
        ? activeIncidents
        : [
            {
              id: 'INC-GAMMON-CMP',
              target_type: 'bridge_group' as const,
              target_id: 'gammon_bridge',
              incident_type: 'full_closure' as const,
              lanes_closed: 2,
              allowed_direction: 'eastbound_or_forward',
              start_min: 0,
              duration_min: null,
              description: 'Gammon Bridge (NH-16) full closure',
            },
          ];

    try {
      const res = await fetch('/api/scenarios/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          simulation: {
            duration_min: durationMin,
            day_type: dayType,
            time_period: timePeriod,
            demand_scale_pct: demandScalePct,
            deltan: 5,
            incidents: incidentsForCmp,
            include_timeline: true,
            use_cctv_observations: useCctvInSimulation,
          },
          ga: gaOptions,
        }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const cmp = (await res.json()) as ThreeWayComparisonResult;
      setComparison(cmp);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : 'Three-way comparison failed');
    } finally {
      setIsComparing(false);
    }
  }, [activeIncidents, durationMin, dayType, timePeriod, demandScalePct, useCctvInSimulation, gaOptions]);

  const handleSaveScenario = useCallback(
    async (name: string, notes: string) => {
      if (!comparison) return;
      setIsSavingScenario(true);
      try {
        const res = await fetch('/api/scenarios', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name,
            notes,
            parameters: {
              duration_min: durationMin,
              day_type: dayType,
              time_period: timePeriod,
              demand_scale_pct: demandScalePct,
            },
            incidents: activeIncidents,
            comparison,
            ga_result: gaResult,
          }),
        });
        if (res.ok) {
          await loadSavedScenarios();
        }
      } finally {
        setIsSavingScenario(false);
      }
    },
    [
      comparison,
      durationMin,
      dayType,
      timePeriod,
      demandScalePct,
      activeIncidents,
      gaResult,
      loadSavedScenarios,
    ]
  );

  const handleLoadScenario = useCallback((record: SavedScenarioRecord) => {
    if (record.comparison) setComparison(record.comparison);
    if (record.ga_result) setGaResult(record.ga_result);
    if (record.incidents) setActiveIncidents(record.incidents);
    if (record.parameters.day_type) setDayType(record.parameters.day_type);
    if (record.parameters.time_period) setTimePeriod(record.parameters.time_period);
    if (record.parameters.demand_scale_pct !== undefined) {
      setDemandScalePct(record.parameters.demand_scale_pct);
    }
    if (record.parameters.duration_min) setDurationMin(record.parameters.duration_min);
  }, []);

  const handleDeleteScenario = useCallback(
    async (id: string) => {
      await fetch(`/api/scenarios/${id}`, { method: 'DELETE' });
      await loadSavedScenarios();
    },
    [loadSavedScenarios]
  );

  const filteredSegments = useMemo(() => {
    if (!network) return [];
    return filterSegments(network.segments, roadFilter, searchQuery);
  }, [network, roadFilter, searchQuery]);

  const filteredNodes = useMemo(() => {
    if (!network) return [];
    return filterConnectedNodes(network.nodes, filteredSegments, roadFilter);
  }, [network, filteredSegments, roadFilter]);

  const filteredSummary = useMemo(() => summarizeSegments(filteredSegments), [filteredSegments]);

  const handleSelectSegment = useCallback((segment: SampleRoadSegment) => {
    setSelectedNode(null);
    setSelectedSegment(segment);
  }, []);

  const handleSelectNode = useCallback((node: SampleNode) => {
    setSelectedSegment(null);
    setSelectedNode(node);
  }, []);

  const handleClearSelection = useCallback(() => {
    setSelectedSegment(null);
    setSelectedNode(null);
  }, []);

  const handleResetFilters = useCallback(() => {
    setRoadFilter('all');
    setSearchQuery('');
  }, []);

  const handleVerifyBridge = useCallback(async (segmentId: string | null) => {
    setIsUpdatingVerification(true);
    try {
      const res = await fetch('/api/network/verify-bridge', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ segment_id: segmentId }),
      });
      if (res.ok) {
        const updated = (await res.json()) as SampleNetworkPayload;
        setNetwork(updated);
      }
    } finally {
      setIsUpdatingVerification(false);
    }
  }, []);

  const handleNavClick = (section: NavSection) => {
    setActiveSection(section);
    setMobileMenuOpen(false);
  };

  const activeNavItem = NAV_ITEMS.find((item) => item.id === activeSection) ?? NAV_ITEMS[0];
  const handleRefreshAll = () => {
    void checkHealth();
    void loadDashboardData();
    void loadSavedScenarios();
    void loadCctvResults();
  };

  const isDemoFallback = network?.is_sample_data ?? false;
  const hasGoogleMapsKey = GOOGLE_MAPS_API_KEY.length > 0;

  const appShell = (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      {gmpQuotaExceeded && (
        <div className="bg-amber-50 border-b border-amber-200 text-amber-900 px-4 py-2.5 text-xs md:text-sm text-center sticky top-0 z-50 shadow-sm">
          <span>
            Google Maps Platform quota reached. If you are the app owner, visit{' '}
            <a
              href="https://developers.google.com/maps/ai/ai-studio?utm_campaign=gmp_mcp_codeassist_v1_aistudio#quota_exceeded_errors"
              target="_blank"
              rel="noopener noreferrer"
              className="underline font-semibold text-amber-950 hover:text-amber-800"
            >
              maps developer site
            </a>{' '}
            for instructions to update your account.
          </span>
        </div>
      )}
      <div className="flex min-h-0 flex-1">
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-start justify-between gap-2 border-b border-slate-200 px-5 py-4">
          <div>
            <div className="font-display text-sm font-bold tracking-wide text-slate-900">
              GODAVARI TRAFFIC TWIN
            </div>
            <p className="mt-1 text-[11px] leading-snug text-slate-600">
              AI-Powered Traffic Diversion Simulation and Planning System
            </p>
          </div>
          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Close navigation menu"
            className="rounded-md p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-900 lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNavClick(item.id)}
                className={`flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-left text-xs font-medium transition-colors whitespace-nowrap ${
                  isActive
                    ? 'bg-sky-50 text-sky-700'
                    : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'
                }`}
              >
                <span className="flex items-center gap-2.5 truncate">
                  <Icon
                    className={`h-4 w-4 shrink-0 ${
                      isActive ? 'text-sky-600' : 'text-slate-500'
                    }`}
                    aria-hidden="true"
                  />
                  <span className="truncate">{item.label}</span>
                </span>
                {item.stageTag && (
                  <span className="font-mono text-[10px] text-slate-500">{item.stageTag}</span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-200 px-4 py-3 text-xs">
          <div className="font-medium text-slate-800">Rajamahendravaram Study Area</div>
          <div className="mt-1 text-[11px] text-slate-500">
            UXsim · Custom GA · {isDemoFallback ? 'Demo Fallback' : 'OSMnx Active'}
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-slate-200 bg-white/95 px-4 py-3 backdrop-blur sm:gap-4 sm:px-6">
          <div className="flex min-w-0 flex-1 items-center gap-2.5 sm:gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="shrink-0 rounded-md border border-slate-200 bg-white p-2 text-slate-700 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <h1 className="font-display truncate text-base font-semibold text-slate-900">
              {activeNavItem.label}
            </h1>
          </div>

          <div className="hidden items-center gap-3 text-xs text-slate-600 md:flex whitespace-nowrap shrink-0">
            <span>UXsim + Genetic Algorithm Digital Twin</span>
            <span aria-hidden="true">·</span>
            <span className={isDemoFallback ? 'text-amber-700 font-medium' : 'text-sky-700 font-medium'}>
              {isDemoFallback
                ? 'DEMO DATA FALLBACK'
                : hasGoogleMapsKey
                  ? 'Google Maps Live + OSMnx'
                  : 'OpenStreetMap (OSMnx)'}
            </span>
          </div>

          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            <div
              data-testid="backend-health-status"
              className="flex items-center gap-1.5 sm:gap-2 text-xs whitespace-nowrap"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  health ? 'bg-emerald-500' : healthError ? 'bg-red-500' : 'bg-amber-500'
                }`}
                aria-hidden="true"
              />
              <span className={health ? 'text-emerald-700 font-medium' : healthError ? 'text-red-700 font-medium' : 'text-slate-600'}>
                {health ? (
                  <>
                    <span className="sm:hidden">Connected</span>
                    <span className="hidden sm:inline">
                      {`FastAPI Connected${healthLatencyMs !== null ? ` (${healthLatencyMs}ms)` : ''}`}
                    </span>
                  </>
                ) : healthError ? (
                  <>
                    <span className="sm:hidden">Offline</span>
                    <span className="hidden sm:inline">Backend Offline</span>
                  </>
                ) : (
                  <>
                    <span className="sm:hidden">Checking</span>
                    <span className="hidden sm:inline">Checking Backend...</span>
                  </>
                )}
              </span>
            </div>

            <button
              type="button"
              onClick={handleRefreshAll}
              disabled={isLoadingData || isCheckingHealth}
              aria-label="Refresh dashboard data"
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100 disabled:opacity-60 whitespace-nowrap shrink-0 sm:px-3"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isLoadingData || isCheckingHealth ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              <span>Refresh</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6">
          {dataError && (
            <div className="mb-6 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
              Backend data error: {dataError}. Verify FastAPI is running and click Refresh.
            </div>
          )}

          {activeSection === 'overview' && (
            <div className="space-y-6">
              <div className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs lg:flex-row lg:items-center lg:justify-between">
                <div className="min-w-0 text-slate-700">
                  <span
                    className={`font-semibold ${
                      isDemoFallback ? 'text-amber-700' : 'text-emerald-700'
                    }`}
                  >
                    {isDemoFallback
                      ? 'DEMO DATA FALLBACK:'
                      : 'Godavari Traffic Twin Operational:'}
                  </span>{' '}
                  {overview?.simulation_metrics.note ??
                    'Real OpenStreetMap geometry coupled with UXsim traffic simulation and custom Genetic Algorithm optimization.'}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setActiveSection('simulation')}
                    className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-700 whitespace-nowrap"
                  >
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    Simulate Traffic
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveSection('incidents')}
                    className="inline-flex items-center gap-1.5 rounded-md border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100 whitespace-nowrap"
                  >
                    <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                    Bridge Closures
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveSection('optimizer')}
                    className="inline-flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-100 whitespace-nowrap"
                  >
                    <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
                    GA Optimizer
                  </button>
                </div>
              </div>

              <section aria-label="Network and simulation metrics">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                  <StatCard
                    label="Total Road Network Length"
                    value={
                      overview
                        ? formatMetric(overview.network_metrics.total_road_length_km, 'km')
                        : 'Loading...'
                    }
                    sourceNote={
                      overview
                        ? `${overview.is_sample_data ? 'Demo Data' : 'OSMnx Graph'} · ${overview.network_metrics.segment_count.toLocaleString()} segments`
                        : 'Loading...'
                    }
                    tone="cyan"
                  />
                  <StatCard
                    label="Mapped Bridges"
                    value={
                      overview ? String(overview.network_metrics.mapped_bridges) : 'Loading...'
                    }
                    sourceNote={
                      overview?.gammon_bridge_verified
                        ? 'Gammon Bridge Verified · RCR & Barrage'
                        : 'Godavari crossings'
                    }
                    tone="cyan"
                  />
                  <StatCard
                    label="Junctions"
                    value={overview ? String(overview.network_metrics.junctions) : 'Loading...'}
                    sourceNote="Key interchanges & high-degree nodes"
                    tone="default"
                  />
                  <StatCard
                    label="Active Incidents"
                    value={
                      overview ? String(overview.network_metrics.active_incidents) : 'Loading...'
                    }
                    sourceNote={
                      overview && overview.network_metrics.active_incidents > 0
                        ? 'Restrictions applied in latest run'
                        : 'Baseline open network'
                    }
                    tone={
                      overview && overview.network_metrics.active_incidents > 0
                        ? 'amber'
                        : 'emerald'
                    }
                  />
                  <StatCard
                    label="Simulated Vehicle Count"
                    value={
                      overview
                        ? formatMetric(
                            overview.simulation_metrics.simulated_vehicle_count,
                            'veh'
                          )
                        : 'Loading...'
                    }
                    sourceNote="UXsim · Synthetic demand profile"
                    tone="cyan"
                  />
                  <StatCard
                    label="Average Travel Time"
                    value={
                      overview
                        ? formatMetric(
                            overview.simulation_metrics.avg_travel_time_min,
                            'min'
                          )
                        : 'Loading...'
                    }
                    sourceNote="UXsim mean OD travel duration"
                    tone="default"
                  />
                  <StatCard
                    label="Congestion Level"
                    value={overview ? overview.simulation_metrics.congestion_level : 'Loading...'}
                    sourceNote="Derived from UXsim delay & queue telemetry"
                    tone={
                      overview?.simulation_metrics.congestion_level === 'Free Flow'
                        ? 'emerald'
                        : 'amber'
                    }
                  />
                  <StatCard
                    label="Maximum Queue Length"
                    value={
                      overview
                        ? formatMetric(
                            overview.simulation_metrics.max_queue_length_m,
                            'm'
                          )
                        : 'Loading...'
                    }
                    sourceNote="UXsim congested space-time cells"
                    tone={
                      (overview?.simulation_metrics.max_queue_length_m ?? 0) > 300
                        ? 'amber'
                        : 'emerald'
                    }
                  />
                </div>
              </section>

              <section className="grid gap-6 xl:grid-cols-3" aria-label="Interactive corridor map">
                <div className="xl:col-span-2">
                  {network ? (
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
                      cctvCameras={cctvResults?.cameras ?? []}
                      onSelectSegment={handleSelectSegment}
                      onSelectNode={handleSelectNode}
                    />
                  ) : (
                    <div className="flex h-[510px] items-center justify-center rounded-lg border border-slate-200 bg-white text-sm text-slate-600">
                      Loading Rajamahendravaram road network map...
                    </div>
                  )}
                </div>

                <div className="space-y-6">
                  <ScenarioControlPanel
                    roadFilter={roadFilter}
                    searchQuery={searchQuery}
                    showJunctions={showJunctions}
                    showLabels={showLabels}
                    filteredSummary={filteredSummary}
                    onChangeRoadFilter={setRoadFilter}
                    onChangeSearchQuery={setSearchQuery}
                    onToggleJunctions={() => setShowJunctions((prev) => !prev)}
                    onToggleLabels={() => setShowLabels((prev) => !prev)}
                    onResetFilters={handleResetFilters}
                  />
                  <SegmentInspectorPanel
                    selectedSegment={selectedSegment}
                    selectedNode={selectedNode}
                    manualGammonSegmentId={
                      network?.bridge_verification?.manual_override_segment_id ?? null
                    }
                    isUpdatingVerification={isUpdatingVerification}
                    onClearSelection={handleClearSelection}
                    onVerifyAsGammonBridge={handleVerifyBridge}
                  />
                </div>
              </section>

              <section aria-label="Network capacity chart">
                <RoadCapacityChart data={overview?.road_class_breakdown ?? []} />
              </section>

              <section aria-label="Development progress">
                <DevelopmentProgressPanel progress={progress} />
              </section>
            </div>
          )}

          {activeSection === 'cctv' && (
            <CCTVMonitoringView
              corridor={corridor}
              cctvResults={cctvResults}
              liveSimResult={liveSimResult}
              gaResult={gaResult}
              activeIncidents={activeIncidents}
              useCctvInSimulation={useCctvInSimulation}
              autoRefreshEnabled={autoRefreshCctv}
              autoSimRefreshEnabled={autoSimRefresh}
              isLoadingCctv={isLoadingCctv}
              isSimulating={isSimulating}
              cctvError={cctvError}
              onToggleUseCctv={setUseCctvInSimulation}
              onToggleAutoRefresh={setAutoRefreshCctv}
              onToggleAutoSimRefresh={setAutoSimRefresh}
              onRefreshCctv={() => void loadCctvResults()}
              onUploadFootage={handleUploadCctvFootage}
              onProcessCamera={handleProcessCctvCamera}
              onAutoAlignLine={handleAutoAlignCctvLine}
              onUpdateCameraMapping={handleUpdateCctvMapping}
              onUpdateTimingConfig={handleUpdateCctvTiming}
              onRunSimulationWithCctv={() => void handleRunSimulation()}
            />
          )}

          {activeSection === 'simulation' && (
            <LiveSimulationView
              corridor={corridor}
              simulationResult={liveSimResult}
              activeIncidents={activeIncidents}
              dayType={dayType}
              timePeriod={timePeriod}
              demandScalePct={demandScalePct}
              durationMin={durationMin}
              isSimulating={isSimulating}
              simError={simError}
              onChangeDayType={setDayType}
              onChangeTimePeriod={setTimePeriod}
              onChangeDemandScalePct={setDemandScalePct}
              onChangeDurationMin={setDurationMin}
              onRunSimulation={() => void handleRunSimulation()}
              onProceedToIncidents={() => setActiveSection('incidents')}
              cctvCameras={cctvResults?.cameras ?? []}
              useCctvInSimulation={useCctvInSimulation}
              onToggleUseCctv={setUseCctvInSimulation}
            />
          )}

          {activeSection === 'network' && (
            <RoadNetworkView
              network={network}
              filteredSegments={filteredSegments}
              filteredNodes={filteredNodes}
              roadFilter={roadFilter}
              searchQuery={searchQuery}
              showJunctions={showJunctions}
              showLabels={showLabels}
              selectedSegment={selectedSegment}
              selectedNode={selectedNode}
              highlightedRoute={highlightedRoute}
              isUpdatingVerification={isUpdatingVerification}
              onChangeRoadFilter={setRoadFilter}
              onChangeSearchQuery={setSearchQuery}
              onToggleJunctions={() => setShowJunctions((prev) => !prev)}
              onToggleLabels={() => setShowLabels((prev) => !prev)}
              onResetFilters={handleResetFilters}
              onSelectSegment={handleSelectSegment}
              onSelectNode={handleSelectNode}
              onClearSelection={handleClearSelection}
              onSelectRoute={setHighlightedRoute}
              onVerifyAsGammonBridge={handleVerifyBridge}
            />
          )}

          {activeSection === 'incidents' && (
            <IncidentManagementView
              corridor={corridor}
              activeIncidents={activeIncidents}
              baselineSim={baselineSim}
              incidentSim={incidentSim}
              availability={availability}
              isSimulating={isSimulating}
              onSetIncidents={(incs) => void handleSetIncidents(incs)}
              onSimulateIncidentImpact={(incs) => void handleRunSimulation(incs, true)}
              onProceedToOptimizer={() => setActiveSection('optimizer')}
            />
          )}

          {activeSection === 'optimizer' && (
            <DiversionOptimizerView
              corridor={corridor}
              activeIncidents={activeIncidents}
              gaOptions={gaOptions}
              gaResult={gaResult}
              isOptimizing={isOptimizing}
              optimizerError={optimizerError}
              onChangeGAOptions={setGaOptions}
              onRunOptimizer={() => void handleRunOptimizer()}
              onProceedToComparison={() => setActiveSection('comparison')}
              cctvCameras={cctvResults?.cameras ?? []}
              useCctvInSimulation={useCctvInSimulation}
            />
          )}

          {activeSection === 'comparison' && (
            <ScenarioComparisonView
              comparison={comparison}
              savedScenarios={savedScenarios}
              isComparing={isComparing}
              isSaving={isSavingScenario}
              compareError={compareError}
              onRunComparison={() => void handleRunComparison()}
              onSaveScenario={(n, notes) => void handleSaveScenario(n, notes)}
              onLoadScenario={handleLoadScenario}
              onDeleteScenario={(id) => void handleDeleteScenario(id)}
              onProceedToBriefing={() => setActiveSection('briefing')}
            />
          )}

          {activeSection === 'briefing' && (
            <PoliceBriefingView
              parameters={{
                duration_min: durationMin,
                day_type: dayType,
                time_period: timePeriod,
                demand_scale_pct: demandScalePct,
              }}
              incidents={activeIncidents}
              gaResult={gaResult}
              comparison={comparison}
            />
          )}

          {activeSection === 'settings' && (
            <SettingsView
              health={health}
              healthLatencyMs={healthLatencyMs}
              healthError={healthError}
              isCheckingHealth={isCheckingHealth}
              network={network}
              onRefreshHealth={checkHealth}
            />
          )}
        </main>
      </div>
      </div>
    </div>
  );

  if (hasGoogleMapsKey) {
    return (
      <APIProvider
        apiKey={GOOGLE_MAPS_API_KEY}
        language="en"
        region="IN"
        libraries={['maps', 'marker']}
      >
        {appShell}
      </APIProvider>
    );
  }

  return appShell;
}
