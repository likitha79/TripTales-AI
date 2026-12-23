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

The repository is initialized with the foundational **FastAPI backend** structure, environment configuration, CORS setup, MongoDB connection scaffolding, error handling, health/root endpoints, and initial Pytest suite.

Feature modules (authentication, media processing, AI analysis, vector search, storytelling, frontend UI, and observability integrations) will be added incrementally.

## Getting Started

- **Backend**: See [backend/README.md](backend/README.md)
- **Frontend**: See [frontend/README.md](frontend/README.md)
- **Project Overview**: See [docs/project-overview.md](docs/project-overview.md)
