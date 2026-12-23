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
- Interactive OpenAPI docs: `http://localhost:8000/docs`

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
