# Smart Ambulance Priority and Crash-to-Care Green Corridor System

**IIT Madras Road Safety Hackathon 2027**  
**Theme:** *Emergency Care that Saves Crash Victims*

## Overview

This web-based emergency traffic command dashboard demonstrates how an existing single-junction **Siren-Based Automatic Traffic Signal System** can be extended into a **GPS-based multi-junction green corridor** to reduce ambulance transit delay during the Golden Hour.

> **Important Prototype & Hardware Boundary Notice**
> - **Existing Prototype (Hardware Implemented):** Visual emergency vehicle detection (camera + Python AI), siren detection (microphone), audio-visual verification, and local ESP32 traffic signal control.
> - **Proposed Development (Simulated in This Dashboard):** GPS-based ambulance tracking, route-based junction identification, multi-junction coordination (J1 → J2 → J3), emergency response dashboard, and crash location alerts.
> - All GPS coordinates, junction signals, statistics, and alerts displayed in the simulation are clearly labeled as **demonstration / simulation data** and kept strictly separate from future hardware integration endpoints.

---

## Project Structure

```text
smart_ambulance_green_corridor/
├── app.py                  # Flask backend, safe signal state machine, & REST API
├── requirements.txt        # Python dependencies (Flask)
├── README.md               # Installation & execution guide
├── templates/
│   └── index.html          # Command dashboard HTML5 layout
└── static/
    ├── css/
    │   └── style.css       # Dark-navy emergency command stylesheet
    ├── js/
    │   └── dashboard.js    # Leaflet.js map, Chart.js analytics, & simulation UI
    └── images/
        ├── corridor-logo.svg
        └── architecture-diagram.svg
```

---

## Features

1. **Live Simulation & Leaflet + OpenStreetMap Corridor Tracking**
   - Predefined demonstration corridor along Sardar Patel Road (Guindy / Little Mount Crash Site → Anna University Gate J1 → IIT Madras / Madhya Kailash J2 → Adyar Signal J3 → Fortis Malar Hospital).
   - Start, Stop, Reset, Speed multiplier (`1.0x`, `1.5x`, `2.0x`), Traffic Scenario selector, and Map Contrast toggle (`Dark Ops` / `Standard OSM`).
2. **Conflict-Free Signal State Machine & Safety Interlock**
   - Never allows conflicting vehicular directions (`Corridor` vs. `Cross-Street`) to be green or yellow simultaneously.
   - Enforces sequential **Yellow Warning** and **All-Red Clearance** intervals before phase changes.
   - Includes **Pedestrian Crossing Protection** (`WALK` / `FLASHING_WAIT` / `DON'T WALK`) and a global **Emergency Stop (All-Red Hold)** control.
   - Includes a **Manual Junction Control Panel** and a **Test Conflict Guard** button that verifies HTTP `409 SAFETY_INTERLOCK_VIOLATION` rejection of unsafe dual-green requests.
3. **Six Functional Dashboard Sections**
   - `Overview`, `Ambulance Tracking`, `Junction Management`, `Route Planning`, `Emergency Alerts`, and `System Information`.
4. **Future Hardware Integration REST API**
   - `POST /api/ambulance/location` — Ingest onboard GPS coordinates into an isolated hardware stub buffer and match the nearest corridor junction.
   - `POST /api/detection/event` — Ingest camera + microphone audio-visual verification events.
   - `GET/POST /api/junctions/<id>/status` — Read or safely update junction phase through the conflict interlock.
   - `POST /api/junctions/<id>/priority` — Request or release junction priority preemption.

---

## Installation & Running Locally (Windows)

1. Open PowerShell or Command Prompt and navigate into the project directory:

   ```powershell
   cd d:\OA_ML_Project\OA_ML_Project\results\smart_ambulance_green_corridor
   ```

2. *(Optional)* Create and activate a virtual environment:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

3. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

4. Start the Flask server:

   ```powershell
   python app.py
   ```

5. Open your browser and navigate to:

   ```text
   http://127.0.0.1:5000
   ```

---

## Verification Checklist

- Click **Start Simulation** and observe sequential priority activation: `Junction 1` → `Junction 2` → `Junction 3`, each transitioning safely via Yellow + All-Red clearance before Corridor Green, then returning to normal operation after the ambulance passes.
- Click **Stop Simulation** to halt movement/timers and restore junctions to their safe default baseline.
- Open **Junction Management** and click **Test Conflict Guard (Attempt Dual-Green)** to verify conflicting signal phases are blocked (`HTTP 409`).
- Open **System Information** to review the Existing vs. Proposed boundary diagram and test the future hardware REST API endpoints interactively.
