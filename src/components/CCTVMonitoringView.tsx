import React, { useMemo, useState } from 'react';
import {
  Activity,
  AlertCircle,
  Camera,
  CheckCircle2,
  Clock,
  Crosshair,
  Eye,
  Play,
  RefreshCw,
  Sliders,
  Upload,
  Video,
  VideoOff,
} from 'lucide-react';
import type {
  CCTVCameraRecord,
  CCTVCongestionLevel,
  CCTVResultsPayload,
  CCTVTimingConfig,
  CorridorGraphPayload,
  GAOptimizationResult,
  IncidentConfigPayload,
  SimulationResult,
} from '../types/traffic';
import { CorridorSimMap, type HighlightedDiversionOverlay } from './CorridorSimMap';

export interface CCTVMonitoringViewProps {
  corridor: CorridorGraphPayload | null;
  cctvResults: CCTVResultsPayload | null;
  liveSimResult: SimulationResult | null;
  gaResult: GAOptimizationResult | null;
  activeIncidents: IncidentConfigPayload[];
  useCctvInSimulation: boolean;
  autoRefreshEnabled: boolean;
  autoSimRefreshEnabled: boolean;
  isLoadingCctv: boolean;
  isSimulating: boolean;
  cctvError: string | null;
  onToggleUseCctv: (next: boolean) => void;
  onToggleAutoRefresh: (next: boolean) => void;
  onToggleAutoSimRefresh: (next: boolean) => void;
  onRefreshCctv: () => void;
  onUploadFootage: (cameraId: string, file: File) => Promise<void>;
  onProcessCamera: (cameraId: string) => Promise<void>;
  onAutoAlignLine: (cameraId: string) => Promise<void>;
  onUpdateCameraMapping: (
    cameraId: string,
    payload: Record<string, unknown>
  ) => Promise<void>;
  onUpdateTimingConfig: (updates: Partial<CCTVTimingConfig>) => Promise<void>;
  onRunSimulationWithCctv: () => void;
}

const CONGESTION_BADGE_STYLES: Record<CCTVCongestionLevel, string> = {
  Free: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  Moderate: 'border-amber-200 bg-amber-50 text-amber-700',
  High: 'border-orange-200 bg-orange-50 text-orange-700',
  Severe: 'border-red-200 bg-red-50 text-red-700',
  Unavailable: 'border-slate-200 bg-slate-100 text-slate-600',
};

const STATUS_DOT_STYLES: Record<CCTVCameraRecord['status'], string> = {
  idle: 'bg-slate-400',
  uploaded: 'bg-sky-500',
  queued: 'bg-amber-500 animate-pulse',
  processing: 'bg-amber-500 animate-pulse',
  ready: 'bg-emerald-500',
  unavailable: 'bg-red-500',
  error: 'bg-red-500',
};

