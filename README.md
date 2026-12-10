# Godavari Traffic Twin

**AI-Powered Traffic Diversion Simulation and Planning System for Rajamahendravaram, Andhra Pradesh**

Godavari Traffic Twin is a full-stack geographical traffic digital twin designed to help traffic planners and Rajamahendravaram traffic police simulate bridge closures, evaluate spillover congestion, optimize cross-river traffic diversions using a custom Genetic Algorithm + UXsim, compare scenarios side-by-side, and generate printable ReportLab police briefing PDFs.

---

## Architecture & Tech Stack

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, Google Maps Platform (`@vis.gl/react-google-maps` + Live TrafficLayer), Leaflet / React-Leaflet, Recharts, Lucide React
- **Proxy & Dev Server:** Node.js Express (`server.ts`, port `3000`) spawning and proxying `/api/*` to FastAPI Uvicorn (`127.0.0.1:8001`)
- **Backend API:** Python 3.11, FastAPI, Uvicorn, Pydantic
- **Geographical & Graph Processing:** OpenStreetMap, OSMnx, NetworkX
- **Traffic Simulation:** UXsim 1.15.1 (kinematic wave simulator)
- **Optimization:** Custom Genetic Algorithm in `backend/ga_optimizer.py` (tournament selection, arithmetic crossover, perturbation mutation, elitism, evaluation memoization cache)
- **PDF Reporting:** ReportLab (`backend/pdf_briefing.py`)

---

## Key Features & 6-Step Demonstration Flow

1. **Road Network Explorer (`Road Network` & `Overview`):** Inspect the cached 403.96 km Rajamahendravaram OpenStreetMap road network, verified bridges (**Gammon Bridge / NH-16**, **Godavari Road-cum-Rail Bridge**, **Dowleswaram Barrage**), and NetworkX cross-river routes.
2. **Baseline Traffic Simulation (`Live Simulation`):** Inject synthetic weekday, weekend, holiday, festival, or special event demand into UXsim with Start/Pause/Resume/Reset, speed control, time scrubber, moving/queued vehicle markers, and space-time congestion charts.
3. **Bridge Closure & Incident Management (`Incident Management`):** Apply one-click **Gammon Bridge (NH-16)** full closure or custom lane/one-way restrictions with NetworkX reachability checks and before/after UXsim metrics.
4. **Custom Genetic Algorithm Optimizer (`Diversion Optimizer`):** Evolve bridge-diverse OD diversion route percentages using UXsim-in-the-loop fitness evaluation under exact demand conservation (`sum == 100%`) and optional pedestrian/emergency corridor protections.
5. **Three-Way Scenario Comparison (`Scenario Comparison`):** Compare Baseline vs. Unoptimized Closure vs. GA-Optimized Diversion side by side, inspect road-level congestion matrices, and save/reopen scenario plans.
6. **Police Traffic Briefing PDF (`Police Briefing`):** Export a printable ReportLab PDF containing incident details, a schematic geographical corridor diversion map, OD allocation splits, control point instructions, comparison metrics, and simulation assumptions.

---

## Installation & Running

### Prerequisites
- Node.js 20+
- Python 3.11+

### Setup & Start
1. Install Node.js dependencies:
   ```bash
   npm install
   ```
2. Ensure Python virtual environment is configured in `backend/.venv` with requirements:
   ```bash
   backend/.venv/bin/pip install -r requirements.txt
   ```
3. Start the unified development server (Express + Vite + FastAPI Uvicorn):
   ```bash
   npm run dev
   ```
4. Open `http://localhost:3000` in your browser.

---

## Verification & Testing

- **Frontend Unit Tests (`node:test`):**
  ```bash
  npx --yes tsx --test src/utils/networkStats.test.ts
  ```
- **Backend API & Optimization Tests:**
  ```bash
  backend/.venv/bin/python -m unittest backend/tests/test_api.py -v
  ```
- **Production Build:**
  ```bash
  npm run build
  ```

---

## Data Provenance & Simulation Disclaimers

- Road alignments, segment lengths, and bridge geometry are derived from locally cached OpenStreetMap data (`backend/data/rajamahendravaram.osm`).
- Free-flow speeds, capacities, and OD demand profiles are synthetic engineering inputs (not live traffic sensors).
- Travel times, vehicle throughput, delays, and queue lengths are computed by UXsim 1.15.1 and do not constitute official police orders or field measurements.
