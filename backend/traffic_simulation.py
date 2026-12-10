"""Stage 3 & Stage 4: Traffic simulation and incident management using UXsim + NetworkX."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import time
from typing import Any

import networkx as nx
import uxsim

from backend.corridor_network import get_corridor_graph

DAY_TYPE_MULTIPLIER = {
    "weekday": 1.0,
    "weekend": 0.85,
    "public_holiday": 0.75,
    "festival": 1.45,
    "special_event": 1.30,
}

TIME_PERIOD_MULTIPLIER = {
    "morning": 1.15,
    "afternoon": 0.90,
    "evening": 1.25,
    "night": 0.55,
}

# Base hourly synthetic demand (vehicles/hr) per major Rajamahendravaram OD pair
BASE_OD_DEMAND_VEH_HR = [
    {"id": "OD_NH16_EB", "name": "NH-16 Eastbound (Kovvur -> Diwancheruvu)", "origin": "J_KOVVUR_NH16", "dest": "J_DIWANCHERUVU", "base_flow_hr": 960},
    {"id": "OD_NH16_WB", "name": "NH-16 Westbound (Diwancheruvu -> Kovvur)", "origin": "J_DIWANCHERUVU", "dest": "J_KOVVUR_NH16", "base_flow_hr": 880},
    {"id": "OD_KOV_GOK", "name": "Kovvur -> Central Rajamahendravaram", "origin": "J_KOVVUR_TOWN", "dest": "J_GOKAVARAM", "base_flow_hr": 340},
    {"id": "OD_GOK_KOV", "name": "Central Rajamahendravaram -> Kovvur", "origin": "J_GOKAVARAM", "dest": "J_KOVVUR_TOWN", "base_flow_hr": 320},
    {"id": "OD_KOV_MOR", "name": "Kovvur NH-16 -> Morampudi Bypass", "origin": "J_KOVVUR_NH16", "dest": "J_MORAMPUDI", "base_flow_hr": 480},
    {"id": "OD_DOW_MOR", "name": "Dowleswaram West -> Morampudi NH-16", "origin": "J_DOWLESWARAM_W", "dest": "J_MORAMPUDI", "base_flow_hr": 260},
]


@dataclass
class IncidentConfig:
    id: str
    target_type: str  # "bridge_group" | "corridor_pair" | "link_id"
    target_id: str
    incident_type: str  # "full_closure" | "lane_closure" | "one_way"
    lanes_closed: int = 1
    allowed_direction: str = "eastbound_or_forward"
    start_min: float = 0.0
    duration_min: float | None = None
    description: str = ""


@dataclass
class SimulationRequestConfig:
    duration_min: int = 60
    day_type: str = "weekday"
    time_period: str = "evening"
    demand_scale_pct: float = 0.0
    deltan: int = 5
    incidents: list[IncidentConfig] = field(default_factory=list)
    excluded_link_ids: list[str] = field(default_factory=list)
    route_allocations: dict[str, list[dict[str, Any]]] | None = None
    include_timeline: bool = True
    cctv_snapshot: dict[str, Any] | None = None


def _interpolate_polyline(coords: list[list[float]], fraction: float) -> tuple[float, float]:
    if not coords:
        return 17.0, 81.77
    if len(coords) == 1 or fraction <= 0.0:
        return coords[0][0], coords[0][1]
    if fraction >= 1.0:
        return coords[-1][0], coords[-1][1]

    seg_lengths: list[float] = []
    total = 0.0
    for i in range(len(coords) - 1):
        d = math.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1])
        seg_lengths.append(d)
        total += d

    if total <= 1e-12:
        return coords[0][0], coords[0][1]

    target = fraction * total
    acc = 0.0
    for i, slen in enumerate(seg_lengths):
        if acc + slen >= target or i == len(seg_lengths) - 1:
            local_f = (target - acc) / max(slen, 1e-12)
            local_f = min(max(local_f, 0.0), 1.0)
            lat = coords[i][0] + local_f * (coords[i + 1][0] - coords[i][0])
            lng = coords[i][1] + local_f * (coords[i + 1][1] - coords[i][1])
            return round(lat, 6), round(lng, 6)
        acc += slen
    return coords[-1][0], coords[-1][1]


def _incident_matches_link(inc: IncidentConfig, link: dict[str, Any]) -> bool:
    if inc.target_type == "bridge_group":
        return link.get("bridge_group") == inc.target_id
    if inc.target_type == "corridor_pair":
        return link.get("corridor_pair") == inc.target_id
    return link["id"] == inc.target_id


def analyze_network_availability(
    incidents: list[IncidentConfig],
    excluded_link_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Build available NetworkX graph after applying incidents and detect disconnected components."""
    corridor = get_corridor_graph()
    excluded_set = set(excluded_link_ids or [])

    closed_links: list[str] = []
    restricted_links: dict[str, dict[str, Any]] = {}
    G_avail = nx.DiGraph()

    for node in corridor["nodes"]:
        G_avail.add_node(node["id"], **node)

    for link in corridor["links"]:
        lid = link["id"]
        if lid in excluded_set:
            closed_links.append(lid)
            continue

        is_closed = False
        effective_lanes = int(link["lanes"])
        effective_speed_mps = float(link["free_flow_speed_mps"])
        incident_notes: list[str] = []

        for inc in incidents:
            if not _incident_matches_link(inc, link):
                continue
            if inc.incident_type == "full_closure":
                is_closed = True
                incident_notes.append("Full closure")
            elif inc.incident_type == "one_way":
                if link["direction"] != inc.allowed_direction:
                    is_closed = True
                    incident_notes.append(f"One-way restriction ({inc.allowed_direction} only)")
                else:
                    incident_notes.append("One-way active direction")
            elif inc.incident_type == "lane_closure":
                effective_lanes = max(1, effective_lanes - max(1, inc.lanes_closed))
                effective_speed_mps = round(effective_speed_mps * 0.78, 2)
                incident_notes.append(f"Reduced to {effective_lanes} lane(s)")

        if is_closed:
            closed_links.append(lid)
            continue

        if incident_notes:
            restricted_links[lid] = {
                "lanes": effective_lanes,
                "speed_mps": effective_speed_mps,
                "notes": incident_notes,
            }

        tt_min = (float(link["length_m"]) / effective_speed_mps) / 60.0
        G_avail.add_edge(
            link["start_node"],
            link["end_node"],
            id=lid,
            weight=tt_min,
            length_m=float(link["length_m"]),
            lanes=effective_lanes,
            speed_mps=effective_speed_mps,
            bridge_group=link.get("bridge_group"),
            emergency_corridor=link.get("emergency_corridor", True),
            pedestrian_sensitive=link.get("pedestrian_sensitive", False),
            name=link["name"],
            coordinates=link["coordinates"],
        )

    # Check reachability for all strategic OD pairs and overall strong connectivity
    sccs = list(nx.strongly_connected_components(G_avail))
    disconnected_pairs = []
    for od in BASE_OD_DEMAND_VEH_HR:
        if not nx.has_path(G_avail, od["origin"], od["dest"]):
            disconnected_pairs.append(
                {
                    "od_id": od["id"],
                    "name": od["name"],
                    "origin": od["origin"],
                    "dest": od["dest"],
                }
            )

    inaccessible_nodes = []
    if len(sccs) > 1:
        main_scc = max(sccs, key=len)
        for nid in G_avail.nodes:
            if nid not in main_scc:
                inaccessible_nodes.append(
                    {
                        "id": nid,
                        "name": G_avail.nodes[nid]["name"],
                    }
                )

    return {
        "corridor": corridor,
        "graph": G_avail,
        "closed_link_ids": closed_links,
        "restricted_links": restricted_links,
        "disconnected_od_pairs": disconnected_pairs,
        "inaccessible_nodes": inaccessible_nodes,
        "is_fully_connected": len(disconnected_pairs) == 0 and len(inaccessible_nodes) == 0,
    }


