# Project Instructions

## Overview
Smart Farm Multi-Pen & AI Vision system combining a FastAPI backend, AI vision/RAG services, a Next.js web dashboard, and an Android app.

## Tech Stack
- **Backend:** Python, FastAPI, Pydantic, Supabase (`app/main.py`, port `8000`)
- **AI Services:** `standalone_ai_engine/` (Face/Uniform, port `8001`), `action_vision_api/` (Motion/Action Vision, port `8002`), `disease_diagnosis_rag/`
- **Frontend:** Next.js 14, React 18, TypeScript 5, Tailwind CSS 3 (`frontend/`, port `3000`)
- **Mobile:** Android Kotlin/Gradle (`android/`), `pwa-ios/`
- **Database & MCP:** Supabase + SQL schemas (`schema.sql`, `database.sql`), `mcp_server.py`

## Build & Run
- **Start all services:** `./start.sh` (stop with `./stop.sh`)
- **Start APIs only:** `./start_apis.sh` (stop with `./stop_apis.sh`)
- **Frontend dev / build / lint:** `cd frontend && npm run dev` | `npm run build` | `npm run lint`
- **Android APK:** `./build_apk.sh` (`debug` | `release`, `--clean`, `--install`)

## Testing
- No unified root test runner detected yet; verify frontend changes with `cd frontend && npm run build` and `npm run lint`.

## Project Structure
- `app/` — FastAPI app (`api/`, `background/`, `db/repositories/`, `mcp/`, `models/schemas.py`, `services/`)
- `frontend/` — Next.js App Router (`app/`, `components/`, `lib/`)
- `android/` — Kotlin/Gradle Android client (`dist/` for built APKs)
- `standalone_ai_engine/`, `action_vision_api/`, `disease_diagnosis_rag/` — AI & RAG services
- `scripts/` — Helper scripts
- `ECC/` — Local Everything Claude Code repo (note: ECC is also active as a global plugin)

## Conventions
- **Backend:** Repository pattern in `app/db/repositories/`, Pydantic request/response models in `app/models/schemas.py`, `snake_case` filenames, `logging` module for logs.
- **Frontend:** TypeScript with Next.js App Router (`frontend/app/`) and Tailwind CSS.
- **Secrets:** Keep credentials in `.env` (never commit secrets).
