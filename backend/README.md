# TripTales AI — Backend

FastAPI backend foundation for **TripTales AI**.

## Prerequisites

- Python 3.11+
- `pip`
- (Optional for this stage) MongoDB instance or Atlas connection string

## Setup

From the repository root, navigate to `backend/`:

```bash
cd backend
```

Create and activate a virtual environment:

```bash
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

Install the initial dependencies:

```bash
pip install -r requirements.txt
```

Create a local `.env` file from the template (never commit `.env` to Git):

```bash
# Windows (PowerShell)
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```

> **Note:** Credentials for MongoDB, Groq, HuggingFace, and Langfuse are **not required** for initial startup. The backend boots cleanly with default settings and reports MongoDB as `not_configured` until `MONGODB_URI` is provided.

## MongoDB Atlas Setup

1. Create a MongoDB Atlas cluster in your Atlas dashboard.
2. Create a database user under **Database Access** with read/write permissions.
3. Add your development IP address under **Network Access**.
4. Copy the connection string from **Connect → Drivers (Python)**.
5. Add the variables to `backend/.env` (never commit `backend/.env` or real credentials to Git):

```env
MONGODB_URI="mongodb+srv://<username>:<password>@<cluster-url>/?retryWrites=true&w=majority"
MONGODB_DATABASE="triptales_ai"
MONGODB_TIMEOUT_MS=5000
MONGODB_CONNECT_TIMEOUT_MS=5000
MONGODB_SOCKET_TIMEOUT_MS=10000
```

> `MONGODB_DB_NAME` is also accepted as a fallback alias if set, though `MONGODB_DATABASE` is the primary variable.
>
> Settings always load `backend/.env` regardless of the working directory you run `uvicorn` or `pytest` from.

### Database Status in `GET /health`

The FastAPI lifespan initializes `MongoClient` and runs a `ping` check on startup, and closes the client cleanly on shutdown. `GET /health` reports the live database status:

| `database` | `status` | Meaning |
| :--- | :--- | :--- |
| `connected` | `ok` | `MONGODB_URI` is configured and the ping check succeeded |
| `not_configured` | `ok` | `MONGODB_URI` is not set; the backend is running without a database |
| `disconnected` | `degraded` | `MONGODB_URI` is configured, but client initialization or ping failed |

## Authentication Setup

User authentication uses **bcrypt** password hashing and signed **JWT** access tokens (`PyJWT`) stored against the MongoDB `users` collection (with a unique index on normalized `email`).

Add the following variables to `backend/.env` (never commit real secrets):

```env
JWT_SECRET_KEY="<generate-a-long-random-secret>"
JWT_ALGORITHM="HS256"
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60
```

To generate a strong secret key locally:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Authentication Endpoints

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/register` | Public | Register a new user (`full_name`, `email`, `password`) |
| `POST` | `/api/auth/login` | Public | Authenticate user and return JWT `access_token`, `token_type`, `expires_in`, `expires_at`, and `user` |
| `GET` | `/api/auth/me` | Bearer JWT | Return the authenticated user's profile (`Authorization: Bearer <token>`) |

Passwords are always hashed with `bcrypt` before storage and are never returned in any API response.

## Travel Management Endpoints

