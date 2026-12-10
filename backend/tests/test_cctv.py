"""Comprehensive unit and API integration tests for CCTV ingestion, YOLO + ByteTrack,
rolling 60-second analytics, congestion stability/hysteresis, NetworkX link mapping,
overlap deduplication, and UXsim/GA/Scenario integration.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import time
import unittest

import cv2
import numpy as np
from fastapi.testclient import TestClient

from backend.cctv_service import CCTVConfigError, CCTVService, MAPPING_PATH
from backend.corridor_network import get_corridor_graph
from backend.main import app
from backend.traffic_analytics import (
    CameraAnalyticsState,
    CrossingObservation,
    FrameMetricSample,
    evaluate_raw_congestion,
)
from backend.vision_service import (
    COCO_VEHICLE_CLASSES,
    CountingLineConfig,
    GeometryCalibrationConfig,
    LineCrossingCounter,
    create_bytetrack_tracker,
    get_shared_yolo_model,
)


def _create_test_mp4(path: Path, num_frames: int = 30, fps: float = 10.0) -> Path:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (320, 240))
    for i in range(num_frames):
        frame = np.full((240, 320, 3), 30, dtype=np.uint8)
        # Draw a moving rectangle across the frame
        y = int(20 + (i / max(num_frames - 1, 1)) * 180)
        cv2.rectangle(frame, (120, y), (180, min(235, y + 35)), (220, 220, 220), -1)
        writer.write(frame)
    writer.release()
    return path


class CCTVAnalyticsAndVisionTests(unittest.TestCase):
    def test_coco_vehicle_classes_and_yolo_model_reuse(self) -> None:
        self.assertEqual(
            COCO_VEHICLE_CLASSES,
            {1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"},
        )
        m1 = get_shared_yolo_model()
        m2 = get_shared_yolo_model()
        self.assertIs(m1, m2, "Pretrained YOLO model must be loaded once and reused.")

        # Verify ByteTrack tracker initializes cleanly per stream
        bt1 = create_bytetrack_tracker()
        bt2 = create_bytetrack_tracker()
        self.assertIsNot(bt1, bt2)

    def test_unique_line_crossing_never_double_counts_vehicle_across_100_frames(self) -> None:
        counter = LineCrossingCounter(
            line_config=CountingLineConfig(x1=0.1, y1=0.5, x2=0.9, y2=0.5, direction="any"),
            frame_width=200,
            frame_height=200,
            calibration=GeometryCalibrationConfig(calibrated=False),
        )

        total_crossings = []
        # Simulate one tracked vehicle (track_id=42) appearing across 100 frames and crossing y=100
        for frame_i in range(100):
            y_bottom = 20.0 + frame_i * 1.6  # moves from y=20 to y=178.4 across y=100
            tracks = [
                {
                    "track_id": 42,
                    "class_id": 2,
                    "confidence": 0.91,
                    "xyxy": (80.0, y_bottom - 20.0, 120.0, y_bottom),
                }
            ]
            crossings, speed_kmh, queue_m = counter.update(
                tracks, video_time_sec=float(frame_i), observed_epoch=1000.0 + frame_i
            )
            # Uncalibrated camera must NOT fabricate speed or queue length
            self.assertIsNone(speed_kmh)
            self.assertIsNone(queue_m)
            total_crossings.extend(crossings)

        self.assertEqual(
            len(total_crossings),
            1,
            "A single tracked vehicle visible in 100 frames must be counted exactly once on line crossing.",
        )
        self.assertEqual(total_crossings[0].track_id, 42)
        self.assertEqual(total_crossings[0].vehicle_class, "car")

    def test_rolling_60s_window_and_extrapolated_hourly_flow(self) -> None:
        state = CameraAnalyticsState(camera_id="cam_1", window_sec=60)
        # Add 10 crossings at t=10..19s and 5 crossings at t=80..84s
        for idx in range(10):
            state.add_observation(
                CrossingObservation(
                    track_id=idx + 1,
                    vehicle_class="car",
                    timeline_sec=10.0 + idx,
                    observed_epoch=1010.0 + idx,
                )
            )
        snap1 = state.recompute_analytics(
            reference_timeline_sec=20.0,
            now_epoch=1020.0,
            road_capacity_veh_hr=3600.0,
        )
        self.assertEqual(snap1["unique_crossings_window"], 10)
        self.assertEqual(snap1["estimated_hourly_flow"], 600.0)  # 10 * 60
        self.assertAlmostEqual(snap1["vc_ratio"], 600.0 / 3600.0, places=3)
        self.assertIsNone(snap1["road_occupancy_pct"])
        self.assertIsNone(snap1["speed_kmh"])
        self.assertIsNone(snap1["queue_length_m"])

        # Advance to t=90s -> observations at t=10..19s (older than 30s) must expire!
        for idx in range(5):
            state.add_observation(
                CrossingObservation(
                    track_id=100 + idx,
                    vehicle_class="truck",
                    timeline_sec=80.0 + idx,
                    observed_epoch=1080.0 + idx,
                )
            )
        snap2 = state.recompute_analytics(
            reference_timeline_sec=90.0,
            now_epoch=1090.0,
            road_capacity_veh_hr=3600.0,
        )
        self.assertEqual(snap2["unique_crossings_window"], 5)
        self.assertEqual(snap2["cumulative_unique_crossings"], 15)
        self.assertEqual(snap2["estimated_hourly_flow"], 300.0)
        self.assertEqual(snap2["vehicle_classification_window"]["truck"], 5)
        self.assertEqual(snap2["vehicle_classification_window"]["car"], 0)
        self.assertEqual(snap2["analytics_updates_count"], 2)

    def test_congestion_two_of_three_unavailable_not_zero_and_stability_hysteresis(self) -> None:
        # 2-of-3 rule: V/C=0.95 (Severe), Occupancy=30% (High), Speed=45/60=75% (Free) -> High (2 metrics >= High)
        ev1 = evaluate_raw_congestion(
            vc_ratio=0.95,
            road_occupancy_pct=30.0,
            speed_kmh=45.0,
            calibrated_free_flow_speed_kmh=60.0,
        )
        self.assertEqual(ev1["raw_level"], "High")
        self.assertEqual(ev1["available_metrics_count"], 3)

        # Unavailable metrics must NOT be treated as zero:
        # Only V/C=0.92 available -> Severe (not diluted by missing occupancy/speed)
        ev2 = evaluate_raw_congestion(
            vc_ratio=0.92,
            road_occupancy_pct=None,
            speed_kmh=None,
            calibrated_free_flow_speed_kmh=None,
        )
        self.assertEqual(ev2["raw_level"], "Severe")
        self.assertEqual(ev2["available_metrics_count"], 1)

        # Zero available metrics -> Unavailable
        ev0 = evaluate_raw_congestion(None, None, None, None)
        self.assertEqual(ev0["raw_level"], "Unavailable")

        # Stability: require 2 consecutive updates before switching category + hysteresis on downgrade
        state = CameraAnalyticsState(camera_id="cam_test", window_sec=60)
        # Initial Free observation (5 crossings => 300 veh/hr vs 1200 cap => V/C 0.25)
        for i in range(5):
            state.add_observation(CrossingObservation(i + 1, "car", 10.0, 1010.0))
        s_init = state.recompute_analytics(10.0, 1010.0, road_capacity_veh_hr=1200.0)
        self.assertEqual(s_init["congestion_level"], "Free")

        # Jump to Severe (20 crossings => 1200 veh/hr => V/C 1.0) -> 1st update holds Free (pending Severe)
        for i in range(15):
            state.add_observation(CrossingObservation(100 + i, "car", 20.0, 1020.0))
        s_up1 = state.recompute_analytics(20.0, 1020.0, road_capacity_veh_hr=1200.0)
        self.assertEqual(s_up1["raw_congestion_level"], "Severe")
        self.assertEqual(s_up1["congestion_level"], "Free")
        self.assertEqual(s_up1["pending_consecutive_updates"], 1)

        # 2nd consecutive Severe update switches to Severe
        s_up2 = state.recompute_analytics(30.0, 1030.0, road_capacity_veh_hr=1200.0)
        self.assertEqual(s_up2["congestion_level"], "Severe")

        # Hysteresis check: V/C=0.88 is below 0.90 threshold, but above 0.90 - 0.05 = 0.85, so stays Severe!
        ev_hyst = evaluate_raw_congestion(
            vc_ratio=0.88,
            road_occupancy_pct=None,
            speed_kmh=None,
            calibrated_free_flow_speed_kmh=None,
            current_stable_level="Severe",
        )
        self.assertEqual(ev_hyst["raw_level"], "Severe")


class CCTVServiceAndApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="gtt_cctv_test_"))
        cls.sample_mp4 = _create_test_mp4(cls.tmp_dir / "sample_traffic.mp4", num_frames=20, fps=10.0)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_cctv_mapping_uses_actual_networkx_links_and_deduplicates_overlap(self) -> None:
        tmp_map = self.tmp_dir / "cctv_mapping.json"
        shutil.copy(MAPPING_PATH, tmp_map)
        svc = CCTVService(mapping_path=tmp_map, upload_dir=self.tmp_dir / "uploads")

        corridor_links = {l["id"] for l in get_corridor_graph()["links"]}
        res = svc.get_results()
        self.assertEqual(len(res["cameras"]), 3)
        for cam in res["cameras"]:
            self.assertTrue(cam["mapping_valid"])
            self.assertIn(cam["link_id"], corridor_links)
            self.assertIsNotNone(cam["map_position"])

        # Reject invalid road-link ID
        with self.assertRaises(CCTVConfigError):
            svc.update_camera_mapping("cam_1", link_id="INVENTED_FAKE_LINK_999")

        # Overlap deduplication test: map cam_2 to same link as cam_1, inject observations on both
        svc.update_camera_mapping("cam_2", link_id="L_GAMMON_BR_FWD")
        now = time.time()
        for cid, count in (("cam_1", 12), ("cam_2", 14)):
            cam = svc._cameras[cid]
            for i in range(count):
                cam.analytics.add_observation(CrossingObservation(i + 1, "car", 30.0, now))
            cam.analytics.recompute_analytics(30.0, now, cam.road_capacity_veh_hr)
            cam.status = "ready"
            cam.last_processed_epoch = now

        snap = svc.build_observation_snapshot(now_epoch=now)
        self.assertTrue(snap["overlap_deduplicated"])
        self.assertEqual(snap["active_observed_links"], 1, "Overlapping cameras must not double-count.")

        # Stale observations must be excluded from active snapshot
        stale_snap = svc.build_observation_snapshot(now_epoch=now + 600.0)
        self.assertEqual(stale_snap["active_observed_links"], 0)

        # Missing / unavailable camera must NOT silently convert into zero traffic
        svc.update_camera_mapping("cam_3", unavailable=True)
        res_unavail = svc.get_results()
        cam3 = next(c for c in res_unavail["cameras"] if c["camera_id"] == "cam_3")
        self.assertEqual(cam3["status"], "unavailable")
        self.assertIsNone(cam3["latest_analytics"])

    def test_upload_process_and_status_api_endpoints(self) -> None:
        # 1. Invalid video format rejected
        bad_res = self.client.post(
            "/api/cctv/upload/cam_1",
            files={"file": ("notes.txt", b"not a video", "text/plain")},
        )
        self.assertEqual(bad_res.status_code, 400)

        # 2. Upload MP4 footage to all three cameras
        mp4_bytes = self.sample_mp4.read_bytes()
        for cid in ("cam_1", "cam_2", "cam_3"):
            up_res = self.client.post(
                f"/api/cctv/upload/{cid}",
                files={"file": (f"{cid}_clip.mp4", mp4_bytes, "video/mp4")},
            )
            self.assertEqual(up_res.status_code, 200, up_res.text)
            self.assertEqual(up_res.json()["status"], "uploaded")
            self.assertTrue(up_res.json()["has_video"])

        # 3. Process cam_1 synchronously (verifies full OpenCV -> YOLO -> ByteTrack -> Analytics)
        proc_res = self.client.post("/api/cctv/process/cam_1?sync=true")
        self.assertEqual(proc_res.status_code, 200, proc_res.text)
        cam1_data = proc_res.json()
        self.assertEqual(cam1_data["status"], "ready")
        self.assertGreaterEqual(cam1_data["processed_frames"], 1)
        self.assertIsNotNone(cam1_data["latest_analytics"])
        # Uncalibrated geometry must report None (displayed as "Not available"), never fabricated
        self.assertIsNone(cam1_data["latest_analytics"]["speed_kmh"])
        self.assertIsNone(cam1_data["latest_analytics"]["road_occupancy_pct"])
        self.assertIsNone(cam1_data["latest_analytics"]["queue_length_m"])

        # 4. Verify non-blocking background processing on cam_2
        bg_res = self.client.post("/api/cctv/process/cam_2")
        self.assertEqual(bg_res.status_code, 200)
        self.assertIn(bg_res.json()["status"], ("queued", "processing", "ready"))

        # Status & results endpoints respond immediately
        st_res = self.client.get("/api/cctv/status")
        self.assertEqual(st_res.status_code, 200)
        self.assertEqual(st_res.json()["total_cameras"], 3)

        res_all = self.client.get("/api/cctv/results")
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(len(res_all.json()["cameras"]), 3)

        # Wait briefly for cam_2 background worker to finish cleanly
        for _ in range(30):
            s = self.client.get("/api/cctv/status").json()
            c2 = next(c for c in s["cameras"] if c["camera_id"] == "cam_2")
            if c2["status"] == "ready":
                break
            time.sleep(0.2)

    def test_cctv_informed_simulation_ga_and_comparison_demand_labeling(self) -> None:
        # Pass explicit observed CCTV link flow on Gammon Bridge forward link
        observed = {
            "L_GAMMON_BR_FWD": {
                "camera_id": "cam_1",
                "estimated_hourly_flow": 1800.0,
                "vc_ratio": 0.50,
                "congestion_level": "Moderate",
            }
        }
        sim_res = self.client.post(
            "/api/simulation/run",
            json={
                "duration_min": 60,
                "day_type": "weekday",
                "time_period": "evening",
                "deltan": 10,
                "observed_link_flows": observed,
            },
        )
        self.assertEqual(sim_res.status_code, 200, sim_res.text)
        sdata = sim_res.json()
        self.assertEqual(sdata["demand_source"], "OD_ESTIMATED")
        self.assertIn("L_GAMMON_BR_FWD", sdata["data_source_summary"]["cctv_measured_links"])
        self.assertGreater(sdata["data_source_summary"]["od_estimated_count"], 0)
        self.assertGreater(sdata["data_source_summary"]["synthetic_fallback_count"], 0)

        # Unobserved OD pairs stay SYNTHETIC_FALLBACK while observed corridor OD pairs are OD_ESTIMATED
        sources_by_od = {d["id"]: d["demand_source"] for d in sdata["demands"]}
        self.assertEqual(sources_by_od["OD_NH16_EB"], "OD_ESTIMATED")
        self.assertEqual(sources_by_od["OD_NH16_WB"], "SYNTHETIC_FALLBACK")

        # Invalid link ID in observed_link_flows must be rejected
        bad_sim = self.client.post(
            "/api/simulation/run",
            json={
                "duration_min": 60,
                "observed_link_flows": {"FAKE_LINK": {"estimated_hourly_flow": 500}},
            },
        )
        self.assertEqual(bad_sim.status_code, 400)

        # GA optimization and 3-way comparison with CCTV observations + Gammon Bridge closure
        cmp_res = self.client.post(
            "/api/scenarios/compare",
            json={
                "simulation": {
                    "duration_min": 60,
                    "day_type": "weekday",
                    "time_period": "evening",
                    "observed_link_flows": observed,
                    "incidents": [
                        {
                            "id": "gammon_cctv_closure",
                            "target_type": "bridge_group",
                            "target_id": "gammon_bridge",
                            "incident_type": "full_closure",
                        }
                    ],
                },
                "ga": {"population_size": 6, "generations": 3, "k_routes": 3},
            },
        )
        self.assertEqual(cmp_res.status_code, 200, cmp_res.text)
        cdata = cmp_res.json()
        self.assertEqual(cdata["demand_source"], "OD_ESTIMATED")
        self.assertEqual(len(cdata["scenarios"]), 3)


if __name__ == "__main__":
    unittest.main()
