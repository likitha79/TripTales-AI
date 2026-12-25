# TripTales AI

TripTales AI is a multimodal AI-powered travel memory organization and storytelling platform.

Users can upload travel photographs, short videos, and personal notes. The platform analyzes uploaded memories, extracts metadata, identifies landmarks and objects, organizes photographs chronologically and geographically, highlights key moments, and generates personalized travel stories and digital travel journals.

## Key Features (Planned)

- **Multimodal Memory Upload**: Upload travel photos, short videos, and personal notes.
- **Metadata Extraction**: Extract timestamps, camera details, and GPS coordinates.
- **Computer Vision Analysis**: Identify landmarks, scenes, and objects in travel media.
- **Memory Organization**: Automatically organize memories chronologically and geographically.
- **Smart Memory Highlights**: Select and surface the most meaningful photographs from a trip.
- **Interactive Travel Map**: Visualize trips and memories on a geographic map.
- **AI Storytelling & Travel Journals**: Generate personalized narratives and digital travel journals.

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| Frontend | React.js, Vite, Tailwind CSS |
| Backend | Python, FastAPI |
| Database | MongoDB |
| LLM | Groq Cloud API |
| Embeddings | HuggingFace Sentence Transformers |
| Vector Search | FAISS |
| LLM Monitoring | Langfuse |
| Metrics | Prometheus |
| Dashboards | Grafana |
| Version Control | Git & GitHub |
| Backend Testing | Pytest + TestClient |
| Frontend Testing | Vitest + React Testing Library |

## Project Structure

```text
TripTales-AI/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── routes/          # FastAPI route definitions
│   │   ├── core/                # Configuration and exception handlers
│   │   ├── database/            # MongoDB connection management
│   │   ├── models/              # Domain/database models (future)
│   │   ├── schemas/             # Pydantic request/response schemas
│   │   ├── controllers/         # Request orchestration / business logic
│   │   ├── services/            # Feature services (scaffolded)
│   │   │   ├── auth/
│   │   │   ├── media/
│   │   │   ├── metadata/
│   │   │   ├── computer_vision/
│   │   │   ├── memory_organization/
│   │   │   ├── smart_highlights/
│   │   │   ├── travel_map/
│   │   │   ├── storytelling/
│   │   │   ├── embeddings/
│   │   │   └── journal/
│   │   └── utils/               # Shared utilities (future)
│   ├── tests/                   # Pytest test suite
│   ├── main.py                  # FastAPI entry point
│   ├── requirements.txt         # Initial backend dependencies
│   ├── .env.example             # Environment variable template
│   └── README.md                # Backend setup and usage guide
├── frontend/
│   └── README.md                # Frontend placeholder guide
├── docs/
│   └── project-overview.md      # Architecture and project overview
├── .gitignore
└── README.md
```

## Current Status

The repository includes the **FastAPI backend** foundation, environment configuration, CORS setup, **MongoDB Atlas** connection manager (`pymongo`) with startup/shutdown lifespan hooks and live `/health` ping checks, **User Authentication** (`POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me` with `bcrypt` + JWT), **Travel Management** (`POST/GET/PUT/DELETE /api/trips` with per-user ownership checks), **Multimodal Memory Upload & Processing (Stage 1)** (multi-photo upload with Pillow EXIF extraction, video upload with OpenCV frame extraction, personal travel notes, and filtered memory retrieval), **AI-Based Image Understanding** (`POST /api/memories/{memory_id}/analyze` and `GET /api/memories/{memory_id}/analysis` using Groq Vision), **Intelligent Travel Memory Organization** (`POST /api/trips/{trip_id}/organize`, `/organization`, `/timeline`, `/albums`, `/albums/{album_id}`, and `/duplicates`), **Smart Memory Highlights** (`POST /api/trips/{trip_id}/highlights/generate`, `/highlights`, `/highlights/{day_number}`, `/highlights/{memory_id}/accept`, `/highlights/{memory_id}/reject`, `/highlights/{day_number}/replace`, and `/highlights/accepted`), **Interactive Travel Map & Location Management** (`GET /api/trips/{trip_id}/map`, `/locations`, `POST`/`PUT`/`DELETE /api/trips/{trip_id}/memories/{memory_id}/location`, `/memories/{memory_id}/media`, plus the React Leaflet + OpenStreetMap frontend), **Generative AI Travel Storytelling** (`POST /api/trips/{trip_id}/stories/generate`, `/stories`, `/stories/{story_id}`, `/stories/{story_id}/regenerate`, `PUT /stories/{story_id}`, `/stories/{story_id}/select`, `DELETE /stories/{story_id}`, `/stories/daily-summaries`, and `/stories/captions` using Groq text generation), **Digital Travel Journal & PDF Export** (`POST/GET/PUT/DELETE /api/trips/{trip_id}/journals`, `/journals/{journal_id}/preview`, `/journals/{journal_id}/photos`, and `/journals/{journal_id}/export/pdf` using ReportLab), **HuggingFace Sentence Transformers & FAISS Semantic Search** (`GET /api/trips/{trip_id}/embeddings/status`, `POST /embeddings/index`, `/embeddings/rebuild`, `/embeddings/search`, and `DELETE /embeddings/{memory_id}` integrated with Storytelling and the React Semantic Search UI), error handling, and mocked Pytest / Vitest suites.