All `/api/trips` endpoints require a valid Bearer JWT (`Authorization: Bearer <token>`) and strictly enforce per-user ownership. Trips are stored in the MongoDB `trips` collection with a compound index on `(user_id, start_date DESC)`.

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/trips` | Bearer JWT | Create a new trip (`title`, `destination`, `start_date`, `end_date`, optional `description`) |
| `GET` | `/api/trips` | Bearer JWT | List all trips owned by the authenticated user (sorted by `start_date`, newest first) |
| `GET` | `/api/trips/{trip_id}` | Bearer JWT | Retrieve a single trip owned by the authenticated user |
| `PUT` | `/api/trips/{trip_id}` | Bearer JWT | Update a trip owned by the authenticated user (full or partial fields) |
| `DELETE` | `/api/trips/{trip_id}` | Bearer JWT | Delete a trip owned by the authenticated user (`204 No Content`) |

## Multimodal Memory Endpoints

All memory endpoints require a valid Bearer JWT and verify that the authenticated user owns the target trip. Uploaded files are stored locally under `backend/uploads/` (excluded from Git via `.gitignore`) using UUID filenames and strict path-traversal checks.

### Configuration (`backend/.env`)

```env
MAX_PHOTO_SIZE_MB=10
MAX_VIDEO_SIZE_MB=100
MAX_PHOTOS_PER_UPLOAD=10
VIDEO_MAX_FRAMES=5
```

### Endpoints

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/trips/{trip_id}/memories/photos` | Bearer JWT | Upload one or more photos (`JPEG`, `JPG`, `PNG`, `WEBP`; multipart field `files`) and extract EXIF metadata (capture date, camera, GPS when available) |
| `POST` | `/api/trips/{trip_id}/memories/videos` | Bearer JWT | Upload a video (`MP4`, `MOV`; multipart field `file`) and extract metadata + representative frames using OpenCV |
| `POST` | `/api/trips/{trip_id}/memories/notes` | Bearer JWT | Add a personal text note (`content`, optional `title`) to a trip |
| `GET` | `/api/trips/{trip_id}/memories` | Bearer JWT | List memories for a trip with optional `?memory_type=photo\|video\|note` filter |

## AI Image Understanding (Groq Vision)

Photo memories can be analyzed asynchronously using the official Groq Cloud SDK (`AsyncGroq`) to extract structured scene understanding without altering the original uploaded file or EXIF metadata. Results are persisted in the MongoDB `image_analyses` collection (unique index on `memory_id`).

### Configuration (`backend/.env`)

```env
GROQ_API_KEY="your_groq_api_key_here"
GROQ_VISION_MODEL="qwen/qwen3.8-27b"
GROQ_TIMEOUT_SECONDS=30
```

Supported vision-capable Groq models:
- `qwen/qwen3.8-27b` *(default)*
- `meta-llama/llama-4-scout-17b-16e-instruct`
- `meta-llama/llama-4-maverick-17b-128e-instruct`

If a non-vision model is configured, the API rejects the request explicitly instead of silently switching models.

### Analysis Workflow

1. Caller triggers `POST /api/memories/{memory_id}/analyze` with a valid Bearer JWT.
2. Backend verifies trip ownership, confirms the memory is a `photo`, and verifies the image file exists on disk.
3. A `processing` record is created in `image_analyses` (existing `completed` or `processing` records return `409 Conflict` to prevent duplicate processing; `failed` records can be retried).
4. The image is sent to Groq Vision API; validated JSON results are saved with `status: "completed"`. On API error or timeout, `status` is set to `"failed"` without affecting the original photo.

