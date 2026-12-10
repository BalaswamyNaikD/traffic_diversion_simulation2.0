"""End-to-end FastAPI endpoint tests covering Stages 1 through 8."""

import unittest
from fastapi.testclient import TestClient

from backend.main import app


class GodavariTrafficTwinApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_health_endpoint_all_capabilities_active(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["stage"], 8)
        for cap_key in ("sample_network", "osmnx_network", "uxsim_simulation", "ga_optimizer", "pdf_briefing"):
            self.assertTrue(data["capabilities"][cap_key], f"Expected {cap_key} to be True")

    def test_overview_endpoint_returns_osm_and_uxsim_metrics(self) -> None:
        response = self.client.get("/api/overview")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["stage"], 8)
        self.assertEqual(data["data_mode"], "OPENSTREETMAP_OSMNX")
        self.assertGreater(data["network_metrics"]["total_road_length_km"], 200)
        self.assertEqual(data["network_metrics"]["mapped_bridges"], 3)
        self.assertTrue(data["simulation_metrics"]["simulation_ready"])
        self.assertGreater(data["simulation_metrics"]["simulated_vehicle_count"], 500)

    def test_corridor_and_real_network_endpoints(self) -> None:
        real = self.client.get("/api/network/real")
        self.assertEqual(real.status_code, 200)
        self.assertEqual(len(real.json()["alternative_routes"]), 3)

        corridor = self.client.get("/api/corridor")
        self.assertEqual(corridor.status_code, 200)
        cdata = corridor.json()
        self.assertEqual(len(cdata["nodes"]), 14)
        self.assertGreaterEqual(len(cdata["links"]), 36)

    def test_baseline_and_gammon_closure_simulation(self) -> None:
        base_res = self.client.post(
            "/api/simulation/run",
            json={"duration_min": 60, "day_type": "weekday", "time_period": "evening", "deltan": 10},
        )
        self.assertEqual(base_res.status_code, 200)
        base = base_res.json()
        self.assertEqual(base["metrics"]["congestion_level"], "Free Flow")
        self.assertGreater(len(base["timeline"]), 10)

        closed_res = self.client.post(
            "/api/simulation/run",
            json={
                "duration_min": 60,
                "day_type": "weekday",
                "time_period": "evening",
                "deltan": 10,
                "incidents": [
                    {
                        "id": "gammon_1",
                        "target_type": "bridge_group",
                        "target_id": "gammon_bridge",
                        "incident_type": "full_closure",
                    }
                ],
            },
        )
        self.assertEqual(closed_res.status_code, 200)
        closed = closed_res.json()
        self.assertIn("L_GAMMON_BR_FWD", closed["availability"]["closed_link_ids"])
        self.assertGreater(closed["metrics"]["avg_travel_time_min"], base["metrics"]["avg_travel_time_min"])
        self.assertGreater(closed["metrics"]["max_queue_length_m"], base["metrics"]["max_queue_length_m"])

    def test_ga_optimizer_conservation_and_closed_bridge_exclusion(self) -> None:
        opt_res = self.client.post(
            "/api/optimizer/run",
            json={
                "simulation": {
                    "duration_min": 60,
                    "day_type": "weekday",
                    "time_period": "evening",
                    "incidents": [
                        {
                            "id": "gammon_opt",
                            "target_type": "bridge_group",
                            "target_id": "gammon_bridge",
                            "incident_type": "full_closure",
                        }
                    ],
                },
                "ga": {"population_size": 8, "generations": 4, "k_routes": 3},
            },
        )
        self.assertEqual(opt_res.status_code, 200)
        data = opt_res.json()
        self.assertGreaterEqual(data["execution_stats"]["uxsim_evaluations"], 8)
        self.assertEqual(len(data["convergence_history"]), 4)

        closed_links = set(data["availability"])
        for od in data["best_plan"]["od_allocations"]:
            share_sum = sum(r["share_pct"] for r in od["routes"])
            self.assertAlmostEqual(share_sum, 100.0, delta=0.5)
            for route in od["routes"]:
                for lid in route["link_ids"]:
                    self.assertNotIn(lid, closed_links)

    def test_three_way_comparison_persistence_and_pdf_export(self) -> None:
        comp_res = self.client.post(
            "/api/scenarios/compare",
            json={
                "simulation": {
                    "duration_min": 60,
                    "day_type": "weekday",
                    "time_period": "evening",
                    "incidents": [
                        {
                            "id": "gammon_cmp",
                            "target_type": "bridge_group",
                            "target_id": "gammon_bridge",
                            "incident_type": "full_closure",
                        }
                    ],
                },
                "ga": {"population_size": 8, "generations": 4, "k_routes": 3},
            },
        )
        self.assertEqual(comp_res.status_code, 200)
        comp = comp_res.json()
        self.assertEqual(len(comp["scenarios"]), 3)

        # Save, list, and delete scenario
        save_res = self.client.post(
            "/api/scenarios",
            json={"name": "Unit Test Gammon Closure", "comparison": comp, "parameters": comp["parameters"]},
        )
        self.assertEqual(save_res.status_code, 200)
        sid = save_res.json()["id"]

        list_res = self.client.get("/api/scenarios")
        self.assertEqual(list_res.status_code, 200)
        self.assertTrue(any(s["id"] == sid for s in list_res.json()["scenarios"]))

        del_res = self.client.delete(f"/api/scenarios/{sid}")
        self.assertEqual(del_res.status_code, 200)

        # Export Police Briefing PDF
        pdf_res = self.client.post(
            "/api/briefing/pdf",
            json={
                "scenario_name": "Unit Test Briefing",
                "parameters": comp["parameters"],
                "incidents": comp["incidents"],
                "comparison": comp,
            },
        )
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers["content-type"], "application/pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF"))
        self.assertGreater(len(pdf_res.content), 2500)


if __name__ == "__main__":
    unittest.main()
