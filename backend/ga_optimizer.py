"""Stage 5: Custom Genetic Algorithm traffic diversion optimizer backed by UXsim & NetworkX.

Generates feasible candidate diversion routes via NetworkX shortest_simple_paths,
strictly enforces closed-road and safety exclusions, conserves total OD demand across
route allocations (sum of route shares == 1.0 per OD pair), and evaluates chromosomes
through genuine UXsim traffic simulations using tournament selection, blend crossover,
perturbation mutation, elitism, and phenotype memoization caching.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import random
import time
from typing import Any

import networkx as nx

from backend.traffic_simulation import (
    BASE_OD_DEMAND_VEH_HR,
    IncidentConfig,
    SimulationRequestConfig,
    analyze_network_availability,
    compute_demand_table,
    run_uxsim_simulation,
)


@dataclass
class GAConfig:
    population_size: int = 10
    generations: int = 8
    mutation_rate: float = 0.28
    crossover_rate: float = 0.80
    elite_count: int = 2
    k_routes: int = 3
    random_seed: int = 42
    # Multi-objective fitness weights: αT + βD + γQ + δC + λU + μE
    weight_travel_time: float = 1.8  # α
    weight_delay: float = 1.6        # β
    weight_queue: float = 1.2        # γ
    weight_overload: float = 1.5     # δ
    weight_unmet: float = 4.0        # λ
    weight_emergency: float = 0.8    # μ
    avoid_pedestrian_zones: bool = False
    protect_emergency_corridors: bool = True


def _build_candidate_routes(
    sim_config: SimulationRequestConfig,
    ga_config: GAConfig,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], dict[str, Any]]:
    avail = analyze_network_availability(sim_config.incidents, sim_config.excluded_link_ids)
    corridor = avail["corridor"]
    G_avail: nx.DiGraph = avail["graph"]
    link_map = {l["id"]: l for l in corridor["links"]}

    # Build routing graph optionally avoiding pedestrian-sensitive streets when alternatives exist
    G_pref = G_avail.copy()
    if ga_config.avoid_pedestrian_zones:
        to_remove = [
            (u, v)
            for u, v, d in G_pref.edges(data=True)
            if d.get("pedestrian_sensitive")
        ]
        G_pref.remove_edges_from(to_remove)

    demands = compute_demand_table(sim_config)
    candidates_by_od: dict[str, list[dict[str, Any]]] = {}
    unmet_ods: list[dict[str, Any]] = []

    for od in demands:
        orig, dest = od["origin"], od["dest"]
        search_graph = G_pref if nx.has_path(G_pref, orig, dest) else G_avail

        if not nx.has_path(search_graph, orig, dest):
            candidates_by_od[od["id"]] = []
            unmet_ods.append(
                {
                    "od_id": od["id"],
                    "name": od["name"],
                    "demand_vehicles": od["total_vehicles_window"],
                    "reason": "No feasible route remains after road closures and exclusions.",
                }
            )
            continue

        all_paths: list[dict[str, Any]] = []
        seen_link_tuples: set[tuple[str, ...]] = set()
        try:
            gen = nx.shortest_simple_paths(search_graph, orig, dest, weight="weight")
            for node_path in gen:
                if len(all_paths) >= 18:
                    break
                link_ids: list[str] = []
                coords: list[list[float]] = []
                total_len_m = 0.0
                free_min = 0.0
                bridges_crossed: list[str] = []
                bridge_groups: list[str] = []
                uses_ped_zone = False
                emergency_ok = True

                for i in range(len(node_path) - 1):
                    edata = search_graph[node_path[i]][node_path[i + 1]]
                    lid = edata["id"]
                    link_ids.append(lid)
                    total_len_m += float(edata["length_m"])
                    free_min += float(edata["weight"])
                    if edata.get("bridge_group"):
                        bridges_crossed.append(str(link_map[lid]["base_name"]))
                        bridge_groups.append(str(edata["bridge_group"]))
                    if edata.get("pedestrian_sensitive"):
                        uses_ped_zone = True
                    if not edata.get("emergency_corridor", True):
                        emergency_ok = False
                    seg_coords = edata.get("coordinates") or []
                    if coords and seg_coords and coords[-1] == seg_coords[0]:
                        coords.extend(seg_coords[1:])
                    else:
                        coords.extend(seg_coords)

                key_tuple = tuple(link_ids)
                if key_tuple in seen_link_tuples:
                    continue
                seen_link_tuples.add(key_tuple)

                bridge_sig = "|".join(dict.fromkeys(bridge_groups)) or "none"
                bridge_label = (
                    ", ".join(dict.fromkeys(bridges_crossed))
                    if bridges_crossed
                    else "City / Bypass Arterial"
                )
                all_paths.append(
                    {
                        "od_id": od["id"],
                        "od_name": od["name"],
                        "node_path": node_path,
                        "link_ids": link_ids,
                        "length_km": round(total_len_m / 1000.0, 2),
                        "free_flow_min": round(free_min, 2),
                        "bridge_sig": bridge_sig,
                        "bridges_crossed": bridge_label,
                        "uses_pedestrian_zone": uses_ped_zone,
                        "emergency_friendly": emergency_ok,
                        "coordinates": coords,
                    }
                )
        except nx.NetworkXNoPath:
            pass

        # Select bridge-diverse top k_routes while pruning extreme (>1.85x) detours for short urban ODs
        target_k = max(2, ga_config.k_routes)
        min_tt = min(p["free_flow_min"] for p in all_paths) if all_paths else 1.0
        reasonable_paths = [p for p in all_paths if p["free_flow_min"] <= max(min_tt * 1.85, min_tt + 16.0)]
        if len(reasonable_paths) < 2:
            reasonable_paths = all_paths

        selected: list[dict[str, Any]] = []
        seen_sigs: set[str] = set()
        # Pass 1: fastest route per unique bridge signature
        for p in reasonable_paths:
            if p["bridge_sig"] not in seen_sigs:
                seen_sigs.add(p["bridge_sig"])
                selected.append(p)
                if len(selected) >= target_k:
                    break
        # Pass 2: fill remaining slots with next fastest distinct paths (excluding already selected)
        if len(selected) < target_k:
            sel_tuples = {tuple(p["link_ids"]) for p in selected}
            for p in reasonable_paths:
                if tuple(p["link_ids"]) not in sel_tuples:
                    selected.append(p)
                    sel_tuples.add(tuple(p["link_ids"]))
                    if len(selected) >= target_k:
                        break

        paths_info = []
        for idx_r, p in enumerate(selected, start=1):
            item = {k: v for k, v in p.items() if k != "bridge_sig"}
            item["route_id"] = f"{od['id']}_R{idx_r}"
            paths_info.append(item)

        candidates_by_od[od["id"]] = paths_info

    return candidates_by_od, unmet_ods, avail


def _normalize_weights(weights: list[float]) -> list[float]:
    if not weights:
        return []
    cleaned = [max(0.0, float(w)) for w in weights]
    s = sum(cleaned)
    if s <= 1e-9:
        n = len(cleaned)
        return [1.0 / n for _ in cleaned]
    return [w / s for w in cleaned]


def _chromosome_to_allocations(
    chromosome: dict[str, list[float]],
    candidates_by_od: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    allocs: dict[str, list[dict[str, Any]]] = {}
    for od_id, routes in candidates_by_od.items():
        if not routes:
            continue
        weights = _normalize_weights(chromosome.get(od_id, [1.0 / len(routes)] * len(routes)))
        allocs[od_id] = [
            {
                "route_id": r["route_id"],
                "link_ids": r["link_ids"],
                "weight": round(w, 4),
            }
            for r, w in zip(routes, weights)
        ]
    return allocs


def _score_simulation(
    sim_res: dict[str, Any],
    ga_config: GAConfig,
) -> tuple[float, dict[str, float]]:
    m = sim_res["metrics"]
    total_demand = max(float(m["total_demand_vehicles"]), 1.0)
    t_norm = float(m["avg_travel_time_min"]) / 20.0
    d_norm = float(m["total_delay_veh_hr"]) / 10.0
    q_norm = float(m["max_queue_length_m"]) / 1000.0
    unmet_ratio = float(m["unserved_vehicles"]) / total_demand

    overload_pen = 0.0
    emergency_pen = 0.0
    for lm in sim_res["link_metrics"]:
        if lm["status"] == "closed":
            continue
        util = float(lm["utilization_pct"])
        if util > 80.0:
            overload_pen += ((util - 80.0) / 50.0) ** 2
        if ga_config.protect_emergency_corridors and lm.get("emergency_corridor") and util > 75.0:
            emergency_pen += (util - 75.0) / 100.0
        if ga_config.avoid_pedestrian_zones and lm.get("pedestrian_sensitive") and lm["traffic_volume"] > 0:
            emergency_pen += float(lm["traffic_volume"]) / total_demand

    cost = (
        ga_config.weight_travel_time * t_norm
        + ga_config.weight_delay * d_norm
        + ga_config.weight_queue * q_norm
        + ga_config.weight_overload * overload_pen
        + ga_config.weight_unmet * unmet_ratio * 4.0
        + ga_config.weight_emergency * emergency_pen
    )
    return round(cost, 4), {
        "travel_time_term": round(t_norm, 3),
        "delay_term": round(d_norm, 3),
        "queue_term": round(q_norm, 3),
        "overload_term": round(overload_pen, 3),
        "unmet_term": round(unmet_ratio, 3),
        "emergency_term": round(emergency_pen, 3),
    }


def _phenotype_key(
    chromosome: dict[str, list[float]],
    candidates_by_od: dict[str, list[dict[str, Any]]],
) -> tuple[tuple[str, tuple[int, ...]], ...]:
    items = []
    for od_id in sorted(candidates_by_od.keys()):
        routes = candidates_by_od[od_id]
        if not routes:
            continue
        norm = _normalize_weights(chromosome.get(od_id, [1.0 / len(routes)] * len(routes)))
        items.append((od_id, tuple(int(round(w * 20)) for w in norm)))
    return tuple(items)


def _format_plan_summary(
    chromosome: dict[str, list[float]],
    candidates_by_od: dict[str, list[dict[str, Any]]],
    demands: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    demand_map = {d["id"]: d for d in demands}
    plan_routes: list[dict[str, Any]] = []
    for od_id, routes in candidates_by_od.items():
        if not routes:
            continue
        od_meta = demand_map[od_id]
        weights = _normalize_weights(chromosome[od_id])
        raw_pcts = [round(w * 100.0, 1) for w in weights]
        if raw_pcts:
            diff = round(100.0 - sum(raw_pcts), 1)
            max_idx = max(range(len(raw_pcts)), key=lambda i: raw_pcts[i])
            raw_pcts[max_idx] = round(raw_pcts[max_idx] + diff, 1)
        route_entries = []
        for r, w, pct in zip(routes, weights, raw_pcts):
            if pct <= 0.1 and len(routes) > 1:
                continue
            route_entries.append(
                {
                    "route_id": r["route_id"],
                    "share_pct": pct,
                    "assigned_vehicles": int(round(od_meta["total_vehicles_window"] * w)),
                    "length_km": r["length_km"],
                    "free_flow_min": r["free_flow_min"],
                    "bridges_crossed": r["bridges_crossed"],
                    "link_ids": r["link_ids"],
                    "uses_pedestrian_zone": r["uses_pedestrian_zone"],
                    "emergency_friendly": r["emergency_friendly"],
                    "coordinates": r["coordinates"],
                }
            )
        plan_routes.append(
            {
                "od_id": od_id,
                "od_name": od_meta["name"],
                "total_vehicles": od_meta["total_vehicles_window"],
                "routes": sorted(route_entries, key=lambda x: -x["share_pct"]),
            }
        )
    return plan_routes


def run_ga_diversion_optimization(
    sim_config: SimulationRequestConfig,
    ga_config: GAConfig | None = None,
    unoptimized_closure_sim: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run custom Genetic Algorithm optimizing multi-OD route allocations in UXsim."""
    t0 = time.perf_counter()
    cfg = ga_config or GAConfig()
    rng = random.Random(cfg.random_seed)

    candidates_by_od, unmet_ods, avail = _build_candidate_routes(sim_config, cfg)
    demands = compute_demand_table(sim_config)

    # Check if any OD pair even has routes
    active_ods = [od_id for od_id, routes in candidates_by_od.items() if len(routes) > 0]
    if not active_ods:
        raise ValueError("No feasible diversion routes exist on the remaining open road network.")

    # Run or reuse high-res unoptimized closure baseline for truthful before/after delta
    if unoptimized_closure_sim is None:
        unoptimized_closure_sim = run_uxsim_simulation(
            SimulationRequestConfig(
                duration_min=sim_config.duration_min,
                day_type=sim_config.day_type,
                time_period=sim_config.time_period,
                demand_scale_pct=sim_config.demand_scale_pct,
                deltan=5,
                incidents=sim_config.incidents,
                excluded_link_ids=sim_config.excluded_link_ids,
                include_timeline=True,
                cctv_snapshot=sim_config.cctv_snapshot,
            )
        )

    pop_size = max(6, min(36, int(cfg.population_size)))
    generations = max(3, min(30, int(cfg.generations)))
    elite_n = max(1, min(pop_size // 3, int(cfg.elite_count)))

    # 1. Initialize diverse chromosome population
    population: list[dict[str, list[float]]] = []

    # Individual 0: Inverse travel-time bias (shortest-path heavy)
    inv_tt_chrom: dict[str, list[float]] = {}
    # Individual 1: Uniform load-balanced across candidate corridors
    uniform_chrom: dict[str, list[float]] = {}
    # Individual 2: Bridge load-spreading (prioritizes secondary/tertiary corridors)
    spread_chrom: dict[str, list[float]] = {}

    for od_id in active_ods:
        routes = candidates_by_od[od_id]
        inv_raw = [1.0 / max(r["free_flow_min"], 1.0) ** 2 for r in routes]
        inv_tt_chrom[od_id] = _normalize_weights(inv_raw)
        uniform_chrom[od_id] = [1.0 / len(routes)] * len(routes)
        spread_raw = [1.0 if idx == 0 else 1.35 / (idx + 0.5) for idx in range(len(routes))]
        spread_chrom[od_id] = _normalize_weights(spread_raw)

    population.extend([inv_tt_chrom, uniform_chrom, spread_chrom])
    while len(population) < pop_size:
        chrom: dict[str, list[float]] = {}
        for od_id in active_ods:
            routes = candidates_by_od[od_id]
            raw = [rng.gammavariate(1.2, 1.0) for _ in routes]
            chrom[od_id] = _normalize_weights(raw)
        population.append(chrom)
    population = population[:pop_size]

    eval_cache: dict[tuple, dict[str, Any]] = {}
    simulations_run = 0
    cache_hits = 0

    def evaluate_chromosome(chrom: dict[str, list[float]]) -> dict[str, Any]:
        nonlocal simulations_run, cache_hits
        key = _phenotype_key(chrom, candidates_by_od)
        if key in eval_cache:
            cache_hits += 1
            return eval_cache[key]

        allocs = _chromosome_to_allocations(chrom, candidates_by_od)
        # Use coarse platoon size (deltan=20) inside GA evolution loop for rapid evaluation
        sim_res = run_uxsim_simulation(
            SimulationRequestConfig(
                duration_min=sim_config.duration_min,
                day_type=sim_config.day_type,
                time_period=sim_config.time_period,
                demand_scale_pct=sim_config.demand_scale_pct,
                deltan=20,
                incidents=sim_config.incidents,
                excluded_link_ids=sim_config.excluded_link_ids,
                route_allocations=allocs,
                include_timeline=False,
                cctv_snapshot=sim_config.cctv_snapshot,
            )
        )
        simulations_run += 1
        cost, breakdown = _score_simulation(sim_res, cfg)
        record = {
            "chromosome": {k: list(v) for k, v in chrom.items()},
            "cost": cost,
            "breakdown": breakdown,
            "metrics": sim_res["metrics"],
        }
        eval_cache[key] = record
        return record

    convergence_history: list[dict[str, Any]] = []
    best_archive: dict[tuple, dict[str, Any]] = {}

    for gen_idx in range(1, generations + 1):
        evaluated = [evaluate_chromosome(c) for c in population]
        evaluated.sort(key=lambda r: r["cost"])

        for rec in evaluated[:5]:
            k = _phenotype_key(rec["chromosome"], candidates_by_od)
            best_archive[k] = rec

        costs = [r["cost"] for r in evaluated]
        best_rec = evaluated[0]
        convergence_history.append(
            {
                "generation": gen_idx,
                "best_cost": round(best_rec["cost"], 4),
                "mean_cost": round(sum(costs) / len(costs), 4),
                "best_avg_travel_time_min": best_rec["metrics"]["avg_travel_time_min"],
                "best_total_delay_veh_hr": best_rec["metrics"]["total_delay_veh_hr"],
                "best_max_queue_m": best_rec["metrics"]["max_queue_length_m"],
            }
        )

        if gen_idx == generations:
            break

        # Elitism
        next_pop: list[dict[str, list[float]]] = [
            {k: list(v) for k, v in rec["chromosome"].items()}
            for rec in evaluated[:elite_n]
        ]

        def tournament_select() -> dict[str, list[float]]:
            contenders = rng.sample(evaluated, k=min(3, len(evaluated)))
            winner = min(contenders, key=lambda r: r["cost"])
            return winner["chromosome"]

        while len(next_pop) < pop_size:
            p1 = tournament_select()
            p2 = tournament_select()
            child: dict[str, list[float]] = {}

            # Arithmetic / Blend Crossover
            do_xover = rng.random() < cfg.crossover_rate
            for od_id in active_ods:
                w1, w2 = p1[od_id], p2[od_id]
                if do_xover and len(w1) > 1:
                    alpha = rng.uniform(0.15, 0.85)
                    c_w = [alpha * a + (1.0 - alpha) * b for a, b in zip(w1, w2)]
                else:
                    c_w = list(w1)

                # Perturbation Mutation
                if len(c_w) > 1 and rng.random() < cfg.mutation_rate:
                    idx_mut = rng.randrange(len(c_w))
                    c_w[idx_mut] = max(0.0, c_w[idx_mut] + rng.gauss(0.0, 0.25))
                    if rng.random() < 0.35:
                        # Occasional corridor weight swap/boost to escape local minima
                        i, j = rng.sample(range(len(c_w)), 2)
                        delta = c_w[i] * rng.uniform(0.15, 0.45)
                        c_w[i] = max(0.0, c_w[i] - delta)
                        c_w[j] += delta

                child[od_id] = _normalize_weights(c_w)
            next_pop.append(child)

        population = next_pop

    # Rank distinct top solutions and run final high-resolution deltan=5 UXsim verification on #1
    ranked_solutions = sorted(best_archive.values(), key=lambda r: r["cost"])
    winner = ranked_solutions[0]
    winner_allocs = _chromosome_to_allocations(winner["chromosome"], candidates_by_od)

    final_opt_sim = run_uxsim_simulation(
        SimulationRequestConfig(
            duration_min=sim_config.duration_min,
            day_type=sim_config.day_type,
            time_period=sim_config.time_period,
            demand_scale_pct=sim_config.demand_scale_pct,
            deltan=5,
            incidents=sim_config.incidents,
            excluded_link_ids=sim_config.excluded_link_ids,
            route_allocations=winner_allocs,
            include_timeline=True,
            cctv_snapshot=sim_config.cctv_snapshot,
        )
    )

    unopt_m = unoptimized_closure_sim["metrics"]
    opt_m = final_opt_sim["metrics"]

    def pct_reduction(before: float, after: float) -> float:
        if before <= 1e-6:
            return 0.0
        return round(((before - after) / before) * 100.0, 1)

    def pct_gain(before: float, after: float) -> float:
        if before <= 1e-6:
            return 0.0
        return round(((after - before) / before) * 100.0, 1)

    improvements = {
        "travel_time_reduction_pct": pct_reduction(unopt_m["avg_travel_time_min"], opt_m["avg_travel_time_min"]),
        "delay_reduction_pct": pct_reduction(unopt_m["total_delay_veh_hr"], opt_m["total_delay_veh_hr"]),
        "queue_reduction_pct": pct_reduction(unopt_m["max_queue_length_m"], opt_m["max_queue_length_m"]),
        "throughput_gain_pct": pct_gain(unopt_m["throughput_veh_hr"], opt_m["throughput_veh_hr"]),
        "unserved_reduction_pct": pct_reduction(unopt_m["unserved_vehicles"], opt_m["unserved_vehicles"]),
    }

    alternative_plans = []
    for idx, cand in enumerate(ranked_solutions[:3], start=1):
        alternative_plans.append(
            {
                "rank": idx,
                "label": "Optimal GA Plan" if idx == 1 else f"Alternative Candidate #{idx}",
                "fitness_cost": cand["cost"],
                "cost_breakdown": cand["breakdown"],
                "metrics": cand["metrics"],
                "od_allocations": _format_plan_summary(cand["chromosome"], candidates_by_od, demands),
            }
        )

    exec_time_sec = round(time.perf_counter() - t0, 2)

    return {
        "algorithm": "Custom Genetic Algorithm (Tournament + Arithmetic Crossover + Perturbation Mutation + Elitism)",
        "simulator": "UXsim 1.15.1",
        "demand_source": final_opt_sim.get("demand_source", "SYNTHETIC_FALLBACK"),
        "data_source_summary": final_opt_sim.get("data_source_summary"),
        "disclaimer": (
            "Optimization evaluated directly through UXsim kinematic wave simulations. "
            "All route shares per OD pair strictly sum to 100% (exact demand conservation), and closed links are excluded."
        ),
        "ga_parameters": {
            "population_size": pop_size,
            "generations": generations,
            "mutation_rate": cfg.mutation_rate,
            "crossover_rate": cfg.crossover_rate,
            "elite_count": elite_n,
            "k_routes": cfg.k_routes,
            "avoid_pedestrian_zones": cfg.avoid_pedestrian_zones,
            "protect_emergency_corridors": cfg.protect_emergency_corridors,
            "weights": {
                "alpha_travel_time": cfg.weight_travel_time,
                "beta_delay": cfg.weight_delay,
                "gamma_queue": cfg.weight_queue,
                "delta_overload": cfg.weight_overload,
                "lambda_unmet": cfg.weight_unmet,
                "mu_emergency": cfg.weight_emergency,
            },
        },
        "execution_stats": {
            "execution_time_sec": exec_time_sec,
            "uxsim_evaluations": simulations_run,
            "cache_hits": cache_hits,
            "initial_best_cost": convergence_history[0]["best_cost"],
            "final_best_cost": convergence_history[-1]["best_cost"],
            "fitness_improvement_pct": pct_reduction(
                convergence_history[0]["best_cost"],
                convergence_history[-1]["best_cost"],
            ),
        },
        "availability": avail["closed_link_ids"],
        "disconnected_od_pairs": avail["disconnected_od_pairs"],
        "unmet_demand_ods": unmet_ods,
        "convergence_history": convergence_history,
        "best_plan": {
            "fitness_cost": winner["cost"],
            "cost_breakdown": winner["breakdown"],
            "od_allocations": _format_plan_summary(winner["chromosome"], candidates_by_od, demands),
            "raw_allocations": winner_allocs,
        },
        "alternative_plans": alternative_plans,
        "unoptimized_closure_metrics": unopt_m,
        "optimized_simulation": final_opt_sim,
        "improvements_vs_unoptimized": improvements,
    }
