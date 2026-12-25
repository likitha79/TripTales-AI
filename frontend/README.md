# TripTales AI — Frontend

React + Vite + Tailwind CSS frontend for **TripTales AI**, featuring **Module 6 – Interactive Travel Map** powered by **React Leaflet** and **OpenStreetMap** tiles.

## Stack

- **Framework**: React 18
- **Build Tool**: Vite
- **Styling**: Tailwind CSS v4
- **Map**: React Leaflet + OpenStreetMap
- **Testing**: Vitest + React Testing Library

## Setup & Scripts

From `TripTales-AI/frontend`:

```bash
npm install
npm run dev      # Start Vite dev server (default http://localhost:5173)
npm run build    # Production build
npm test         # Run Vitest unit tests
```

Configure `VITE_API_BASE_URL` (defaults to `http://localhost:8000`) in `.env` if the FastAPI backend runs on a different host/port.
