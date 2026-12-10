"""Stage 2: Real Rajamahendravaram geographical road network via OSMnx and NetworkX.

Loads cached OpenStreetMap data (or downloads a tiled bounding-box extract from the
official OpenStreetMap API v0.6 when cache is absent), builds a directed NetworkX
graph with road lengths, assumed speeds, and free-flow travel times, verifies the
three Godavari River crossings (Gammon Bridge, Road-cum-Rail Bridge, Dowleswaram
Barrage), and computes alternative cross-river diversion routes.

Falls back to Stage 1 sample network (clearly flagged as DEMO DATA) only if both
local cache and OSM download are unavailable.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

import networkx as nx
import osmnx as ox

from backend.sample_network import get_sample_network_payload

DATA_DIR = Path(__file__).resolve().parent / "data"
OSM_XML_PATH = DATA_DIR / "rajamahendravaram.osm"
GRAPHML_PATH = DATA_DIR / "rajamahendravaram_major.graphml"
CACHE_JSON_PATH = DATA_DIR / "rajamahendravaram_network.json"
OVERRIDE_PATH = DATA_DIR / "bridge_verification_override.json"

# Study bounding box covering Kovvur, Gammon Bridge, Diwancheruvu, Morampudi, and Dowleswaram Barrage
STUDY_BBOX = {
    "south": 16.930,
    "west": 81.690,
    "north": 17.065,
    "east": 81.840,
}

MAJOR_HIGHWAY_TYPES = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
}

ASSUMED_SPEED_KMH = {
    "motorway": 80,
    "trunk": 65,
    "motorway_link": 45,
    "trunk_link": 45,
    "primary": 45,
    "primary_link": 35,
    "secondary": 35,
    "secondary_link": 30,
    "tertiary": 30,
    "tertiary_link": 25,
    "unclassified": 25,
}

DEFAULT_LANES = {
    "motorway": 4,
    "trunk": 2,  # oneway carriageways typically tagged lanes=2 each direction
    "trunk_link": 1,
    "primary": 2,
    "primary_link": 1,
    "secondary": 2,
    "secondary_link": 1,
    "tertiary": 2,
    "tertiary_link": 1,
}


def _first_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if v is not None)
    return str(value)


def _parse_int(value: object, default: int) -> int:
    text = _first_str(value)
    match = re.search(r"\d+", text)
    if match:
        parsed = int(match.group(0))
        if parsed > 0:
            return parsed
    return default


def _classify_road(highway_raw: object, is_bridge: bool) -> str:
    if is_bridge:
        return "bridge"
    hw = _first_str(highway_raw).split(",")[0].strip()
    if hw in {"motorway", "trunk", "motorway_link", "trunk_link"}:
        return "highway"
    if hw in {"primary", "primary_link", "secondary", "secondary_link"}:
        return "arterial"
    return "connector"


def _identify_bridge_group(
    name: str,
    ref: str,
    highway: str,
    mid_lat: float,
    mid_lng: float,
    length_m: float,
) -> tuple[str | None, str]:
    """Identify verified Godavari River bridge groups from OSM tags and coordinates."""
    lower_name = name.lower()
    lower_ref = ref.lower()

    # Gammon Bridge (Godavari Fourth Bridge) carries NH-16 Rajahmundry Bypass across the river
    if (
        ("rajahmundry bypass" in lower_name or "gammon" in lower_name or "nh16" in lower_ref)
        and 17.020 <= mid_lat <= 17.056
        and 81.720 <= mid_lng <= 81.795
        and length_m >= 400
    ):
        return "gammon_bridge", "Gammon Bridge (NH-16 Rajahmundry Bypass)"

    # Road-cum-Rail Bridge (Godavari Bridge) in central corridor
    if (
        ("road cum railway" in lower_name or "godavari bridge" in lower_name)
        and 16.985 <= mid_lat <= 17.015
        and 81.735 <= mid_lng <= 81.785
    ):
        return "rcr_bridge", "Godavari Road-cum-Rail Bridge"

    # Dowleswaram (Sir Arthur Cotton) Barrage southern crossing
    if (
        16.930 <= mid_lat <= 16.946
        and 81.735 <= mid_lng <= 81.790
        and length_m >= 500
        and "primary" in highway.lower()
    ):
        return "dowleswaram_barrage", "Dowleswaram (Sir Arthur Cotton) Barrage Crossing"

    return None, name or "Bridge Structure"


def download_osm_extract(target_path: Path = OSM_XML_PATH) -> Path:
    """Download tiled OpenStreetMap XML extract via official OSM API v0.6."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    step_lat = 0.025
    step_lng = 0.024
    lats = [STUDY_BBOX["south"] + i * step_lat for i in range(6)]
    lngs = [STUDY_BBOX["west"] + j * step_lng for j in range(6)]

    nodes_by_id: dict[str, ET.Element] = {}
    ways_by_id: dict[str, ET.Element] = {}

    def fetch_tile(s: float, w: float, n: float, e: float, depth: int = 0) -> None:
        url = f"https://api.openstreetmap.org/api/0.6/map?bbox={w:.5f},{s:.5f},{e:.5f},{n:.5f}"
        req = urllib.request.Request(url, headers={"User-Agent": "GodavariTrafficTwin/2.0"})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = resp.read()
            root = ET.fromstring(data)
            for el in root:
                if el.tag == "node":
                    nodes_by_id[el.attrib["id"]] = el
                elif el.tag == "way":
                    is_hw = any(
                        c.tag == "tag" and c.attrib.get("k") == "highway" for c in el
                    )
                    if is_hw:
                        ways_by_id[el.attrib["id"]] = el
        except urllib.error.HTTPError as err:
            if err.code == 400 and depth < 2:
                mid_lat = (s + n) / 2
                mid_lng = (w + e) / 2
                fetch_tile(s, w, mid_lat, mid_lng, depth + 1)
                fetch_tile(s, mid_lng, mid_lat, e, depth + 1)
                fetch_tile(mid_lat, w, n, mid_lng, depth + 1)
                fetch_tile(mid_lat, mid_lng, n, e, depth + 1)
                return
            raise

    for i in range(len(lats) - 1):
        for j in range(len(lngs) - 1):
            fetch_tile(lats[i], lngs[j], lats[i + 1], lngs[j + 1])

    needed_node_ids: set[str] = set()
    for way in ways_by_id.values():
        for child in way:
            if child.tag == "nd":
                needed_node_ids.add(child.attrib["ref"])

    osm_root = ET.Element("osm", {"version": "0.6", "generator": "GodavariTrafficTwin"})
    for nid in needed_node_ids:
        if nid in nodes_by_id:
            osm_root.append(nodes_by_id[nid])
    for way in ways_by_id.values():
        osm_root.append(way)

    ET.ElementTree(osm_root).write(target_path, encoding="utf-8", xml_declaration=True)
    return target_path


