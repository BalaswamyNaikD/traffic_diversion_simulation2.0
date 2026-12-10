"""Stage 1 sample road network for Rajamahendravaram corridor.

NOTE: This module provides Stage 1 placeholder corridor data only.
Real OpenStreetMap extraction via OSMnx and NetworkX will be implemented in Stage 2.
"""

from __future__ import annotations

from typing import Literal, TypedDict


class SampleNode(TypedDict):
    id: str
    name: str
    node_type: Literal["junction", "bridge_approach", "highway_interchange"]
    lat: float
    lng: float
    corridor: str
    is_sample_data: bool


class SampleRoadSegment(TypedDict):
    id: str
    name: str
    road_class: Literal["bridge", "highway", "arterial", "connector"]
    from_node: str
    to_node: str
    length_km: float
    lanes: int
    assumed_speed_kmh: int
    capacity_veh_hr: int
    status: Literal["open", "restricted", "closed"]
    is_bridge: bool
    is_sample_data: bool
    notes: str
    coordinates: list[list[float]]


SAMPLE_NODES: list[SampleNode] = [
    {
        "id": "N_KOVVUR",
        "name": "Kovvur Toll / NH-16 Junction",
        "node_type": "highway_interchange",
        "lat": 17.0155,
        "lng": 81.7295,
        "corridor": "West Godavari Approach",
        "is_sample_data": True,
    },
    {
        "id": "N_GAMMON_W",
        "name": "Gammon Bridge West Approach",
        "node_type": "bridge_approach",
        "lat": 17.0332,
        "lng": 81.7560,
        "corridor": "NH-16 Bridge Corridor",
        "is_sample_data": True,
    },
    {
        "id": "N_GAMMON_E",
        "name": "Gammon Bridge East Approach",
        "node_type": "bridge_approach",
        "lat": 17.0410,
        "lng": 81.7920,
        "corridor": "NH-16 Bridge Corridor",
        "is_sample_data": True,
    },
    {
        "id": "N_DIWANCHERUVU",
        "name": "Diwancheruvu NH-16 Junction",
        "node_type": "highway_interchange",
        "lat": 17.0455,
        "lng": 81.8325,
        "corridor": "North Bypass",
        "is_sample_data": True,
    },
    {
        "id": "N_RCR_W",
        "name": "Road-cum-Rail Bridge West (Kovvur)",
        "node_type": "bridge_approach",
        "lat": 17.0018,
        "lng": 81.7415,
        "corridor": "Central River Crossing",
        "is_sample_data": True,
    },
    {
        "id": "N_RCR_E",
        "name": "Road-cum-Rail Bridge East (Godavari Bund)",
        "node_type": "bridge_approach",
        "lat": 16.9990,
        "lng": 81.7735,
        "corridor": "Central River Crossing",
        "is_sample_data": True,
    },
    {
        "id": "N_GOKAVARAM",
        "name": "Gokavaram Bus Stand Junction",
        "node_type": "junction",
        "lat": 17.0082,
        "lng": 81.7872,
        "corridor": "Urban Core",
        "is_sample_data": True,
    },
    {
        "id": "N_KOTIPALLI",
        "name": "Kotipalli Bus Stand Junction",
        "node_type": "junction",
        "lat": 16.9922,
        "lng": 81.7888,
        "corridor": "Urban Core",
        "is_sample_data": True,
    },
    {
        "id": "N_MORAMPUDI",
        "name": "Morampudi Junction (NH-16)",
        "node_type": "highway_interchange",
        "lat": 16.9942,
        "lng": 81.8152,
        "corridor": "East Arterial Bypass",
        "is_sample_data": True,
    },
    {
        "id": "N_DOWLESWARAM_W",
        "name": "Dowleswaram Barrage West",
        "node_type": "bridge_approach",
        "lat": 16.9375,
        "lng": 81.7510,
        "corridor": "South Barrage Crossing",
        "is_sample_data": True,
    },
    {
        "id": "N_DOWLESWARAM_E",
        "name": "Dowleswaram Barrage East Junction",
        "node_type": "bridge_approach",
        "lat": 16.9428,
        "lng": 81.7838,
        "corridor": "South Barrage Crossing",
        "is_sample_data": True,
    },
]

