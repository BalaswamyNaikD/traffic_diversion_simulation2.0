"""Stage 6: Three-way scenario comparison & JSON persistence for saved diversion plans."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
import uuid

from backend.ga_optimizer import GAConfig, run_ga_diversion_optimization
from backend.traffic_simulation import IncidentConfig, SimulationRequestConfig, run_uxsim_simulation

DATA_DIR = Path(__file__).resolve().parent / "data"
SCENARIOS_PATH = DATA_DIR / "scenarios.json"


def _load_saved_list() -> list[dict[str, Any]]:
    if not SCENARIOS_PATH.exists():
        return []
    try:
        with open(SCENARIOS_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_saved_list(items: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(SCENARIOS_PATH, "w", encoding="utf-8") as fh:
        json.dump(items, fh, indent=2)


def list_saved_scenarios() -> list[dict[str, Any]]:
    items = _load_saved_list()
    return sorted(items, key=lambda s: s.get("created_at_utc", ""), reverse=True)


def save_scenario(payload: dict[str, Any]) -> dict[str, Any]:
    items = _load_saved_list()
    scenario_id = payload.get("id") or f"SCN-{uuid.uuid4().hex[:8].upper()}"
    record = {
        "id": scenario_id,
        "name": payload.get("name") or "Rajamahendravaram Diversion Plan",
        "notes": payload.get("notes") or "",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "parameters": payload.get("parameters", {}),
        "incidents": payload.get("incidents", []),
        "comparison": payload.get("comparison"),
        "ga_result": payload.get("ga_result"),
    }
    items = [it for it in items if it.get("id") != scenario_id]
    items.insert(0, record)
    _write_saved_list(items[:25])
    return record


def delete_saved_scenario(scenario_id: str) -> bool:
    items = _load_saved_list()
    filtered = [it for it in items if it.get("id") != scenario_id]
    if len(filtered) == len(items):
        return False
    _write_saved_list(filtered)
    return True


def run_three_way_comparison(
    sim_config: SimulationRequestConfig,
    ga_config: GAConfig | None = None,
    existing_baseline: dict[str, Any] | None = None,
    existing_unoptimized: dict[str, Any] | None = None,
    existing_ga_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare (1) Normal Baseline, (2) Bridge Closure Unoptimized DUO, and (3) GA-Optimized Diversion."""
    incidents = sim_config.incidents
    if not incidents:
        incidents = [
            IncidentConfig(
                id="gammon_default",
                target_type="bridge_group",
                target_id="gammon_bridge",
                incident_type="full_closure",
                description="Gammon Bridge (NH-16) full closure",
            )
        ]

    baseline_sim = existing_baseline or run_uxsim_simulation(
        SimulationRequestConfig(
            duration_min=sim_config.duration_min,
            day_type=sim_config.day_type,
            time_period=sim_config.time_period,
            demand_scale_pct=sim_config.demand_scale_pct,
            deltan=5,
            incidents=[],
            excluded_link_ids=[],
            include_timeline=False,
            cctv_snapshot=sim_config.cctv_snapshot,
        )
    )

    unopt_sim = existing_unoptimized or run_uxsim_simulation(
        SimulationRequestConfig(
            duration_min=sim_config.duration_min,
            day_type=sim_config.day_type,
            time_period=sim_config.time_period,
            demand_scale_pct=sim_config.demand_scale_pct,
            deltan=5,
            incidents=incidents,
            excluded_link_ids=sim_config.excluded_link_ids,
            include_timeline=False,
            cctv_snapshot=sim_config.cctv_snapshot,
        )
    )

    ga_res = existing_ga_result or run_ga_diversion_optimization(
        SimulationRequestConfig(
            duration_min=sim_config.duration_min,
            day_type=sim_config.day_type,
            time_period=sim_config.time_period,
            demand_scale_pct=sim_config.demand_scale_pct,
            deltan=5,
            incidents=incidents,
            excluded_link_ids=sim_config.excluded_link_ids,
            include_timeline=True,
            cctv_snapshot=sim_config.cctv_snapshot,
        ),
        ga_config or GAConfig(),
        unoptimized_closure_sim=unopt_sim,
    )

    opt_sim = ga_res["optimized_simulation"]

    bm = baseline_sim["metrics"]
    um = unopt_sim["metrics"]
    om = opt_sim["metrics"]

    # Road-level comparison across forward corridors
    base_links = {l["id"]: l for l in baseline_sim["link_metrics"]}
    unopt_links = {l["id"]: l for l in unopt_sim["link_metrics"]}
    opt_links = {l["id"]: l for l in opt_sim["link_metrics"]}

    road_comparison: list[dict[str, Any]] = []
    for lid, bl in base_links.items():
        if not lid.endswith("_FWD") and bl.get("bridge_group") is None:
            continue
        ul = unopt_links.get(lid, bl)
        ol = opt_links.get(lid, bl)
        road_comparison.append(
            {
                "link_id": lid,
                "name": bl["name"].replace(" (Forward)", ""),
                "road_class": bl["road_class"],
                "status_during_incident": ul["status"],
                "baseline_volume": bl["traffic_volume"],
                "unoptimized_volume": ul["traffic_volume"],
                "optimized_volume": ol["traffic_volume"],
                "baseline_delay_ratio": bl["delay_ratio"],
                "unoptimized_delay_ratio": ul["delay_ratio"],
                "optimized_delay_ratio": ol["delay_ratio"],
                "unoptimized_queue_m": ul["queue_length_m"],
                "optimized_queue_m": ol["queue_length_m"],
                "unoptimized_util_pct": ul["utilization_pct"],
                "optimized_util_pct": ol["utilization_pct"],
            }
        )
    road_comparison.sort(key=lambda r: -(r["unoptimized_queue_m"] + r["optimized_queue_m"] + r["unoptimized_volume"]))

    # Congestion severity band distribution
    def count_bands(links: list[dict[str, Any]]) -> dict[str, int]:
        bands = {"free": 0, "moderate": 0, "heavy": 0, "closed": 0}
        for lm in links:
            if lm["status"] == "closed":
                bands["closed"] += 1
            elif lm["delay_ratio"] >= 1.30 or lm["queue_length_m"] >= 450:
                bands["heavy"] += 1
            elif lm["delay_ratio"] >= 1.06 or lm["queue_length_m"] >= 80:
                bands["moderate"] += 1
            else:
                bands["free"] += 1
        return bands

    return {
        "demand_source": opt_sim.get("demand_source", "SYNTHETIC_FALLBACK"),
        "data_source_summary": opt_sim.get("data_source_summary"),
        "disclaimer": (
            "All three scenarios are evaluated via UXsim kinematic wave traffic simulation using "
            "an identical observation snapshot and cached OpenStreetMap corridor geometry."
        ),
        "parameters": {
            "duration_min": sim_config.duration_min,
            "day_type": sim_config.day_type,
            "time_period": sim_config.time_period,
            "demand_scale_pct": sim_config.demand_scale_pct,
        },
        "scenarios": [
            {
                "key": "baseline",
                "label": "1. Baseline (Normal Traffic)",
                "metrics": bm,
                "congestion_distribution": count_bands(baseline_sim["link_metrics"]),
            },
            {
                "key": "unoptimized_closure",
                "label": "2. Bridge Closure (Unoptimized DUO)",
                "metrics": um,
                "congestion_distribution": count_bands(unopt_sim["link_metrics"]),
            },
            {
                "key": "ga_optimized",
                "label": "3. Bridge Closure (GA Optimized)",
                "metrics": om,
                "congestion_distribution": count_bands(opt_sim["link_metrics"]),
            },
        ],
        "improvements_vs_unoptimized": ga_res["improvements_vs_unoptimized"],
        "ga_summary": {
            "execution_stats": ga_res["execution_stats"],
            "convergence_history": ga_res["convergence_history"],
            "od_allocations": ga_res["best_plan"]["od_allocations"],
        },
        "road_comparison": road_comparison[:14],
        "incidents": [
            {
                "id": inc.id,
                "target_type": inc.target_type,
                "target_id": inc.target_id,
                "incident_type": inc.incident_type,
                "description": inc.description,
            }
            for inc in incidents
        ],
    }
