"""CCTV computer vision pipeline: Pretrained Ultralytics YOLO + OpenCV + ByteTrack.

Supports uploaded MP4 footage with a VideoSource abstraction designed so RTSP live
streams can be plugged in without rewriting detection, tracking, or counting logic.
Reuses a single loaded YOLO model instance across processing tasks while isolating
ByteTrack tracker state per camera/video run.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import math
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from typing import Any, Callable
from urllib.parse import urlparse

import cv2
import numpy as np

# Target COCO vehicle classes strictly per specification
COCO_VEHICLE_CLASSES: dict[int, str] = {
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}
TARGET_CLASS_IDS: list[int] = sorted(COCO_VEHICLE_CLASSES.keys())

DEFAULT_MODEL_PATH = Path(__file__).resolve().parent / "data" / "yolov8n.pt"
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}

_MODEL_LOCK = threading.Lock()
_INFERENCE_LOCK = threading.Lock()
_SHARED_YOLO_MODEL: Any = None
_SHARED_MODEL_PATH: str | None = None


class VisionProcessingError(RuntimeError):
    """Raised when video reading, YOLO detection, or ByteTrack tracking fails."""


@dataclass
class CountingLineConfig:
    x1: float = 0.15
    y1: float = 0.60
    x2: float = 0.85
    y2: float = 0.60
    direction: str = "any"  # "any" | "positive" | "negative"


@dataclass
class GeometryCalibrationConfig:
    calibrated: bool = False
    meters_per_pixel: float | None = None
    calibrated_free_flow_speed_kmh: float | None = None
    queue_zone_length_m: float | None = None


@dataclass
class TrackedCrossingEvent:
    track_id: int
    vehicle_class: str
    class_id: int
    confidence: float
    video_time_sec: float
    observed_epoch: float
    speed_kmh: float | None = None


@dataclass
class FrameVisionTelemetry:
    frame_index: int
    video_time_sec: float
    observed_epoch: float
    active_tracks: int
    new_crossings: list[TrackedCrossingEvent] = field(default_factory=list)
    road_occupancy_pct: float | None = None
    mean_speed_kmh: float | None = None
    queue_length_m: float | None = None


class VideoSource(ABC):
    """Abstract video reader interface supporting both MP4 files and future RTSP streams."""

    @abstractmethod
    def open(self) -> None:
        ...

    @abstractmethod
    def read(self) -> tuple[bool, np.ndarray | None]:
        ...

    @abstractmethod
    def close(self) -> None:
        ...

    @property
    @abstractmethod
    def native_fps(self) -> float:
        ...

    @property
    @abstractmethod
    def total_frames(self) -> int:
        ...

    @property
    @abstractmethod
    def is_live(self) -> bool:
        ...


class MP4VideoSource(VideoSource):
    """OpenCV reader for uploaded MP4/video files."""

    def __init__(self, file_path: Path) -> None:
        self._path = Path(file_path)
        self._cap: cv2.VideoCapture | None = None
        self._fps = 25.0
        self._total_frames = 0

    def open(self) -> None:
        if not self._path.exists() or not self._path.is_file():
            raise VisionProcessingError(f"Video file not found: {self._path.name}")
        cap = cv2.VideoCapture(str(self._path))
        if not cap.isOpened():
            cap.release()
            raise VisionProcessingError(
                f"Unable to open video file '{self._path.name}'. Ensure it is a valid MP4/H.264 file."
            )
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self._fps = fps if 1.0 <= fps <= 240.0 else 25.0
        self._total_frames = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0))
        self._cap = cap

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self._cap is None:
            return False, None
        return self._cap.read()

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    @property
    def native_fps(self) -> float:
        return self._fps

    @property
    def total_frames(self) -> int:
        return self._total_frames

    @property
    def is_live(self) -> bool:
        return False


class RTSPVideoSource(VideoSource):
    """Future-ready RTSP stream reader using OpenCV behind the same VideoSource interface."""

    def __init__(self, rtsp_url: str) -> None:
        parsed = urlparse(rtsp_url)
        if parsed.scheme not in {"rtsp", "rtsps"} or not parsed.hostname:
            raise VisionProcessingError("Invalid RTSP URL: must use rtsp:// or rtsps:// scheme.")
        self._url = rtsp_url
        self._cap: cv2.VideoCapture | None = None
        self._fps = 25.0

    def open(self) -> None:
        cap = cv2.VideoCapture(self._url, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            cap.release()
            raise VisionProcessingError("Unable to connect to RTSP camera stream.")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self._fps = fps if 1.0 <= fps <= 120.0 else 25.0
        self._cap = cap

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self._cap is None:
            return False, None
        return self._cap.read()

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    @property
    def native_fps(self) -> float:
        return self._fps

    @property
    def total_frames(self) -> int:
        return 0

    @property
    def is_live(self) -> bool:
        return True


def create_video_source(source_type: str, source_uri: str | Path) -> VideoSource:
    if source_type == "rtsp":
        return RTSPVideoSource(str(source_uri))
    return MP4VideoSource(Path(source_uri))


def validate_video_file(file_path: Path) -> dict[str, Any]:
    """Validate an uploaded video file by opening it with OpenCV and reading a test frame."""
    if not file_path.exists() or file_path.stat().st_size == 0:
        raise VisionProcessingError("Uploaded video file is empty or missing.")

    cap = cv2.VideoCapture(str(file_path))
    try:
        if not cap.isOpened():
            raise VisionProcessingError("Invalid or unsupported video format. Please upload an MP4 video.")
        ok, frame = cap.read()
        if not ok or frame is None or frame.size == 0:
            raise VisionProcessingError("Video contains no readable frames.")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if not (1.0 <= fps <= 240.0):
            fps = 25.0
        frame_count = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1))
        height, width = frame.shape[:2]
        duration_sec = round(frame_count / fps, 2)
        return {
            "width": int(width),
            "height": int(height),
            "fps": round(fps, 2),
            "frame_count": frame_count,
            "duration_sec": duration_sec,
        }
    finally:
        cap.release()


def get_shared_yolo_model(model_path: Path | str | None = None) -> Any:
    """Load the pretrained YOLO model once and reuse it across all camera processing tasks."""
    global _SHARED_YOLO_MODEL, _SHARED_MODEL_PATH
    resolved = str(model_path or DEFAULT_MODEL_PATH)
    with _MODEL_LOCK:
        if _SHARED_YOLO_MODEL is not None and _SHARED_MODEL_PATH == resolved:
            return _SHARED_YOLO_MODEL
        try:
            from ultralytics import YOLO

            model = YOLO(resolved)
            _SHARED_YOLO_MODEL = model
            _SHARED_MODEL_PATH = resolved
            return _SHARED_YOLO_MODEL
        except Exception as exc:
            raise VisionProcessingError(f"Failed to load pretrained YOLO model: {exc}") from exc


def create_bytetrack_tracker(
    track_high_thresh: float = 0.20,
    track_low_thresh: float = 0.10,
    new_track_thresh: float = 0.20,
    track_buffer: int = 30,
    match_thresh: float = 0.90,
) -> Any:
    """Instantiate an isolated ByteTrack tracker tuned for low-FPS CCTV vehicle tracking."""
    try:
        from ultralytics.trackers.byte_tracker import BYTETracker

        args = SimpleNamespace(
            track_high_thresh=track_high_thresh,
            track_low_thresh=track_low_thresh,
            new_track_thresh=new_track_thresh,
            track_buffer=track_buffer,
            match_thresh=match_thresh,
            fuse_score=True,
        )
        return BYTETracker(args)
    except Exception as exc:
        raise VisionProcessingError(f"Failed to initialize ByteTrack tracker: {exc}") from exc


def _cross_2d(ax: float, ay: float, bx: float, by: float) -> float:
    return ax * by - ay * bx


def _segments_intersect(
    p1: tuple[float, float],
    p2: tuple[float, float],
    q1: tuple[float, float],
    q2: tuple[float, float],
) -> tuple[bool, float]:
    """Return (crossed, signed_direction) for trajectory p1->p2 against counting line q1->q2."""
    # Check signed side of p1 and p2 relative to line q1->q2
    lx, ly = q2[0] - q1[0], q2[1] - q1[1]
    if abs(lx) < 1e-6 and abs(ly) < 1e-6:
        return False, 0.0

    side_prev = _cross_2d(lx, ly, p1[0] - q1[0], p1[1] - q1[1])
    side_curr = _cross_2d(lx, ly, p2[0] - q1[0], p2[1] - q1[1])

    # Must actually move across the line (opposite sides or touching from one side)
    if (side_prev > 0 and side_curr > 0) or (side_prev < 0 and side_curr < 0):
        return False, 0.0
    if side_prev == 0 and side_curr == 0:
        return False, 0.0

    # Compute exact intersection parameter u along q1->q2 to confirm crossing happens within the segment
    rx, ry = p2[0] - p1[0], p2[1] - p1[1]
    denom = _cross_2d(rx, ry, lx, ly)
    if abs(denom) < 1e-9:
        return False, 0.0

    qpx, qpy = q1[0] - p1[0], q1[1] - p1[1]
    t = _cross_2d(qpx, qpy, lx, ly) / denom
    u = _cross_2d(qpx, qpy, rx, ry) / denom
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        direction_sign = 1.0 if (side_curr - side_prev) >= 0 else -1.0
        return True, direction_sign
    return False, 0.0


def _build_roi_mask(
    roi_polygon: list[list[float]] | None,
    width: int,
    height: int,
) -> tuple[np.ndarray | None, int]:
    """Rasterize a calibrated road-region ROI polygon mask. Returns (mask, area_px)."""
    if not roi_polygon or len(roi_polygon) < 3:
        return None, 0
    pts = np.array(
        [[int(round(max(0.0, min(1.0, pt[0])) * width)), int(round(max(0.0, min(1.0, pt[1])) * height))] for pt in roi_polygon],
        dtype=np.int32,
    )
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.fillPoly(mask, [pts], 1)
    area = int(mask.sum())
    if area <= 0:
        return None, 0
    return mask, area


def _compute_calibrated_roi_occupancy(
    roi_mask: np.ndarray,
    roi_area_px: int,
    boxes_xyxy: list[tuple[float, float, float, float]],
) -> float:
    """Compute road occupancy (%) strictly as vehicle overlap inside the calibrated ROI mask."""
    if roi_area_px <= 0:
        return 0.0
    h, w = roi_mask.shape[:2]
    veh_mask = np.zeros((h, w), dtype=np.uint8)
    for x1, y1, x2, y2 in boxes_xyxy:
        ix1 = max(0, min(w - 1, int(round(x1))))
        iy1 = max(0, min(h - 1, int(round(y1))))
        ix2 = max(0, min(w, int(round(x2))))
        iy2 = max(0, min(h, int(round(y2))))
        if ix2 > ix1 and iy2 > iy1:
            veh_mask[iy1:iy2, ix1:ix2] = 1
    overlap = int(np.logical_and(roi_mask > 0, veh_mask > 0).sum())
    return round((overlap / float(roi_area_px)) * 100.0, 2)


class LineCrossingCounter:
    """Tracks unique ByteTrack IDs crossing a configured virtual counting line."""

    def __init__(
        self,
        line_config: CountingLineConfig,
        frame_width: int,
        frame_height: int,
        calibration: GeometryCalibrationConfig | None = None,
    ) -> None:
        self.line_p1 = (line_config.x1 * frame_width, line_config.y1 * frame_height)
        self.line_p2 = (line_config.x2 * frame_width, line_config.y2 * frame_height)
        self.direction = line_config.direction
        self.calibration = calibration or GeometryCalibrationConfig()

        # track_id -> (cx, cy, video_time_sec)
        self._last_positions: dict[int, tuple[float, float, float]] = {}
        # track_id -> most recent calibrated speed km/h
        self._track_speeds: dict[int, float] = {}
        # Guarantee each unique tracking ID is counted at most once
        self.counted_track_ids: set[int] = set()

    def update(
        self,
        tracks: list[dict[str, Any]],
        video_time_sec: float,
        observed_epoch: float,
    ) -> tuple[list[TrackedCrossingEvent], float | None, float | None]:
        """Process tracked detections for one frame and return (new_crossings, mean_speed_kmh, queue_length_m)."""
        new_crossings: list[TrackedCrossingEvent] = []
        frame_speeds: list[float] = []
        stationary_points: list[tuple[float, float]] = []

        can_calc_speed = (
            self.calibration.calibrated
            and self.calibration.meters_per_pixel is not None
            and self.calibration.meters_per_pixel > 0.0
        )

        for tr in tracks:
            tid = int(tr["track_id"])
            x1, y1, x2, y2 = tr["xyxy"]
            # Use bottom-center of bounding box (road contact point) for line crossing
            cx = 0.5 * (x1 + x2)
            cy = y2

            speed_kmh: float | None = None
            prev = self._last_positions.get(tid)
            if prev is not None:
                px, py, prev_t = prev
                dt = video_time_sec - prev_t
                if can_calc_speed and dt > 0.05:
                    dist_px = math.hypot(cx - px, cy - py)
                    dist_m = dist_px * float(self.calibration.meters_per_pixel)
                    spd = (dist_m / dt) * 3.6
                    # Filter physically implausible tracker jump outliers
                    if 0.0 <= spd <= 160.0:
                        speed_kmh = round(spd, 2)
                        self._track_speeds[tid] = speed_kmh
                        frame_speeds.append(speed_kmh)
                        if speed_kmh < 5.0:
                            stationary_points.append((cx, cy))

                if tid not in self.counted_track_ids:
                    crossed, sign = _segments_intersect((px, py), (cx, cy), self.line_p1, self.line_p2)
                    if crossed:
                        dir_ok = (
                            self.direction == "any"
                            or (self.direction == "positive" and sign > 0)
                            or (self.direction == "negative" and sign < 0)
                        )
                        if dir_ok:
                            self.counted_track_ids.add(tid)
                            cls_id = int(tr["class_id"])
                            new_crossings.append(
                                TrackedCrossingEvent(
                                    track_id=tid,
                                    vehicle_class=COCO_VEHICLE_CLASSES.get(cls_id, "car"),
                                    class_id=cls_id,
                                    confidence=round(float(tr["confidence"]), 3),
                                    video_time_sec=round(video_time_sec, 3),
                                    observed_epoch=observed_epoch,
                                    speed_kmh=speed_kmh or self._track_speeds.get(tid),
                                )
                            )

            self._last_positions[tid] = (cx, cy, video_time_sec)

        mean_speed = round(sum(frame_speeds) / len(frame_speeds), 2) if frame_speeds else None

        queue_length_m: float | None = None
        if (
            can_calc_speed
            and self.calibration.queue_zone_length_m is not None
            and self.calibration.queue_zone_length_m > 0.0
        ):
            if len(stationary_points) >= 2:
                # Span between furthest stationary vehicles inside calibrated zone
                max_span_px = 0.0
                for i in range(len(stationary_points)):
                    for j in range(i + 1, len(stationary_points)):
                        d = math.hypot(
                            stationary_points[i][0] - stationary_points[j][0],
                            stationary_points[i][1] - stationary_points[j][1],
                        )
                        if d > max_span_px:
                            max_span_px = d
                est_q = max_span_px * float(self.calibration.meters_per_pixel)
                queue_length_m = round(min(est_q, float(self.calibration.queue_zone_length_m)), 1)
            elif len(stationary_points) == 1:
                queue_length_m = 5.0
            else:
                queue_length_m = 0.0

        return new_crossings, mean_speed, queue_length_m


_CLASS_BGR_COLORS: dict[str, tuple[int, int, int]] = {
    "car": (248, 189, 56),        # sky
    "motorcycle": (11, 158, 245), # amber
    "bus": (129, 185, 16),        # emerald
    "truck": (68, 68, 239),       # red-orange
    "bicycle": (247, 85, 168),    # purple
}


def _render_annotated_frame(
    frame: np.ndarray,
    tracked_list: list[dict[str, Any]],
    raw_boxes: list[tuple[float, float, float, float, int, float]],
    counting_line: CountingLineConfig,
    counted_ids: set[int],
    frame_idx: int,
    total_crossings: int,
    output_path: Path,
) -> bool:
    """Render YOLO detections, ByteTrack IDs, and the virtual counting line onto a JPEG preview."""
    try:
        canvas = frame.copy()
        h, w = canvas.shape[:2]
        line_thickness = max(2, int(round(min(w, h) / 260.0)))
        box_thickness = max(2, int(round(min(w, h) / 360.0)))
        font_scale = max(0.45, min(0.95, min(w, h) / 950.0))

        # Draw raw YOLO detections subtly if not yet promoted to active ByteTrack tracks
        tracked_boxes = [tr["xyxy"] for tr in tracked_list]
        for x1, y1, x2, y2, cls_id, conf in raw_boxes:
            cls_name = COCO_VEHICLE_CLASSES.get(cls_id, "vehicle")
            color = _CLASS_BGR_COLORS.get(cls_name, (200, 200, 200))
            cv2.rectangle(canvas, (int(x1), int(y1)), (int(x2), int(y2)), color, max(1, box_thickness - 1))

        # Draw active ByteTrack tracks with ID + class label
        for tr in tracked_list:
            x1, y1, x2, y2 = tr["xyxy"]
            tid = int(tr["track_id"])
            cls_name = COCO_VEHICLE_CLASSES.get(int(tr["class_id"]), "vehicle")
            conf = float(tr["confidence"])
            is_counted = tid in counted_ids
            color = (129, 185, 16) if is_counted else _CLASS_BGR_COLORS.get(cls_name, (248, 189, 56))
            ix1, iy1, ix2, iy2 = int(x1), int(y1), int(x2), int(y2)
            cv2.rectangle(canvas, (ix1, iy1), (ix2, iy2), color, box_thickness)
            label = f"#{tid} {cls_name} {int(conf * 100)}%"
            if is_counted:
                label += " [OK]"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
            ty = max(th + 6, iy1)
            cv2.rectangle(canvas, (ix1, ty - th - 6), (ix1 + tw + 8, ty), color, -1)
            cv2.putText(
                canvas,
                label,
                (ix1 + 4, ty - 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                font_scale,
                (15, 23, 42),
                max(1, box_thickness - 1),
                cv2.LINE_AA,
            )

        # Draw virtual counting line prominently in yellow
        lp1 = (int(round(counting_line.x1 * w)), int(round(counting_line.y1 * h)))
        lp2 = (int(round(counting_line.x2 * w)), int(round(counting_line.y2 * h)))
        cv2.line(canvas, lp1, lp2, (0, 215, 255), line_thickness + 1, cv2.LINE_AA)
        cv2.circle(canvas, lp1, line_thickness + 3, (0, 215, 255), -1)
        cv2.circle(canvas, lp2, line_thickness + 3, (0, 215, 255), -1)

        # Draw compact HUD strip at top
        hud_h = max(34, int(round(h * 0.045)))
        overlay = canvas.copy()
        cv2.rectangle(overlay, (0, 0), (w, hud_h), (15, 23, 42), -1)
        cv2.addWeighted(overlay, 0.78, canvas, 0.22, 0, canvas)
        hud_text = (
            f"YOLO+ByteTrack | Frame {frame_idx} | "
            f"Detections: {max(len(raw_boxes), len(tracked_boxes))} | "
            f"Unique Crossings: {total_crossings}"
        )
        cv2.putText(
            canvas,
            hud_text,
            (12, int(hud_h * 0.68)),
            cv2.FONT_HERSHEY_SIMPLEX,
            max(0.45, font_scale * 0.88),
            (248, 250, 252),
            1,
            cv2.LINE_AA,
        )

        # Downscale large 1080p/4K frames cleanly for fast UI preview loading
        max_dim = 960
        if max(w, h) > max_dim:
            scale = max_dim / float(max(w, h))
            canvas = cv2.resize(canvas, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_AREA)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        return bool(cv2.imwrite(str(output_path), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 86]))
    except Exception:
        return False


def auto_align_counting_line(
    source: VideoSource,
    model_path: Path | str | None = None,
    confidence_threshold: float = 0.20,
    max_sample_frames: int = 18,
) -> tuple[CountingLineConfig, bool]:
    """Inspect vehicle detections & trajectories to place the counting line across the active road corridor."""
    model = get_shared_yolo_model(model_path)
    tracker = create_bytetrack_tracker(match_thresh=0.92)
    source.open()
    try:
        native_fps = source.native_fps
        stride = max(1, int(round(native_fps / 3.0)))
        raw_idx = 0
        sampled = 0
        all_pts: list[tuple[float, float]] = []
        trajs: dict[int, list[tuple[float, float]]] = {}
        frame_w, frame_h = 0, 0

        while sampled < max_sample_frames:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            if raw_idx % stride != 0:
                raw_idx += 1
                continue

            h, w = frame.shape[:2]
            frame_w, frame_h = w, h
            imgsz = 960 if max(w, h) >= 1080 else 640
            with _INFERENCE_LOCK:
                results = model.predict(
                    frame,
                    classes=TARGET_CLASS_IDS,
                    conf=confidence_threshold,
                    imgsz=imgsz,
                    verbose=False,
                )
            res0 = results[0]
            boxes_cpu = res0.boxes.cpu()
            # Record raw box road-contact points so even brief detections define the road zone
            if boxes_cpu is not None and len(boxes_cpu) > 0:
                xyxy_arr = boxes_cpu.xyxy.numpy()
                for row in xyxy_arr:
                    cx = 0.5 * (float(row[0]) + float(row[2])) / float(w)
                    cy = float(row[3]) / float(h)
                    all_pts.append((cx, cy))

            tracks_arr = tracker.update(boxes_cpu, frame)
            if tracks_arr is not None and len(tracks_arr) > 0:
                for row in tracks_arr:
                    cls_id = int(row[6])
                    if cls_id not in COCO_VEHICLE_CLASSES:
                        continue
                    tid = int(row[4])
                    cx = 0.5 * (float(row[0]) + float(row[2])) / float(w)
                    cy = float(row[3]) / float(h)
                    trajs.setdefault(tid, []).append((cx, cy))

            sampled += 1
            raw_idx += 1

        if not all_pts or frame_w <= 0 or frame_h <= 0:
            return CountingLineConfig(), False

        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        mx = float(np.median(xs))
        my = float(np.median(ys))
        x_lo = max(0.05, float(np.percentile(xs, 5)) - 0.05)
        x_hi = min(0.95, float(np.percentile(xs, 95)) + 0.05)
        y_lo = max(0.05, float(np.percentile(ys, 5)) - 0.05)
        y_hi = min(0.97, float(np.percentile(ys, 95)) + 0.05)

        if x_hi - x_lo < 0.20:
            x_lo, x_hi = max(0.05, mx - 0.25), min(0.95, mx + 0.25)
        if y_hi - y_lo < 0.15:
            y_lo, y_hi = max(0.05, my - 0.20), min(0.97, my + 0.20)

        # Evaluate 4 candidate straight counting lines against real observed trajectories
        candidates = [
            CountingLineConfig(round(x_lo, 3), round(my, 3), round(x_hi, 3), round(my, 3), "any"),
            CountingLineConfig(round(mx, 3), round(y_lo, 3), round(mx, 3), round(y_hi, 3), "any"),
            CountingLineConfig(round(x_lo, 3), round(y_hi, 3), round(x_hi, 3), round(y_lo, 3), "any"),
            CountingLineConfig(round(x_lo, 3), round(y_lo, 3), round(x_hi, 3), round(y_hi, 3), "any"),
        ]

        best_cfg = candidates[0]
        best_score = -1
        for cand in candidates:
            q1 = (cand.x1, cand.y1)
            q2 = (cand.x2, cand.y2)
            crossings = 0
            for pts in trajs.values():
                if len(pts) < 2:
                    continue
                for i in range(1, len(pts)):
                    crossed, _ = _segments_intersect(pts[i - 1], pts[i], q1, q2)
                    if crossed:
                        crossings += 1
                        break
            if crossings > best_score:
                best_score = crossings
                best_cfg = cand

        return best_cfg, True
    finally:
        source.close()


def process_video_source(
    source: VideoSource,
    counting_line: CountingLineConfig,
    inference_fps: float = 1.0,
    roi_polygon: list[list[float]] | None = None,
    calibration: GeometryCalibrationConfig | None = None,
    confidence_threshold: float = 0.20,
    model_path: Path | str | None = None,
    on_frame_telemetry: Callable[[FrameVisionTelemetry], None] | None = None,
    stop_event: threading.Event | None = None,
    max_processed_frames: int | None = None,
    annotated_output_path: Path | None = None,
) -> dict[str, Any]:
    """Run OpenCV reading -> YOLO vehicle detection -> ByteTrack tracking -> unique line counting."""
    model = get_shared_yolo_model(model_path)
    eff_inf_fps = max(0.2, min(15.0, float(inference_fps)))
    tracker = create_bytetrack_tracker(
        track_high_thresh=max(0.15, min(0.35, confidence_threshold)),
        track_low_thresh=0.10,
        new_track_thresh=max(0.15, min(0.35, confidence_threshold)),
        track_buffer=max(20, int(round(eff_inf_fps * 6))),
        match_thresh=0.92,
    )

    source.open()
    processed_frames = 0
    raw_frame_idx = 0
    total_crossings = 0
    total_raw_detections = 0
    max_detections_in_frame = 0
    class_counts = {name: 0 for name in COCO_VEHICLE_CLASSES.values()}
    unique_track_ids_seen: set[int] = set()
    counted_ids: set[int] = set()
    last_video_time_sec = 0.0

    best_snapshot: dict[str, Any] | None = None
    best_snapshot_score = -1

    counter: LineCrossingCounter | None = None
    roi_mask: np.ndarray | None = None
    roi_area_px = 0

    try:
        native_fps = source.native_fps
        frame_stride = max(1, int(round(native_fps / eff_inf_fps)))

        while True:
            if stop_event is not None and stop_event.is_set():
                break
            ok, frame = source.read()
            if not ok or frame is None:
                break

            if raw_frame_idx % frame_stride != 0:
                raw_frame_idx += 1
                continue

            if max_processed_frames is not None and processed_frames >= max_processed_frames:
                break

            h, w = frame.shape[:2]
            if counter is None:
                counter = LineCrossingCounter(counting_line, w, h, calibration)
                roi_mask, roi_area_px = _build_roi_mask(roi_polygon, w, h)

            video_time_sec = raw_frame_idx / native_fps
            last_video_time_sec = video_time_sec
            now_epoch = time.time()
            imgsz = 960 if max(w, h) >= 1080 else 640

            # 1. Run YOLO detection under inference lock so shared model weights are thread-safe
            try:
                with _INFERENCE_LOCK:
                    results = model.predict(
                        frame,
                        classes=TARGET_CLASS_IDS,
                        conf=confidence_threshold,
                        imgsz=imgsz,
                        verbose=False,
                    )
                res0 = results[0]
            except Exception as exc:
                raise VisionProcessingError(f"YOLO inference failed at frame {raw_frame_idx}: {exc}") from exc

            # Collect raw YOLO boxes for telemetry and annotated preview
            raw_boxes_list: list[tuple[float, float, float, float, int, float]] = []
            boxes_cpu = res0.boxes.cpu()
            if boxes_cpu is not None and len(boxes_cpu) > 0:
                xyxy_np = boxes_cpu.xyxy.numpy()
                cls_np = boxes_cpu.cls.numpy()
                conf_np = boxes_cpu.conf.numpy()
                for i in range(len(xyxy_np)):
                    cid = int(cls_np[i])
                    if cid in COCO_VEHICLE_CLASSES:
                        raw_boxes_list.append(
                            (
                                float(xyxy_np[i][0]),
                                float(xyxy_np[i][1]),
                                float(xyxy_np[i][2]),
                                float(xyxy_np[i][3]),
                                cid,
                                float(conf_np[i]),
                            )
                        )
            total_raw_detections += len(raw_boxes_list)
            if len(raw_boxes_list) > max_detections_in_frame:
                max_detections_in_frame = len(raw_boxes_list)

            # 2. Pass detections to isolated per-camera ByteTrack tracker
            tracked_list: list[dict[str, Any]] = []
            boxes_xyxy: list[tuple[float, float, float, float]] = []
            try:
                tracks_arr = tracker.update(boxes_cpu, frame)
                if tracks_arr is not None and len(tracks_arr) > 0:
                    for row in tracks_arr:
                        # BYTETracker output row: [x1, y1, x2, y2, track_id, score, cls, idx]
                        x1, y1, x2, y2 = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                        tid = int(row[4])
                        score = float(row[5])
                        cls_id = int(row[6])
                        if cls_id not in COCO_VEHICLE_CLASSES:
                            continue
                        unique_track_ids_seen.add(tid)
                        boxes_xyxy.append((x1, y1, x2, y2))
                        tracked_list.append(
                            {
                                "track_id": tid,
                                "class_id": cls_id,
                                "confidence": score,
                                "xyxy": (x1, y1, x2, y2),
                            }
                        )
            except Exception as exc:
                raise VisionProcessingError(f"ByteTrack tracking failed at frame {raw_frame_idx}: {exc}") from exc

            # 3. Line crossing unique counting & optional calibrated metrics
            new_crossings, mean_speed_kmh, queue_length_m = counter.update(
                tracked_list,
                video_time_sec=video_time_sec,
                observed_epoch=now_epoch,
            )

            occupancy_pct: float | None = None
            if roi_mask is not None and roi_area_px > 0:
                occupancy_pct = _compute_calibrated_roi_occupancy(roi_mask, roi_area_px, boxes_xyxy)

            for ev in new_crossings:
                total_crossings += 1
                class_counts[ev.vehicle_class] = class_counts.get(ev.vehicle_class, 0) + 1
                counted_ids.add(ev.track_id)

            # Retain highest-value frame for annotated detection preview
            if annotated_output_path is not None:
                snap_score = len(tracked_list) * 3 + len(raw_boxes_list) + len(new_crossings) * 5
                if snap_score > best_snapshot_score:
                    best_snapshot_score = snap_score
                    best_snapshot = {
                        "frame": frame.copy(),
                        "tracked_list": list(tracked_list),
                        "raw_boxes": list(raw_boxes_list),
                        "frame_idx": raw_frame_idx,
                    }

            telemetry = FrameVisionTelemetry(
                frame_index=raw_frame_idx,
                video_time_sec=round(video_time_sec, 3),
                observed_epoch=now_epoch,
                active_tracks=len(tracked_list),
                new_crossings=new_crossings,
                road_occupancy_pct=occupancy_pct,
                mean_speed_kmh=mean_speed_kmh,
                queue_length_m=queue_length_m,
            )
            if on_frame_telemetry is not None:
                on_frame_telemetry(telemetry)

            processed_frames += 1
            raw_frame_idx += 1

        annotated_saved = False
        if annotated_output_path is not None and best_snapshot is not None:
            annotated_saved = _render_annotated_frame(
                frame=best_snapshot["frame"],
                tracked_list=best_snapshot["tracked_list"],
                raw_boxes=best_snapshot["raw_boxes"],
                counting_line=counting_line,
                counted_ids=counted_ids,
                frame_idx=best_snapshot["frame_idx"],
                total_crossings=total_crossings,
                output_path=annotated_output_path,
            )

        avg_dets = round(total_raw_detections / float(processed_frames), 1) if processed_frames > 0 else 0.0

        return {
            "processed_frames": processed_frames,
            "total_frames_read": raw_frame_idx,
            "native_fps": round(source.native_fps, 2),
            "inference_fps": eff_inf_fps,
            "video_duration_processed_sec": round(last_video_time_sec, 2),
            "unique_tracks_seen": len(unique_track_ids_seen),
            "unique_crossings": total_crossings,
            "avg_detections_per_frame": avg_dets,
            "max_detections_in_frame": max_detections_in_frame,
            "annotated_frame_saved": annotated_saved,
            "counted_track_ids": sorted(counted_ids),
            "class_counts": class_counts,
        }
    finally:
        source.close()