def _is_major_edge(data: dict) -> bool:
    hw = data.get("highway")
    if isinstance(hw, list):
        hw_match = any(h in MAJOR_HIGHWAY_TYPES for h in hw)
    else:
        hw_match = hw in MAJOR_HIGHWAY_TYPES
    return hw_match


def _build_major_graph() -> nx.MultiDiGraph:
    if GRAPHML_PATH.exists():
        return ox.load_graphml(GRAPHML_PATH)

    if not OSM_XML_PATH.exists():
        download_osm_extract(OSM_XML_PATH)

    full_graph = ox.graph_from_xml(OSM_XML_PATH, simplify=True, retain_all=False)
    major_edges = [
        (u, v, k)
        for u, v, k, d in full_graph.edges(keys=True, data=True)
        if _is_major_edge(d)
    ]
    major_graph = full_graph.edge_subgraph(major_edges).copy()

    # Keep the largest weakly connected component so routing stays connected
    largest_wcc = max(nx.weakly_connected_components(major_graph), key=len)
    major_graph = major_graph.subgraph(largest_wcc).copy()

    # Enrich every edge with normalized speed, travel time, capacity, and road class
    for u, v, k, data in major_graph.edges(keys=True, data=True):
        hw_str = _first_str(data.get("highway")).split(",")[0].strip() or "tertiary"
        is_bridge = bool(data.get("bridge")) and str(data.get("bridge")).lower() not in {"no", "false"}
        length_m = float(data.get("length") or 50.0)

        maxspeed_val = _parse_int(data.get("maxspeed"), 0)
        if maxspeed_val > 0:
            speed_kmh = min(max(maxspeed_val, 15), 100)
            speed_source = "osm_maxspeed"
        else:
            speed_kmh = ASSUMED_SPEED_KMH.get(hw_str, 30)
            speed_source = "assumed_by_road_class"

        lanes = _parse_int(data.get("lanes"), DEFAULT_LANES.get(hw_str, 2))
        travel_time_min = round((length_m / 1000.0) / speed_kmh * 60.0, 3)

        # Standard HCM-style approximate per-lane saturation flow
        per_lane_cap = 1800 if hw_str in {"motorway", "trunk"} else 1200 if "primary" in hw_str else 900
        capacity_veh_hr = lanes * per_lane_cap

        data["road_class"] = _classify_road(hw_str, is_bridge)
        data["is_bridge_bool"] = is_bridge
        data["assumed_speed_kmh"] = speed_kmh
        data["speed_source"] = speed_source
        data["lanes_int"] = lanes
        data["travel_time_min"] = max(travel_time_min, 0.01)
        data["capacity_veh_hr"] = capacity_veh_hr

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ox.save_graphml(major_graph, GRAPHML_PATH)
    return major_graph


