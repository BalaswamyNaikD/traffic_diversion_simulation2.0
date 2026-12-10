"""Traffic analytics, rolling 60-second window aggregation, and stable congestion classification.

Implements:
- Configurable processing/analytics timing schedule (10s analytics, 60s rolling window, 15m summaries).
- Extrapolated hourly flow strictly as (unique vehicle crossings in latest 60s window * 60),
  explicitly labeled as an estimated hourly rate.
- Four-level congestion classification (Free, Moderate, High, Severe) using prototype thresholds
  for V/C ratio, calibrated road occupancy, and calibrated speed ratio via a two-out-of-three rule
  across available metrics only (unavailable metrics are never treated as zero).
- Stability requiring 2 consecutive analytics updates plus hysteresis when downgrading.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

VEHICLE_CLASSES = ("car", "motorcycle", "bus", "truck", "bicycle")

CONGESTION_LEVELS = ("Free", "Moderate", "High", "Severe")
LEVEL_TO_RANK = {lvl: idx for idx, lvl in enumerate(CONGESTION_LEVELS)}
RANK_TO_LEVEL = {idx: lvl for idx, lvl in enumerate(CONGESTION_LEVELS)}

# Initial prototype calibration thresholds (explicitly not universal standards)
VC_THRESHOLDS = (0.50, 0.70, 0.90)  # Moderate, High, Severe
OCCUPANCY_THRESHOLDS = (15.0, 25.0, 40.0)  # Moderate, High, Severe (%)
SPEED_RATIO_THRESHOLDS = (0.75, 0.60, 0.40)  # Below 75% Moderate, below 60% High, below 40% Severe

# Hysteresis margins when transitioning downward to a lower congestion category
VC_HYSTERESIS_MARGIN = 0.05
OCC_HYSTERESIS_MARGIN = 3.0
SPEED_RATIO_HYSTERESIS_MARGIN = 0.04


@dataclass
class TimingConfig:
    video_reading_mode: str = "continuous"
    yolo_inference_fps: float = 1.0
    analytics_interval_sec: int = 10
    congestion_window_sec: int = 60
    dashboard_refresh_sec: int = 10
    main_simulation_interval_sec: int = 60
    ga_optimization_min_interval_sec: int = 60
    ga_optimization_max_interval_sec: int = 300
    historical_summary_interval_sec: int = 900
    stale_threshold_sec: int = 180

    def to_dict(self) -> dict[str, Any]:
        return {
            "video_reading_mode": self.video_reading_mode,
            "yolo_inference_fps": self.yolo_inference_fps,
            "analytics_interval_sec": self.analytics_interval_sec,
            "congestion_window_sec": self.congestion_window_sec,
            "dashboard_refresh_sec": self.dashboard_refresh_sec,
            "main_simulation_interval_sec": self.main_simulation_interval_sec,
            "ga_optimization_min_interval_sec": self.ga_optimization_min_interval_sec,
            "ga_optimization_max_interval_sec": self.ga_optimization_max_interval_sec,
            "historical_summary_interval_sec": self.historical_summary_interval_sec,
            "stale_threshold_sec": self.stale_threshold_sec,
        }


@dataclass
class CrossingObservation:
    track_id: int
    vehicle_class: str
    timeline_sec: float
    observed_epoch: float
    speed_kmh: float | None = None


@dataclass
class FrameMetricSample:
    timeline_sec: float
    observed_epoch: float
    road_occupancy_pct: float | None = None
    speed_kmh: float | None = None
    queue_length_m: float | None = None


def _rank_vc(vc_ratio: float, current_rank: int | None = None) -> int:
    """Rank V/C ratio with optional downgrade hysteresis."""
    t_mod, t_high, t_sev = VC_THRESHOLDS
    if current_rank is not None:
        if current_rank >= 3 and vc_ratio >= (t_sev - VC_HYSTERESIS_MARGIN):
            return 3
        if current_rank >= 2 and vc_ratio >= (t_high - VC_HYSTERESIS_MARGIN):
            return 2 if vc_ratio < t_sev else 3
        if current_rank >= 1 and vc_ratio >= (t_mod - VC_HYSTERESIS_MARGIN):
            if vc_ratio >= t_sev:
                return 3
            if vc_ratio >= t_high:
                return 2
            return 1

    if vc_ratio >= t_sev:
        return 3
    if vc_ratio >= t_high:
        return 2
    if vc_ratio >= t_mod:
        return 1
    return 0


def _rank_occupancy(occupancy_pct: float, current_rank: int | None = None) -> int:
    """Rank calibrated road occupancy (%) with optional downgrade hysteresis."""
    t_mod, t_high, t_sev = OCCUPANCY_THRESHOLDS
    if current_rank is not None:
        if current_rank >= 3 and occupancy_pct >= (t_sev - OCC_HYSTERESIS_MARGIN):
            return 3
        if current_rank >= 2 and occupancy_pct >= (t_high - OCC_HYSTERESIS_MARGIN):
            return 2 if occupancy_pct < t_sev else 3
        if current_rank >= 1 and occupancy_pct >= (t_mod - OCC_HYSTERESIS_MARGIN):
            if occupancy_pct >= t_sev:
                return 3
            if occupancy_pct >= t_high:
                return 2
            return 1

    if occupancy_pct >= t_sev:
        return 3
    if occupancy_pct >= t_high:
        return 2
    if occupancy_pct >= t_mod:
        return 1
    return 0


def _rank_speed_ratio(speed_ratio: float, current_rank: int | None = None) -> int:
    """Rank calibrated speed relative to free-flow speed (0..1+) with optional downgrade hysteresis."""
    t_free, t_mod, t_high = SPEED_RATIO_THRESHOLDS
    if current_rank is not None:
        if current_rank >= 3 and speed_ratio < (t_high + SPEED_RATIO_HYSTERESIS_MARGIN):
            return 3
        if current_rank >= 2 and speed_ratio < (t_mod + SPEED_RATIO_HYSTERESIS_MARGIN):
            return 3 if speed_ratio < t_high else 2
        if current_rank >= 1 and speed_ratio < (t_free + SPEED_RATIO_HYSTERESIS_MARGIN):
            if speed_ratio < t_high:
                return 3
            if speed_ratio < t_mod:
                return 2
            return 1

    if speed_ratio < t_high:
        return 3
    if speed_ratio < t_mod:
        return 2
    if speed_ratio < t_free:
        return 1
    return 0


def evaluate_raw_congestion(
    vc_ratio: float | None,
    road_occupancy_pct: float | None,
    speed_kmh: float | None,
    calibrated_free_flow_speed_kmh: float | None,
    current_stable_level: str | None = None,
) -> dict[str, Any]:
    """Classify congestion using a 2-of-3 rule across available metrics only."""
    cur_rank = LEVEL_TO_RANK.get(current_stable_level) if current_stable_level in LEVEL_TO_RANK else None
    metric_ranks: dict[str, int] = {}
    metric_levels: dict[str, str] = {}

    if vc_ratio is not None:
        r = _rank_vc(vc_ratio, cur_rank)
        metric_ranks["vc_ratio"] = r
        metric_levels["vc_ratio"] = RANK_TO_LEVEL[r]

    if road_occupancy_pct is not None:
        r = _rank_occupancy(road_occupancy_pct, cur_rank)
        metric_ranks["road_occupancy"] = r
        metric_levels["road_occupancy"] = RANK_TO_LEVEL[r]

    speed_ratio: float | None = None
    if (
        speed_kmh is not None
        and calibrated_free_flow_speed_kmh is not None
        and calibrated_free_flow_speed_kmh > 0.0
    ):
        speed_ratio = round(speed_kmh / calibrated_free_flow_speed_kmh, 3)
        r = _rank_speed_ratio(speed_ratio, cur_rank)
        metric_ranks["speed_ratio"] = r
        metric_levels["speed_ratio"] = RANK_TO_LEVEL[r]

    available_count = len(metric_ranks)
    if available_count == 0:
        return {
            "raw_level": "Unavailable",
            "available_metrics_count": 0,
            "classification_rule": "insufficient_metrics",
            "metric_levels": {},
            "speed_ratio": None,
        }

    ranks = list(metric_ranks.values())
    if available_count >= 2:
        # Highest congestion rank supported by at least 2 available metrics
        chosen_rank = 0
        for candidate_rank in (3, 2, 1):
            if sum(1 for r in ranks if r >= candidate_rank) >= 2:
                chosen_rank = candidate_rank
                break
        rule_name = "two_of_three_available" if available_count == 3 else "two_of_two_available"
    else:
        # Only one calibrated/available metric (typically V/C ratio before ROI/geometry calibration)
        chosen_rank = ranks[0]
        rule_name = "single_available_metric"

    return {
        "raw_level": RANK_TO_LEVEL[chosen_rank],
        "available_metrics_count": available_count,
        "classification_rule": rule_name,
        "metric_levels": metric_levels,
        "speed_ratio": speed_ratio,
    }


class CameraAnalyticsState:
    """Maintains rolling 60-second window, 10-second analytics snapshots, stability & 15-min history."""

    def __init__(self, camera_id: str, window_sec: int = 60, history_interval_sec: int = 900) -> None:
        self.camera_id = camera_id
        self.window_sec = max(10, int(window_sec))
        self.history_interval_sec = max(60, int(history_interval_sec))

        self._crossings: deque[CrossingObservation] = deque()
        self._samples: deque[FrameMetricSample] = deque()
        self._cumulative_counts: dict[str, int] = {cls: 0 for cls in VEHICLE_CLASSES}
        self._cumulative_total = 0

        # Stability state: require 2 consecutive updates before switching congestion category
        self.stable_congestion_level: str = "Unavailable"
        self._pending_level: str | None = None
        self._pending_streak: int = 0
        self.analytics_updates_count: int = 0

        self.latest_snapshot: dict[str, Any] | None = None
        self.last_analytics_epoch: float | None = None
        self.last_timeline_sec: float = 0.0
        self.historical_summaries: list[dict[str, Any]] = []
        self._history_bucket_start_epoch: float | None = None
        self._history_bucket_snapshots: list[dict[str, Any]] = []

    def reset(self) -> None:
        self._crossings.clear()
        self._samples.clear()
        self._cumulative_counts = {cls: 0 for cls in VEHICLE_CLASSES}
        self._cumulative_total = 0
        self.stable_congestion_level = "Unavailable"
        self._pending_level = None
        self._pending_streak = 0
        self.analytics_updates_count = 0
        self.latest_snapshot = None
        self.last_analytics_epoch = None
        self.last_timeline_sec = 0.0

    def add_observation(self, obs: CrossingObservation) -> None:
        self._crossings.append(obs)
        self._cumulative_total += 1
        cls = obs.vehicle_class if obs.vehicle_class in self._cumulative_counts else "car"
        self._cumulative_counts[cls] = self._cumulative_counts.get(cls, 0) + 1
        if obs.timeline_sec > self.last_timeline_sec:
            self.last_timeline_sec = obs.timeline_sec

    def add_frame_sample(self, sample: FrameMetricSample) -> None:
        self._samples.append(sample)
        if sample.timeline_sec > self.last_timeline_sec:
            self.last_timeline_sec = sample.timeline_sec

    def _prune_expired(self, reference_timeline_sec: float) -> None:
        cutoff = reference_timeline_sec - float(self.window_sec)
        while self._crossings and self._crossings[0].timeline_sec < cutoff:
            self._crossings.popleft()
        while self._samples and self._samples[0].timeline_sec < cutoff:
            self._samples.popleft()

    def _apply_stability(self, raw_level: str) -> tuple[str, bool]:
        """Require 2 consecutive updates before switching categories (except initializing from Unavailable)."""
        if raw_level == "Unavailable":
            if self.stable_congestion_level == "Unavailable":
                return "Unavailable", False
            # Do not silently clear to Free; require 2 updates to mark Unavailable
            if self._pending_level == "Unavailable":
                self._pending_streak += 1
            else:
                self._pending_level = "Unavailable"
                self._pending_streak = 1
            if self._pending_streak >= 2:
                self.stable_congestion_level = "Unavailable"
                self._pending_level = None
                self._pending_streak = 0
                return self.stable_congestion_level, True
            return self.stable_congestion_level, False

        if self.stable_congestion_level == "Unavailable":
            # First valid assessment sets initial baseline after observation window has data;
            # subsequent category transitions strictly require 2 consecutive updates.
            self.stable_congestion_level = raw_level
            self._pending_level = None
            self._pending_streak = 0
            return self.stable_congestion_level, True

        if raw_level == self.stable_congestion_level:
            self._pending_level = None
            self._pending_streak = 0
            return self.stable_congestion_level, False

        if self._pending_level == raw_level:
            self._pending_streak += 1
        else:
            self._pending_level = raw_level
            self._pending_streak = 1

        if self._pending_streak >= 2:
            self.stable_congestion_level = raw_level
            self._pending_level = None
            self._pending_streak = 0
            return self.stable_congestion_level, True

        return self.stable_congestion_level, False

    def recompute_analytics(
        self,
        reference_timeline_sec: float,
        now_epoch: float,
        road_capacity_veh_hr: float | None,
        calibrated_free_flow_speed_kmh: float | None = None,
        has_valid_observations: bool = True,
    ) -> dict[str, Any]:
        """Recalculate rolling 60-second traffic metrics and stable congestion classification."""
        self._prune_expired(reference_timeline_sec)
        self.analytics_updates_count += 1
        self.last_analytics_epoch = now_epoch
        self.last_timeline_sec = max(self.last_timeline_sec, reference_timeline_sec)

        window_counts = {cls: 0 for cls in VEHICLE_CLASSES}
        for obs in self._crossings:
            cls = obs.vehicle_class if obs.vehicle_class in window_counts else "car"
            window_counts[cls] += 1
        unique_crossings_window = len(self._crossings)

        # Prompt formula: Hourly flow = unique vehicle crossings in latest 60-second window * 60
        vehicles_per_min: float | None = None
        estimated_hourly_flow: float | None = None
        vc_ratio: float | None = None

        if has_valid_observations:
            vehicles_per_min = round(unique_crossings_window * (60.0 / float(self.window_sec)), 2)
            estimated_hourly_flow = round(unique_crossings_window * 60.0, 1)
            if road_capacity_veh_hr is not None and road_capacity_veh_hr > 0.0:
                vc_ratio = round(estimated_hourly_flow / float(road_capacity_veh_hr), 3)

        occ_vals = [s.road_occupancy_pct for s in self._samples if s.road_occupancy_pct is not None]
        spd_vals = [s.speed_kmh for s in self._samples if s.speed_kmh is not None]
        q_vals = [s.queue_length_m for s in self._samples if s.queue_length_m is not None]

        road_occupancy_pct = round(sum(occ_vals) / len(occ_vals), 2) if occ_vals else None
        speed_kmh = round(sum(spd_vals) / len(spd_vals), 2) if spd_vals else None
        queue_length_m = round(max(q_vals), 1) if q_vals else None

        eval_info = evaluate_raw_congestion(
            vc_ratio=vc_ratio,
            road_occupancy_pct=road_occupancy_pct,
            speed_kmh=speed_kmh,
            calibrated_free_flow_speed_kmh=calibrated_free_flow_speed_kmh,
            current_stable_level=self.stable_congestion_level,
        )
        stable_level, switched = self._apply_stability(eval_info["raw_level"])

        snapshot = {
            "camera_id": self.camera_id,
            "updated_at_utc": datetime.fromtimestamp(now_epoch, tz=timezone.utc).isoformat(),
            "updated_epoch": now_epoch,
            "window_sec": self.window_sec,
            "window_end_timeline_sec": round(reference_timeline_sec, 2),
            "unique_crossings_window": unique_crossings_window if has_valid_observations else None,
            "cumulative_unique_crossings": self._cumulative_total if has_valid_observations else None,
            "vehicle_classification_window": window_counts if has_valid_observations else None,
            "vehicle_classification_cumulative": dict(self._cumulative_counts) if has_valid_observations else None,
            "vehicles_per_min": vehicles_per_min,
            "estimated_hourly_flow": estimated_hourly_flow,
            "estimated_hourly_flow_note": (
                "Estimated hourly rate (unique crossings in latest 60-second window × 60; "
                "not an actual 1-hour vehicle count)."
            ),
            "road_capacity_veh_hr": road_capacity_veh_hr,
            "vc_ratio": vc_ratio,
            "road_occupancy_pct": road_occupancy_pct,
            "speed_kmh": speed_kmh,
            "speed_ratio_to_free_flow": eval_info["speed_ratio"],
            "queue_length_m": queue_length_m,
            "congestion_level": stable_level,
            "raw_congestion_level": eval_info["raw_level"],
            "congestion_switched": switched,
            "pending_congestion_level": self._pending_level,
            "pending_consecutive_updates": self._pending_streak,
            "available_metrics_count": eval_info["available_metrics_count"],
            "classification_rule": eval_info["classification_rule"],
            "metric_levels": eval_info["metric_levels"],
            "threshold_note": "Initial prototype calibration thresholds, not official universal standards.",
            "analytics_updates_count": self.analytics_updates_count,
        }

        self.latest_snapshot = snapshot
        self._record_historical_bucket(snapshot, now_epoch)
        return snapshot

    def _record_historical_bucket(self, snapshot: dict[str, Any], now_epoch: float) -> None:
        if self._history_bucket_start_epoch is None:
            self._history_bucket_start_epoch = now_epoch
        self._history_bucket_snapshots.append(snapshot)

        if (now_epoch - self._history_bucket_start_epoch) >= float(self.history_interval_sec):
            self.flush_historical_summary(now_epoch)

    def flush_historical_summary(self, now_epoch: float) -> dict[str, Any] | None:
        if not self._history_bucket_snapshots:
            return None
        snaps = self._history_bucket_snapshots
        flows = [s["estimated_hourly_flow"] for s in snaps if s.get("estimated_hourly_flow") is not None]
        vcs = [s["vc_ratio"] for s in snaps if s.get("vc_ratio") is not None]
        summary = {
            "bucket_start_utc": datetime.fromtimestamp(
                self._history_bucket_start_epoch or now_epoch, tz=timezone.utc
            ).isoformat(),
            "bucket_end_utc": datetime.fromtimestamp(now_epoch, tz=timezone.utc).isoformat(),
            "sample_count": len(snaps),
            "avg_estimated_hourly_flow": round(sum(flows) / len(flows), 1) if flows else None,
            "peak_estimated_hourly_flow": round(max(flows), 1) if flows else None,
            "avg_vc_ratio": round(sum(vcs) / len(vcs), 3) if vcs else None,
            "latest_congestion_level": snaps[-1]["congestion_level"],
        }
        self.historical_summaries.append(summary)
        self.historical_summaries = self.historical_summaries[-96:]  # retain up to 24h of 15m buckets
        self._history_bucket_start_epoch = now_epoch
        self._history_bucket_snapshots = []
        return summary
