# AeroMarine AI — Maritime Intelligence Command Center

An AI-powered maritime surveillance and oil-spill intelligence platform combining live AIS vessel tracking, SAR-image oil-spill segmentation, georeferenced spill mapping, autonomous alerting, and incident reporting. Built for Smart India Hackathon (SIH).

## Overview

AeroMarine AI provides a unified command-center dashboard for monitoring maritime traffic and marine pollution events:

- **Live Maritime Command Map** — Interactive Leaflet map visualizing live AIS/fleet vessels, shipping routes, and georeferenced oil-spill zones with region quick-filters, layer toggles, and timeline playback.
- **AI Oil-Spill Detection** — Upload SAR/satellite imagery (`.png`, `.jpg`, `.bmp`, `.tif`, `.tiff`) to run a trained Keras/TensorFlow U-Net segmentation model (`server/models_store/`), returning a probability mask overlay, contour polygons, estimated affected area ($\text{km}^2$), and confidence score.
- **Zero-Click SAR Watcher** — Background folder watcher (`server/watcher.py`) that monitors `server/incoming_sar/` and automatically dispatches new satellite scenes to `/api/detect-spill`.
- **Sentinel-1 SAR & AIS Harvesting** — Periodic and on-demand Sentinel-1 scene syncing via Microsoft Planetary Computer (`server/services/sar_harvester.py`) and live vessel tracking (`server/services/ais_harvester.py`) streamed to the UI over Server-Sent Events (`/api/stream`).
- **Autonomous Reporting & PDF Export** — Generates incident PDF reports (`jspdf` on the frontend, `fpdf2` on the backend) and supports SMTP email and webhook alerts when spill thresholds are exceeded.

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 19, TypeScript, Vite 8, Tailwind CSS 4, Leaflet, `lucide-react`, `jspdf` |
| **Backend API** | FastAPI, Uvicorn, `sse-starlette`, SQLAlchemy (async) + `aiosqlite` (SQLite) |
| **ML & Geospatial** | TensorFlow, `tf-keras`, OpenCV (`opencv-python-headless`), Pillow, NumPy, `rasterio`, `pyproj`, `shapely` |
| **Satellite & HTTP** | `planetary-computer`, `pystac-client`, `httpx`, `watchdog`, `python-dotenv`, `fpdf2` |
| **Linting** | `oxlint` |

## Project Structure

```text
aeromarine/
├── src/                        # React + TypeScript frontend
│   ├── components/
│   │   ├── aerospace/          # Map, vessel tracking, asset list/details, spill layers
│   │   ├── ai/                 # Spill analyzer, AI summary, PDF report generator
│   │   ├── common/             # Notification panel, page header, user menu
│   │   ├── dashboard/          # KPI cards, status widgets
│   │   ├── layout/             # Navbar, sidebar, notification dropdown, register modal
│   │   ├── map/                # Geo/map utility helpers
│   │   └── timeline/           # Timeline playback control
│   ├── pages/                  # Dashboard, OilSpillDetection, IncidentReports, Analytics, Settings
│   ├── context/                # ThemeContext (light/dark theming)
│   ├── data/                   # Fallback mock/seed data
│   ├── hooks/                  # useMaritimeSimulation
│   ├── lib/                    # api.ts — backend API & SSE client
│   └── types/                  # Shared TypeScript types
├── server/                     # FastAPI backend, ML inference & automation
│   ├── main.py                 # FastAPI app, lifespan tasks (AIS/SAR loops), CORS, SSE stream
│   ├── db.py                   # Async SQLAlchemy + SQLite persistence & SSE broadcaster
│   ├── automation.py           # Autonomous PDF report generation, SMTP & webhook alerts
│   ├── watcher.py              # Watchdog daemon monitoring server/incoming_sar/
│   ├── seed_data.py            # Seed incidents & vessel data
│   ├── ml/
│   │   ├── model_loader.py     # Loads U-Net .h5 model via tf-keras
│   │   ├── inference.py        # Oil-spill segmentation & contour extraction
│   │   └── georef.py           # GeoTIFF metadata extraction & GeoJSON projection
│   ├── routers/
│   │   ├── detect.py           # /api/model-status, /api/detect-spill
│   │   ├── vessels.py          # /api/vessels
│   │   ├── incidents.py        # /api/incidents, /api/incidents/oil-spill
│   │   └── demo.py             # Spill simulation demo endpoints
│   ├── services/
│   │   ├── ais_harvester.py    # AIS vessel ingestion & suspect vessel attribution
│   │   └── sar_harvester.py    # Sentinel-1 SAR scene sync (Planetary Computer)
│   ├── models_store/           # Trained U-Net model weights (.h5)
│   ├── .env.example            # Backend environment template
│   └── requirements.txt        # Core Python dependencies
├── public/                     # Static assets
├── index.html                  # Vite HTML entry point
├── package.json                # Frontend dependencies & scripts
└── vite.config.ts              # Vite dev server & /api proxy config
```

