"""CCTV orchestration service: camera mapping, secure MP4 uploads, background processing,
rolling 10-second analytics, staleness/error handling, and deduplicated NetworkX link snapshots.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time
from typing import Any

from backend.corridor_network import get_corridor_graph
from backend.traffic_analytics import (
    CameraAnalyticsState,
    CrossingObservation,
    FrameMetricSample,
    TimingConfig,
)
from backend.vision_service import (
    ALLOWED_VIDEO_EXTENSIONS,
    CountingLineConfig,
    FrameVisionTelemetry,
    GeometryCalibrationConfig,
    VisionProcessingError,
    auto_align_counting_line,
    create_video_source,
    process_video_source,
    validate_video_file,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
MAPPING_PATH = DATA_DIR / "cctv_mapping.json"
STATE_PATH = DATA_DIR / "cctv_state.json"
UPLOAD_DIR = DATA_DIR / "cctv_uploads"
MAX_UPLOAD_BYTES = 150 * 1024 * 1024  # 150 MB safety cap


class CCTVConfigError(ValueError):
    """Raised when camera ID, link ID mapping, or uploaded video configuration is invalid."""


@dataclass
class CameraRuntimeRecord:
    camera_id: str
    camera_name: str
    route_name: str
    link_id: str
    traffic_direction: str
    source_type: str = "mp4"
    source_uri: str | None = None
    counting_line: CountingLineConfig = field(default_factory=CountingLineConfig)
    roi_polygon: list[list[float]] | None = None
    geometry_calibration: GeometryCalibrationConfig = field(default_factory=GeometryCalibrationConfig)

    # Link metadata resolved strictly from NetworkX corridor graph
    mapping_valid: bool = False
    mapping_error: str | None = None
    link_name: str | None = None
    corridor_pair: str | None = None
    bridge_group: str | None = None
    road_capacity_veh_hr: float | None = None
    link_free_flow_speed_kmh: float | None = None
    map_lat: float | None = None
    map_lng: float | None = None

    # Processing & runtime status
    status: str = "idle"  # idle | uploaded | queued | processing | ready | unavailable | error
    error_message: str | None = None
    uploaded_filename: str | None = None
    video_metadata: dict[str, Any] | None = None
    processing_progress_pct: float = 0.0
    processed_frames: int = 0
    last_processed_utc: str | None = None
    last_processed_epoch: float | None = None
    last_processing_summary: dict[str, Any] | None = None
    annotated_snapshot_path: str | None = None
    counting_line_user_customized: bool = False
    counting_line_auto_aligned: bool = False

    analytics: CameraAnalyticsState = field(init=False)

    def __post_init__(self) -> None:
        self.analytics = CameraAnalyticsState(camera_id=self.camera_id)


def _midpoint_from_coordinates(coords: list[list[float]]) -> tuple[float | None, float | None]:
    if not coords:
        return None, None
    mid = coords[len(coords) // 2]
    if len(mid) >= 2:
        return round(float(mid[0]), 6), round(float(mid[1]), 6)
    return None, None


class CCTVService:
    """Thread-safe manager for the three CCTV sources, background workers, and NetworkX link mapping."""

    def __init__(self, mapping_path: Path = MAPPING_PATH, upload_dir: Path = UPLOAD_DIR) -> None:
        self._mapping_path = mapping_path
        self._upload_dir = upload_dir.resolve()
        self._upload_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="cctv-worker")
        self._futures: dict[str, Future[Any]] = {}
        self._stop_events: dict[str, threading.Event] = {}

        self.timing = TimingConfig()
        self._cameras: dict[str, CameraRuntimeRecord] = {}
        self._last_ga_trigger_epoch: float | None = None
        self._last_major_change_utc: str | None = None

        self._state_path = mapping_path.parent / "cctv_state.json"
        self._load_configuration()
        self._restore_runtime_state()

    def _corridor_link_lookup(self) -> dict[str, dict[str, Any]]:
        corridor = get_corridor_graph()
        return {link["id"]: link for link in corridor.get("links", [])}

    def _bind_camera_to_graph_link(
        self,
        cam: CameraRuntimeRecord,
        link_lookup: dict[str, dict[str, Any]],
    ) -> None:
        link = link_lookup.get(cam.link_id)
        if link is None:
            cam.mapping_valid = False
            cam.mapping_error = f"Invalid road-link ID '{cam.link_id}': not found in corridor NetworkX graph."
            cam.link_name = None
            cam.corridor_pair = None
            cam.bridge_group = None
            cam.road_capacity_veh_hr = None
            cam.link_free_flow_speed_kmh = None
            cam.map_lat = None
            cam.map_lng = None
            return

        cam.mapping_valid = True
        cam.mapping_error = None
        cam.link_name = str(link["name"])
        cam.corridor_pair = str(link.get("corridor_pair") or "")
        cam.bridge_group = link.get("bridge_group")
        cam.road_capacity_veh_hr = float(link["capacity_veh_hr"])
        cam.link_free_flow_speed_kmh = float(link["free_flow_speed_kmh"])
        cam.traffic_direction = str(link.get("direction") or cam.traffic_direction)
        lat, lng = _midpoint_from_coordinates(link.get("coordinates") or [])
        cam.map_lat = lat
        cam.map_lng = lng

    def _load_configuration(self) -> None:
        if not self._mapping_path.exists():
            raise CCTVConfigError(f"Missing CCTV mapping file: {self._mapping_path}")
        with open(self._mapping_path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)

        t_raw = raw.get("timing_config") or {}
        self.timing = TimingConfig(
            video_reading_mode=str(t_raw.get("video_reading_mode", "continuous")),
            yolo_inference_fps=float(t_raw.get("yolo_inference_fps", 1.0)),
            analytics_interval_sec=int(t_raw.get("analytics_interval_sec", 10)),
            congestion_window_sec=int(t_raw.get("congestion_window_sec", 60)),
            dashboard_refresh_sec=int(t_raw.get("dashboard_refresh_sec", 10)),
            main_simulation_interval_sec=int(t_raw.get("main_simulation_interval_sec", 60)),
            ga_optimization_min_interval_sec=int(t_raw.get("ga_optimization_min_interval_sec", 60)),
            ga_optimization_max_interval_sec=int(t_raw.get("ga_optimization_max_interval_sec", 300)),
            historical_summary_interval_sec=int(t_raw.get("historical_summary_interval_sec", 900)),
            stale_threshold_sec=int(t_raw.get("stale_threshold_sec", 180)),
        )

        link_lookup = self._corridor_link_lookup()
        self._cameras.clear()

        for item in raw.get("cameras", []):
            cl_raw = item.get("counting_line") or {}
            gc_raw = item.get("geometry_calibration") or {}
            cam = CameraRuntimeRecord(
                camera_id=str(item["camera_id"]),
                camera_name=str(item["camera_name"]),
                route_name=str(item["route_name"]),
                link_id=str(item["link_id"]),
                traffic_direction=str(item.get("traffic_direction", "eastbound_or_forward")),
                source_type=str(item.get("source_type", "mp4")),
                source_uri=item.get("source_uri"),
                counting_line=CountingLineConfig(
                    x1=float(cl_raw.get("x1", 0.15)),
                    y1=float(cl_raw.get("y1", 0.60)),
                    x2=float(cl_raw.get("x2", 0.85)),
                    y2=float(cl_raw.get("y2", 0.60)),
                    direction=str(cl_raw.get("direction", "any")),
                ),
                roi_polygon=item.get("roi_polygon"),
                geometry_calibration=GeometryCalibrationConfig(
                    calibrated=bool(gc_raw.get("calibrated", False)),
                    meters_per_pixel=(
                        float(gc_raw["meters_per_pixel"])
                        if gc_raw.get("meters_per_pixel") is not None
                        else None
                    ),
                    calibrated_free_flow_speed_kmh=(
                        float(gc_raw["calibrated_free_flow_speed_kmh"])
                        if gc_raw.get("calibrated_free_flow_speed_kmh") is not None
                        else None
                    ),
                    queue_zone_length_m=(
                        float(gc_raw["queue_zone_length_m"])
                        if gc_raw.get("queue_zone_length_m") is not None
                        else None
                    ),
                ),
            )
            cam.analytics = CameraAnalyticsState(
                camera_id=cam.camera_id,
                window_sec=self.timing.congestion_window_sec,
                history_interval_sec=self.timing.historical_summary_interval_sec,
            )
            self._bind_camera_to_graph_link(cam, link_lookup)

            # Re-attach existing uploaded MP4 if present on disk inside confined upload dir
            canonical = (self._upload_dir / f"{cam.camera_id}.mp4").resolve()
            if canonical.is_relative_to(self._upload_dir) and canonical.exists() and canonical.stat().st_size > 0:
                try:
                    cam.video_metadata = validate_video_file(canonical)
                    cam.source_uri = str(canonical)
                    cam.uploaded_filename = canonical.name
                    cam.status = "uploaded"
                except VisionProcessingError:
                    cam.source_uri = None
                    cam.status = "idle"

            self._cameras[cam.camera_id] = cam

    def _persist_runtime_state(self) -> None:
        state_payload: dict[str, Any] = {"cameras": {}}
        for cid, cam in self._cameras.items():
            if cam.status == "ready" and cam.analytics.latest_snapshot is not None:
                state_payload["cameras"][cid] = {
                    "status": cam.status,
                    "processed_frames": cam.processed_frames,
                    "processing_progress_pct": cam.processing_progress_pct,
                    "last_processed_utc": cam.last_processed_utc,
                    "last_processed_epoch": cam.last_processed_epoch,
                    "last_processing_summary": cam.last_processing_summary,
                    "annotated_snapshot_path": cam.annotated_snapshot_path,
                    "counting_line_auto_aligned": cam.counting_line_auto_aligned,
                    "latest_snapshot": cam.analytics.latest_snapshot,
                    "historical_summaries": cam.analytics.historical_summaries[-12:],
                }
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._state_path, "w", encoding="utf-8") as fh:
                json.dump(state_payload, fh, indent=2)
        except OSError:
            pass

    def _restore_runtime_state(self) -> None:
        if not self._state_path.exists():
            return
        try:
            with open(self._state_path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
        except (OSError, ValueError):
            return
        saved_cams = raw.get("cameras") or {}
        for cid, saved in saved_cams.items():
            cam = self._cameras.get(cid)
            if cam is None or cam.source_uri is None:
                continue
            snap = saved.get("latest_snapshot")
            if not isinstance(snap, dict):
                continue
            cam.status = "ready"
            cam.processed_frames = int(saved.get("processed_frames") or 0)
            cam.processing_progress_pct = float(saved.get("processing_progress_pct") or 100.0)
            cam.last_processed_utc = saved.get("last_processed_utc")
            cam.last_processed_epoch = (
                float(saved["last_processed_epoch"])
                if saved.get("last_processed_epoch") is not None
                else None
            )
            cam.last_processing_summary = saved.get("last_processing_summary")
            ann = saved.get("annotated_snapshot_path")
            cam.annotated_snapshot_path = ann if ann and Path(ann).exists() else None
            cam.counting_line_auto_aligned = bool(saved.get("counting_line_auto_aligned", False))
            cam.analytics.latest_snapshot = snap
            hist = saved.get("historical_summaries")
            if isinstance(hist, list):
                cam.analytics.historical_summaries = hist[-12:]

    def _persist_mapping(self) -> None:
        payload = {
            "version": "1.0",
            "description": (
                "Maps three independent CCTV sources to actual NetworkX directed links in "
                "backend/data/corridor_simulation_graph.json. Coordinates are derived strictly "
                "from the mapped graph link geometry at runtime."
            ),
            "timing_config": self.timing.to_dict(),
            "cameras": [
                {
                    "camera_id": cam.camera_id,
                    "camera_name": cam.camera_name,
                    "route_name": cam.route_name,
                    "link_id": cam.link_id,
                    "traffic_direction": cam.traffic_direction,
                    "source_type": cam.source_type,
                    "source_uri": None,
                    "counting_line": {
                        "x1": cam.counting_line.x1,
                        "y1": cam.counting_line.y1,
                        "x2": cam.counting_line.x2,
                        "y2": cam.counting_line.y2,
                        "direction": cam.counting_line.direction,
                    },
                    "roi_polygon": cam.roi_polygon,
                    "geometry_calibration": {
                        "calibrated": cam.geometry_calibration.calibrated,
                        "meters_per_pixel": cam.geometry_calibration.meters_per_pixel,
                        "calibrated_free_flow_speed_kmh": cam.geometry_calibration.calibrated_free_flow_speed_kmh,
                        "queue_zone_length_m": cam.geometry_calibration.queue_zone_length_m,
                    },
                }
                for cam in self._cameras.values()
            ],
        }
        self._mapping_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._mapping_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)

    def _require_camera(self, camera_id: str) -> CameraRuntimeRecord:
        cam = self._cameras.get(camera_id)
        if cam is None:
            valid = ", ".join(sorted(self._cameras.keys()))
            raise CCTVConfigError(f"Unknown camera_id '{camera_id}'. Expected one of: {valid}.")
        return cam

    def get_video_path(self, camera_id: str) -> Path:
        with self._lock:
            cam = self._require_camera(camera_id)
            if not cam.source_uri or cam.source_type != "mp4":
                raise CCTVConfigError(f"No uploaded MP4 footage available for {camera_id}.")
            p = Path(cam.source_uri).resolve()
            if not p.is_relative_to(self._upload_dir) or not p.exists():
                raise CCTVConfigError(f"Uploaded video file for {camera_id} is unavailable.")
            return p

    def get_annotated_snapshot_path(self, camera_id: str) -> Path:
        with self._lock:
            cam = self._require_camera(camera_id)
            if not cam.annotated_snapshot_path:
                raise CCTVConfigError(f"No annotated detection snapshot available for {camera_id}.")
            p = Path(cam.annotated_snapshot_path).resolve()
            if not p.is_relative_to(self._upload_dir) or not p.exists():
                raise CCTVConfigError(f"Annotated snapshot for {camera_id} is unavailable.")
            return p

    def save_uploaded_video(
        self,
        camera_id: str,
        original_filename: str,
        content_bytes: bytes,
        auto_process: bool = False,
    ) -> dict[str, Any]:
        """Validate and store uploaded MP4 footage safely inside the confined upload directory."""
        with self._lock:
            cam = self._require_camera(camera_id)

        suffix = Path(original_filename or "video.mp4").suffix.lower()
        if suffix not in ALLOWED_VIDEO_EXTENSIONS:
            raise CCTVConfigError(
                f"Invalid video format '{suffix or 'unknown'}'. Supported formats: {', '.join(sorted(ALLOWED_VIDEO_EXTENSIONS))}."
            )
        if not content_bytes:
            raise CCTVConfigError("Uploaded video file is empty.")
        if len(content_bytes) > MAX_UPLOAD_BYTES:
            raise CCTVConfigError(f"Video exceeds maximum allowed size ({MAX_UPLOAD_BYTES // (1024 * 1024)} MB).")

        # Confined canonical path (never incorporates untrusted filename segments)
        temp_path = (self._upload_dir / f"{camera_id}.tmp{suffix}").resolve()
        target_path = (self._upload_dir / f"{camera_id}.mp4").resolve()
        if not temp_path.is_relative_to(self._upload_dir) or not target_path.is_relative_to(self._upload_dir):
            raise CCTVConfigError("Upload target path rejected by confinement check.")

        try:
            with open(temp_path, "wb") as fh:
                fh.write(content_bytes)
            metadata = validate_video_file(temp_path)
            temp_path.replace(target_path)
        except VisionProcessingError as exc:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise CCTVConfigError(str(exc)) from exc
        except Exception as exc:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise CCTVConfigError(f"Failed to store uploaded video: {exc}") from exc

        old_snap = (self._upload_dir / f"{camera_id}_annotated.jpg").resolve()
        if old_snap.is_relative_to(self._upload_dir) and old_snap.exists():
            old_snap.unlink(missing_ok=True)

        with self._lock:
            cam.source_type = "mp4"
            cam.source_uri = str(target_path)
            cam.uploaded_filename = Path(original_filename).name
            cam.video_metadata = metadata
            cam.status = "uploaded"
            cam.error_message = None
            cam.processing_progress_pct = 0.0
            cam.processed_frames = 0
            cam.annotated_snapshot_path = None
            cam.counting_line_user_customized = False
            cam.counting_line_auto_aligned = False
            cam.analytics.reset()
            serialized = self._serialize_camera(cam, now_epoch=time.time())

        if auto_process:
            return self.start_processing(camera_id=camera_id, sync=False)
        return serialized

    def update_camera_mapping(
        self,
        camera_id: str,
        *,
        camera_name: str | None = None,
        route_name: str | None = None,
        link_id: str | None = None,
        counting_line: dict[str, Any] | None = None,
        roi_polygon: list[list[float]] | None = None,
        clear_roi: bool = False,
        geometry_calibration: dict[str, Any] | None = None,
        unavailable: bool | None = None,
    ) -> dict[str, Any]:
        """Update camera-to-NetworkX directed-link mapping, counting line, or calibration."""
        with self._lock:
            cam = self._require_camera(camera_id)
            link_lookup = self._corridor_link_lookup()

            if link_id is not None:
                if link_id not in link_lookup:
                    raise CCTVConfigError(
                        f"Invalid road-link ID '{link_id}'. Must match an actual directed link in the corridor NetworkX graph."
                    )
                cam.link_id = link_id
                self._bind_camera_to_graph_link(cam, link_lookup)
                if route_name is None and cam.link_name:
                    cam.route_name = cam.link_name.replace(" (Forward)", "").replace(" (Reverse)", "")

            if camera_name is not None and camera_name.strip():
                cam.camera_name = camera_name.strip()
            if route_name is not None and route_name.strip():
                cam.route_name = route_name.strip()

            if counting_line is not None:
                x1 = max(0.0, min(1.0, float(counting_line.get("x1", cam.counting_line.x1))))
                y1 = max(0.0, min(1.0, float(counting_line.get("y1", cam.counting_line.y1))))
                x2 = max(0.0, min(1.0, float(counting_line.get("x2", cam.counting_line.x2))))
                y2 = max(0.0, min(1.0, float(counting_line.get("y2", cam.counting_line.y2))))
                direction = str(counting_line.get("direction", cam.counting_line.direction))
                if direction not in {"any", "positive", "negative"}:
                    raise CCTVConfigError("counting_line.direction must be 'any', 'positive', or 'negative'.")
                cam.counting_line = CountingLineConfig(x1=x1, y1=y1, x2=x2, y2=y2, direction=direction)
                cam.counting_line_user_customized = True
                cam.counting_line_auto_aligned = False

            if clear_roi:
                cam.roi_polygon = None
            elif roi_polygon is not None:
                if len(roi_polygon) < 3:
                    raise CCTVConfigError("roi_polygon must contain at least 3 [x, y] vertices.")
                cleaned_poly = [
                    [max(0.0, min(1.0, float(pt[0]))), max(0.0, min(1.0, float(pt[1])))]
                    for pt in roi_polygon
                ]
                cam.roi_polygon = cleaned_poly

            if geometry_calibration is not None:
                calibrated = bool(geometry_calibration.get("calibrated", False))
                mpp = geometry_calibration.get("meters_per_pixel")
                ffs = geometry_calibration.get("calibrated_free_flow_speed_kmh")
                qzl = geometry_calibration.get("queue_zone_length_m")
                cam.geometry_calibration = GeometryCalibrationConfig(
                    calibrated=calibrated,
                    meters_per_pixel=float(mpp) if (mpp is not None and float(mpp) > 0) else None,
                    calibrated_free_flow_speed_kmh=float(ffs) if (ffs is not None and float(ffs) > 0) else None,
                    queue_zone_length_m=float(qzl) if (qzl is not None and float(qzl) > 0) else None,
                )

            if unavailable is True:
                cam.status = "unavailable"
                cam.error_message = "Camera marked unavailable."
            elif unavailable is False and cam.status == "unavailable":
                cam.status = "uploaded" if cam.source_uri else "idle"
                cam.error_message = None

            self._persist_mapping()
            return self._serialize_camera(cam, now_epoch=time.time())

    def update_timing_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if "yolo_inference_fps" in updates:
                self.timing.yolo_inference_fps = max(0.2, min(10.0, float(updates["yolo_inference_fps"])))
            if "analytics_interval_sec" in updates:
                self.timing.analytics_interval_sec = max(5, min(60, int(updates["analytics_interval_sec"])))
            if "congestion_window_sec" in updates:
                self.timing.congestion_window_sec = max(30, min(300, int(updates["congestion_window_sec"])))
                for cam in self._cameras.values():
                    cam.analytics.window_sec = self.timing.congestion_window_sec
            if "dashboard_refresh_sec" in updates:
                self.timing.dashboard_refresh_sec = max(5, min(60, int(updates["dashboard_refresh_sec"])))
            if "main_simulation_interval_sec" in updates:
                self.timing.main_simulation_interval_sec = max(30, min(600, int(updates["main_simulation_interval_sec"])))
            if "ga_optimization_min_interval_sec" in updates:
                self.timing.ga_optimization_min_interval_sec = max(60, min(600, int(updates["ga_optimization_min_interval_sec"])))
            if "ga_optimization_max_interval_sec" in updates:
                self.timing.ga_optimization_max_interval_sec = max(
                    self.timing.ga_optimization_min_interval_sec,
                    min(900, int(updates["ga_optimization_max_interval_sec"])),
                )
            if "historical_summary_interval_sec" in updates:
                self.timing.historical_summary_interval_sec = max(60, min(3600, int(updates["historical_summary_interval_sec"])))
                for cam in self._cameras.values():
                    cam.analytics.history_interval_sec = self.timing.historical_summary_interval_sec
            if "stale_threshold_sec" in updates:
                self.timing.stale_threshold_sec = max(60, min(3600, int(updates["stale_threshold_sec"])))

            self._persist_mapping()
            return self.timing.to_dict()

    def start_processing(self, camera_id: str, sync: bool = False) -> dict[str, Any]:
        """Queue non-blocking background YOLO + ByteTrack processing for the camera."""
        with self._lock:
            cam = self._require_camera(camera_id)
            if not cam.mapping_valid:
                raise CCTVConfigError(cam.mapping_error or f"Camera {camera_id} has invalid road-link mapping.")
            if not cam.source_uri:
                raise CCTVConfigError(f"Missing video for {camera_id}. Upload MP4 footage before processing.")
            if cam.source_type == "mp4" and not Path(cam.source_uri).exists():
                cam.status = "unavailable"
                cam.error_message = "Uploaded video file is missing from storage."
                raise CCTVConfigError(cam.error_message)

            existing = self._futures.get(camera_id)
            if existing is not None and not existing.done():
                return self._serialize_camera(cam, now_epoch=time.time())

            stop_ev = threading.Event()
            self._stop_events[camera_id] = stop_ev
            cam.status = "queued"
            cam.error_message = None
            cam.processing_progress_pct = 0.0
            cam.processed_frames = 0
            cam.analytics.reset()

        if sync:
            self._run_camera_job(camera_id, stop_ev)
            with self._lock:
                return self._serialize_camera(self._cameras[camera_id], now_epoch=time.time())

        fut = self._executor.submit(self._run_camera_job, camera_id, stop_ev)
        with self._lock:
            self._futures[camera_id] = fut
            return self._serialize_camera(self._cameras[camera_id], now_epoch=time.time())

    def auto_align_camera_line(self, camera_id: str, reprocess: bool = True) -> dict[str, Any]:
        """Auto-detect the road flow corridor in uploaded video, update counting line, and optionally reprocess."""
        with self._lock:
            cam = self._require_camera(camera_id)
            if not cam.source_uri:
                raise CCTVConfigError(f"Upload MP4 footage for {camera_id} before auto-aligning the counting line.")
            source_type = cam.source_type
            source_uri = cam.source_uri

        try:
            source = create_video_source(source_type, source_uri)
            aligned_line, did_align = auto_align_counting_line(source)
        except VisionProcessingError as exc:
            raise CCTVConfigError(str(exc)) from exc

        with self._lock:
            cam = self._cameras[camera_id]
            if did_align:
                cam.counting_line = aligned_line
                cam.counting_line_user_customized = False
                cam.counting_line_auto_aligned = True
                self._persist_mapping()
            serialized = self._serialize_camera(cam, now_epoch=time.time())

        if reprocess and did_align:
            return self.start_processing(camera_id=camera_id, sync=False)
        return serialized

    def _run_camera_job(self, camera_id: str, stop_ev: threading.Event) -> None:
        with self._lock:
            cam = self._cameras[camera_id]
            cam.status = "processing"
            source_type = cam.source_type
            source_uri = cam.source_uri
            counting_line = cam.counting_line
            should_auto_align = (
                source_type == "mp4"
                and not cam.counting_line_user_customized
                and not cam.counting_line_auto_aligned
            )
            roi_polygon = cam.roi_polygon
            calibration = cam.geometry_calibration
            inf_fps = self.timing.yolo_inference_fps
            analytics_interval = float(self.timing.analytics_interval_sec)
            total_frames_est = int((cam.video_metadata or {}).get("frame_count") or 0)

        if not source_uri:
            with self._lock:
                cam.status = "error"
                cam.error_message = "Missing video source URI."
            return

        last_analytics_video_t = -analytics_interval
        last_analytics_wall_t = 0.0
        last_video_t = 0.0

        def handle_telemetry(tel: FrameVisionTelemetry) -> None:
            nonlocal last_analytics_video_t, last_analytics_wall_t, last_video_t
            last_video_t = tel.video_time_sec
            with self._lock:
                cam_ref = self._cameras[camera_id]
                cam_ref.processed_frames += 1
                if total_frames_est > 0:
                    cam_ref.processing_progress_pct = round(
                        min(99.0, ((tel.frame_index + 1) / float(total_frames_est)) * 100.0),
                        1,
                    )

                for ev in tel.new_crossings:
                    cam_ref.analytics.add_observation(
                        CrossingObservation(
                            track_id=ev.track_id,
                            vehicle_class=ev.vehicle_class,
                            timeline_sec=ev.video_time_sec,
                            observed_epoch=ev.observed_epoch,
                            speed_kmh=ev.speed_kmh,
                        )
                    )
                cam_ref.analytics.add_frame_sample(
                    FrameMetricSample(
                        timeline_sec=tel.video_time_sec,
                        observed_epoch=tel.observed_epoch,
                        road_occupancy_pct=tel.road_occupancy_pct,
                        speed_kmh=tel.mean_speed_kmh,
                        queue_length_m=tel.queue_length_m,
                    )
                )

                # Refresh analytics every configured analytics_interval_sec (default 10s)
                if (
                    (tel.video_time_sec - last_analytics_video_t) >= analytics_interval
                    or (tel.observed_epoch - last_analytics_wall_t) >= analytics_interval
                ):
                    snap = cam_ref.analytics.recompute_analytics(
                        reference_timeline_sec=tel.video_time_sec,
                        now_epoch=tel.observed_epoch,
                        road_capacity_veh_hr=cam_ref.road_capacity_veh_hr,
                        calibrated_free_flow_speed_kmh=cam_ref.geometry_calibration.calibrated_free_flow_speed_kmh,
                        has_valid_observations=True,
                    )
                    last_analytics_video_t = tel.video_time_sec
                    last_analytics_wall_t = tel.observed_epoch
                    cam_ref.last_processed_epoch = tel.observed_epoch
                    cam_ref.last_processed_utc = snap["updated_at_utc"]
                    if snap.get("congestion_switched") and snap.get("congestion_level") in {"High", "Severe"}:
                        self._last_major_change_utc = snap["updated_at_utc"]

        try:
            # Automatically align uncustomized counting line onto the active road corridor in uploaded footage
            if should_auto_align:
                align_src = create_video_source(source_type, source_uri)
                aligned_cfg, did_align = auto_align_counting_line(align_src)
                if did_align:
                    counting_line = aligned_cfg
                    with self._lock:
                        cam_ref = self._cameras[camera_id]
                        cam_ref.counting_line = aligned_cfg
                        cam_ref.counting_line_auto_aligned = True
                        self._persist_mapping()

            annotated_path = (self._upload_dir / f"{camera_id}_annotated.jpg").resolve()
            if not annotated_path.is_relative_to(self._upload_dir):
                annotated_path = None

            source = create_video_source(source_type, source_uri)
            summary = process_video_source(
                source=source,
                counting_line=counting_line,
                inference_fps=inf_fps,
                roi_polygon=roi_polygon,
                calibration=calibration,
                on_frame_telemetry=handle_telemetry,
                stop_event=stop_ev,
                annotated_output_path=annotated_path,
            )
            now_epoch = time.time()
            with self._lock:
                cam_ref = self._cameras[camera_id]
                # Final analytics refresh anchored to the end of the processed video
                final_snap = cam_ref.analytics.recompute_analytics(
                    reference_timeline_sec=max(last_video_t, float(summary.get("video_duration_processed_sec", 0.0))),
                    now_epoch=now_epoch,
                    road_capacity_veh_hr=cam_ref.road_capacity_veh_hr,
                    calibrated_free_flow_speed_kmh=cam_ref.geometry_calibration.calibrated_free_flow_speed_kmh,
                    has_valid_observations=summary.get("processed_frames", 0) > 0,
                )
                cam_ref.analytics.flush_historical_summary(now_epoch)
                cam_ref.status = "ready"
                cam_ref.error_message = None
                cam_ref.processing_progress_pct = 100.0
                cam_ref.last_processed_epoch = now_epoch
                cam_ref.last_processed_utc = final_snap["updated_at_utc"]
                cam_ref.last_processing_summary = summary
                cam_ref.annotated_snapshot_path = (
                    str(annotated_path)
                    if annotated_path is not None and summary.get("annotated_frame_saved")
                    else None
                )
                if final_snap.get("congestion_level") in {"High", "Severe"}:
                    self._last_major_change_utc = final_snap["updated_at_utc"]
                self._persist_runtime_state()
        except VisionProcessingError as exc:
            with self._lock:
                cam_ref = self._cameras[camera_id]
                cam_ref.status = "error"
                cam_ref.error_message = str(exc)
        except Exception as exc:
            with self._lock:
                cam_ref = self._cameras[camera_id]
                cam_ref.status = "error"
                cam_ref.error_message = f"Unexpected CCTV processing error: {exc}"

    def _is_camera_stale(self, cam: CameraRuntimeRecord, now_epoch: float) -> bool:
        if cam.last_processed_epoch is None:
            return True
        return (now_epoch - cam.last_processed_epoch) > float(self.timing.stale_threshold_sec)

    def _serialize_camera(self, cam: CameraRuntimeRecord, now_epoch: float) -> dict[str, Any]:
        snap = cam.analytics.latest_snapshot
        is_stale = False
        observation_age_sec: float | None = None
        if cam.last_processed_epoch is not None:
            observation_age_sec = round(max(0.0, now_epoch - cam.last_processed_epoch), 1)
            is_stale = observation_age_sec > float(self.timing.stale_threshold_sec)

        has_fresh_data = (
            cam.status in {"ready", "processing"}
            and cam.mapping_valid
            and snap is not None
            and not is_stale
        )

        return {
            "camera_id": cam.camera_id,
            "camera_name": cam.camera_name,
            "route_name": cam.route_name,
            "link_id": cam.link_id,
            "link_name": cam.link_name,
            "corridor_pair": cam.corridor_pair,
            "bridge_group": cam.bridge_group,
            "traffic_direction": cam.traffic_direction,
            "mapping_valid": cam.mapping_valid,
            "mapping_error": cam.mapping_error,
            "map_position": (
                {"lat": cam.map_lat, "lng": cam.map_lng}
                if cam.map_lat is not None and cam.map_lng is not None
                else None
            ),
            "source_type": cam.source_type,
            "has_video": cam.source_uri is not None,
            "video_preview_url": f"/api/cctv/video/{cam.camera_id}" if cam.source_uri and cam.source_type == "mp4" else None,
            "annotated_preview_url": (
                f"/api/cctv/annotated/{cam.camera_id}?t={int(cam.last_processed_epoch or 0)}"
                if cam.annotated_snapshot_path
                else None
            ),
            "uploaded_filename": cam.uploaded_filename,
            "video_metadata": cam.video_metadata,
            "counting_line": {
                "x1": cam.counting_line.x1,
                "y1": cam.counting_line.y1,
                "x2": cam.counting_line.x2,
                "y2": cam.counting_line.y2,
                "direction": cam.counting_line.direction,
            },
            "counting_line_auto_aligned": cam.counting_line_auto_aligned,
            "roi_calibrated": cam.roi_polygon is not None and len(cam.roi_polygon) >= 3,
            "roi_polygon": cam.roi_polygon,
            "geometry_calibration": {
                "calibrated": cam.geometry_calibration.calibrated,
                "meters_per_pixel": cam.geometry_calibration.meters_per_pixel,
                "calibrated_free_flow_speed_kmh": cam.geometry_calibration.calibrated_free_flow_speed_kmh,
                "queue_zone_length_m": cam.geometry_calibration.queue_zone_length_m,
            },
            "status": cam.status,
            "error_message": cam.error_message,
            "processing_progress_pct": cam.processing_progress_pct,
            "processed_frames": cam.processed_frames,
            "last_processed_utc": cam.last_processed_utc,
            "observation_age_sec": observation_age_sec,
            "is_stale": is_stale if snap is not None else False,
            "has_fresh_observations": has_fresh_data,
            "data_source_label": "CCTV_MEASURED" if has_fresh_data else "UNAVAILABLE",
            "road_capacity_veh_hr": cam.road_capacity_veh_hr,
            "latest_analytics": snap,
            "last_processing_summary": cam.last_processing_summary,
            "historical_summaries": cam.analytics.historical_summaries[-12:],
        }

    def get_status(self) -> dict[str, Any]:
        now_epoch = time.time()
        with self._lock:
            cams = [self._serialize_camera(c, now_epoch) for c in self._cameras.values()]
            return {
                "timestamp_utc": datetime.fromtimestamp(now_epoch, tz=timezone.utc).isoformat(),
                "timing_config": self.timing.to_dict(),
                "cameras": [
                    {
                        "camera_id": c["camera_id"],
                        "camera_name": c["camera_name"],
                        "route_name": c["route_name"],
                        "link_id": c["link_id"],
                        "mapping_valid": c["mapping_valid"],
                        "status": c["status"],
                        "error_message": c["error_message"],
                        "has_video": c["has_video"],
                        "processing_progress_pct": c["processing_progress_pct"],
                        "processed_frames": c["processed_frames"],
                        "last_processed_utc": c["last_processed_utc"],
                        "is_stale": c["is_stale"],
                        "has_fresh_observations": c["has_fresh_observations"],
                    }
                    for c in cams
                ],
                "ready_cameras": sum(1 for c in cams if c["has_fresh_observations"]),
                "total_cameras": len(cams),
                "last_major_change_utc": self._last_major_change_utc,
                "ga_throttle": self.get_ga_throttle_status(now_epoch),
            }

    def get_results(self) -> dict[str, Any]:
        now_epoch = time.time()
        with self._lock:
            cams = [self._serialize_camera(c, now_epoch) for c in self._cameras.values()]
            snapshot = self.build_observation_snapshot(now_epoch=now_epoch)
            corridor = get_corridor_graph()
            available_links = [
                {
                    "id": l["id"],
                    "name": l["name"],
                    "direction": l["direction"],
                    "road_class": l["road_class"],
                    "capacity_veh_hr": l["capacity_veh_hr"],
                    "free_flow_speed_kmh": l["free_flow_speed_kmh"],
                    "bridge_group": l.get("bridge_group"),
                }
                for l in corridor.get("links", [])
            ]
            return {
                "timestamp_utc": datetime.fromtimestamp(now_epoch, tz=timezone.utc).isoformat(),
                "timing_config": self.timing.to_dict(),
                "cameras": cams,
                "network_snapshot": snapshot,
                "available_graph_links": available_links,
                "ga_throttle": self.get_ga_throttle_status(now_epoch),
            }

    def build_observation_snapshot(
        self,
        now_epoch: float | None = None,
        allow_stale: bool = False,
    ) -> dict[str, Any]:
        """Build a deduplicated, consistent NetworkX link observation snapshot for simulation & GA."""
        now = now_epoch if now_epoch is not None else time.time()
        with self._lock:
            link_observations: dict[str, dict[str, Any]] = {}
            overlap_deduplicated_pairs: list[dict[str, Any]] = []
            excluded_cameras: list[dict[str, Any]] = []

            # Track corridor_pair + direction to detect overlapping cameras on same corridor
            corridor_dir_owner: dict[tuple[str, str], str] = {}

            for cam in self._cameras.values():
                if not cam.mapping_valid:
                    excluded_cameras.append({"camera_id": cam.camera_id, "reason": "invalid_mapping"})
                    continue
                if cam.status in {"idle", "uploaded", "unavailable", "error"}:
                    excluded_cameras.append({"camera_id": cam.camera_id, "reason": f"status_{cam.status}"})
                    continue
                snap = cam.analytics.latest_snapshot
                if snap is None or snap.get("estimated_hourly_flow") is None:
                    excluded_cameras.append({"camera_id": cam.camera_id, "reason": "insufficient_observation_data"})
                    continue
                is_stale = self._is_camera_stale(cam, now)
                if is_stale and not allow_stale:
                    excluded_cameras.append({"camera_id": cam.camera_id, "reason": "stale_observations"})
                    continue

                obs_entry = {
                    "link_id": cam.link_id,
                    "link_name": cam.link_name,
                    "camera_id": cam.camera_id,
                    "camera_name": cam.camera_name,
                    "route_name": cam.route_name,
                    "traffic_direction": cam.traffic_direction,
                    "corridor_pair": cam.corridor_pair,
                    "data_source": "CCTV_MEASURED",
                    "unique_crossings_60s": snap["unique_crossings_window"],
                    "vehicles_per_min": snap["vehicles_per_min"],
                    "estimated_hourly_flow": snap["estimated_hourly_flow"],
                    "road_capacity_veh_hr": cam.road_capacity_veh_hr,
                    "vc_ratio": snap["vc_ratio"],
                    "road_occupancy_pct": snap["road_occupancy_pct"],
                    "speed_kmh": snap["speed_kmh"],
                    "queue_length_m": snap["queue_length_m"],
                    "congestion_level": snap["congestion_level"],
                    "updated_at_utc": snap["updated_at_utc"],
                    "updated_epoch": snap["updated_epoch"],
                    "is_stale": is_stale,
                }

                # Deduplicate overlapping cameras monitoring the same link or same corridor_pair+direction
                cd_key = (cam.corridor_pair or cam.link_id, cam.traffic_direction)
                if cd_key in corridor_dir_owner:
                    prev_lid = corridor_dir_owner[cd_key]
                    prev_obs = link_observations[prev_lid]
                    overlap_deduplicated_pairs.append(
                        {
                            "corridor_pair": cd_key[0],
                            "traffic_direction": cd_key[1],
                            "kept_camera_id": (
                                cam.camera_id
                                if obs_entry["updated_epoch"] > prev_obs["updated_epoch"]
                                else prev_obs["camera_id"]
                            ),
                            "deduplicated_camera_id": (
                                prev_obs["camera_id"]
                                if obs_entry["updated_epoch"] > prev_obs["updated_epoch"]
                                else cam.camera_id
                            ),
                        }
                    )
                    if obs_entry["updated_epoch"] > prev_obs["updated_epoch"]:
                        del link_observations[prev_lid]
                        link_observations[cam.link_id] = obs_entry
                        corridor_dir_owner[cd_key] = cam.link_id
                    continue

                link_observations[cam.link_id] = obs_entry
                corridor_dir_owner[cd_key] = cam.link_id

            return {
                "snapshot_utc": datetime.fromtimestamp(now, tz=timezone.utc).isoformat(),
                "snapshot_epoch": now,
                "active_observed_links": len(link_observations),
                "link_observations": link_observations,
                "overlap_deduplicated": len(overlap_deduplicated_pairs) > 0,
                "overlap_deduplication_log": overlap_deduplicated_pairs,
                "excluded_cameras": excluded_cameras,
            }

    def record_ga_run(self, now_epoch: float | None = None) -> None:
        with self._lock:
            self._last_ga_trigger_epoch = now_epoch if now_epoch is not None else time.time()

    def get_ga_throttle_status(self, now_epoch: float | None = None) -> dict[str, Any]:
        now = now_epoch if now_epoch is not None else time.time()
        with self._lock:
            if self._last_ga_trigger_epoch is None:
                return {
                    "min_interval_sec": self.timing.ga_optimization_min_interval_sec,
                    "max_interval_sec": self.timing.ga_optimization_max_interval_sec,
                    "seconds_since_last_run": None,
                    "recommended_to_run": True,
                }
            elapsed = round(max(0.0, now - self._last_ga_trigger_epoch), 1)
            return {
                "min_interval_sec": self.timing.ga_optimization_min_interval_sec,
                "max_interval_sec": self.timing.ga_optimization_max_interval_sec,
                "seconds_since_last_run": elapsed,
                "recommended_to_run": elapsed >= float(self.timing.ga_optimization_min_interval_sec),
            }


_CCTV_SERVICE_SINGLETON: CCTVService | None = None
_SERVICE_LOCK = threading.Lock()


def get_cctv_service() -> CCTVService:
    global _CCTV_SERVICE_SINGLETON
    with _SERVICE_LOCK:
        if _CCTV_SERVICE_SINGLETON is None:
            _CCTV_SERVICE_SINGLETON = CCTVService()
        return _CCTV_SERVICE_SINGLETON