function formatUtcTimestamp(iso: string | null): string {
  if (!iso) return 'Not available';
  try {
    const dt = new Date(iso);
    return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch {
    return iso;
  }
}

export const CCTVMonitoringView: React.FC<CCTVMonitoringViewProps> = ({
  corridor,
  cctvResults,
  liveSimResult,
  gaResult,
  activeIncidents,
  useCctvInSimulation,
  autoRefreshEnabled,
  autoSimRefreshEnabled,
  isLoadingCctv,
  isSimulating,
  cctvError,
  onToggleUseCctv,
  onToggleAutoRefresh,
  onToggleAutoSimRefresh,
  onRefreshCctv,
  onUploadFootage,
  onProcessCamera,
  onAutoAlignLine,
  onUpdateCameraMapping,
  onUpdateTimingConfig,
  onRunSimulationWithCctv,
}) => {
  const [uploadingCam, setUploadingCam] = useState<string | null>(null);
  const [processingRequestCam, setProcessingRequestCam] = useState<string | null>(null);
  const [aligningCam, setAligningCam] = useState<string | null>(null);
  const [cardErrors, setCardErrors] = useState<Record<string, string | null>>({});
  const [expandedConfigCam, setExpandedConfigCam] = useState<string | null>(null);
  const [showTimingPanel, setShowTimingPanel] = useState(false);
  const [videoCacheBust, setVideoCacheBust] = useState<Record<string, number>>({});
  const [previewModeByCam, setPreviewModeByCam] = useState<Record<string, 'video' | 'annotated'>>({});

  const cameras = cctvResults?.cameras ?? [];
  const timing = cctvResults?.timing_config ?? null;
  const graphLinks = cctvResults?.available_graph_links ?? [];
  const snapshot = cctvResults?.network_snapshot ?? null;

  const closedLinkIds = useMemo(() => {
    if (liveSimResult?.availability.closed_link_ids) {
      return liveSimResult.availability.closed_link_ids;
    }
    const ids: string[] = [];
    for (const inc of activeIncidents) {
      if (inc.incident_type === 'full_closure' && inc.target_type === 'link_id') {
        ids.push(inc.target_id);
      }
    }
    return ids;
  }, [liveSimResult, activeIncidents]);

  const diversionOverlays: HighlightedDiversionOverlay[] = useMemo(() => {
    if (!gaResult) return [];
    const items: HighlightedDiversionOverlay[] = [];
    const palette = ['#10B981', '#F59E0B', '#38BDF8'];
    let idx = 0;
    for (const od of gaResult.best_plan.od_allocations) {
      for (const r of od.routes) {
        if (r.share_pct >= 15) {
          items.push({
            id: r.route_id,
            label: `${od.od_id}: ${r.bridges_crossed}`,
            sharePct: r.share_pct,
            coordinates: r.coordinates,
            color: palette[idx % palette.length],
          });
          idx += 1;
        }
      }
    }
    return items.slice(0, 6);
  }, [gaResult]);

  const handleFileChange = async (cameraId: string, file: File | null) => {
    if (!file) return;
    setUploadingCam(cameraId);
    setCardErrors((prev) => ({ ...prev, [cameraId]: null }));
    try {
      await onUploadFootage(cameraId, file);
      setVideoCacheBust((prev) => ({ ...prev, [cameraId]: Date.now() }));
    } catch (err) {
      setCardErrors((prev) => ({
        ...prev,
        [cameraId]: err instanceof Error ? err.message : 'Upload failed',
      }));
    } finally {
      setUploadingCam(null);
    }
  };

  const handleTriggerProcess = async (cameraId: string) => {
    setProcessingRequestCam(cameraId);
    setCardErrors((prev) => ({ ...prev, [cameraId]: null }));
    try {
      await onProcessCamera(cameraId);
    } catch (err) {
      setCardErrors((prev) => ({
        ...prev,
        [cameraId]: err instanceof Error ? err.message : 'Processing failed to start',
      }));
    } finally {
      setProcessingRequestCam(null);
    }
  };

  const handleAutoAlign = async (cameraId: string) => {
    setAligningCam(cameraId);
    setCardErrors((prev) => ({ ...prev, [cameraId]: null }));
    try {
      await onAutoAlignLine(cameraId);
    } catch (err) {
      setCardErrors((prev) => ({
        ...prev,
        [cameraId]: err instanceof Error ? err.message : 'Auto-align failed',
      }));
    } finally {
      setAligningCam(null);
    }
  };

  const activeObservedCount = snapshot?.active_observed_links ?? 0;

  return (
    <div className="space-y-6">
      {/* Top Control & Integration Bar */}
      <div className="rounded-lg border border-slate-200 bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
          <div>
            <h2 className="font-display text-sm font-semibold text-slate-900">
              CCTV Vehicle Detection, Tracking &amp; Corridor Traffic Analytics
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Pretrained Ultralytics YOLO + ByteTrack unique line-crossing analytics mapped to actual
              Rajamahendravaram NetworkX directed links. Analytics refresh every{' '}
              {timing?.dashboard_refresh_sec ?? 10}s over a rolling {timing?.congestion_window_sec ?? 60}s window.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onRefreshCctv}
              disabled={isLoadingCctv}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isLoadingCctv ? 'animate-spin' : ''}`} aria-hidden="true" />
              Refresh Analytics
            </button>
            <button
              type="button"
              onClick={() => setShowTimingPanel((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              <Sliders className="h-3.5 w-3.5" aria-hidden="true" />
              Timing Schedule
            </button>
            <button
              type="button"
              onClick={onRunSimulationWithCctv}
              disabled={isSimulating}
              className="inline-flex items-center gap-1.5 rounded-md bg-sky-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-sky-700 disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {isSimulating ? 'Running UXsim...' : 'Run Simulation Snapshot'}
            </button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-4 text-xs">
          <div className="flex flex-wrap items-center gap-5">
            <label className="inline-flex cursor-pointer items-center gap-2 text-slate-800">
              <input
                type="checkbox"
                checked={useCctvInSimulation}
                onChange={(e) => onToggleUseCctv(e.target.checked)}
                className="rounded border-slate-300 bg-white accent-sky-600"
              />
              <span>Feed Fresh CCTV Observations into UXsim &amp; GA</span>
            </label>

            <label className="inline-flex cursor-pointer items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={autoRefreshEnabled}
                onChange={(e) => onToggleAutoRefresh(e.target.checked)}
                className="rounded border-slate-300 bg-white accent-emerald-600"
              />
              <span>Dashboard Poll ({timing?.dashboard_refresh_sec ?? 10}s)</span>
            </label>

            <label className="inline-flex cursor-pointer items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={autoSimRefreshEnabled}
                onChange={(e) => onToggleAutoSimRefresh(e.target.checked)}
                className="rounded border-slate-300 bg-white accent-amber-600"
              />
              <span>Auto-Sync Main Simulation ({timing?.main_simulation_interval_sec ?? 60}s)</span>
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
            {timing && (
              <div className="inline-flex items-center gap-1 rounded border border-slate-300 bg-slate-50 px-2 py-0.5 text-slate-700">
                <span className="font-sans text-[10px] text-slate-600">YOLO Rate:</span>
                {[1, 2, 3, 5].map((fpsVal) => (
                  <button
                    key={fpsVal}
                    type="button"
                    onClick={() => void onUpdateTimingConfig({ yolo_inference_fps: fpsVal })}
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold transition-colors ${
                      Math.abs(timing.yolo_inference_fps - fpsVal) < 0.1
                        ? 'bg-sky-600 text-white'
                        : 'text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    {fpsVal}fps
                  </button>
                ))}
              </div>
            )}
            <span
              className={`rounded border px-2 py-0.5 ${
                activeObservedCount > 0 && useCctvInSimulation
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                  : 'border-slate-200 bg-slate-100 text-slate-700'
              }`}
            >
              ACTIVE DATA SOURCE:{' '}
              {activeObservedCount > 0 && useCctvInSimulation
                ? `CCTV_MEASURED (${activeObservedCount} link${activeObservedCount === 1 ? '' : 's'}) -> OD_ESTIMATED + SYNTHETIC_FALLBACK`
                : 'SYNTHETIC_FALLBACK'}
            </span>
            {snapshot?.overlap_deduplicated && (
              <span className="rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-amber-700">
                Overlapping corridor deduplicated
              </span>
            )}
          </div>
        </div>

        {showTimingPanel && timing && (
          <div className="mt-4 grid grid-cols-1 gap-3 rounded-md border border-slate-200 bg-slate-50 p-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <label className="space-y-1">
              <span className="text-slate-600">YOLO Inference FPS</span>
              <input
                type="number"
                step={0.5}
                min={0.5}
                max={10}
                defaultValue={timing.yolo_inference_fps}
                onBlur={(e) =>
                  void onUpdateTimingConfig({ yolo_inference_fps: Number(e.target.value) })
                }
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-slate-900"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-600">Analytics Update (sec)</span>
              <input
                type="number"
                min={5}
                max={60}
                defaultValue={timing.analytics_interval_sec}
                onBlur={(e) =>
                  void onUpdateTimingConfig({ analytics_interval_sec: Number(e.target.value) })
                }
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-slate-900"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-600">Congestion Rolling Window (sec)</span>
              <input
                type="number"
                min={30}
                max={300}
                defaultValue={timing.congestion_window_sec}
                onBlur={(e) =>
                  void onUpdateTimingConfig({ congestion_window_sec: Number(e.target.value) })
                }
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-slate-900"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-600">Main Simulation Interval (sec)</span>
              <input
                type="number"
                min={30}
                max={600}
                defaultValue={timing.main_simulation_interval_sec}
                onBlur={(e) =>
                  void onUpdateTimingConfig({
                    main_simulation_interval_sec: Number(e.target.value),
                  })
                }
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-slate-900"
              />
            </label>
            <div className="sm:col-span-2 lg:col-span-4 text-[11px] text-slate-600">
              GA optimization cadence: every {timing.ga_optimization_min_interval_sec}–
              {timing.ga_optimization_max_interval_sec}s (never executed every 10s). Historical summary
              aggregation: every {Math.round(timing.historical_summary_interval_sec / 60)} min.
              Staleness cutoff: {timing.stale_threshold_sec}s.
            </div>
          </div>
        )}

        {cctvError && (
          <div className="mt-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
            CCTV Service Error: {cctvError}
          </div>
        )}
      </div>

      {/* Three Independent Camera Monitoring Cards */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        {cameras.map((cam) => {
          const analytics = cam.latest_analytics;
          const congestion: CCTVCongestionLevel = analytics?.congestion_level ?? 'Unavailable';
          const clsCounts = analytics?.vehicle_classification_window;
          const cumCounts = analytics?.vehicle_classification_cumulative;
          const cardErr = cardErrors[cam.camera_id] || cam.error_message || cam.mapping_error;
          const isBusy =
            cam.status === 'processing' ||
            cam.status === 'queued' ||
            processingRequestCam === cam.camera_id;
          const isUploading = uploadingCam === cam.camera_id;
          const previewUrl = cam.video_preview_url
            ? `${cam.video_preview_url}?v=${videoCacheBust[cam.camera_id] ?? 1}`
            : null;

          return (
            <div
              key={cam.camera_id}
              data-testid={`cctv-card-${cam.camera_id}`}
              className="flex flex-col rounded-lg border border-slate-200 bg-white overflow-hidden"
            >
              {/* Card Header */}
              <div className="flex items-start justify-between gap-2 border-b border-slate-200 px-4 py-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <Camera className="h-4 w-4 shrink-0 text-sky-600" aria-hidden="true" />
                    <h3 className="font-display truncate text-sm font-semibold text-slate-900">
                      {cam.camera_name}
                    </h3>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-600">
                    <span className="font-mono text-sky-700">{cam.link_id}</span>
                    <span>·</span>
                    <span className="truncate">{cam.traffic_direction.replace(/_/g, ' ')}</span>
                  </div>
                </div>
                <span
                  className={`shrink-0 rounded border px-2 py-0.5 text-[11px] font-semibold ${CONGESTION_BADGE_STYLES[congestion]}`}
                >
                  {congestion}
                </span>
              </div>

              {/* Video Preview / YOLO Detection Snapshot Area */}
              <div className="relative bg-slate-100 border-b border-slate-200">
                {previewUrl ? (
                  <div className="relative aspect-video w-full bg-black">
                    {(previewModeByCam[cam.camera_id] ??
                      (cam.annotated_preview_url ? 'annotated' : 'video')) === 'annotated' &&
                    cam.annotated_preview_url ? (
                      <img
                        src={cam.annotated_preview_url}
                        alt={`YOLO + ByteTrack vehicle detections on ${cam.camera_name}`}
                        className="h-full w-full object-contain"
                      />
                    ) : (
                      <>
                        <video
                          key={previewUrl}
                          src={previewUrl}
                          controls
                          muted
                          playsInline
                          className="h-full w-full object-contain"
                        />
                        {/* Visual virtual counting-line overlay */}
                        <svg
                          viewBox="0 0 100 100"
                          preserveAspectRatio="none"
                          className="pointer-events-none absolute inset-0 h-full w-full"
                          aria-hidden="true"
                        >
                          <line
                            x1={cam.counting_line.x1 * 100}
                            y1={cam.counting_line.y1 * 100}
                            x2={cam.counting_line.x2 * 100}
                            y2={cam.counting_line.y2 * 100}
                            stroke="#FACC15"
                            strokeWidth="1.2"
                            strokeDasharray="3 2"
                          />
                          <circle
                            cx={cam.counting_line.x1 * 100}
                            cy={cam.counting_line.y1 * 100}
                            r="1.6"
                            fill="#FACC15"
                          />
                          <circle
                            cx={cam.counting_line.x2 * 100}
                            cy={cam.counting_line.y2 * 100}
                            r="1.6"
                            fill="#FACC15"
                          />
                        </svg>
                      </>
                    )}
                    <div className="pointer-events-none absolute top-2 left-2 rounded bg-slate-950/80 px-2 py-0.5 font-mono text-[10px] text-slate-200 border border-slate-700/80">
                      {cam.uploaded_filename ?? `${cam.camera_id}.mp4`}
                      {cam.video_metadata
                        ? ` · ${cam.video_metadata.duration_sec}s @ ${cam.video_metadata.fps}fps`
                        : ''}
                    </div>
                    {cam.annotated_preview_url && (
                      <div className="absolute top-2 right-2 inline-flex overflow-hidden rounded border border-slate-700 bg-slate-950/90 text-[10px] font-medium">
                        <button
                          type="button"
                          onClick={() =>
                            setPreviewModeByCam((prev) => ({
                              ...prev,
                              [cam.camera_id]: 'annotated',
                            }))
                          }
                          className={`inline-flex items-center gap-1 px-2 py-0.5 ${
                            (previewModeByCam[cam.camera_id] ?? 'annotated') === 'annotated'
                              ? 'bg-emerald-500 text-slate-950 font-semibold'
                              : 'text-slate-300 hover:bg-slate-800'
                          }`}
                        >
                          <Eye className="h-3 w-3" aria-hidden="true" />
                          YOLO Boxes
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setPreviewModeByCam((prev) => ({
                              ...prev,
                              [cam.camera_id]: 'video',
                            }))
                          }
                          className={`px-2 py-0.5 border-l border-slate-700 ${
                            (previewModeByCam[cam.camera_id] ?? 'annotated') === 'video'
                              ? 'bg-sky-500 text-slate-950 font-semibold'
                              : 'text-slate-300 hover:bg-slate-800'
                          }`}
                        >
                          Video
                        </button>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="flex aspect-video w-full flex-col items-center justify-center gap-2 px-4 text-center text-xs text-slate-600">
                    {cam.status === 'unavailable' ? (
                      <>
                        <VideoOff className="h-7 w-7 text-red-500" aria-hidden="true" />
                        <span className="text-red-700 font-medium">Camera Unavailable</span>
                      </>
                    ) : (
                      <>
                        <Video className="h-7 w-7 text-slate-400" aria-hidden="true" />
                        <span className="font-medium text-slate-700">No MP4 footage uploaded yet</span>
                        <span className="text-[11px] text-slate-500">
                          Upload an MP4 clip — YOLO + ByteTrack auto-aligns to the road and starts immediately
                        </span>
                      </>
                    )}
                  </div>
                )}
              </div>

              {/* Status + Upload / Process Controls */}
              <div className="space-y-3 p-4 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`h-2 w-2 rounded-full ${STATUS_DOT_STYLES[cam.status]}`}
                      aria-hidden="true"
                    />
                    <span className="font-medium capitalize text-slate-800">
                      {cam.status}
                      {cam.status === 'processing' ? ` (${cam.processing_progress_pct}%)` : ''}
                    </span>
                    {cam.is_stale && (
                      <span className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[10px] text-amber-800">
                        STALE
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1 font-mono text-[11px] text-slate-500">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    <span>{formatUtcTimestamp(cam.last_processed_utc)}</span>
                  </div>
                </div>

                {cam.status === 'processing' && (
                  <div className="h-1.5 w-full overflow-hidden rounded bg-slate-200">
                    <div
                      className="h-full bg-sky-600 transition-all"
                      style={{ width: `${Math.min(100, Math.max(4, cam.processing_progress_pct))}%` }}
                    />
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2">
                  <label className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-100">
                    <Upload className="h-3.5 w-3.5 text-sky-600" aria-hidden="true" />
                    <span>{isUploading ? 'Uploading...' : 'Upload MP4'}</span>
                    <input
                      type="file"
                      accept="video/mp4,.mp4,.mov,.avi,.mkv"
                      disabled={isUploading || isBusy}
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0] ?? null;
                        void handleFileChange(cam.camera_id, f);
                        e.currentTarget.value = '';
                      }}
                    />
                  </label>

                  <button
                    type="button"
                    disabled={!cam.has_video || isBusy || isUploading || cam.status === 'unavailable'}
                    onClick={() => void handleTriggerProcess(cam.camera_id)}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700 disabled:opacity-45"
                  >
                    <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{isBusy ? 'Processing...' : 'Run YOLO + Track'}</span>
                  </button>
                </div>

                {cardErr && (
                  <div className="flex items-start gap-2 rounded border border-red-200 bg-red-50 px-2.5 py-2 text-[11px] text-red-700">
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" aria-hidden="true" />
                    <span>{cardErr}</span>
                  </div>
                )}

                {cam.last_processing_summary &&
                  cam.last_processing_summary.unique_tracks_seen > 0 &&
                  cam.last_processing_summary.unique_crossings === 0 && (
                    <div className="flex items-start justify-between gap-2 rounded border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] text-amber-900">
                      <span>
                        YOLO tracked {cam.last_processing_summary.unique_tracks_seen} vehicles, but 0
                        crossed the current counting line. Align the line to the road or raise YOLO
                        rate to 3fps.
                      </span>
                      <button
                        type="button"
                        disabled={aligningCam === cam.camera_id || isBusy}
                        onClick={() => void handleAutoAlign(cam.camera_id)}
                        className="shrink-0 rounded bg-amber-600 px-2 py-1 text-[10px] font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
                      >
                        Auto-Align
                      </button>
                    </div>
                  )}

                {/* Traffic Analytics Metrics Grid */}
                <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50 p-3 font-mono tabular-nums">
                  <div>
                    <div className="font-sans text-[10px] uppercase tracking-wider text-slate-500">
                      Unique Crossings (60s)
                    </div>
                    <div className="mt-0.5 text-sm font-semibold text-slate-900">
                      {analytics?.unique_crossings_window !== null &&
                      analytics?.unique_crossings_window !== undefined
                        ? `${analytics.unique_crossings_window} veh`
                        : 'Not available'}
                    </div>
                    {cam.last_processing_summary && (
                      <div className="font-sans text-[10px] text-slate-500">
                        Tracked: {cam.last_processing_summary.unique_tracks_seen} · Peak/frame:{' '}
                        {cam.last_processing_summary.max_detections_in_frame ?? '—'}
                      </div>
                    )}
                  </div>

                  <div>
                    <div className="font-sans text-[10px] uppercase tracking-wider text-slate-500">
                      Traffic Flow
                    </div>
                    <div className="mt-0.5 text-sm font-semibold text-sky-700">
                      {analytics?.vehicles_per_min !== null &&
                      analytics?.vehicles_per_min !== undefined
                        ? `${analytics.vehicles_per_min} veh/min`
                        : 'Not available'}
                    </div>
                  </div>

                  <div className="col-span-2 border-t border-slate-200 pt-2">
                    <div className="flex items-center justify-between">
                      <span className="font-sans text-[10px] uppercase tracking-wider text-slate-500">
                        Est. Hourly Rate (60s × 60)
                      </span>
                      <span className="text-sm font-semibold text-emerald-700">
                        {analytics?.estimated_hourly_flow !== null &&
                        analytics?.estimated_hourly_flow !== undefined
                          ? `${analytics.estimated_hourly_flow.toLocaleString()} veh/hr`
                          : 'Not available'}
                      </span>
                    </div>
                    <div className="mt-0.5 font-sans text-[10px] text-slate-500">
                      Extrapolated rate (not an actual 1-hour count) · Link cap:{' '}
                      {cam.road_capacity_veh_hr?.toLocaleString() ?? 'N/A'} veh/hr
                    </div>
                  </div>

                  <div className="border-t border-slate-200 pt-2">
                    <div className="font-sans text-[10px] text-slate-500">V/C Ratio</div>
                    <div className="text-xs font-semibold text-slate-900">
                      {analytics?.vc_ratio !== null && analytics?.vc_ratio !== undefined
                        ? analytics.vc_ratio.toFixed(2)
                        : 'Not available'}
                    </div>
                  </div>

                  <div className="border-t border-slate-200 pt-2">
                    <div className="font-sans text-[10px] text-slate-500">Road Occupancy (ROI)</div>
                    <div className="text-xs font-semibold text-slate-900">
                      {analytics?.road_occupancy_pct !== null &&
                      analytics?.road_occupancy_pct !== undefined
                        ? `${analytics.road_occupancy_pct}%`
                        : 'Not available'}
                    </div>
                  </div>

                  <div>
                    <div className="font-sans text-[10px] text-slate-500">Calibrated Speed</div>
                    <div className="text-xs font-semibold text-slate-900">
                      {analytics?.speed_kmh !== null && analytics?.speed_kmh !== undefined
                        ? `${analytics.speed_kmh} km/h`
                        : 'Not available'}
                    </div>
                  </div>

                  <div>
                    <div className="font-sans text-[10px] text-slate-500">Queue Estimate</div>
                    <div className="text-xs font-semibold text-slate-900">
                      {analytics?.queue_length_m !== null && analytics?.queue_length_m !== undefined
                        ? `${analytics.queue_length_m} m`
                        : 'Not available'}
                    </div>
                  </div>
                </div>

                {/* Vehicle Classification Breakdown */}
                <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2">
                  <div className="flex items-center justify-between text-[11px] text-slate-600">
                    <span>Vehicle Classification (COCO 1,2,3,5,7)</span>
                    <span className="font-mono text-[10px] text-slate-500">60s / Total</span>
                  </div>
                  <div className="mt-1.5 grid grid-cols-5 gap-1.5 text-center font-mono text-[11px] tabular-nums">
                    {(
                      [
                        ['Car', 'car'],
                        ['Moto', 'motorcycle'],
                        ['Bus', 'bus'],
                        ['Truck', 'truck'],
                        ['Bike', 'bicycle'],
                      ] as const
                    ).map(([label, key]) => (
                      <div
                        key={key}
                        className="rounded border border-slate-200 bg-white py-1"
                      >
                        <div className="font-sans text-[10px] text-slate-500">{label}</div>
                        <div className="font-semibold text-slate-900">
                          {clsCounts ? clsCounts[key] : '—'}
                        </div>
                        {cumCounts && (
                          <div className="text-[9px] text-slate-500">{cumCounts[key]}</div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>

                {/* Mapping & Calibration Toggle */}
                <div className="border-t border-slate-200 pt-2">
                  <div className="flex items-center justify-between">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedConfigCam((prev) =>
                          prev === cam.camera_id ? null : cam.camera_id
                        )
                      }
                      className="text-[11px] font-medium text-sky-700 hover:text-sky-800"
                    >
                      {expandedConfigCam === cam.camera_id
                        ? 'Hide Link Mapping & Calibration'
                        : 'Configure Link Mapping & Line'}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void onUpdateCameraMapping(cam.camera_id, {
                          unavailable: cam.status !== 'unavailable',
                        })
                      }
                      className="text-[11px] text-slate-500 hover:text-slate-900"
                    >
                      {cam.status === 'unavailable' ? 'Mark Available' : 'Mark Unavailable'}
                    </button>
                  </div>

                  {expandedConfigCam === cam.camera_id && (
                    <div className="mt-2.5 space-y-2 rounded border border-slate-200 bg-slate-50 p-3 text-[11px]">
                      <label className="block space-y-1">
                        <span className="text-slate-600">
                          Mapped NetworkX Directed Link (Actual Graph ID)
                        </span>
                        <select
                          value={cam.link_id}
                          onChange={(e) =>
                            void onUpdateCameraMapping(cam.camera_id, {
                              link_id: e.target.value,
                            })
                          }
                          className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono text-[11px] text-slate-900"
                        >
                          {graphLinks.map((lnk) => (
                            <option key={lnk.id} value={lnk.id}>
                              {lnk.id} — {lnk.name} ({lnk.capacity_veh_hr} veh/hr)
                            </option>
                          ))}
                        </select>
                      </label>

                      <div className="space-y-2 pt-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-slate-600">
                            Counting Line ({Math.round(cam.counting_line.x1 * 100)}%,
                            {Math.round(cam.counting_line.y1 * 100)}% →{' '}
                            {Math.round(cam.counting_line.x2 * 100)}%,
                            {Math.round(cam.counting_line.y2 * 100)}%)
                            {cam.counting_line_auto_aligned ? ' · Auto-aligned' : ''}
                          </span>
                          <button
                            type="button"
                            disabled={!cam.has_video || aligningCam === cam.camera_id || isBusy}
                            onClick={() => void handleAutoAlign(cam.camera_id)}
                            className="inline-flex items-center gap-1 rounded border border-sky-200 bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-700 hover:bg-sky-100 disabled:opacity-45"
                          >
                            <Crosshair className="h-3 w-3" aria-hidden="true" />
                            {aligningCam === cam.camera_id ? 'Aligning...' : 'Auto-Align to Road'}
                          </button>
                        </div>

                        <div className="flex flex-wrap gap-1.5">
                          {(
                            [
                              ['Horizontal Mid', { x1: 0.1, y1: 0.55, x2: 0.9, y2: 0.55 }],
                              ['Horizontal Lower', { x1: 0.1, y1: 0.78, x2: 0.9, y2: 0.78 }],
                              ['Vertical Center', { x1: 0.5, y1: 0.25, x2: 0.5, y2: 0.95 }],
                            ] as const
                          ).map(([label, coords]) => (
                            <button
                              key={label}
                              type="button"
                              onClick={() =>
                                void onUpdateCameraMapping(cam.camera_id, {
                                  counting_line: {
                                    ...cam.counting_line,
                                    ...coords,
                                  },
                                })
                              }
                              className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[10px] text-slate-700 hover:bg-slate-100"
                            >
                              {label}
                            </button>
                          ))}
                        </div>

                        <label className="block space-y-1">
                          <span className="text-slate-600">
                            Horizontal Line Height Y ({Math.round(cam.counting_line.y1 * 100)}%)
                          </span>
                          <input
                            type="range"
                            min={0.15}
                            max={0.95}
                            step={0.02}
                            value={cam.counting_line.y1}
                            onChange={(e) => {
                              const y = Number(e.target.value);
                              void onUpdateCameraMapping(cam.camera_id, {
                                counting_line: {
                                  ...cam.counting_line,
                                  x1: 0.1,
                                  x2: 0.9,
                                  y1: y,
                                  y2: y,
                                },
                              });
                            }}
                            className="w-full accent-sky-600"
                          />
                        </label>
                      </div>

                      <div className="flex items-center justify-between pt-1 text-slate-600">
                        <span>
                          Calibration: ROI {cam.roi_calibrated ? 'Active' : 'Uncalibrated'} ·
                          Geometry {cam.geometry_calibration.calibrated ? 'Calibrated' : 'Uncalibrated'}
                        </span>
                        {cam.mapping_valid && (
                          <span className="inline-flex items-center gap-1 text-emerald-700">
                            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                            Graph Verified
                          </span>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Corridor Map with CCTV Camera Markers & Monitored Link Congestion */}
      <CorridorSimMap
        title="CCTV Monitored Corridor Map & NetworkX Link Associations"
        subtitle="Displays the three CCTV camera markers on their mapped NetworkX directed links, congestion status, active closures, and GA diversion routes"
        corridor={corridor}
        linkMetrics={liveSimResult?.link_metrics ?? []}
        closedLinkIds={closedLinkIds}
        diversionRoutes={diversionOverlays}
        cctvCameras={cameras}
        heightClass="h-[460px]"
      />
    </div>
  );
};
