# ParkSmart AI — Project Report

**Project Title:** ParkSmart AI — Intelligent Urban Parking Discovery, Demand Forecasting & Slot Reservation Agent  
**Repository:** [https://github.com/Nishith-arch6/ParkSmart-AI](https://github.com/Nishith-arch6/ParkSmart-AI)  
**Tagline:** *Find Your Space. Park Smarter.*

---

## 1. Executive Summary & Problem Statement

Urban drivers in high-density cities such as Bengaluru lose significant time, fuel, and effort cruising for vacant parking bays—especially near commercial hubs, metro stations, hospitals, and crowded arterial corridors. Static parking directories neither model dynamic bay occupancy nor warn drivers against approaching facilities that are likely to fill up before arrival.

**ParkSmart AI** solves this with a full-stack **utility-based intelligent agent** and **Random Forest congestion predictor**, backed by a FastAPI + SQLite + WebSocket server and a responsive React 19 + TypeScript + Tailwind CSS web interface:

- **Secure JWT + bcrypt Authentication & Role Control (`USER` / `ADMIN`):** Registration validation, hashed credentials, JWT sessions with token revocation on logout, protected routing, and admin access control.
- **Bengaluru-Wide Geospatial Parking Discovery (7 Zones, 28 Localities):** Overlapping grid discovery powered by Google Places API (New) with automatic OpenStreetMap Overpass multi-mirror fallback, quiet inner-road recommendations, and Google Routes / OSRM driving ETA polylines.
- **Explainable Multi-Criteria AI Scoring & Automatic Re-Planning:** Evaluates candidate facilities using a normalized weighted utility function $U(\text{lot})$ across road distance, hourly tariff, live bay availability, vehicle compatibility, and ML congestion risk, and automatically promotes backup options when a selected facility fills or closes.
- **Direct Map & Card Slot Reservation (Deferred Payment):** Synchronized Google Maps / Leaflet markers and facility cards with numbered bays (`AVAILABLE`, `RESERVED`, `OCCUPIED`, `HELD`, `MAINTENANCE` / `UNKNOWN`), concurrency-safe SQLite `BEGIN IMMEDIATE` reservation transactions, HMAC-SHA256 QR gate passes, and instant `/ws/parking` WebSocket updates.

---

## 2. Intelligent Agent Formulation (PEAS Framework)

ParkSmart AI implements a **Utility-Based Intelligent Agent** (`modules/agent.py`) following the classical **Perceive → Reason → Decide → Act** cycle:

| PEAS Dimension | Specification in ParkSmart AI |
|---|---|
| **Performance Measure** | Minimize driver travel distance, road ETA, and hourly parking tariff; maximize open-bay probability upon arrival and positive driver feedback |
| **Environment** | Bengaluru's 7 urban zones and 28 localities, dynamic bay occupancy counts, overlapping reservation time windows, vehicle-type constraints (`car`, `bike`, `ev`, `suv`), and fluctuating peak/weekend congestion |
| **Actuators** | Ranked AI recommendation cards with per-criterion utility explanations, automated backup facility re-planning notices, persisted slot bookings, signed QR passes, and real-time WebSocket broadcasts |
| **Sensors** | Browser GPS (`navigator.geolocation` with explicit user permission), locality/landmark queries, requested entry/exit windows, live `PARKING_LOT` / `parking_slots` states, `OCCUPANCY_LOG` history, and driver `FEEDBACK` |

### Multi-Criteria Utility Function

Hard constraints (`is_open`, `available_slots > 0`, `vehicle_type` match, `distance_m <= max_distance_m`, `price_per_hour <= max_price_per_hour`) filter candidate facilities first. Remaining candidates are normalized via min–max scaling into $[0, 1]$ and ranked by:

$$U(\text{lot}) = w_d \cdot \hat{s}_{\text{dist}} + w_p \cdot \hat{s}_{\text{price}} + w_a \cdot \hat{s}_{\text{avail}} + w_v \cdot s_{\text{vehicle}} + w_r \cdot (1 - \text{demand\_risk})$$

Default configured weights (`config/settings.yaml`):

- `distance`: `0.30`
- `price`: `0.25`
- `availability`: `0.20`
- `vehicle_match`: `0.15`
- `demand_risk`: `0.10`

---

## 3. System Architecture & Technology Stack

```mermaid
flowchart TB
    FE["React 19 + TypeScript + Vite + Tailwind CSS<br/>Google Maps / Leaflet · Recharts · QRCode"]
    API["FastAPI + WebSocket (/ws/parking)<br/>REST Endpoints · JWT Auth · Role Guard"]
    AUTH["AuthService (backend/auth_service.py)<br/>bcrypt + HS256 PyJWT + Token Revocation"]
    RES["ReservationService (backend/reservation_service.py)<br/>RLock + SQLite BEGIN IMMEDIATE + QR HMAC"]
    AGENT["ParkingAgent (modules/agent.py)<br/>Recommendation · Availability · Re-Planning"]
    DISC["Discovery & Routing (backend/places_discovery.py, routes_service.py)<br/>Google Places (New) / OSM Overpass · OSRM / Routes"]
    DB[("SQLite (database/parking.db)<br/>SQLAlchemy ORM · 13 Tables")]
    ML[("Random Forest Pipeline (models/demand_model.pkl)<br/>Leakage-Free Time & Lag Features")]

    FE <-->|HTTPS + WS| API
    API --> AUTH
    API --> RES
    API --> AGENT
    API --> DISC
    AUTH --> DB
    RES --> DB
    AGENT --> DB
    AGENT --> ML
```

### Core Repository Modules

| Layer | Key Source Files |
|---|---|
| **AI Agent & Core Modules** | `modules/agent.py`, `modules/recommendation.py`, `modules/alternative.py`, `modules/availability.py`, `modules/prediction.py`, `modules/database.py`, `modules/config.py` |
| **Backend API & Auth** | `backend/main.py`, `backend/schemas.py`, `backend/auth_service.py`, `backend/ws_manager.py`, `backend/orm.py` |
| **Reservations & Slots** | `backend/reservation_service.py` |
| **Geo Discovery & Routing** | `backend/bengaluru_geo.py`, `backend/bengaluru_directory.py`, `backend/places_discovery.py`, `backend/routes_service.py`, `backend/discovery_recommender.py` |
| **Frontend Application** | `frontend/src/App.tsx`, `frontend/src/lib/api.ts`, `frontend/src/types/parking.ts`, `frontend/src/hooks/useGeolocation.ts`, `frontend/src/components/{AuthPortal,Navbar,LandingHero,DriverDashboard,ExploreBengaluru,SmartParkingMap,ParkingMap,ReservationModal,BookingConfirmationModal,MyBookingsView,AdminDashboard,AdminReservationsPanel,AdminActivityPanel,HistoryView,ProfileView}.tsx` |
| **Data, Scripts & Tests** | `data/generate_data.py`, `scripts/train_model.py`, `scripts/create_admin.py`, `tests/test_*.py` |

---

## 4. Machine Learning Demand Forecasting Engine

Parking demand is classified into **3 congestion tiers** (`Low`, `Medium`, `High` using configurable occupancy thresholds `low_max: 0.40`, `medium_max: 0.75`) via a scikit-learn `RandomForestClassifier` trained in `scripts/train_model.py` and serialized to `models/demand_model.pkl` with evaluation metadata in `models/demand_model_meta.json`:

- **Dataset Split:** Time-ordered holdout split — `41,448` training rows, `10,368` test rows (`seed: 42`).
- **Best Hyperparameters:** `n_estimators = 150`, `max_depth = 16`, `min_samples_leaf = 2`.
- **Leakage-Free Features:** `lot_id`, `hour_sin`, `hour_cos`, `minute_sin`, `minute_cos`, `day_of_week`, `is_weekend`, `is_peak_hour`, `lot_capacity`, `lag_occupancy_1h`, `rolling_mean_3h`.
- **Model Performance vs. Majority-Class Baseline (`Low`):**
  - **Test Accuracy:** **`90.61%`** (`0.9061`) vs. majority baseline `57.48%` (`0.5748`)
  - **Macro F1-Score:** **`0.8747`** vs. baseline `0.2433`
  - **CV Best Macro F1:** `0.8667`
- **Top Feature Importances:** `lag_occupancy_1h` (`0.3465`), `rolling_mean_3h` (`0.2378`), `hour_cos` (`0.1133`), `is_peak_hour` (`0.0975`), `hour_sin` (`0.0685`).
- **Rule-Based Fallback:** When `models/demand_model.pkl` is absent or unloaded, `modules/prediction.py` seamlessly uses an interpretable rule-based time-of-day fallback and signals fallback mode clearly in the UI.

---

## 5. Database Schema & Concurrency-Safe Reservations

All state is persisted in SQLite (`database/parking.db`) via SQLAlchemy ORM (`backend/orm.py`) across **13 tables**:

- **AI Agent & Analytics Tables:** `PARKING_LOT`, `LOT_VEHICLE_SLOTS`, `OCCUPANCY_LOG`, `RECOMMENDATION`, `FEEDBACK`, `FACILITY_AVAILABILITY_OVERRIDE`
- **Authentication Tables:** `users`, `revoked_tokens`, `user_credentials`
- **Booking & Slot Inventory Tables:** `parking_facilities`, `parking_tariffs`, `parking_slots`, `bookings`

### Reservation Guarantees (`backend/reservation_service.py`)

- **Transaction Serialization:** `create_reservation` acquires a threading lock and begins an immediate SQLite write transaction (`BEGIN IMMEDIATE`) before expiring stale reservations, checking slot state (`OCCUPIED`, `HELD`, `MAINTENANCE`, `UNKNOWN` rejected), verifying vehicle-type match, and rejecting any overlapping active booking (`b_in < req_exit_dt and b_out > req_entry_dt`) with HTTP `409 Conflict`.
- **Backend Fee & Reference Integrity:** Hourly tariffs and total estimated fees are calculated exclusively on the server (`round(max(0.5, duration_hours) * hourly_rate, 2)`), assigned a unique booking ID (`PKSM-YYYYMMDD-XXXXXX`), marked `payment_status = "DEFERRED"` and `booking_status = "CONFIRMED"`, and signed into an HMAC QR pass token.
- **Transparency Policy:** Unmanaged OpenStreetMap / Google Places facilities without operator slot inventory enforce `404` on `/api/facilities/slots` and show `"Online booking unavailable"` rather than fabricating slot numbers.

---

## 6. Key Fixes Completed During Find & Reserve Stabilization

During end-to-end inspection and live headless Chrome verification, the following bugs preventing **Find & Reserve** bookings were diagnosed and fixed:

1. **HTTP Header Override Bug (`frontend/src/lib/api.ts`):** Spreading `...init` after `headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) }` caused any caller passing `Authorization` headers (including `createBookingJwt`) to strip `Content-Type: application/json`, producing FastAPI HTTP `422 Unprocessable Entity` failures. Reordering `...init` before the merged `headers` object restored clean `201 Created` booking persistence.
2. **Silent Error Dismissal (`frontend/src/components/ReservationModal.tsx`):** Calling `await loadSlots()` inside the `catch` handler of `handleConfirm` immediately reset `setErrorMsg(null)`, hiding reservation failure alerts from the user. Added `preserveError?: boolean` support to `loadSlots`, alongside an `Invalid Date` guard preventing `RangeError` crashes while editing dates/times.
3. **Missing Direct Reserve Triggers (`frontend/src/components/Navbar.tsx`, `DriverDashboard.tsx`, `ParkingMap.tsx`, `App.tsx`):** Relabeled the `dashboard` navigation tab to **Find & Reserve**, added `Reserve Slot` buttons to all alternative facility cards in `DriverDashboard` as well as markers/cards in `ParkingMap`, and aligned `BookingConfirmationModal.tsx` confirmation text and **View My Bookings** navigation.

---

## 7. Screenshots of the Working Application

### 7.1 Authentication Portal (Login & Sign Up)

![Authentication Login Screen](docs/screenshots/01_auth_landing.png)
![Authentication Sign Up Screen](docs/screenshots/01b_auth_signup.png)

### 7.2 Find & Reserve — AI Recommendation Console

![Find & Reserve AI Console](docs/screenshots/02_find_and_reserve_ai.png)

### 7.3 Explore Bengaluru — Interactive Map & Quiet Inner-Road Discovery

![Explore Bengaluru Live Map & Discovery](screenshots/Screenshot%202026-12-06%20214020.png)

### 7.4 Interactive Slot Selection & Quick Reservation Modal

![Reservation Slot Grid Modal](docs/screenshots/04_reservation_slot_modal.png)

### 7.5 Booking Confirmation Pass with Live QR Code

![Booking Confirmation QR Pass](docs/screenshots/05_booking_confirmation_qr.png)

### 7.6 My Bookings — Active & Upcoming Reservations

![My Bookings List View](docs/screenshots/06_my_bookings.png)

### 7.7 Operations Admin & ML Analytics Console

![Operations Admin & Demand Forecasting](docs/screenshots/07_admin_analytics_ml.png)

> Additional session captures from live browser testing are stored under [`screenshots/`](screenshots/).

---

## 8. Verification, Testing & Static Analysis

All automated backend, ML, typecheck, linter, and live end-to-end verification checks were executed cleanly:

- **Backend & Reservation API Suite (`pytest`):** `26 passed` (`test_agent.py`, `test_alternative.py`, `test_auth_and_bookings.py`, `test_availability.py`, `test_backend_api.py`, `test_bengaluru_discovery.py`, `test_database.py`, `test_recommendation.py`, `test_reservations.py`).
- **ML Prediction Suite (`tests/test_prediction.py`):** `4 passed` (`test_label_occupancy_rate`, `test_rule_based_fallback_when_model_missing`, `test_feature_engineering_has_no_target_leakage`, `test_training_pipeline_beats_baseline`).
- **Static Quality Checks:** `ruff check .` passed (`0` issues), `black --check .` passed (`34 files would be left unchanged`), `mypy backend` passed (`12 source files` checked with `0` errors).
- **Frontend Production Build:** `tsc -b && vite build` succeeded cleanly with `0` TypeScript errors (`dist/index.html` + bundled assets).
- **Live End-to-End Verification (HTTP + SQLite + Headless Chrome):** Verified SPA root delivery (`200`), user registration (`201`), login (`200`), slot loading, unmanaged spot guard (`404`), real slot reservation (`POST /api/bookings` → `201`), SQLite `bookings` row & `RESERVED` status update, overlapping booking conflict rejection (`409`), booking cancellation releasing slot to `AVAILABLE`, QR confirmation pass rendering, and **My Bookings** retrieval.

---

## 9. Limitations & Future Scope

1. **Demonstration Inventory vs. Live IoT Feeds:** Built-in SQLite facilities use seeded demonstration capacities unless connected to real barrier sensors or ANPR cameras; unmanaged OSM/Google Places locations intentionally report `UNKNOWN` occupancy until operator telemetry is connected.
2. **Deferred Online Payment:** Reservations lock slots without payment collection (`payment_status: "DEFERRED"`) to keep the prototype focused on intelligent discovery and booking reliability; UPI/card payment gateways can be attached prior to production deployment.
3. **Forecasting Drift & Retraining:** Current Random Forest weights reflect synthetic 90-day occupancy patterns; live deployment should schedule periodic retraining pipelines on real gate entry/exit telemetry.