def _build_base_corridor_graph() -> tuple[dict[str, Any], nx.DiGraph]:
    corridor = get_corridor_graph()
    G = nx.DiGraph()
    for node in corridor["nodes"]:
        G.add_node(node["id"], **node)
    for link in corridor["links"]:
        tt_min = (float(link["length_m"]) / max(float(link["free_flow_speed_mps"]), 1.0)) / 60.0
        G.add_edge(link["start_node"], link["end_node"], id=link["id"], weight=tt_min)
    return corridor, G


def compute_demand_table(config: SimulationRequestConfig) -> list[dict[str, Any]]:
    day_mult = DAY_TYPE_MULTIPLIER.get(config.day_type, 1.0)
    time_mult = TIME_PERIOD_MULTIPLIER.get(config.time_period, 1.0)
    scale_mult = max(0.2, 1.0 + (config.demand_scale_pct / 100.0))
    total_mult = day_mult * time_mult * scale_mult

    # Step 1: Compute baseline synthetic OD flows
    base_entries: list[dict[str, Any]] = []
    for od in BASE_OD_DEMAND_VEH_HR:
        synth_flow_hr = round(od["base_flow_hr"] * total_mult, 1)
        base_entries.append({**od, "synthetic_flow_hr": synth_flow_hr})

    # Step 2: Optional explicit link-to-OD calibration from fresh, deduplicated CCTV observations
    snapshot = config.cctv_snapshot or {}
    link_obs: dict[str, dict[str, Any]] = snapshot.get("link_observations") or {}
    usable_obs: dict[str, dict[str, Any]] = {
        lid: obs
        for lid, obs in link_obs.items()
        if obs.get("estimated_hourly_flow") is not None
        and float(obs["estimated_hourly_flow"]) > 0.0
        and not obs.get("is_stale", False)
    }

    od_link_paths: dict[str, list[str]] = {}
    link_scale_factors: dict[str, float] = {}

    if usable_obs:
        _, G_base = _build_base_corridor_graph()
        synth_link_flow: dict[str, float] = {}
        for od in base_entries:
            try:
                node_path = nx.shortest_path(G_base, od["origin"], od["dest"], weight="weight")
                lids = [G_base[node_path[i]][node_path[i + 1]]["id"] for i in range(len(node_path) - 1)]
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                lids = []
            od_link_paths[od["id"]] = lids
            for lid in lids:
                synth_link_flow[lid] = synth_link_flow.get(lid, 0.0) + float(od["synthetic_flow_hr"])

        for lid, obs in usable_obs.items():
            base_l_flow = synth_link_flow.get(lid, 0.0)
            obs_flow_hr = float(obs["estimated_hourly_flow"])
            if base_l_flow > 1.0:
                raw_ratio = obs_flow_hr / base_l_flow
                # Bounded proportional adjustment preserves physical network stability while honoring CCTV flows
                link_scale_factors[lid] = round(max(0.10, min(4.0, raw_ratio)), 3)

    demands = []
    for od in base_entries:
        matched_links = [lid for lid in od_link_paths.get(od["id"], []) if lid in link_scale_factors]
        if matched_links:
            factor = sum(link_scale_factors[lid] for lid in matched_links) / len(matched_links)
            flow_hr = round(od["synthetic_flow_hr"] * factor, 1)
            source_label = "OD_ESTIMATED"
            matched_cams = [
                str(usable_obs[lid].get("camera_id", ""))
                for lid in matched_links
                if usable_obs[lid].get("camera_id")
            ]
        else:
            factor = 1.0
            flow_hr = od["synthetic_flow_hr"]
            source_label = "SYNTHETIC_FALLBACK"
            matched_cams = []

        demands.append(
            {
                "id": od["id"],
                "name": od["name"],
                "origin": od["origin"],
                "dest": od["dest"],
                "base_flow_hr": od["base_flow_hr"],
                "synthetic_flow_hr": od["synthetic_flow_hr"],
                "calibration_factor": round(factor, 3),
                "demand_source": source_label,
                "calibrated_from_links": matched_links,
                "calibrated_from_cameras": matched_cams,
                "flow_veh_hr": flow_hr,
                "flow_veh_sec": round(flow_hr / 3600.0, 5),
                "total_vehicles_window": int(round(flow_hr * (config.duration_min / 60.0))),
            }
        )
    return demands


