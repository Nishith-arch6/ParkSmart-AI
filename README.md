# 🚗 ParkSmart AI

**Find Your Space. Park Smarter.** — A full-stack utility-based intelligent agent for urban parking discovery, Random Forest demand forecasting, real-time re-planning, and slot reservation.

**Repository:** [https://github.com/Nishith-arch6/ParkSmart-AI](https://github.com/Nishith-arch6/ParkSmart-AI) · **Project Report:** [PROJECT_REPORT.md](PROJECT_REPORT.md) · **Screenshots:** [docs/screenshots/](docs/screenshots/) & [screenshots/](screenshots/)

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![React](https://img.shields.io/badge/Frontend-React%2019%20%2B%20Vite-61DAFB)
![scikit-learn](https://img.shields.io/badge/ML-scikit--learn-F7931E)
![Database](https://img.shields.io/badge/DB-SQLite%20%2B%20SQLAlchemy-003B57)
![Code style](https://img.shields.io/badge/code%20style-black-000000)
![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC)
![License](https://img.shields.io/badge/license-MIT-green)



---

## Table of Contents

1. [Overview](#1-overview)
2. [Key Features](#2-key-features)
3. [Agent Design (PEAS)](#3-agent-design-peas)
4. [System Architecture](#4-system-architecture)
5. [Recommendation & Demand Prediction Engines](#5-recommendation--demand-prediction-engines)
6. [Database & Schema](#6-database--schema)
7. [Project Structure](#7-project-structure)
8. [Installation and Setup](#8-installation-and-setup)
9. [Environment Configuration](#9-environment-configuration)
10. [Running the Application](#10-running-the-application)
11. [API Endpoints & Real-Time WebSockets](#11-api-endpoints--real-time-websockets)
12. [Testing & Quality Assurance](#12-testing--quality-assurance)
13. [Evaluation Results & Limitations](#13-evaluation-results--limitations)
14. [License](#14-license)

---

## 1. Overview

**ParkSmart AI** combines a utility-based autonomous agent and Random Forest demand forecaster with a production-style **React + Vite + Tailwind CSS + FastAPI + SQLite + WebSocket** web application:

- **JWT + bcrypt Authentication & Role Control (`USER` / `ADMIN`):** Complete registration, login (`Remember me`), logout token revocation, protected views, and profile management.
- **Bengaluru-Wide Discovery (7 Zones, 28 Localities):** Browser GPS location detection (`navigator.geolocation`), Google Places (New) / multi-mirror free OpenStreetMap Overpass discovery, quiet inner-road recommendations, and Google Routes / OSRM driving ETA polylines.
- **Direct Map & Card Booking (Payment Deferred):** Synchronized two-way Google Maps / React Leaflet markers and facility cards with individual numbered bay grids (`AVAILABLE`, `RESERVED`, `OCCUPIED`, `HELD`, `MAINTENANCE`/`UNKNOWN`), concurrency-safe SQLite `BEGIN IMMEDIATE` reservation locking, HMAC-signed QR passes, and real-time `/ws/parking` updates.
- **Explainable AI Recommendations & Re-Planning:** Multi-criteria utility scoring $U(\text{lot})$ with individual criterion breakdowns and automatic alternative promotion when lots fill up or close.
- **Admin Operations & ML Analytics Console:** Live system activity feed, booking check-in/out/cancellation, slot & tariff controls, user role access management, Recharts demand analytics, and Random Forest evaluation metrics.

---

## 2. Key Features

| Module | Capabilities |
|---|---|
| **Authentication & Roles** | Registration with email/mobile/strong-password validation, `bcrypt` hashing, JWT (`HS256`) sessions, logout revocation, profile updates, and `USER` / `ADMIN` RBAC |
| **Bengaluru Geo Discovery** | Overlapping grid discovery across 28 localities in 7 Bengaluru zones (`CENTRAL`, `EAST`, `SOUTHEAST`, `SOUTH`, `NORTH`, `WEST`, `INDIRANAGAR REGION`), plus quiet side-street parking options |
| **Direct Map & Card Booking** | Click any map marker or facility card `BOOK NOW` to inspect eligibility, view 5-color live bays, pick entry/exit dates & times, and reserve without online payment |
| **My Bookings & QR Pass** | Upcoming, Active, Completed, and Cancelled/Expired views, QR verification codes, downloadable confirmation passes, Google Maps directions, and owner/admin cancellation |
| **Recommendation Engine** | Hard-constraint filtering, min–max normalization, weighted utility ranking across 5 criteria, and explainable score breakdowns |
| **Demand Prediction** | Random Forest classifier (`Low` / `Medium` / `High`) using cyclical time features and leakage-free lag/rolling features, with rule-based fallback |
| **Real-Time Re-Planning & WS** | Automatic backup lot promotion on full/closed state changes and instant WebSocket broadcasts via `/ws/parking` |
| **Admin Operations Console** | Live activity feed, reservation check-in/checkout/expiry sweeps, slot status & tariff editor, lot CRUD, and user role access control |

---

## 3. Agent Design (PEAS)

| Component | Description |
|---|---|
| **Performance measure** | Minimize search time, road distance, ETA, and cost; maximize probability of open bays on arrival and driver satisfaction |
| **Environment** | Dynamic parking lots, overlapping booking windows, geographical zones, and varying driver constraints |
| **Actuators** | Ranked AI picks, fallback promotions, booking confirmations, QR passes, and WebSocket UI updates |
| **Sensors** | Browser GPS coordinates (with permission), locality/query input, vehicle type, occupancy logs, booking windows, and driver feedback |

---

## 4. System Architecture

```mermaid
flowchart TB
    FE["React 19 + Vite + Tailwind + Framer Motion<br/>Google Maps / Leaflet · Recharts · QRCode"]
    API["FastAPI + WebSocket (/ws/parking)<br/>REST Routes · Auth Middleware · RBAC"]
    AUTH["AuthService<br/>bcrypt + PyJWT + Token Revocation"]
    RES["ReservationService<br/>RLock + SQLite BEGIN IMMEDIATE + QR HMAC"]
    AGENT["ParkingAgent<br/>Perceive -> Reason -> Decide -> Act"]
    DISC["Discovery & Routing<br/>Google Places / OSM Overpass + OSRM / Routes"]
    DB[("SQLite (database/parking.db)<br/>SQLAlchemy ORM + Parameterized Queries")]
    MODEL[("Joblib<br/>models/demand_model.pkl")]

    FE <-->|HTTPS / WS| API
    API --> AUTH
    API --> RES
    API --> AGENT
    API --> DISC
    AUTH --> DB
    RES --> DB
    AGENT --> DB
    AGENT --> MODEL
```

---

## 5. Recommendation & Demand Prediction Engines

### Utility Function

$$U(\text{lot}) = w_d \cdot (1 - d_{\text{norm}}) + w_p \cdot (1 - p_{\text{norm}}) + w_a \cdot a_{\text{norm}} + w_v \cdot v_{\text{match}} + w_h \cdot (1 - h_{\text{risk}})$$

Default weights (`Balanced` preset): `distance=0.30`, `price=0.25`, `availability=0.20`, `vehicle_match=0.15`, `demand_risk=0.10`.

### Random Forest Demand Prediction
- **Classes:** `Low` (`< 0.40`), `Medium` (`0.40–0.75`), `High` (`> 0.75`).
- **Features:** `lot_id`, `hour_sin`, `hour_cos`, `minute_sin`, `minute_cos`, `day_of_week`, `is_weekend`, `is_peak_hour`, `lot_capacity`, `lag_occupancy_1h`, `rolling_mean_3h`.
- **Fallback:** Automatically uses rule-based estimation if `models/demand_model.pkl` is absent.

---

## 6. Database & Schema

All relational tables live in `database/parking.db` (auto-created and migrated at startup by `SQLAlchemyStore` in `backend/orm.py` and `ParkingDatabase` in `modules/database.py`):

- **Core Agent & Analytics:** `PARKING_LOT`, `LOT_VEHICLE_SLOTS`, `OCCUPANCY_LOG`, `RECOMMENDATION`, `FEEDBACK`, `FACILITY_AVAILABILITY_OVERRIDE`
- **Auth & Reservations:** `users` (`user_id`, `username`, `full_name`, `email` unique, `phone`, `password_hash`, `role`, `created_at`), `revoked_tokens`, `user_credentials`, `parking_facilities`, `parking_tariffs`, `parking_slots`, `bookings`

---

## 7. Project Structure

```text
ParkSmart-AI/
├── app.py                              # Legacy Streamlit UI entry point (preserved)
├── requirements.txt                    # Production Python dependencies
├── requirements-dev.txt                # Test, lint, and type-check dependencies
├── pyproject.toml                      # Black, Ruff, mypy, pytest configuration
├── Makefile                            # Developer workflow shortcuts
├── Dockerfile                          # Container build definition
├── .env.example                        # Root backend/env template (no secrets)
├── config/
│   └── settings.yaml                   # Agent weights, constraints, ML thresholds, DB path
├── backend/
│   ├── main.py                         # FastAPI server, REST routes, WebSocket, SPA static server
│   ├── auth_service.py                 # bcrypt password hashing, JWT auth, profile & RBAC
│   ├── orm.py                          # SQLAlchemy ORM models, migrations, analytics store
│   ├── reservation_service.py          # Concurrency-safe bookings, slots, tariffs, expiry, QR
│   ├── ws_manager.py                   # WebSocket connection manager & live event buffer
│   ├── schemas.py                      # Pydantic v2 API request/response schemas
│   ├── bengaluru_geo.py                # 7 Bengaluru zones, 28 localities, grid generator
│   ├── bengaluru_directory.py          # Curated parking & quiet inner-road catalog
│   ├── places_discovery.py             # Google Places (New) + multi-mirror OSM Overpass engine
│   ├── routes_service.py               # Google Routes API + OSRM driving ETA & polyline decoder
│   └── discovery_recommender.py        # AI ranking & ML prediction over discovered facilities
├── modules/
│   ├── agent.py                        # ParkingAgent orchestrator & weight presets
│   ├── recommendation.py               # Filtering, normalization & U(lot) scorer
│   ├── prediction.py                   # DemandPredictor + feature engineering
│   ├── alternative.py                  # AlternativePlanner fallback promoter
│   ├── availability.py                 # AvailabilityManager & change notifications
│   ├── database.py                     # SQLite repository
│   └── config.py                       # YAML configuration loader & validator
├── data/
│   ├── generate_data.py                # Synthetic dataset & DB initializer
│   ├── parking_data.csv
│   └── historical_occupancy.csv
├── scripts/
│   ├── train_model.py                  # Random Forest training & evaluation script
│   └── create_admin.py                 # CLI utility to create/promote an ADMIN user
├── frontend/
│   ├── package.json                    # React 19, Vite, Tailwind, Leaflet, Recharts, qrcode.react
│   ├── vite.config.ts                  # /api and /ws proxy configuration
│   ├── .env.example                    # Frontend env template (no secrets)
│   ├── public/images/                  # Parking & urban mobility visual assets
│   └── src/
│       ├── App.tsx                     # Protected routing, auth & pending-booking state, WS sync
│       ├── hooks/useGeolocation.ts     # Permission-aware browser GPS hook
│       ├── lib/api.ts                  # Typed REST client
│       ├── types/parking.ts            # TypeScript interfaces
│       └── components/
│           ├── AuthPortal.tsx          # Glassmorphism Login & Sign Up portal
│           ├── Navbar.tsx              # Navigation tabs & User Profile Menu
│           ├── LandingHero.tsx         # Overview hero & GPS location prompt
│           ├── ExploreBengaluru.tsx    # Synchronized map + facility cards + filters
│           ├── SmartParkingMap.tsx     # Google Maps / Leaflet + marker details & slot overlay
│           ├── ReservationModal.tsx    # Quick Booking Modal & 5-color slot grid
│           ├── BookingConfirmationModal.tsx # QR pass & deferred-payment confirmation modal
│           ├── MyBookingsView.tsx      # Upcoming, Active, Completed & Cancelled bookings
│           ├── DriverDashboard.tsx     # AI utility scoring, simulation & feedback dashboard
│           ├── ParkingMap.tsx          # Managed SQLite lot map view
│           ├── AdminDashboard.tsx      # Admin ML charts & facility management
│           ├── AdminReservationsPanel.tsx # Admin booking ops, slots, tariffs & user roles
│           ├── AdminActivityPanel.tsx  # Live operations & WebSocket event feed
│           ├── ProfileView.tsx         # User profile & password settings
│           ├── HistoryView.tsx         # Recommendation & feedback audit explorer
│           └── ui/                     # Reusable UI primitives
├── screenshots/                        # ML evaluation plots
└── tests/                              # Comprehensive pytest suite
```

---

## 8. Installation and Setup

### Prerequisites
- Python **3.10+**
- Node.js **18+** and `npm`

### 1. Clone and Setup Python Environment

```bash
git clone https://github.com/Nishith-arch6/ParkSmart-AI.git
cd ParkSmart-AI

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

For development/testing tools (`pytest`, `black`, `ruff`, `mypy`, `httpx`), install:

```bash
pip install -r requirements-dev.txt
```

### 2. Generate Data & Train the ML Model

```bash
python data/generate_data.py
python scripts/train_model.py
```

### 3. Build the React Frontend

```bash
cd frontend
npm install
npm run build
cd ..
```

### 4. Create an Admin Account (Optional)

```bash
python -m scripts.create_admin --email admin@parksmart.ai --name "Operations Admin"
```

*(Regular user accounts can be created directly from the **Sign Up** tab in the web UI.)*

---

## 9. Environment Configuration

Copy the example environment files and populate keys only if you want live Google Maps / Google Places integration:

```bash
# Windows PowerShell:
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env
# macOS / Linux:
# cp .env.example .env
# cp frontend/.env.example frontend/.env
```

- **100% Free Mode (no billing account required):** Leave `GOOGLE_MAPS_API_KEY=` and `VITE_GOOGLE_MAPS_API_KEY=` blank. ParkSmart AI will use free OpenStreetMap Overpass + OSRM + React Leaflet + the Bengaluru public & quiet inner-road catalog.
- **Google Maps Mode:** Set `VITE_GOOGLE_MAPS_API_KEY` (browser key with `Maps JavaScript API`) and optionally `GOOGLE_MAPS_API_KEY` (server key with `Places API (New)` / `Routes API` and billing enabled).
- **Security Secrets:** Set strong values for `PARKSMART_JWT_SECRET`, `PARKSMART_QR_SECRET`, and `PARKSMART_ADMIN_SECRET` in `.env` before deploying. Never commit `.env` or `frontend/.env`.

---

## 10. Running the Application

### Production-Style Single Server (Recommended)

After running `npm run build` in `frontend/`, FastAPI serves both the REST/WebSocket API and the compiled React SPA on port `8000`:

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --ws websockets-sansio
```

Open **http://127.0.0.1:8000** in your browser.

### Development Mode (Hot Reload Frontend + Backend)

Terminal 1 (FastAPI backend):
```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload --ws websockets-sansio
```

Terminal 2 (Vite dev server proxying `/api` and `/ws` to port `8000`):
```bash
cd frontend
npm run dev
```

Open **http://localhost:5173**.

---

## 11. API Endpoints & Real-Time WebSockets

- **Authentication & Profile:** `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `POST /api/auth/forgot-password`, `GET /api/auth/me`, `GET /api/users/profile`, `PUT /api/users/profile`
- **Bookings & Slots:** `GET /api/facilities/managed`, `GET /api/facilities/slots`, `GET /api/bookings/my-bookings`, `POST /api/bookings`, `GET /api/bookings/{booking_id}`, `POST /api/bookings/{booking_id}/cancel`
- **Bengaluru Discovery & Routing:** `GET /api/bengaluru/zones`, `POST /api/bengaluru/discover`, `POST /api/bengaluru/recommend`, `POST /api/bengaluru/availability`, `POST /api/bengaluru/route`
- **AI Recommendations, Lots & Analytics:** `GET /api/health`, `GET /api/areas`, `GET /api/presets`, `GET /api/lots`, `POST /api/recommendations`, `POST /api/lots/{id}/occupy`, `POST /api/lots/{id}/release`, `POST /api/lots/{id}/simulate-full`, `POST /api/feedback`, `GET /api/history`, `GET /api/analytics`
- **Admin Operations (`ADMIN` role):** `GET /api/admin/activity`, `GET /api/admin/users`, `PATCH /api/admin/users/{user_id}/role`, `GET /api/admin/reservations`, `GET /api/admin/reservations/stats`, `POST /api/admin/reservations/{id}/checkin`, `POST /api/admin/reservations/{id}/checkout`, `POST /api/admin/reservations/{id}/cancel`, `POST /api/admin/reservations/expire`, `POST /api/admin/slots`, `PATCH /api/admin/slots/{id}`, `PUT /api/admin/tariffs`
- **WebSocket:** `ws://127.0.0.1:8000/ws/parking`

---

## 12. Testing & Quality Assurance

Run the full test suite and static checks:

```bash
python -m pytest tests/test_agent.py tests/test_alternative.py tests/test_auth_and_bookings.py tests/test_availability.py tests/test_backend_api.py tests/test_bengaluru_discovery.py tests/test_database.py tests/test_recommendation.py tests/test_reservations.py
python -c "import sklearn, pytest; raise SystemExit(pytest.main(['tests/test_prediction.py', '-v']))"

python -m ruff check backend modules scripts data tests
python -m black --check backend modules scripts data tests
python -m mypy backend modules scripts data
```

Frontend typecheck and build:

```bash
cd frontend
npm run build
```

---

## 13. Evaluation Results & Limitations

Measured on the 20% time-ordered holdout split (`10,368` test rows after `41,448` training rows):

- **Random Forest Test Accuracy:** `90.61%` (`0.9061`) vs. majority-class baseline `57.48%`
- **Macro F1-score:** `0.8747` vs. baseline `0.2433`
- **Top Features:** `lag_occupancy_1h`, `rolling_mean_3h`, `hour_cos`, `is_peak_hour`
- **Transparency Note:** Managed SQLite facilities and slot bays represent simulated demonstration inventory unless connected to an operator feed; external OSM/Google Places facilities without operator integration strictly report `UNKNOWN` occupancy and disallow fake online bookings.

---

## 14. License

Released under the MIT License. See [LICENSE](LICENSE).