Feature modules (observability integrations: Langfuse, Prometheus, Grafana) will be added incrementally.

## Getting Started

- **Backend, MongoDB Atlas & Authentication Setup**: See [backend/README.md](backend/README.md)
- **Frontend**: See [frontend/README.md](frontend/README.md)
- **Project Overview**: See [docs/project-overview.md](docs/project-overview.md)

## Monitoring & Dashboards (Prometheus + Grafana)

The FastAPI backend exposes Prometheus metrics at `GET /metrics`. Docker is **optional** and not required to run the TripTales AI backend or frontend.

### Monitoring Files

- [docker-compose.monitoring.yml](docker-compose.monitoring.yml) — Optional local Prometheus + Grafana stack
- [monitoring/prometheus/prometheus.yml](monitoring/prometheus/prometheus.yml) — Prometheus scrape configuration (`triptales-backend` job)
- [monitoring/grafana/provisioning/datasources/prometheus.yml](monitoring/grafana/provisioning/datasources/prometheus.yml) — Auto-provisioned Prometheus datasource
- [monitoring/grafana/provisioning/dashboards/dashboards.yml](monitoring/grafana/provisioning/dashboards/dashboards.yml) — Auto-provisioned Grafana dashboard provider
- [monitoring/grafana/dashboards/triptales-ai-overview.json](monitoring/grafana/dashboards/triptales-ai-overview.json) — Prebuilt TripTales AI observability dashboard

### Starting Prometheus and Grafana Locally

1. Start the FastAPI backend (`uvicorn main:app --reload` in `backend/`).
2. From `TripTales-AI/`, start the monitoring stack:

```bash
# Scrape local backend at host.docker.internal:8000 (http)
docker compose -f docker-compose.monitoring.yml up -d
```

To scrape a deployed Render backend or custom host without editing `prometheus.yml`:

```bash
# PowerShell
$env:TRIPTALES_BACKEND_TARGET="your-backend.onrender.com"
$env:TRIPTALES_BACKEND_SCHEME="https"
docker compose -f docker-compose.monitoring.yml up -d
```

### Opening Grafana & Importing Dashboards

- **Prometheus UI**: `http://localhost:9090` (check **Status → Targets** to confirm `triptales-backend` is `UP`)
- **Grafana UI**: `http://localhost:3001` (default credentials `admin` / `admin`, configurable via `GF_SECURITY_ADMIN_USER` and `GF_SECURITY_ADMIN_PASSWORD`)
- The **TripTales AI — Backend & AI Observability** dashboard is auto-provisioned under the **TripTales AI** folder. To import manually into an existing Grafana instance, go to **Dashboards → New → Import** and upload `monitoring/grafana/dashboards/triptales-ai-overview.json`.

### Validating Configuration

- **Prometheus config validation** (via Docker):
  ```bash
  docker run --rm -v "${PWD}/monitoring/prometheus:/etc/prometheus" prom/prometheus:v2.54.1 --config.file=/etc/prometheus/prometheus.yml --dry-run
  ```
  Or with `promtool`:
  ```bash
  promtool check config monitoring/prometheus/prometheus.yml
  ```
- **Grafana provisioning & dashboard validation**:
  - Verify `monitoring/grafana/provisioning/datasources/prometheus.yml` and `monitoring/grafana/provisioning/dashboards/dashboards.yml` are valid YAML and that `uid: triptales-prometheus` matches the datasource UID referenced in `monitoring/grafana/dashboards/triptales-ai-overview.json`.
  - Confirm `GET /metrics` on the backend returns HTTP `200` with `triptales_*` metrics.
