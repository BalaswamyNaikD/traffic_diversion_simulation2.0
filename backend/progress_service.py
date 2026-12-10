"""Development progress state exposed to the dashboard and synchronized with DEVELOPMENT_PROGRESS.md."""

from __future__ import annotations

from datetime import datetime, timezone


def get_development_progress() -> dict:
    stages = [
        {
            "stage_number": 1,
            "name": "Project Foundation and Dashboard",
            "status": "completed",
            "summary": "React + Vite + Tailwind + Leaflet dashboard shell connected to FastAPI backend with sample corridor and progress tracking.",
            "deliverables": [
                "React + TypeScript + Tailwind dark operations UI",
                "FastAPI + Uvicorn backend with Express proxy",
                "Interactive Leaflet map with selectable segments & junctions",
                "Recharts capacity breakdown chart & reusable KPI/scenario components",
                "DEVELOPMENT_PROGRESS.md and README.md",
            ],
        },
        {
            "stage_number": 2,
            "name": "Real Rajamahendravaram Road Network",
            "status": "completed",
            "summary": "OSMnx road network extraction for Rajamahendravaram, NetworkX graph attributes, local caching, verified Gammon Bridge + crossings, and alternative routes.",
            "deliverables": [
                "Real OpenStreetMap extract cached locally (.osm, .graphml, .json)",
                "NetworkX directed graph with lengths, lanes, assumed speeds & travel times",
                "Verified Gammon Bridge (NH-16), Road-cum-Rail Bridge & Dowleswaram Barrage + manual verification control",
                "Alternative cross-river routes computed via NetworkX shortest paths",
            ],
        },
        {
            "stage_number": 3,
            "name": "Baseline Traffic Simulation Using UXsim",
            "status": "completed",
            "summary": "UXsim kinematic wave traffic simulation on contracted OSM corridor graph with synthetic demand profiles and playback controls.",
            "deliverables": [
                "14-node / 38-directed-link Rajamahendravaram corridor graph contracted from OSMnx",
                "Synthetic demand profiles (weekday, weekend, holiday, festival, special event × time periods)",
                "Start, Pause, Resume, Reset, scrubber & playback speed controls on real UXsim trajectories",
                "Live vehicle telemetry, congested link overlays, and UXsim space-time queue measurements",
            ],
        },
        {
            "stage_number": 4,
            "name": "Incident and Road Closure Management",
            "status": "completed",
            "summary": "Interactive bridge/road closures, lane reductions, one-way rules, NetworkX reachability checks, and before/after UXsim runs.",
            "deliverables": [
                "One-click Gammon Bridge closure workflow & general corridor selector",
                "Full closure, partial lane closure, and directional one-way restrictions",
                "NetworkX disconnected-OD detection & baseline vs. incident comparison",
            ],
        },
        {
            "stage_number": 5,
            "name": "Genetic Algorithm Diversion Optimization",
            "status": "completed",
            "summary": "Custom Genetic Algorithm optimizing multi-OD route allocations in UXsim under demand conservation and safety constraints.",
            "deliverables": [
                "Bridge-diverse NetworkX k-shortest candidate route generation excluding closed links",
                "Custom GA (tournament selection, arithmetic crossover, perturbation mutation, elitism, cache)",
                "Multi-objective UXsim fitness evaluation & convergence curve",
            ],
        },
        {
            "stage_number": 6,
            "name": "Scenario Comparison and Analytics",
            "status": "completed",
            "summary": "Three-way comparison across Baseline, Unoptimized Closure, and GA-Optimized Diversion scenarios with JSON scenario persistence.",
            "deliverables": [
                "Baseline vs. Unoptimized Closure vs. GA-Optimized three-way KPI & improvement breakdown",
                "Road-level congestion comparison table & severity band distribution",
                "Save, reopen, and delete scenario plans via FastAPI persistence",
            ],
        },
        {
            "stage_number": 7,
            "name": "Police Traffic Briefing PDF",
            "status": "completed",
            "summary": "ReportLab printable traffic-management briefing PDF containing incident details, vector diversion map, control points, and assumptions.",
            "deliverables": [
                "ReportLab multi-page PDF briefing generator (/api/briefing/pdf)",
                "Embedded Rajamahendravaram corridor diversion drawing & 3-way metrics table",
                "Editable officer notes, one-way instructions, and one-click PDF download",
            ],
        },
        {
            "stage_number": 8,
            "name": "Final Integration and Testing",
            "status": "completed",
            "summary": "End-to-end validation of the 6-step demonstration, demand conservation, closed-road exclusion, PDF validity, and live browser inspection.",
            "deliverables": [
                "Automated backend API & optimization test suite + frontend node:test checks",
                "Headless Chromium end-to-end verification across all 8 views",
                "Updated README.md and DEVELOPMENT_PROGRESS.md",
            ],
        },
    ]

    return {
        "current_stage": 8,
        "current_stage_name": "Stage 8 — Full Integrated System Operational",
        "completed_stages": [1, 2, 3, 4, 5, 6, 7, 8],
        "current_task": "All 8 stages built and integrated (UXsim simulation, Custom GA optimizer, 3-way comparison, ReportLab PDF briefing)",
        "pending_tasks": [],
        "errors_and_fixes": [
            {
                "id": "ENV-001",
                "issue": "Container Python 3.11 lacked pip/venv and port 8000 is reserved by control-plane-api.",
                "resolution": "Bootstrapped isolated backend/.venv via get-pip.py and moved FastAPI Uvicorn to port 8001.",
                "status": "resolved",
            },
            {
                "id": "OSM-001",
                "issue": "Public Overpass mirrors blocked/timed out; initial bbox clipped Kovvur NH-16 interchange and directed OSM snaps introduced flyover U-turn detours.",
                "resolution": "Fetched official OSM API v0.6 tiled extract, snapped strategic nodes to high-degree intersections, and traced centerlines on undirected OSM graph.",
                "status": "resolved",
            },
            {
                "id": "UXSIM-001",
                "issue": "UXsim link.num_vehicles_queue is an integer rather than time series and default IncidentConfig.duration_min=60 triggered timed reopening on 75-min runs.",
                "resolution": "Extracted peak spatial queue lengths from W.analyzer.link_traffic_state_to_pandas() and defaulted IncidentConfig.duration_min to None (full horizon).",
                "status": "resolved",
            },
        ],
        "testing_status": {
            "backend_unit_tests": "Passing (FastAPI TestClient Stages 1-8)",
            "frontend_unit_tests": "Passing (node:test)",
            "osmnx_cache": "Cached locally (rajamahendravaram_network.json + corridor_simulation_graph.json)",
            "browser_preview": "Verified on port 3000",
        },
        "preview_available": True,
        "last_updated_utc": datetime.now(timezone.utc).isoformat(),
        "stages": stages,
    }