### Endpoints

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/memories/{memory_id}/analyze` | Bearer JWT | Analyze an owned photo memory with Groq Vision (or retry a failed analysis) |
| `GET` | `/api/memories/{memory_id}/analysis` | Bearer JWT | Retrieve stored AI analysis for an owned photo memory |

### Example Response (`200 OK`)

```json
{
  "id": "67690a1b2c3d4e5f6a7b8c9d",
  "memory_id": "676909aa2c3d4e5f6a7b8c90",
  "trip_id": "676909002c3d4e5f6a7b8c80",
  "user_id": "676908002c3d4e5f6a7b8c70",
  "status": "completed",
  "model": "qwen/qwen3.8-27b",
  "attempt_count": 1,
  "result": {
    "scene_description": "A red wooden torii gate pathway winding up a forested hillside.",
    "caption": "Walking beneath vibrant red torii gates along a quiet forested trail.",
    "objects_detected": ["torii gates", "stone steps", "lanterns"],
    "buildings_and_landmarks": ["Shinto shrine gate pathway"],
    "natural_elements": ["dense green trees", "shaded hillside"],
    "activities": ["walking"],
    "possible_location": null,
    "location_evidence": null,
    "confidence": "medium",
    "uncertainty_notes": "Resembles a Japanese Shinto shrine trail, but no readable signage confirms the exact shrine name."
  },
  "error_message": null,
  "analyzed_at": "2026-12-23T08:30:00Z",
  "created_at": "2026-12-23T08:29:58Z",
  "updated_at": "2026-12-23T08:30:00Z"
}
```

## Module 4: Intelligent Travel Memory Organization

Organizes all memories for an owned trip into a persistent `trip_organizations` document without modifying or deleting uploaded files.

### Organization Rules

- **Chronological Grouping**:
  - Uses local EXIF `captured_at` (photos) or video `captured_at` without shifting local camera dates into UTC, falling back to upload `created_at` when capture dates are missing or invalid.
  - Groups memories by date relative to `trip.start_date` and `trip.end_date` (e.g., `Day 1 – December 10`), and groups out-of-range dates separately under `Outside Trip Dates`.
- **Location Grouping**:
  - Clusters memories with EXIF GPS coordinates using Haversine distance (`ORGANIZATION_LOCATION_THRESHOLD_KM`, default `1.0` km) and preserves original GPS metadata.
  - Uses AI `possible_location` only when confidence is `high` and no uncertainty notes are present.
  - Places memories without reliable location data under `Location unknown`.
- **Activity Categorization**:
  - Categorizes into `Nature`, `Food`, `Sightseeing`, `Adventure`, `Architecture`, `Beaches`, `Wildlife`, `Culture`, `Shopping`, `Transportation`, or `Other` using existing Groq Vision results (no extra Groq API calls) and note/video metadata.
- **Duplicate & Similarity Detection**:
  - **Exact Duplicates**: Computes SHA-256 hashes of uploaded media files to group identical files across different filenames without deleting them.
  - **Visual Similarity**: Reports `not_configured` for `HuggingFace Sentence Transformers + FAISS` until a dedicated image-embedding pipeline is enabled (text captions are never treated as visual-identity proof).
- **Automatic Albums**:
  - Generates deterministic, deduplicated albums referencing `memory_id`s across trip days, combined activity themes (e.g., `Beach Memories`, `Food and Dining`, `Nature and Adventure`, `Historical Places`), and known locations (filtered by `ORGANIZATION_MIN_ALBUM_SIZE`, default `2`).

### Organization Endpoints

All endpoints require `Authorization: Bearer <token>` and enforce trip ownership:

- `POST /api/trips/{trip_id}/organize` — Run or idempotently re-run organization (also used after uploading new memories).
- `GET /api/trips/{trip_id}/organization` — Retrieve the stored organization document.
- `GET /api/trips/{trip_id}/timeline` — Retrieve day-wise chronological groups.
- `GET /api/trips/{trip_id}/albums` — List generated albums.
- `GET /api/trips/{trip_id}/albums/{album_id}` — Retrieve a single album by ID.
- `GET /api/trips/{trip_id}/duplicates` — Retrieve exact duplicate groups and visual similarity status.

Example `GET /api/trips/{trip_id}/duplicates` response:

```json
{
  "trip_id": "676909002c3d4e5f6a7b8c80",
  "exact_duplicate_groups": [
    {
      "group_id": "dup-a1b2c3d4e5f6",
      "sha256": "a1b2c3d4e5f6...",
      "file_size_bytes": 12450,
      "duplicate_count": 2,
      "memory_ids": ["67690a01...", "67690a02..."],
      "filenames": ["beach.jpg", "beach_copy.jpg"]
    }
  ],
  "total_duplicate_files": 2,
  "visual_similarity": {
    "status": "not_configured",
    "architecture": "HuggingFace Sentence Transformers + FAISS",
    "note": "Visual image-embedding similarity is not enabled in this environment yet. Exact SHA-256 duplicate detection is active, and text captions are not used as proof that two photographs are visually identical.",
    "similar_groups": []
  }
}
```

### Swagger Testing Instructions

1. Start the server (`uvicorn main:app --reload`) and open `http://localhost:8000/docs`.
2. Register (`POST /api/auth/register`), log in (`POST /api/auth/login`), and click **Authorize** with `Bearer <access_token>`.
3. Create a trip (`POST /api/trips`), upload photos/videos/notes (`POST /api/trips/{trip_id}/memories/...`), and optionally analyze photos (`POST /api/memories/{memory_id}/analyze`).
4. Trigger organization via `POST /api/trips/{trip_id}/organize`, then inspect `/organization`, `/timeline`, `/albums`, `/albums/{album_id}`, and `/duplicates`.