def run_uxsim_simulation(config: SimulationRequestConfig) -> dict[str, Any]:
    """Build UXsim world, inject synthetic demand & route overrides, execute, and collect analytics."""
    t_exec_start = time.perf_counter()
    avail = analyze_network_availability(config.incidents, config.excluded_link_ids)
    corridor = avail["corridor"]
    G_avail: nx.DiGraph = avail["graph"]
    closed_set = set(avail["closed_link_ids"])
    restricted_links = avail["restricted_links"]

    tmax = float(config.duration_min * 60)
    # Feed demand over first ~30% of horizon (max ~19 min surge) so diversion corridors clear within window unless queued
    demand_end_t = max(300.0, min(1150.0, tmax * 0.30))
    deltan = max(5, int(config.deltan))

    W = uxsim.World(
        name="Rajamahendravaram_Twin",
        deltan=deltan,
        reaction_time=1.0,
        duo_update_time=300.0,
        duo_update_weight=0.5,
        route_choice_principle="homogeneous_DUO",
        random_seed=42,
        print_mode=0,
        save_mode=1,
        show_mode=0,
        show_progress=0,
        tmax=tmax,
    )

    for node in corridor["nodes"]:
        W.addNode(node["id"], x=float(node["x_m"]), y=float(node["y_m"]))

    link_lookup: dict[str, dict[str, Any]] = {}
    ux_links: dict[str, uxsim.Link] = {}

    # Check if any incident is time-windowed (starts > 0 or ends before simulation horizon)
    has_timed_incidents = any(
        inc.start_min > 0 or (inc.duration_min is not None and 0 < inc.duration_min < config.duration_min and (inc.start_min + inc.duration_min) < config.duration_min)
        for inc in config.incidents
    )

    for link in corridor["links"]:
        lid = link["id"]
        link_lookup[lid] = link

        # If full-horizon closed, omit link completely from UXsim so DUO routes around it
        if lid in closed_set and not has_timed_incidents:
            continue

        lanes = int(link["lanes"])
        speed_mps = float(link["free_flow_speed_mps"])
        if lid in restricted_links and not has_timed_incidents:
            lanes = int(restricted_links[lid]["lanes"])
            speed_mps = float(restricted_links[lid]["speed_mps"])

        # Ensure UXsim CFL condition: length >= speed * deltat
        deltat = deltan * 1.0
        safe_length = max(float(link["length_m"]), speed_mps * deltat + 15.0)

        # Apply realistic corridor saturation flow (veh/sec) when lower than kinematic max
        base_cap_vps = float(link["capacity_veh_hr"]) / 3600.0
        eff_cap_vps = base_cap_vps * (lanes / max(int(link["lanes"]), 1))
        if lid in restricted_links and not has_timed_incidents:
            eff_cap_vps *= 0.85

        ux_link = W.addLink(
            lid,
            link["start_node"],
            link["end_node"],
            length=safe_length,
            free_flow_speed=speed_mps,
            jam_density_per_lane=0.16,
            number_of_lanes=lanes,
            capacity_out=round(eff_cap_vps, 4),
        )
        ux_links[lid] = ux_link

    demands = compute_demand_table(config)
    unserved_disconnected = 0

    for od in demands:
        has_path = nx.has_path(G_avail, od["origin"], od["dest"]) if not has_timed_incidents else True
        if not has_path:
            unserved_disconnected += od["total_vehicles_window"]
            continue

        before_keys = set(W.VEHICLES.keys())
        W.adddemand(
            od["origin"],
            od["dest"],
            0.0,
            demand_end_t,
            flow=od["flow_veh_sec"],
        )
        new_keys = [k for k in W.VEHICLES.keys() if k not in before_keys]

        # Enforce explicit route allocations when supplied by the Genetic Algorithm (Stage 5)
        if config.route_allocations and od["id"] in config.route_allocations:
            allocs = config.route_allocations[od["id"]]
            valid_allocs = [
                a for a in allocs
                if a.get("weight", 0.0) > 0 and all(l_id in ux_links for l_id in a.get("link_ids", []))
            ]
            if valid_allocs:
                total_w = sum(a["weight"] for a in valid_allocs)
                norm_allocs = [(a["link_ids"], a["weight"] / total_w) for a in valid_allocs]
                n_vehs = len(new_keys)
                if n_vehs > 0:
                    # Deterministic proportional assignment across platoons so demand conservation is exact
                    assigned_idx = 0
                    for r_idx, (r_links, prop) in enumerate(norm_allocs):
                        if r_idx == len(norm_allocs) - 1:
                            count = n_vehs - assigned_idx
                        else:
                            count = int(round(prop * n_vehs))
                        for v_key in new_keys[assigned_idx : assigned_idx + count]:
                            W.VEHICLES[v_key].enforce_route(r_links)
                        assigned_idx += count

    if not has_timed_incidents:
        W.exec_simulation()
    else:
        # Phase-step simulation for time-windowed incidents
        step_s = 60.0
        current_t = 0.0
        while current_t < tmax:
            mid_min = (current_t + step_s / 2.0) / 60.0
            for lid, ux_l in ux_links.items():
                base_link = link_lookup[lid]
                base_speed = float(base_link["free_flow_speed_mps"])
                base_lanes = int(base_link["lanes"])
                base_cap_vps = round(float(base_link["capacity_veh_hr"]) / 3600.0, 4)
                active_inc = [
                    inc
                    for inc in config.incidents
                    if _incident_matches_link(inc, base_link)
                    and inc.start_min <= mid_min < (
                        config.duration_min + 1.0
                        if (inc.duration_min is None or inc.duration_min <= 0)
                        else (inc.start_min + inc.duration_min)
                    )
                ]
                if any(
                    inc.incident_type == "full_closure"
                    or (inc.incident_type == "one_way" and base_link["direction"] != inc.allowed_direction)
                    for inc in active_inc
                ):
                    ux_l.capacity_out = 0.0
                    ux_l.capacity_in = 0.0
                elif any(inc.incident_type == "lane_closure" for inc in active_inc):
                    max_closed = max(inc.lanes_closed for inc in active_inc if inc.incident_type == "lane_closure")
                    rem_lanes = max(1, base_lanes - max_closed)
                    ux_l.capacity_out = round(base_cap_vps * (rem_lanes / base_lanes) * 0.85, 4)
                    ux_l.capacity_in = None
                else:
                    ux_l.capacity_out = base_cap_vps
                    ux_l.capacity_in = None
                    if ux_l.u != base_speed:
                        ux_l.change_free_flow_speed(base_speed)
            W.exec_simulation(duration_t=step_s)
            current_t += step_s

    basic_df = W.analyzer.basic_to_pandas()
    basic = basic_df.to_dict(orient="records")[0] if not basic_df.empty else {}
    link_df = W.analyzer.link_to_pandas()
    lts_df = W.analyzer.link_traffic_state_to_pandas()

    total_trips = int(basic.get("total_trips", 0)) + unserved_disconnected
    completed_trips = int(basic.get("completed_trips", 0))
    unserved_trips = max(0, total_trips - completed_trips)
    avg_travel_time_min = round(float(basic.get("average_travel_time", 0.0)) / 60.0, 2)
    avg_delay_min = round(float(basic.get("average_delay", 0.0)) / 60.0, 2)
    total_delay_veh_hr = round(float(basic.get("total_delay", 0.0)) / 3600.0, 2)
    throughput_veh_hr = round(completed_trips / max(config.duration_min / 60.0, 0.1), 1)

    link_metrics: list[dict[str, Any]] = []
    link_df_map: dict[str, dict[str, Any]] = {}
    if not link_df.empty:
        for row in link_df.to_dict(orient="records"):
            link_df_map[str(row["link"])] = row

    # Compute peak congested queue length (m) and queued vehicles per link from UXsim space-time cells
    queue_stats_by_link: dict[str, tuple[int, float]] = {}
    if lts_df is not None and not lts_df.empty:
        speed_map = {l["id"]: float(l["free_flow_speed_mps"]) for l in corridor["links"]}
        for lid_key, grp in lts_df.groupby("link"):
            lid_str = str(lid_key)
            u_free = speed_map.get(lid_str, 12.0)
            congested = grp[grp["v"] < (u_free * 0.72)]
            if not congested.empty:
                by_t = congested.groupby("t")
                peak_veh = int(round(float((congested["k"] * congested["delta_x"]).groupby(congested["t"]).sum().max())))
                peak_len_m = round(float(by_t["delta_x"].sum().max()), 1)
                queue_stats_by_link[lid_str] = (peak_veh, peak_len_m)

    max_queue_vehicles = 0
    max_queue_length_m = 0.0
    util_values: list[float] = []
    delay_ratios: list[float] = []

    cctv_link_obs = (config.cctv_snapshot or {}).get("link_observations") or {}

    for link in corridor["links"]:
        lid = link["id"]
        obs_meta = cctv_link_obs.get(lid)
        if lid in closed_set and not has_timed_incidents:
            link_metrics.append(
                {
                    "id": lid,
                    "name": link["name"],
                    "road_class": link["road_class"],
                    "bridge_group": link.get("bridge_group"),
                    "status": "closed",
                    "traffic_volume": 0,
                    "vehicles_remain": 0,
                    "peak_queue_vehicles": 0,
                    "queue_length_m": 0.0,
                    "avg_travel_time_min": 0.0,
                    "free_travel_time_min": round(link["length_m"] / link["free_flow_speed_mps"] / 60.0, 2),
                    "delay_ratio": 0.0,
                    "utilization_pct": 0.0,
                    "emergency_corridor": link.get("emergency_corridor", True),
                    "pedestrian_sensitive": link.get("pedestrian_sensitive", False),
                    "cctv_observation": obs_meta,
                    "coordinates": link["coordinates"],
                }
            )
            continue

        row = link_df_map.get(lid, {})
        vol = int(row.get("traffic_volume", 0) or 0)
        rem = int(row.get("vehicles_remain", 0) or 0)
        lanes = int(restricted_links[lid]["lanes"]) if lid in restricted_links else int(link["lanes"])
        peak_q_veh, q_meters = queue_stats_by_link.get(lid, (0, 0.0))
        max_queue_vehicles = max(max_queue_vehicles, peak_q_veh)
        max_queue_length_m = max(max_queue_length_m, q_meters)

        cap_window = float(link["capacity_veh_hr"]) * (lanes / int(link["lanes"])) * (config.duration_min / 60.0)
        util_pct = round(min(150.0, (vol / max(cap_window, 1.0)) * 100.0), 1)
        util_values.append(util_pct)

        raw_tt = float(row.get("average_travel_time", -1.0) or -1.0)
        free_tt = float(row.get("free_travel_time", link["length_m"] / link["free_flow_speed_mps"]) or 1.0)
        avg_tt_min = round((raw_tt if raw_tt > 0 else free_tt) / 60.0, 2)
        delay_ratio = round(max(1.0, float(row.get("delay_ratio", 1.0) or 1.0)), 2) if raw_tt > 0 else 1.0
        if vol > 0:
            delay_ratios.append(delay_ratio)

        link_metrics.append(
            {
                "id": lid,
                "name": link["name"],
                "road_class": link["road_class"],
                "bridge_group": link.get("bridge_group"),
                "status": "restricted" if lid in restricted_links else "open",
                "traffic_volume": vol,
                "vehicles_remain": rem,
                "peak_queue_vehicles": peak_q_veh,
                "queue_length_m": q_meters,
                "avg_travel_time_min": avg_tt_min,
                "free_travel_time_min": round(free_tt / 60.0, 2),
                "delay_ratio": delay_ratio,
                "utilization_pct": util_pct,
                "emergency_corridor": link.get("emergency_corridor", True),
                "pedestrian_sensitive": link.get("pedestrian_sensitive", False),
                "cctv_observation": obs_meta,
                "coordinates": link["coordinates"],
            }
        )

    avg_util = round(sum(util_values) / max(len(util_values), 1), 1)
    mean_delay_ratio = sum(delay_ratios) / max(len(delay_ratios), 1)
    if mean_delay_ratio >= 1.45 or max_queue_length_m >= 500 or unserved_trips > total_trips * 0.12:
        congestion_level = "Severe"
    elif mean_delay_ratio >= 1.22 or max_queue_length_m >= 220:
        congestion_level = "Heavy"
    elif mean_delay_ratio >= 1.06 or max_queue_length_m >= 60:
        congestion_level = "Moderate"
    else:
        congestion_level = "Free Flow"

    timeline: list[dict[str, Any]] = []
    if config.include_timeline:
        # Build real UXsim timestep snapshots every 60 seconds from logged vehicle trajectories
        sample_times = list(range(0, int(tmax) + 1, 60))
        vehs = list(W.VEHICLES.values())
        for t_sec in sample_times:
            running = 0
            waiting = 0
            completed = 0
            speed_sum_mps = 0.0
            speed_cnt = 0
            link_counts: dict[str, int] = {}
            vehicle_dots: list[dict[str, Any]] = []

            for veh in vehs:
                if not veh.log_t:
                    continue
                # Find nearest logged timestep index <= t_sec
                idx = -1
                for i, lt in enumerate(veh.log_t):
                    if lt <= t_sec:
                        idx = i
                    else:
                        break
                if idx < 0:
                    continue
                st = veh.log_state[idx]
                if st == "run":
                    running += deltan
                    lk = veh.log_link[idx]
                    lk_name = getattr(lk, "name", str(lk))
                    if lk_name in link_lookup:
                        link_counts[lk_name] = link_counts.get(lk_name, 0) + deltan
                        v_mps = float(veh.log_v[idx]) if idx < len(veh.log_v) else 0.0
                        speed_sum_mps += max(0.0, v_mps)
                        speed_cnt += 1
                        if len(vehicle_dots) < 160:
                            l_len = max(1.0, float(getattr(lk, "length", link_lookup[lk_name]["length_m"])))
                            frac = min(1.0, max(0.0, float(veh.log_x[idx]) / l_len))
                            lat, lng = _interpolate_polyline(link_lookup[lk_name]["coordinates"], frac)
                            vehicle_dots.append(
                                {
                                    "lat": lat,
                                    "lng": lng,
                                    "link_id": lk_name,
                                    "speed_kmh": round(max(0.0, v_mps) * 3.6, 1),
                                    "state": "queued" if v_mps < 2.5 else "moving",
                                }
                            )
                elif st == "wait":
                    waiting += deltan
                elif st == "end":
                    completed += deltan

            timeline.append(
                {
                    "t_sec": t_sec,
                    "t_min": round(t_sec / 60.0, 1),
                    "running_vehicles": running,
                    "waiting_vehicles": waiting,
                    "completed_vehicles": completed,
                    "avg_speed_kmh": round((speed_sum_mps / max(speed_cnt, 1)) * 3.6, 1) if speed_cnt > 0 else 0.0,
                    "link_loads": link_counts,
                    "vehicles": vehicle_dots,
                }
            )

    runtime_ms = round((time.perf_counter() - t_exec_start) * 1000.0, 1)

    od_estimated_count = sum(1 for d in demands if d.get("demand_source") == "OD_ESTIMATED")
    synthetic_fallback_count = sum(1 for d in demands if d.get("demand_source") == "SYNTHETIC_FALLBACK")
    measured_link_ids = sorted(cctv_link_obs.keys())
    if od_estimated_count > 0:
        primary_demand_source = "OD_ESTIMATED"
    elif measured_link_ids:
        primary_demand_source = "CCTV_MEASURED"
    else:
        primary_demand_source = "SYNTHETIC_FALLBACK"

    data_source_summary = {
        "primary_demand_source": primary_demand_source,
        "cctv_measured_links": measured_link_ids,
        "od_estimated_count": od_estimated_count,
        "synthetic_fallback_count": synthetic_fallback_count,
        "overlap_deduplicated": bool((config.cctv_snapshot or {}).get("overlap_deduplicated", False)),
        "snapshot_utc": (config.cctv_snapshot or {}).get("snapshot_utc"),
        "calibration_method": (
            "Proportional link-to-OD shortest-path incidence calibration from CCTV_MEASURED links "
            "(bounded 0.10x-4.00x) with SYNTHETIC_FALLBACK preserved for unobserved OD pairs."
            if od_estimated_count > 0
            else "Baseline synthetic Rajamahendravaram OD demand table (SYNTHETIC_FALLBACK)."
        ),
    }

    return {
        "simulator": "UXsim 1.15.1",
        "demand_source": primary_demand_source,
        "data_source_summary": data_source_summary,
        "disclaimer": (
            "Simulated results computed by UXsim kinematic wave model using contracted OpenStreetMap corridor links. "
            + (
                f"Demand calibrated on {od_estimated_count} OD pair(s) from {len(measured_link_ids)} CCTV_MEASURED "
                f"link(s) (OD_ESTIMATED), with SYNTHETIC_FALLBACK for {synthetic_fallback_count} unobserved OD pair(s). "
                if od_estimated_count > 0
                else "Using synthetic traffic demand (SYNTHETIC_FALLBACK). "
            )
            + "Queue lengths (m) are measured directly from UXsim space-time congested link states (speeds below 72% of free-flow speed)."
        ),
        "parameters": {
            "duration_min": config.duration_min,
            "day_type": config.day_type,
            "time_period": config.time_period,
            "demand_scale_pct": config.demand_scale_pct,
            "deltan": deltan,
            "runtime_ms": runtime_ms,
        },
        "availability": {
            "closed_link_ids": avail["closed_link_ids"],
            "restricted_links": avail["restricted_links"],
            "disconnected_od_pairs": avail["disconnected_od_pairs"],
            "inaccessible_nodes": avail["inaccessible_nodes"],
            "is_fully_connected": avail["is_fully_connected"],
        },
        "metrics": {
            "total_demand_vehicles": total_trips,
            "completed_vehicles": completed_trips,
            "unserved_vehicles": unserved_trips,
            "avg_travel_time_min": avg_travel_time_min,
            "avg_delay_min": avg_delay_min,
            "total_delay_veh_hr": total_delay_veh_hr,
            "throughput_veh_hr": throughput_veh_hr,
            "max_queue_vehicles": max_queue_vehicles,
            "max_queue_length_m": max_queue_length_m,
            "avg_utilization_pct": avg_util,
            "congestion_level": congestion_level,
        },
        "demands": demands,
        "link_metrics": link_metrics,
        "timeline": timeline,
    }