SAMPLE_SEGMENTS: list[SampleRoadSegment] = [
    {
        "id": "SEG_GAMMON_BRIDGE",
        "name": "Gammon Bridge (Godavari Fourth Bridge · Sample)",
        "road_class": "bridge",
        "from_node": "N_GAMMON_W",
        "to_node": "N_GAMMON_E",
        "length_km": 4.1,
        "lanes": 4,
        "assumed_speed_kmh": 60,
        "capacity_veh_hr": 3600,
        "status": "open",
        "is_bridge": True,
        "is_sample_data": True,
        "notes": "Primary NH-16 4-lane river crossing (Stage 1 sample corridor alignment; exact OSM geometry in Stage 2).",
        "coordinates": [[17.0332, 81.7560], [17.0372, 81.7740], [17.0410, 81.7920]],
    },
    {
        "id": "SEG_RCR_BRIDGE",
        "name": "Godavari Road-cum-Rail Bridge (Sample)",
        "road_class": "bridge",
        "from_node": "N_RCR_W",
        "to_node": "N_RCR_E",
        "length_km": 2.9,
        "lanes": 2,
        "assumed_speed_kmh": 40,
        "capacity_veh_hr": 1600,
        "status": "open",
        "is_bridge": True,
        "is_sample_data": True,
        "notes": "2-lane urban river crossing connecting Kovvur and Rajamahendravaram core (Stage 1 sample).",
        "coordinates": [[17.0018, 81.7415], [17.0004, 81.7575], [16.9990, 81.7735]],
    },
    {
        "id": "SEG_DOWLESWARAM_BARRAGE",
        "name": "Dowleswaram Barrage Crossing (Sample)",
        "road_class": "bridge",
        "from_node": "N_DOWLESWARAM_W",
        "to_node": "N_DOWLESWARAM_E",
        "length_km": 3.6,
        "lanes": 2,
        "assumed_speed_kmh": 35,
        "capacity_veh_hr": 1200,
        "status": "open",
        "is_bridge": True,
        "is_sample_data": True,
        "notes": "Southern barrage crossing corridor (Stage 1 sample; heavy vehicle restrictions apply in practice).",
        "coordinates": [[16.9375, 81.7510], [16.9402, 81.7675], [16.9428, 81.7838]],
    },
    {
        "id": "SEG_NH16_KOVVUR_GAMMON",
        "name": "NH-16 Kovvur – Gammon Approach (Sample)",
        "road_class": "highway",
        "from_node": "N_KOVVUR",
        "to_node": "N_GAMMON_W",
        "length_km": 3.5,
        "lanes": 4,
        "assumed_speed_kmh": 70,
        "capacity_veh_hr": 3800,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "Western highway approach toward Gammon Bridge.",
        "coordinates": [[17.0155, 81.7295], [17.0245, 81.7425], [17.0332, 81.7560]],
    },
    {
        "id": "SEG_NH16_GAMMON_DIWAN",
        "name": "NH-16 Gammon East – Diwancheruvu (Sample)",
        "road_class": "highway",
        "from_node": "N_GAMMON_E",
        "to_node": "N_DIWANCHERUVU",
        "length_km": 4.4,
        "lanes": 4,
        "assumed_speed_kmh": 70,
        "capacity_veh_hr": 3800,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "Eastern highway approach connecting Gammon Bridge to Diwancheruvu interchange.",
        "coordinates": [[17.0410, 81.7920], [17.0436, 81.8120], [17.0455, 81.8325]],
    },
    {
        "id": "SEG_NH16_DIWAN_MORAMPUDI",
        "name": "NH-16 Diwancheruvu – Morampudi Bypass (Sample)",
        "road_class": "highway",
        "from_node": "N_DIWANCHERUVU",
        "to_node": "N_MORAMPUDI",
        "length_km": 6.0,
        "lanes": 4,
        "assumed_speed_kmh": 65,
        "capacity_veh_hr": 3400,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "Eastern perimeter highway corridor carrying through-traffic around central city.",
        "coordinates": [[17.0455, 81.8325], [17.0210, 81.8255], [16.9942, 81.8152]],
    },
    {
        "id": "SEG_KOVVUR_RCR_LINK",
        "name": "Kovvur – Road-cum-Rail Link (Sample)",
        "road_class": "arterial",
        "from_node": "N_KOVVUR",
        "to_node": "N_RCR_W",
        "length_km": 2.1,
        "lanes": 2,
        "assumed_speed_kmh": 45,
        "capacity_veh_hr": 1800,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "West bank arterial connecting NH-16 Kovvur junction to Road-cum-Rail Bridge.",
        "coordinates": [[17.0155, 81.7295], [17.0085, 81.7358], [17.0018, 81.7415]],
    },
    {
        "id": "SEG_KOVVUR_DOWLESWARAM",
        "name": "Kovvur – Dowleswaram Canal Road (Sample)",
        "road_class": "arterial",
        "from_node": "N_RCR_W",
        "to_node": "N_DOWLESWARAM_W",
        "length_km": 7.4,
        "lanes": 2,
        "assumed_speed_kmh": 45,
        "capacity_veh_hr": 1400,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "West bank diversion arterial toward Dowleswaram Barrage.",
        "coordinates": [[17.0018, 81.7415], [16.9700, 81.7460], [16.9375, 81.7510]],
    },
    {
        "id": "SEG_RCR_GOKAVARAM",
        "name": "Godavari Bund – Gokavaram Arterial (Sample)",
        "road_class": "arterial",
        "from_node": "N_RCR_E",
        "to_node": "N_GOKAVARAM",
        "length_km": 1.9,
        "lanes": 2,
        "assumed_speed_kmh": 35,
        "capacity_veh_hr": 1600,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "High-density urban arterial entering central Rajamahendravaram.",
        "coordinates": [[16.9990, 81.7735], [17.0038, 81.7805], [17.0082, 81.7872]],
    },
    {
        "id": "SEG_GOKAVARAM_GAMMON",
        "name": "Gokavaram – Gammon East Connector (Sample)",
        "road_class": "arterial",
        "from_node": "N_GOKAVARAM",
        "to_node": "N_GAMMON_E",
        "length_km": 3.8,
        "lanes": 2,
        "assumed_speed_kmh": 45,
        "capacity_veh_hr": 1800,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "North-south urban connector to Gammon Bridge eastern approach.",
        "coordinates": [[17.0082, 81.7872], [17.0245, 81.7896], [17.0410, 81.7920]],
    },
    {
        "id": "SEG_GOKAVARAM_KOTIPALLI",
        "name": "Main Road (Gokavaram – Kotipalli) (Sample)",
        "road_class": "connector",
        "from_node": "N_GOKAVARAM",
        "to_node": "N_KOTIPALLI",
        "length_km": 1.8,
        "lanes": 2,
        "assumed_speed_kmh": 30,
        "capacity_veh_hr": 1300,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "Central commercial corridor.",
        "coordinates": [[17.0082, 81.7872], [17.0002, 81.7880], [16.9922, 81.7888]],
    },
    {
        "id": "SEG_KOTIPALLI_MORAMPUDI",
        "name": "Kotipalli – Morampudi Arterial (Sample)",
        "road_class": "arterial",
        "from_node": "N_KOTIPALLI",
        "to_node": "N_MORAMPUDI",
        "length_km": 3.0,
        "lanes": 4,
        "assumed_speed_kmh": 45,
        "capacity_veh_hr": 2400,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "Eastbound urban connector toward NH-16 Morampudi junction.",
        "coordinates": [[16.9922, 81.7888], [16.9932, 81.8020], [16.9942, 81.8152]],
    },
    {
        "id": "SEG_DOWLESWARAM_KOTIPALLI",
        "name": "Dowleswaram – Kotipalli Road (Sample)",
        "road_class": "arterial",
        "from_node": "N_DOWLESWARAM_E",
        "to_node": "N_KOTIPALLI",
        "length_km": 5.6,
        "lanes": 2,
        "assumed_speed_kmh": 40,
        "capacity_veh_hr": 1500,
        "status": "open",
        "is_bridge": False,
        "is_sample_data": True,
        "notes": "Southern arterial connecting Dowleswaram Barrage to city center.",
        "coordinates": [[16.9428, 81.7838], [16.9675, 81.7863], [16.9922, 81.7888]],
    },
]