## Module 5: Smart Memory Highlights

Selects and ranks the best representative photographs per travel day using OpenCV quality assessment, stored Groq Vision scene understanding, exact duplicate avoidance, and diversity-aware ranking.

### Quality & Ranking Formulas

- **Photo Quality Score (0–100)**:
  - `0.40 * sharpness` (Laplacian variance relative to `HIGHLIGHT_BLUR_VARIANCE_REFERENCE`)
  - `+ 0.30 * resolution` (megapixels relative to `HIGHLIGHT_RESOLUTION_MEGAPIXELS_REFERENCE`)
  - `+ 0.20 * exposure` (mean grayscale luminance; dark/artistic photos are never rejected outright)
  - `+ 0.10 * usability` (valid dimensions, non-blank contrast; portrait orientation is not penalized)
- **Scene Importance Score (0–100)**:
  - Reuses stored Groq Vision results (landmarks, natural elements, activities, confidence, uncertainty notes) with no extra Groq API calls; missing analysis defaults to a `35.0` baseline.
- **Duplicate & Diversity Handling**:
  - Reuses Module 4's SHA-256 exact duplicate detection so duplicate copies are excluded from recommendations, and applies greedy per-day diversity scoring across activity categories and locations.
- **Final Ranking Score (0–100)** (configurable weights):
  - `0.35 * quality_score + 0.35 * scene_importance_score + 0.20 * diversity_score + 0.10 * metadata_score`

### User Selection Workflow & Endpoints

All endpoints require `Authorization: Bearer <token>` and enforce trip ownership:

- `POST /api/trips/{trip_id}/highlights/generate` — Generate or regenerate day-wise highlights (default 3/day; preserves user `accepted`/`rejected`/`replaced` decisions by default).
- `GET /api/trips/{trip_id}/highlights` — Retrieve all day-wise recommendations and candidates.
- `GET /api/trips/{trip_id}/highlights/accepted` — Retrieve all user-accepted highlights.
- `GET /api/trips/{trip_id}/highlights/{day_number}` — Retrieve highlights for a specific travel day.
- `POST /api/trips/{trip_id}/highlights/{memory_id}/accept` — Accept a highlight.
- `POST /api/trips/{trip_id}/highlights/{memory_id}/reject` — Reject a highlight.
- `POST /api/trips/{trip_id}/highlights/{day_number}/replace` — Replace a day's highlight with another eligible photo from the same trip/day (`{"old_memory_id": "...", "new_memory_id": "..."}`).

Example `POST /api/trips/{trip_id}/highlights/generate` response:

```json
{
  "trip_id": "676909002c3d4e5f6a7b8c80",
  "count_per_day": 3,
  "total_recommended": 1,
  "total_accepted": 0,
  "days": [
    {
      "day_number": 1,
      "travel_date": "2026-12-10",
      "recommended": [
        {
          "id": "67690b01...",
          "trip_id": "676909002c3d4e5f6a7b8c80",
          "user_id": "676908002c3d4e5f6a7b8c70",
          "memory_id": "67690a01...",
          "day_number": 1,
          "travel_date": "2026-12-10",
          "quality_score": 88.4,
          "scene_importance_score": 80.0,
          "diversity_score": 100.0,
          "metadata_score": 100.0,
          "final_score": 88.94,
          "reasons": ["High image clarity", "Unique landmark", "Top representative moment for this day"],
          "recommendation_status": "recommended",
          "user_selection_status": "pending",
          "replaced_by_memory_id": null
        }
      ],
      "candidates": []
    }
  ]
}
```

## Module 6: Interactive Travel Map & Location Management

Provides GPS extraction/validation, manual location overrides, Haversine nearby grouping, and interactive map data without exposing local filesystem paths.

### Location Sources & Verification

- `exif_gps` (`verified`): Extracted from valid EXIF GPS coordinates (`-90 <= lat <= 90`, `-180 <= lon <= 180`). Missing vs. invalid GPS is preserved distinctly.
- `manual` (`user_confirmed` / `unverified`): User-entered coordinates. Existing verified EXIF GPS cannot be overwritten silently; callers must pass `replace_verified_gps: true`.
- `ai_suggestion` (`unverified`): Unverified landmark/location name from Groq Vision; never treated as verified GPS coordinates.

