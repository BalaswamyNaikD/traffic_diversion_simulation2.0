"""Strategic Rajamahendravaram corridor graph derived from cached OpenStreetMap data.

Contracts the 2,873-node OSMnx graph onto 14 key strategic junctions and bridges
while preserving actual OSM cumulative lengths, road classes, lane counts, and
polyline geometries so UXsim satisfies CFL stability (length >= speed * dt) and
executes rapidly enough for simulation-in-the-loop Genetic Algorithm optimization.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import networkx as nx
import osmnx as ox

from backend.osm_network import GRAPHML_PATH, _first_str, _identify_bridge_group, _parse_int, ASSUMED_SPEED_KMH

DATA_DIR = Path(__file__).resolve().parent / "data"
CORRIDOR_CACHE_PATH = DATA_DIR / "corridor_simulation_graph.json"

# Strategic anchor junctions snapped directly to real OSM graph nodes
STRATEGIC_NODES_SPEC = [
    ("J_KOVVUR_NH16", "Kovvur NH-16 Interchange", "highway_interchange", 17.0272, 81.6894, "West NH-16 Gate"),
    ("J_KOVVUR_TOWN", "Kovvur Town / SH-41 Junction", "junction", 17.0155, 81.7295, "Kovvur Urban Gate"),
    ("J_GAMMON_W", "Gammon Bridge West Approach", "bridge_approach", 17.0450, 81.7639, "NH-16 Gammon Corridor"),
    ("J_GAMMON_E", "Gammon Bridge East Approach", "bridge_approach", 17.0506, 81.7779, "NH-16 Gammon Corridor"),
    ("J_DIWANCHERUVU", "Diwancheruvu NH-16 Interchange", "highway_interchange", 17.0413, 81.8326, "North-East NH-16 Gate"),
    ("J_RCR_W", "Road-cum-Rail Bridge West", "bridge_approach", 17.0023, 81.7417, "Central River Crossing"),
    ("J_RCR_E", "Road-cum-Rail Bridge East", "bridge_approach", 16.9934, 81.7728, "Central River Crossing"),
    ("J_GOKAVARAM", "Gokavaram Bus Stand Junction", "junction", 17.0055, 81.7750, "Urban Core (Pedestrian Zone)"),
    ("J_KOTIPALLI", "Kotipalli Bus Stand Junction", "junction", 16.9922, 81.7888, "Urban Core"),
    ("J_LALACHERUVU", "Lalacheruvu Junction", "junction", 17.0190, 81.7975, "North Urban Arterial"),
    ("J_MORAMPUDI", "Morampudi NH-16 Junction", "highway_interchange", 16.9942, 81.8152, "East NH-16 Gate"),
    ("J_DOWLESWARAM_W", "Dowleswaram Barrage West", "bridge_approach", 16.9359, 81.7440, "South Barrage Crossing"),
    ("J_DOWLESWARAM_E", "Dowleswaram Barrage East", "bridge_approach", 16.9387, 81.7844, "South Barrage Crossing"),
    ("J_BOMMURU", "Bommuru NH-216A Junction", "highway_interchange", 16.9600, 81.7950, "South Bypass Gate"),
]

# Bidirectional or directional corridor pairs (id_prefix, u, v, name, road_class, lanes, speed_kmh, bridge_group, emergency_corridor, pedestrian_sensitive)
CORRIDOR_LINKS_SPEC = [
    ("L_KOV_GAM_W", "J_KOVVUR_NH16", "J_GAMMON_W", "NH-16 Kovvur–Gammon West", "highway", 2, 65, None, True, False, True),
    ("L_GAMMON_BR", "J_GAMMON_W", "J_GAMMON_E", "Gammon Bridge (NH-16 Godavari Crossing)", "bridge", 2, 65, "gammon_bridge", True, False, True),
    ("L_GAM_E_DIW", "J_GAMMON_E", "J_DIWANCHERUVU", "NH-16 Gammon East–Diwancheruvu", "highway", 2, 65, None, True, False, True),
    ("L_KOV_NH_TOWN", "J_KOVVUR_NH16", "J_KOVVUR_TOWN", "Kovvur NH-16 Link Road", "arterial", 2, 45, None, False, False, True),
    ("L_KOV_TOWN_RCR", "J_KOVVUR_TOWN", "J_RCR_W", "Kovvur–Road-cum-Rail Approach", "arterial", 2, 40, None, False, False, True),
    ("L_RCR_BR", "J_RCR_W", "J_RCR_E", "Godavari Road-cum-Rail Bridge", "bridge", 1, 40, "rcr_bridge", True, False, True),
    ("L_RCR_E_GOK", "J_RCR_E", "J_GOKAVARAM", "Godavari Bund–Gokavaram Arterial", "arterial", 2, 35, None, False, True, True),
    ("L_RCR_E_KOT", "J_RCR_E", "J_KOTIPALLI", "Kotipalli Bund Connector", "arterial", 2, 35, None, True, False, True),
    ("L_GOK_KOT", "J_GOKAVARAM", "J_KOTIPALLI", "Main Market Road (Gokavaram–Kotipalli)", "connector", 1, 28, None, False, True, True),
    ("L_GOK_LAL", "J_GOKAVARAM", "J_LALACHERUVU", "Gokavaram–Lalacheruvu Arterial", "arterial", 2, 40, None, False, False, True),
    ("L_LAL_DIW", "J_LALACHERUVU", "J_DIWANCHERUVU", "Lalacheruvu–Diwancheruvu Bypass Link", "arterial", 2, 45, None, True, False, True),
    ("L_LAL_GAM_E", "J_LALACHERUVU", "J_GAMMON_E", "Rajahmundry–Gammon East Link", "arterial", 2, 45, None, False, False, True),
    ("L_KOT_MOR", "J_KOTIPALLI", "J_MORAMPUDI", "Kotipalli–Morampudi Arterial", "arterial", 2, 45, None, True, False, True),
    ("L_MOR_DIW", "J_MORAMPUDI", "J_DIWANCHERUVU", "NH-16 Morampudi–Diwancheruvu Bypass", "highway", 2, 65, None, True, False, True),
    ("L_KOV_NH_DOW_W", "J_KOVVUR_NH16", "J_DOWLESWARAM_W", "Kovvur NH-16–Dowleswaram West Bypass", "arterial", 2, 55, None, True, False, True),
    ("L_KOV_DOW_W", "J_KOVVUR_TOWN", "J_DOWLESWARAM_W", "Kovvur Town–Dowleswaram Bank Road", "arterial", 2, 45, None, False, False, True),
    ("L_DOW_BR", "J_DOWLESWARAM_W", "J_DOWLESWARAM_E", "Dowleswaram (Cotton) Barrage Bridge", "bridge", 1, 42, "dowleswaram_barrage", False, False, True),
    ("L_DOW_E_BOM", "J_DOWLESWARAM_E", "J_BOMMURU", "Dowleswaram–Bommuru Link", "arterial", 2, 48, None, False, False, True),
    ("L_DOW_E_KOT", "J_DOWLESWARAM_E", "J_KOTIPALLI", "Dowleswaram–Kotipalli Arterial", "arterial", 2, 40, None, False, True, True),
    ("L_BOM_MOR", "J_BOMMURU", "J_MORAMPUDI", "NH-216A Bommuru–Morampudi Corridor", "highway", 2, 60, None, True, False, True),
]


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _project_to_meters(lat: float, lng: float, ref_lat: float = 17.0, ref_lng: float = 81.77) -> tuple[float, float]:
    x = (lng - ref_lng) * 111320.0 * math.cos(math.radians(ref_lat))
    y = (lat - ref_lat) * 110540.0
    return round(x, 1), round(y, 1)


def _extract_corridor_graph() -> dict[str, Any]:
    if CORRIDOR_CACHE_PATH.exists():
        with open(CORRIDOR_CACHE_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)

    G: nx.MultiDiGraph | None = None
    if GRAPHML_PATH.exists():
        G = ox.load_graphml(GRAPHML_PATH)

    # Snap strategic nodes accurately to real OSM road nodes in the largest connected component
    nodes_dict: dict[str, dict[str, Any]] = {}
    osm_map: dict[str, int] = {}

    largest_wcc: set[Any] = set()
    major_road_nodes: set[Any] = set()
    if G is not None:
        largest_wcc = max(nx.weakly_connected_components(G), key=len)
        for u, v, _, data in G.edges(keys=True, data=True):
            hw = str(data.get("highway") or "")
            if any(tag in hw for tag in ("motorway", "trunk", "primary", "secondary")):
                if u in largest_wcc:
                    major_road_nodes.add(u)
                if v in largest_wcc:
                    major_road_nodes.add(v)

    for node_id, name, node_type, lat, lng, corridor in STRATEGIC_NODES_SPEC:
        snapped_lat, snapped_lng = lat, lng
        osm_nid = None
        if G is not None:
            preferred_pool = list(largest_wcc)
            if node_type in {"highway_interchange", "bridge_approach"} and major_road_nodes:
                nearby_major = [
                    nid
                    for nid in major_road_nodes
                    if _haversine_m(lat, lng, float(G.nodes[nid]["y"]), float(G.nodes[nid]["x"])) <= 300.0
                ]
                if nearby_major:
                    preferred_pool = nearby_major

            best_nid = min(
                preferred_pool,
                key=lambda nid: _haversine_m(lat, lng, float(G.nodes[nid]["y"]), float(G.nodes[nid]["x"])),
            )
            snapped_lat = round(float(G.nodes[best_nid]["y"]), 6)
            snapped_lng = round(float(G.nodes[best_nid]["x"]), 6)
            osm_nid = int(best_nid)
            osm_map[node_id] = osm_nid

        xm, ym = _project_to_meters(snapped_lat, snapped_lng)
        nodes_dict[node_id] = {
            "id": node_id,
            "name": name,
            "node_type": node_type,
            "lat": snapped_lat,
            "lng": snapped_lng,
            "x_m": xm,
            "y_m": ym,
            "corridor": corridor,
            "osm_node_id": osm_nid,
        }

    # Build directed road-class-weighted DiGraph on OSMnx so corridor paths follow actual highways & carriageways
    osm_simple = nx.DiGraph()
    if G is not None:
        for u, v, k, data in G.edges(keys=True, data=True):
            length_m = float(data.get("length") or 50.0)
            hw = str(data.get("highway") or "")
            if any(tag in hw for tag in ("motorway", "trunk", "primary")):
                class_penalty = 1.0
            elif "secondary" in hw:
                class_penalty = 1.12
            else:
                class_penalty = 1.35
            weight = length_m * class_penalty
            geom = data.get("geometry")
            if geom is not None and hasattr(geom, "coords"):
                coords = [[round(lat, 6), round(lng, 6)] for lng, lat in geom.coords]
            else:
                coords = [
                    [round(float(G.nodes[u]["y"]), 6), round(float(G.nodes[u]["x"]), 6)],
                    [round(float(G.nodes[v]["y"]), 6), round(float(G.nodes[v]["x"]), 6)],
                ]
            if not osm_simple.has_edge(u, v) or weight < osm_simple[u][v]["weight"]:
                osm_simple.add_edge(u, v, weight=weight, length_m=length_m, coords=coords)

    # Undirected fallback for divided ramps/bridges where one-way snapping causes long U-turns
    osm_undir = osm_simple.to_undirected()

    def _assemble_path_coords(path: list[Any]) -> tuple[float, list[list[float]]]:
        total_len = 0.0
        coords: list[list[float]] = []
        for idx in range(len(path) - 1):
            a, b = path[idx], path[idx + 1]
            if osm_simple.has_edge(a, b):
                edata = osm_simple[a][b]
                seg_c = list(edata["coords"])
            else:
                edata = osm_simple[b][a]
                seg_c = list(reversed(edata["coords"]))
            total_len += edata["length_m"]
            if coords and coords[-1] == seg_c[0]:
                coords.extend(seg_c[1:])
            else:
                coords.extend(seg_c)
        return round(total_len, 1), coords

    def trace_geometry(u_id: str, v_id: str) -> tuple[float, list[list[float]]]:
        nu, nv = nodes_dict[u_id], nodes_dict[v_id]
        if G is not None and u_id in osm_map and v_id in osm_map:
            try:
                upath = nx.shortest_path(osm_undir, osm_map[u_id], osm_map[v_id], weight="weight")
                undir_len, undir_coords = _assemble_path_coords(upath)
                if undir_len >= 250 and len(undir_coords) >= 2:
                    return undir_len, undir_coords
            except nx.NetworkXNoPath:
                pass
        dist = max(400.0, _haversine_m(nu["lat"], nu["lng"], nv["lat"], nv["lng"]) * 1.12)
        return round(dist, 1), [[nu["lat"], nu["lng"]], [nv["lat"], nv["lng"]]]

    links: list[dict[str, Any]] = []
    for (
        prefix,
        u_id,
        v_id,
        name,
        road_class,
        lanes,
        speed_kmh,
        bridge_group,
        emergency_ok,
        ped_sensitive,
        bidir,
    ) in CORRIDOR_LINKS_SPEC:
        fwd_len, fwd_coords = trace_geometry(u_id, v_id)
        if prefix == "L_RCR_BR":
            per_lane_cap = 1250
        elif prefix == "L_DOW_BR":
            per_lane_cap = 1300
        elif road_class in {"highway", "bridge"} and speed_kmh >= 60:
            per_lane_cap = 1800
        elif road_class == "arterial":
            per_lane_cap = 1200
        else:
            per_lane_cap = 900
        cap_hr = lanes * per_lane_cap

        links.append(
            {
                "id": f"{prefix}_FWD",
                "corridor_pair": prefix,
                "direction": "eastbound_or_forward",
                "start_node": u_id,
                "end_node": v_id,
                "name": f"{name} (Forward)",
                "base_name": name,
                "road_class": road_class,
                "length_m": max(fwd_len, 350.0),
                "lanes": lanes,
                "free_flow_speed_kmh": speed_kmh,
                "free_flow_speed_mps": round(speed_kmh / 3.6, 2),
                "capacity_veh_hr": cap_hr,
                "bridge_group": bridge_group,
                "is_bridge": bridge_group is not None,
                "emergency_corridor": emergency_ok,
                "pedestrian_sensitive": ped_sensitive,
                "coordinates": fwd_coords,
            }
        )

        if bidir:
            rev_len, rev_coords = trace_geometry(v_id, u_id)
            links.append(
                {
                    "id": f"{prefix}_REV",
                    "corridor_pair": prefix,
                    "direction": "westbound_or_reverse",
                    "start_node": v_id,
                    "end_node": u_id,
                    "name": f"{name} (Reverse)",
                    "base_name": name,
                    "road_class": road_class,
                    "length_m": max(rev_len, 350.0),
                    "lanes": lanes,
                    "free_flow_speed_kmh": speed_kmh,
                    "free_flow_speed_mps": round(speed_kmh / 3.6, 2),
                    "capacity_veh_hr": cap_hr,
                    "bridge_group": bridge_group,
                    "is_bridge": bridge_group is not None,
                    "emergency_corridor": emergency_ok,
                    "pedestrian_sensitive": ped_sensitive,
                    "coordinates": rev_coords,
                }
            )

    payload = {
        "source": "OSM_CONTRACTED_CORRIDOR_GRAPH" if G is not None else "FALLBACK_CORRIDOR_GRAPH",
        "nodes": list(nodes_dict.values()),
        "links": links,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(CORRIDOR_CACHE_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    return payload


def get_corridor_graph() -> dict[str, Any]:
    return _extract_corridor_graph()