def get_sample_network_payload() -> dict:
    total_length_km = round(sum(seg["length_km"] for seg in SAMPLE_SEGMENTS), 2)
    bridge_count = sum(1 for seg in SAMPLE_SEGMENTS if seg["is_bridge"])
    junction_count = len(SAMPLE_NODES)
    active_incidents = sum(1 for seg in SAMPLE_SEGMENTS if seg["status"] != "open")

    class_totals: dict[str, dict[str, float | int]] = {}
    for seg in SAMPLE_SEGMENTS:
        cls = seg["road_class"]
        if cls not in class_totals:
            class_totals[cls] = {"road_class": cls, "segments": 0, "length_km": 0.0, "avg_capacity": 0}
        class_totals[cls]["segments"] += 1
        class_totals[cls]["length_km"] = round(float(class_totals[cls]["length_km"]) + seg["length_km"], 2)
        class_totals[cls]["avg_capacity"] += seg["capacity_veh_hr"]

    road_class_breakdown = []
    for cls, item in class_totals.items():
        segs = int(item["segments"])
        road_class_breakdown.append(
            {
                "road_class": cls.title(),
                "segments": segs,
                "length_km": item["length_km"],
                "avg_capacity_veh_hr": round(int(item["avg_capacity"]) / max(segs, 1)),
            }
        )

    return {
        "data_source": "STAGE_1_SAMPLE_DATA",
        "is_sample_data": True,
        "disclaimer": (
            "Stage 1 sample corridor dataset for foundation layout verification. "
            "Real OpenStreetMap road geometry will be extracted in Stage 2."
        ),
        "center": {"lat": 16.9980, "lng": 81.7810, "zoom": 12},
        "summary": {
            "total_length_km": total_length_km,
            "bridge_count": bridge_count,
            "junction_count": junction_count,
            "segment_count": len(SAMPLE_SEGMENTS),
            "active_incidents": active_incidents,
        },
        "road_class_breakdown": road_class_breakdown,
        "nodes": SAMPLE_NODES,
        "segments": SAMPLE_SEGMENTS,
    }