def _select_key_junctions(G: nx.MultiDiGraph, edges_list: list[dict]) -> list[dict]:
    """Identify important junctions (high degree, highway/bridge endpoints, named approaches)."""
    # Named landmarks in Rajamahendravaram mapped to nearest graph nodes by proximity
    anchor_landmarks = [
        ("Kovvur NH-16 Interchange", "highway_interchange", 17.0272, 81.6894, "West Godavari NH-16"),
        ("Kovvur Town / SH-41 Approach", "junction", 17.0155, 81.7295, "West Godavari Approach"),
        ("Gammon Bridge West Approach", "bridge_approach", 17.0450, 81.7639, "NH-16 Gammon Corridor"),
        ("Gammon Bridge East Approach", "bridge_approach", 17.0506, 81.7779, "NH-16 Gammon Corridor"),
        ("Diwancheruvu NH-16 Junction", "highway_interchange", 17.0413, 81.8326, "North Bypass"),
        ("Road-cum-Rail Bridge West", "bridge_approach", 17.0023, 81.7417, "Central River Crossing"),
        ("Road-cum-Rail Bridge East", "bridge_approach", 16.9934, 81.7728, "Central River Crossing"),
        ("Gokavaram Bus Stand Area", "junction", 17.0055, 81.7750, "Urban Core"),
        ("Kotipalli / Morampudi Link", "junction", 16.9922, 81.7888, "Urban Core"),
        ("Morampudi NH-16 Junction", "highway_interchange", 16.9942, 81.8152, "East Bypass"),
        ("Dowleswaram Barrage West", "bridge_approach", 16.9359, 81.7440, "South Barrage Crossing"),
        ("Dowleswaram Barrage East", "bridge_approach", 16.9387, 81.7844, "South Barrage Crossing"),
    ]

    selected_nodes: dict[str, dict] = {}

    # Snap each real landmark anchor to the nearest real OSM node in G
    for label, node_type, target_lat, target_lng, corridor in anchor_landmarks:
        best_nid = None
        best_dist = float("inf")
        for nid, ndata in G.nodes(data=True):
            d2 = (float(ndata["y"]) - target_lat) ** 2 + (float(ndata["x"]) - target_lng) ** 2
            if d2 < best_dist:
                best_dist = d2
                best_nid = nid
        if best_nid is not None:
            ndata = G.nodes[best_nid]
            selected_nodes[str(best_nid)] = {
                "id": str(best_nid),
                "osm_node_id": int(best_nid),
                "name": label,
                "node_type": node_type,
                "lat": round(float(ndata["y"]), 6),
                "lng": round(float(ndata["x"]), 6),
                "corridor": corridor,
                "degree": int(G.degree(best_nid)),
                "is_sample_data": False,
            }

    # Add top high-degree intersections from the OSM graph for broader junction coverage
    degree_sorted = sorted(G.degree(), key=lambda item: item[1], reverse=True)
    for nid, deg in degree_sorted:
        if len(selected_nodes) >= 36:
            break
        key = str(nid)
        if key in selected_nodes or deg < 6:
            continue
        ndata = G.nodes[nid]
        selected_nodes[key] = {
            "id": key,
            "osm_node_id": int(nid),
            "name": f"OSM Junction #{nid}",
            "node_type": "junction",
            "lat": round(float(ndata["y"]), 6),
            "lng": round(float(ndata["x"]), 6),
            "corridor": "Major Intersection",
            "degree": int(deg),
            "is_sample_data": False,
        }

    return list(selected_nodes.values())