### Endpoints

All endpoints require `Authorization: Bearer <token>` and enforce trip ownership:

- `GET /api/trips/{trip_id}/map` — Returns trip info, computed center, geolocated markers, nearby Haversine groups (`MAP_LOCATION_THRESHOLD_KM`, default `1.0` km), and unlocated memories. Supports `start_date`, `end_date`, `activity`, and `location_source` query filters.
- `GET /api/trips/{trip_id}/locations` — Lists effective location records for all memories in the trip.
- `POST /api/trips/{trip_id}/memories/{memory_id}/location` — Adds a manual location override.
- `PUT /api/trips/{trip_id}/memories/{memory_id}/location` — Updates a manual location override.
- `DELETE /api/trips/{trip_id}/memories/{memory_id}/location` — Removes only the manual override without deleting original media or EXIF metadata.
- `GET /api/trips/{trip_id}/memories/{memory_id}/media` — Serves authenticated photo or video thumbnail bytes without exposing local server paths.

## Module 7: Generative AI Travel Storytelling

Generates personalized, grounded travel stories, chronological daily summaries, and photo captions using the official Groq SDK (`GROQ_STORY_MODEL`, default `llama-3.3-70b-versatile`) without making extra vision API calls.

### Grounding, Highlights & Versioning

- **Grounded Context**: Uses verified trip details, chronological capture dates, personal notes, stored Groq Vision analyses, and EXIF/manual locations while marking AI-suggested locations or missing metadata as unverified.
- **Highlight Respect**: Prioritizes `accepted` highlights and excludes `rejected` memories.
- **Writing Styles**: `emotional_nostalgic`, `adventure_exciting`, `cinematic_descriptive`, `simple_personal_diary`, `professional_travel_blog`, and `social_media_short`.
- **Version History**: Regenerating or editing preserves earlier versions in `travel_stories` (`version`, `story_group_id`, `parent_story_id`) and tracks the user's selected/final version (`is_selected`, `status: "final"`).

### Endpoints

All endpoints require `Authorization: Bearer <token>` and enforce trip ownership:

- `POST /api/trips/{trip_id}/stories/generate` — Generate a new travel story in the chosen writing style with optional `instructions` and `daily_summaries`.
- `GET /api/trips/{trip_id}/stories` — List story versions for a trip (supports `story_group_id` and `selected_only`).
- `GET /api/trips/{trip_id}/stories/{story_id}` — Retrieve a specific story version.
- `POST /api/trips/{trip_id}/stories/{story_id}/regenerate` — Regenerate with a new style and/or revision instructions as a new version.
- `PUT /api/trips/{trip_id}/stories/{story_id}` — Save manual edits as a new `revised` version while preserving the original.
- `POST /api/trips/{trip_id}/stories/{story_id}/select` — Mark a version as the selected/final story.
- `DELETE /api/trips/{trip_id}/stories/{story_id}` — Delete a story version.
- `POST /api/trips/{trip_id}/stories/daily-summaries` — Generate chronological, non-repetitive daily travel summaries.
- `POST /api/trips/{trip_id}/stories/captions` — Generate grounded captions for selected photos reusing stored image analysis.

## Module 8: Digital Travel Journal & PDF Export

Creates customizable digital travel journals from stored trip details, accepted highlights, locations, image analyses, and generated stories, and exports formatted PDFs via **ReportLab**.

### Themes & Customization

- **Themes**: `minimal`, `classic`, `adventure`, `elegant`.
- **Customization**: Editable `cover_title`, `introduction`, `cover_photo_memory_id`, `chapter_order`, chapter `title` / `story_text`, photo captions, and adding/removing photos without altering original memories or stories.
- **PDF Export**: Generates an A4 PDF with a cover page, page numbers, downscaled bounded images, chronological chapters, and graceful handling of missing photos or metadata.

### Endpoints

All endpoints require `Authorization: Bearer <token>` and enforce trip ownership:

- `POST /api/trips/{trip_id}/journals` — Create a digital travel journal for a trip.
- `GET /api/trips/{trip_id}/journals` — List journals for a trip.
- `GET /api/trips/{trip_id}/journals/{journal_id}` — Retrieve a journal.
- `GET /api/trips/{trip_id}/journals/{journal_id}/preview` — Preview a journal before PDF export.
- `PUT /api/trips/{trip_id}/journals/{journal_id}` — Customize theme, cover, chapters, text, and captions.
- `POST /api/trips/{trip_id}/journals/{journal_id}/photos` — Add a trip photo to a journal chapter.
- `DELETE /api/trips/{trip_id}/journals/{journal_id}/photos/{memory_id}` — Remove a photo from the journal.
- `GET /api/trips/{trip_id}/journals/{journal_id}/export/pdf` — Download the formatted PDF (`application/pdf`).
- `DELETE /api/trips/{trip_id}/journals/{journal_id}` — Delete a journal.

## Semantic Search: HuggingFace Sentence Transformers & FAISS

Encodes meaningful memory text (titles, travel notes, stored Groq Vision captions/descriptions/tags, and location names) using `sentence-transformers` (`EMBEDDING_MODEL_NAME`, default `sentence-transformers/all-MiniLM-L6-v2`) into L2-normalized vectors stored in a persistent FAISS `IndexIDMap2(IndexFlatIP)` index (`FAISS_INDEX_DIR`, default `backend/faiss_index`) and synchronized with MongoDB `memory_embeddings`.

- **Lazy Model Initialization**: Loaded on first encode via `SentenceTransformerEmbedder`, using optional `HUGGINGFACE_API_TOKEN` for gated/rate-limited downloads.
- **User & Trip Isolation**: Every FAISS search filters strictly by authenticated `user_id` and `trip_id` using `faiss.IDSelectorBatch`.
- **Storytelling Integration**: `StorytellingService` optionally queries FAISS for relevant trip memories and attaches `semantic_retrieval_context` to Groq prompts without failing if the index is empty or unavailable.

### Endpoints

All endpoints require `Authorization: Bearer <token>` and enforce trip ownership:

- `GET /api/trips/{trip_id}/embeddings/status` — Check MongoDB/FAISS synchronization status.
- `POST /api/trips/{trip_id}/embeddings/index` — Index or incrementally update meaningful trip memories.
- `POST /api/trips/{trip_id}/embeddings/rebuild` — Re-synchronize MongoDB metadata and rebuild the persistent FAISS index.
- `POST /api/trips/{trip_id}/embeddings/search` — Search trip memories with `{"query": "...", "top_k": 5}`.
- `DELETE /api/trips/{trip_id}/embeddings/{memory_id}` — Remove a memory's embedding from FAISS and MongoDB.

## Running the Server

```bash
uvicorn main:app --reload
```

Or run the entry point directly:

```bash
python main.py
```

By default, the server starts at `http://localhost:8000`:

- Root endpoint: `GET http://localhost:8000/`
- Health check: `GET http://localhost:8000/health`
- Prometheus metrics: `GET http://localhost:8000/metrics`
- Interactive OpenAPI docs: `http://localhost:8000/docs`

## Observability & Prometheus Metrics

- **Prometheus Metrics (`GET /metrics`)**: Exposes HTTP request counts, request duration, active requests, Groq API latency/errors, image analysis, story generation/regeneration, embedding generation, FAISS indexing, and semantic search metrics in standard Prometheus exposition format (`prometheus-client`) using low-cardinality labels only.
- **Langfuse Tracing**: Optional LLM observability via `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_HOST` (traces Groq Vision, Storytelling, Embeddings, and Semantic Search when configured; safely disabled otherwise).

## Running Tests

From the `backend/` directory:

```bash
pytest
```

## Architecture Notes

- `app/api/routes/`: HTTP route definitions only.
- `app/controllers/`: Request handling and coordination between routes, schemas, and services.
- `app/core/`: Environment configuration (`pydantic-settings`) and global exception handlers.
- `app/database/`: MongoDB client lifecycle management (`pymongo`).
- `app/schemas/`: Pydantic request/response contracts.
- `app/services/`: Reserved module packages for upcoming features.
