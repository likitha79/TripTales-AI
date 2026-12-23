# TripTales AI — Project Overview

## 1. Vision

**TripTales AI** is a multimodal AI-powered travel memory organization and storytelling platform. Travelers often end up with hundreds of unorganized photos, short video clips, and scattered notes across devices. TripTales AI turns raw travel media into structured, searchable timelines, interactive maps, curated highlights, and personalized digital travel journals.

## 2. Core Capabilities

1. **Multimodal Memory Ingestion**: Upload photographs, short videos, and personal travel notes.
2. **Metadata Extraction**: Parse capture timestamps, EXIF details, and geolocation data.
3. **Computer Vision Understanding**: Identify landmarks, environments, and objects to enrich each memory.
4. **Chronological & Geographic Organization**: Group memories into trip days, locations, and journeys.
5. **Smart Memory Highlights**: Rank and select standout photographs to summarize each trip.
6. **Interactive Travel Map**: Explore memories plotted geographically across destinations.
7. **Semantic Search & Retrieval**: Generate embeddings with HuggingFace Sentence Transformers and index them with FAISS.
8. **AI Storytelling & Travel Journals**: Generate personalized narratives and formatted digital travel journals using Groq Cloud API.

## 3. Architecture Overview

The repository follows a modular client-server architecture:

- **Frontend (`frontend/`)**: React.js + Vite + Tailwind CSS single-page application (tested with Vitest + React Testing Library).
- **Backend (`backend/`)**: Python + FastAPI REST API separated into `routes`, `controllers`, `schemas`, `models`, `services`, `database`, `core`, and `utils` (tested with Pytest + TestClient).
- **Database**: MongoDB for storing users, trips, memories, extracted metadata, and generated journals.
- **AI & Search Layer** *(planned)*:
  - Groq Cloud API for LLM-powered storytelling and summarization.
  - HuggingFace Sentence Transformers for multimodal/text embeddings.
  - FAISS for fast vector similarity search.
- **Observability & Monitoring** *(planned)*:
  - Langfuse for LLM tracing, prompt monitoring, and evaluation.
  - Prometheus for backend and pipeline metrics collection.
  - Grafana for operational dashboards and visualization.

## 4. Backend Service Modules

The `backend/app/services/` package reserves dedicated modules for incremental team development:

| Module | Responsibility |
| :--- | :--- |
| `auth` | Authentication and user session management |
| `media` | Upload handling and media storage management |
| `metadata` | EXIF, timestamp, and GPS metadata extraction |
| `computer_vision` | Landmark, scene, and object detection |
| `memory_organization` | Chronological and geographic clustering |
| `smart_highlights` | Key memory ranking and selection |
| `travel_map` | Geospatial aggregation and route data |
| `storytelling` | Groq-powered narrative generation |
| `embeddings` | Sentence Transformer embeddings and FAISS indexing |
| `journal` | Digital travel journal assembly and export |

## 5. Development Workflow

- Keep secrets and local environment variables strictly inside untracked `.env` files.
- Follow the documented separation of concerns (routes → controllers → services → database).
- Add dependencies only when implementing the module that requires them.
- Verify changes with automated tests before committing.