def _compute_alternative_routes(G: nx.MultiDiGraph, junctions: list[dict]) -> list[dict]:
    """Compute real NetworkX alternative routes across the Godavari River (West <-> East)."""
    by_name = {j["name"]: j["osm_node_id"] for j in junctions}
    origin = by_name.get("Kovvur NH-16 Interchange")
    dest = by_name.get("Diwancheruvu NH-16 Junction")
    if origin is None or dest is None:
        return []

    # Build a simple weighted DiGraph using minimum travel_time_min between node pairs
    simple_g = nx.DiGraph()
    for u, v, k, data in G.edges(keys=True, data=True):
        tt = float(data.get("travel_time_min", 1.0))
        length_km = float(data.get("length", 50.0)) / 1000.0
        bridge_group = data.get("bridge_group")
        if simple_g.has_edge(u, v):
            if tt < simple_g[u][v]["weight"]:
                simple_g[u][v].update(
                    {"weight": tt, "length_km": length_km, "bridge_group": bridge_group}
                )
        else:
            simple_g.add_edge(
                u,
                v,
                weight=tt,
                length_km=length_km,
                bridge_group=bridge_group,
                geom_coords=data.get("geom_coords"),
            )

    def path_coords_and_stats(node_path: list[int]) -> dict:
        coords: list[list[float]] = []
        total_km = 0.0
        total_min = 0.0
        for idx in range(len(node_path) - 1):
            u, v = node_path[idx], node_path[idx + 1]
            edata = simple_g[u][v]
            total_km += edata["length_km"]
            total_min += edata["weight"]
            seg_coords = edata.get("geom_coords")
            if seg_coords:
                if coords and coords[-1] == seg_coords[0]:
                    coords.extend(seg_coords[1:])
                else:
                    coords.extend(seg_coords)
            else:
                coords.append([round(float(G.nodes[u]["y"]), 6), round(float(G.nodes[u]["x"]), 6)])
                coords.append([round(float(G.nodes[v]["y"]), 6), round(float(G.nodes[v]["x"]), 6)])

        return {
            "length_km": round(total_km, 2),
            "free_flow_min": round(total_min, 1),
            "node_count": len(node_path),
            "coordinates": coords,
        }

    routes: list[dict] = []

    # Route 1: Normal fastest path (typically via Gammon Bridge / NH-16)
    try:
        path1 = nx.shortest_path(simple_g, origin, dest, weight="weight")
        stats1 = path_coords_and_stats(path1)
        routes.append(
            {
                "id": "ALT_GAMMON_NH16",
                "name": "Primary Corridor via Gammon Bridge (NH-16)",
                "bridge_used": "Gammon Bridge (NH-16)",
                "role": "primary",
                **stats1,
            }
        )
    except nx.NetworkXNoPath:
        pass

    # Route 2: Alternative excluding Gammon Bridge edges -> routes via Road-cum-Rail Bridge
    g_no_gammon = simple_g.copy()
    gammon_edges = [
        (u, v) for u, v, d in g_no_gammon.edges(data=True) if d.get("bridge_group") == "gammon_bridge"
    ]
    g_no_gammon.remove_edges_from(gammon_edges)
    try:
        path2 = nx.shortest_path(g_no_gammon, origin, dest, weight="weight")
        stats2 = path_coords_and_stats(path2)
        routes.append(
            {
                "id": "ALT_RCR_BRIDGE",
                "name": "Diversion 1 via Road-cum-Rail Bridge (Central)",
                "bridge_used": "Godavari Road-cum-Rail Bridge",
                "role": "diversion_primary",
                **stats2,
            }
        )
    except nx.NetworkXNoPath:
        pass

    # Route 3: Alternative excluding both Gammon & Road-cum-Rail -> routes via Dowleswaram Barrage
    g_barrage = g_no_gammon.copy()
    rcr_edges = [
        (u, v) for u, v, d in g_barrage.edges(data=True) if d.get("bridge_group") == "rcr_bridge"
    ]
    g_barrage.remove_edges_from(rcr_edges)
    try:
        path3 = nx.shortest_path(g_barrage, origin, dest, weight="weight")
        stats3 = path_coords_and_stats(path3)
        routes.append(
            {
                "id": "ALT_DOWLESWARAM_BARRAGE",
                "name": "Diversion 2 via Dowleswaram Barrage (South)",
                "bridge_used": "Dowleswaram Barrage",
                "role": "diversion_secondary",
                **stats3,
            }
        )
    except nx.NetworkXNoPath:
        pass

    return routes