## Prerequisites

- **Node.js** 18+ and `npm`
- **Python** 3.12+ (with `pip` or [`uv`](https://docs.astral.sh/uv/))

## Installation

### 1. Frontend
```bash
npm install
```

### 2. Backend
Create a virtual environment in `server/.venv` and install all required packages:

```bash
python3 -m venv server/.venv
source server/.venv/bin/activate   # On Windows: server\.venv\Scripts\activate

pip install -r server/requirements.txt
pip install sse-starlette sqlalchemy aiosqlite greenlet rasterio pyproj planetary-computer pystac-client shapely
```

*(Or using `uv`:)*
```bash
uv venv server/.venv --python python3
uv pip install --python server/.venv/bin/python -r server/requirements.txt
uv pip install --python server/.venv/bin/python sse-starlette sqlalchemy aiosqlite greenlet rasterio pyproj planetary-computer pystac-client shapely
```

## Environment Variables

Copy `server/.env.example` to `server/.env` and configure as needed:

```env
# Global Fishing Watch (GFW) API Token
GFW_API_TOKEN=your_gfw_api_token_here

# Autonomous Oil Spill Alert Thresholds
AUTO_REPORT_MIN_CONFIDENCE=0.80
AUTO_REPORT_MIN_AREA_KM2=5.0

# SMTP / Email Notification Configuration
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=alerts@aeromarine.ai
SMTP_APP_PASSWORD=your_app_password_here
AUTHORITY_EMAIL=coastguard-ops@maritime.gov

# External Webhook Alerting (Slack / Discord / Custom REST)
ALERT_WEBHOOK_URL=https://hooks.slack.com/services/xxx/yyy/zzz
```

Optional frontend build-time override (`.env.local`):
```env
VITE_API_BASE_URL=http://localhost:8000
```

## Running All Services

Run each service in a separate terminal from the project root:

1. **Frontend (Vite Dev Server — port `5173`)**
   ```bash
   npm run dev
   ```
   Open [http://localhost:5173/](http://localhost:5173/).

2. **Backend API (FastAPI / Uvicorn — port `8000`)**
   ```bash
   server/.venv/bin/uvicorn main:app --app-dir server --port 8000
   ```
   - Health check: [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health)
   - Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

3. **SAR Folder Watcher (Zero-Click Detection)**
   ```bash
   server/.venv/bin/python server/watcher.py
   ```
   Drop `.tif`, `.tiff`, `.png`, or `.jpg` images into `server/incoming_sar/` to trigger automatic detection.

## Build & Lint

```bash
# Type-check and build production bundle into dist/
npm run build

# Preview production build
npm run preview

# Run linter (oxlint)
npm run lint
```

Once `dist/` is built, the FastAPI backend can also serve the compiled frontend directly from a single process.

## Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Backend liveness and data source counts |
| `GET` | `/api/model-status` | Loaded U-Net model metadata and load state |
| `POST` | `/api/detect-spill` | Run oil-spill segmentation on an uploaded SAR/satellite image |
| `POST` | `/api/sat/sync` | Trigger on-demand Sentinel-1 SAR sync and georeferenced detection |
| `GET` | `/api/vessels` | Current tracked AIS and fleet vessels |
| `GET` | `/api/incidents` | Persisted and seeded incident records |
| `GET` | `/api/stream` | Server-Sent Events (SSE) stream for real-time vessel & spill updates |