def _build_and_cache_network() -> dict:
    G = _build_major_graph()

    segments: list[dict] = []
    seen_undirected_pairs: set[tuple[int, int, str]] = set()
    bridge_groups_summary: dict[str, dict] = {}

    for u, v, k, data in G.edges(keys=True, data=True):
        u_lat, u_lng = float(G.nodes[u]["y"]), float(G.nodes[u]["x"])
        v_lat, v_lng = float(G.nodes[v]["y"]), float(G.nodes[v]["x"])

        geom = data.get("geometry")
        if geom is not None and hasattr(geom, "coords"):
            coords = [[round(lat, 6), round(lng, 6)] for lng, lat in geom.coords]
        else:
            coords = [[round(u_lat, 6), round(u_lng, 6)], [round(v_lat, 6), round(v_lng, 6)]]

        data["geom_coords"] = coords
        mid_lat = (u_lat + v_lat) / 2.0
        mid_lng = (u_lng + v_lng) / 2.0

        name = _first_str(data.get("name"))
        ref = _first_str(data.get("ref"))
        hw_str = _first_str(data.get("highway"))
        length_m = float(data.get("length") or 50.0)
        is_bridge = bool(data.get("is_bridge_bool")) or str(data.get("bridge", "")).lower() not in {"", "no", "false"}

        bridge_group: str | None = None
        bridge_label = ""
        if is_bridge:
            bridge_group, bridge_label = _identify_bridge_group(
                name, ref, hw_str, mid_lat, mid_lng, length_m
            )
            data["bridge_group"] = bridge_group
        else:
            data["bridge_group"] = None

        # Deduplicate symmetric two-way display links while keeping directed one-way links intact
        pair_key = (min(int(u), int(v)), max(int(u), int(v)), str(data.get("osmid", k)))
        is_oneway = str(data.get("oneway", "False")).lower() in {"true", "yes", "1"}
        if not is_oneway and pair_key in seen_undirected_pairs:
            continue
        seen_undirected_pairs.add(pair_key)

        road_class = str(data.get("road_class") or _classify_road(hw_str, is_bridge))
        display_name = name or (f"{ref} ({hw_str})" if ref else f"{hw_str.replace('_', ' ').title()} Link")
        if bridge_group == "gammon_bridge" and "gammon" not in display_name.lower():
            display_name = f"Gammon Bridge — {display_name}"
        elif bridge_group == "dowleswaram_barrage" and "dowleswaram" not in display_name.lower():
            display_name = "Dowleswaram Barrage Road"

        seg_id = f"OSM_{u}_{v}_{k}"
        seg_obj = {
            "id": seg_id,
            "osm_id": _first_str(data.get("osmid")),
            "name": display_name,
            "ref": ref,
            "highway_tag": hw_str,
            "road_class": road_class,
            "from_node": str(u),
            "to_node": str(v),
            "length_km": round(length_m / 1000.0, 3),
            "length_m": round(length_m, 1),
            "lanes": int(data.get("lanes_int") or _parse_int(data.get("lanes"), 2)),
            "assumed_speed_kmh": int(data.get("assumed_speed_kmh") or 35),
            "speed_source": str(data.get("speed_source") or "assumed_by_road_class"),
            "travel_time_min": round(float(data.get("travel_time_min") or 0.1), 2),
            "capacity_veh_hr": int(data.get("capacity_veh_hr") or 1800),
            "oneway": is_oneway,
            "status": "open",
            "is_bridge": is_bridge,
            "bridge_group": bridge_group,
            "is_sample_data": False,
            "notes": (
                f"OSM highway={hw_str}"
                + (f" · ref={ref}" if ref else "")
                + f" · speed={data.get('speed_source', 'assumed')}"
            ),
            "coordinates": coords,
        }
        segments.append(seg_obj)

        if bridge_group:
            if bridge_group not in bridge_groups_summary:
                bridge_groups_summary[bridge_group] = {
                    "group_id": bridge_group,
                    "name": bridge_label,
                    "verified_by_osm": True,
                    "segment_ids": [],
                    "total_length_km": 0.0,
                    "lanes": seg_obj["lanes"],
                    "ref": ref or "SH/Local",
                }
            bridge_groups_summary[bridge_group]["segment_ids"].append(seg_id)
            bridge_groups_summary[bridge_group]["total_length_km"] = round(
                bridge_groups_summary[bridge_group]["total_length_km"] + seg_obj["length_km"], 2
            )

    junctions = _select_key_junctions(G, segments)
    alternative_routes = _compute_alternative_routes(G, junctions)

    total_length_km = round(sum(seg["length_km"] for seg in segments), 2)
    bridge_segments_count = sum(1 for seg in segments if seg["is_bridge"])

    class_totals: dict[str, dict[str, float | int]] = {}
    for seg in segments:
        cls = seg["road_class"]
        if cls not in class_totals:
            class_totals[cls] = {
                "road_class": cls,
                "segments": 0,
                "length_km": 0.0,
                "cap_sum": 0,
            }
        class_totals[cls]["segments"] += 1
        class_totals[cls]["length_km"] = round(
            float(class_totals[cls]["length_km"]) + seg["length_km"], 2
        )
        class_totals[cls]["cap_sum"] += seg["capacity_veh_hr"]

    road_class_breakdown = [
        {
            "road_class": cls.title(),
            "segments": int(item["segments"]),
            "length_km": item["length_km"],
            "avg_capacity_veh_hr": round(int(item["cap_sum"]) / max(int(item["segments"]), 1)),
        }
        for cls, item in class_totals.items()
    ]

    payload = {
        "data_source": "OPENSTREETMAP_OSMNX",
        "is_sample_data": False,
        "disclaimer": (
            "Real OpenStreetMap road network extracted via OSMnx & NetworkX and cached locally. "
            "Speeds marked 'assumed_by_road_class' are engineering estimates where OSM maxspeed is absent."
        ),
        "bbox": STUDY_BBOX,
        "center": {"lat": 16.9980, "lng": 81.7780, "zoom": 12},
        "summary": {
            "total_length_km": total_length_km,
            "bridge_count": len(bridge_groups_summary),
            "bridge_segments_count": bridge_segments_count,
            "junction_count": len(junctions),
            "graph_node_count": G.number_of_nodes(),
            "graph_edge_count": G.number_of_edges(),
            "segment_count": len(segments),
            "active_incidents": 0,
        },
        "bridge_verification": {
            "gammon_bridge_verified": "gammon_bridge" in bridge_groups_summary,
            "verification_method": (
                "Matched OSM tags: bridge=yes, highway=trunk, ref=NH16, name='Rajahmundry Bypass'"
            ),
            "manual_override_segment_id": None,
            "bridges": list(bridge_groups_summary.values()),
        },
        "alternative_routes": alternative_routes,
        "road_class_breakdown": road_class_breakdown,
        "nodes": junctions,
        "segments": segments,
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(CACHE_JSON_PATH, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)

    return payload


def _apply_manual_override(payload: dict) -> dict:
    if not OVERRIDE_PATH.exists():
        return payload
    try:
        with open(OVERRIDE_PATH, "r", encoding="utf-8") as fh:
            override = json.load(fh)
        seg_id = override.get("segment_id")
        if seg_id and "bridge_verification" in payload:
            payload["bridge_verification"]["manual_override_segment_id"] = seg_id
            payload["bridge_verification"]["verification_method"] = (
                f"Manually verified by planner (segment {seg_id})"
            )
    except Exception:
        pass
    return payload


def set_manual_gammon_bridge(segment_id: str | None) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if segment_id is None:
        if OVERRIDE_PATH.exists():
            OVERRIDE_PATH.unlink()
    else:
        with open(OVERRIDE_PATH, "w", encoding="utf-8") as fh:
            json.dump({"segment_id": segment_id}, fh)
    return get_real_network_payload()


def get_real_network_payload(force_rebuild: bool = False) -> dict:
    """Return cached OSMnx/NetworkX network payload, or fall back honestly to Stage 1 DEMO DATA."""
    try:
        if CACHE_JSON_PATH.exists() and not force_rebuild:
            with open(CACHE_JSON_PATH, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            return _apply_manual_override(payload)
        payload = _build_and_cache_network()
        return _apply_manual_override(payload)
    except Exception as exc:
        fallback = get_sample_network_payload()
        fallback["data_source"] = "DEMO_DATA_FALLBACK"
        fallback["disclaimer"] = (
            f"DEMO DATA FALLBACK: Real OSM network unavailable ({type(exc).__name__}: {exc}). "
            "Displaying sample corridor geometry."
        )
        fallback["bridge_verification"] = {
            "gammon_bridge_verified": False,
            "verification_method": "Unavailable in demo fallback — use manual map selection",
            "manual_override_segment_id": None,
            "bridges": [],
        }
        fallback["alternative_routes"] = []
        return fallback
