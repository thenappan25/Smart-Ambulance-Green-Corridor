"""
Smart Ambulance Priority and Crash-to-Care Green Corridor System
IIT Madras Road Safety Hackathon 2027

Flask Backend & Safe Signal Simulation Server.

IMPORTANT HARDWARE BOUNDARY NOTICE:
- Existing Prototype Hardware (represented in architecture documentation and
  isolated hardware stub registry): visual emergency vehicle detection,
  siren detection, audio-visual verification, and ESP32 local signal control.
- Proposed Developments (demonstrated via this simulation engine): GPS-based
  ambulance tracking, route-based junction identification, multi-junction
  coordination, crash-to-care dashboard, and emergency response alerts.
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from flask import Flask, jsonify, render_template, request

try:
    import fcntl  # type: ignore[import-not-found]
except ImportError:
    fcntl = None

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("green_corridor")

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Demonstration Route Geometry (Sardar Patel Road, Guindy -> Adyar, Chennai)
# Pre-computed road-aligned polyline coordinates strictly for DEMONSTRATION.
# ---------------------------------------------------------------------------
DEMO_ROUTE_POINTS: List[Tuple[float, float]] = [
    (13.010990, 80.227574),  # 0  Simulated Crash Site (Little Mount / Sardar Patel Rd Entry)
    (13.010325, 80.227840),
    (13.009750, 80.228070),
    (13.009541, 80.228184),
    (13.009313, 80.228355),
    (13.009236, 80.228505),
    (13.009194, 80.228609),
    (13.008899, 80.230024),
    (13.008862, 80.230203),
    (13.008846, 80.230283),
    (13.008681, 80.231140),
    (13.008361, 80.232793),
    (13.008246, 80.233476),
    (13.007968, 80.234809),
    (13.007916, 80.235082),  # 14 Junction 1: Anna University / Gandhi Mandapam Junction
    (13.007895, 80.235184),
    (13.007327, 80.238004),
    (13.007226, 80.238270),
    (13.007090, 80.239037),
    (13.007029, 80.239339),
    (13.006897, 80.240058),
    (13.006776, 80.240717),
    (13.006748, 80.240872),
    (13.006678, 80.241335),
    (13.006663, 80.241876),
    (13.006658, 80.242769),
    (13.006713, 80.243202),
    (13.006710, 80.243859),
    (13.006734, 80.244112),
    (13.006755, 80.244941),
    (13.006769, 80.245421),
    (13.006817, 80.246627),
    (13.006821, 80.246997),
    (13.006775, 80.247621),  # 33 Junction 2: IIT Madras / Madhya Kailash Junction
    (13.006770, 80.247828),
    (13.006765, 80.248077),
    (13.006767, 80.248380),
    (13.006789, 80.248918),
    (13.006793, 80.249015),
    (13.006826, 80.249683),
    (13.006837, 80.250036),
    (13.006849, 80.250442),
    (13.006825, 80.251316),
    (13.006774, 80.251635),
    (13.006602, 80.252461),
    (13.006588, 80.252602),
    (13.006575, 80.252875),
    (13.006582, 80.254046),
    (13.006587, 80.254267),
    (13.006600, 80.254418),
    (13.006622, 80.254703),
    (13.006629, 80.254831),
    (13.006630, 80.255820),
    (13.006630, 80.256458),  # 53 Junction 3: Adyar Signal / LB Road Junction
    (13.006651, 80.257012),
    (13.006676, 80.257272),
    (13.006742, 80.257499),
    (13.006778, 80.257599),
    (13.006823, 80.257721),
    (13.006926, 80.257951),
    (13.006942, 80.257980),
    (13.007053, 80.258168),
    (13.007265, 80.258427),
    (13.007526, 80.258616),
    (13.007909, 80.258838),
    (13.008075, 80.258906),
    (13.008252, 80.258969),
    (13.008501, 80.259015),
    (13.008692, 80.259029),
    (13.008709, 80.259029),
    (13.009259, 80.259055),
    (13.009264, 80.258956),
    (13.009283, 80.258713),
    (13.009304, 80.258453),
    (13.009332, 80.258003),
    (13.009883, 80.258017),
    (13.009915, 80.258039),
    (13.009944, 80.258087),
    (13.009951, 80.258175),
    (13.009953, 80.258196),  # 79 Simulated Destination Hospital (Fortis Malar Hospital, Adyar)
]

JUNCTION_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "id": "J1",
        "name": "Junction 1 — Anna Univ / Gandhi Mandapam",
        "short_name": "Anna Univ Gate (J1)",
        "road": "Sardar Patel Rd × Gandhi Mandapam Rd",
        "route_index": 14,
        "initial_phase": "CROSS_GREEN",
        "esp32_node_id": "ESP32-NODE-01 (SIMULATED)",
    },
    {
        "id": "J2",
        "name": "Junction 2 — IIT Madras / Madhya Kailash",
        "short_name": "Madhya Kailash (J2)",
        "road": "Sardar Patel Rd × Rajiv Gandhi Salai (OMR)",
        "route_index": 33,
        "initial_phase": "PEDESTRIAN_WALK",
        "esp32_node_id": "ESP32-NODE-02 (SIMULATED)",
    },
    {
        "id": "J3",
        "name": "Junction 3 — Adyar Signal / LB Road",
        "short_name": "Adyar Signal (J3)",
        "road": "Sardar Patel Rd × Lattice Bridge Rd",
        "route_index": 53,
        "initial_phase": "CROSS_GREEN",
        "esp32_node_id": "ESP32-NODE-03 (SIMULATED)",
    },
]

# Valid conflict-free signal phases. Every lamp state derives strictly from this
# table so conflicting axes or pedestrian WALK + green traffic can never coexist.
PHASE_OUTPUTS: Dict[str, Dict[str, Any]] = {
    "CORRIDOR_GREEN": {
        "corridor_signal": "GREEN",
        "cross_signal": "RED",
        "pedestrian_signal": "DON'T WALK",
        "pedestrian_protected": True,
        "label": "Corridor Axis Green (Cross & Ped Locked)",
    },
    "CORRIDOR_YELLOW": {
        "corridor_signal": "YELLOW",
        "cross_signal": "RED",
        "pedestrian_signal": "DON'T WALK",
        "pedestrian_protected": True,
        "label": "Corridor Yellow Warning Interval",
    },
    "CROSS_GREEN": {
        "corridor_signal": "RED",
        "cross_signal": "GREEN",
        "pedestrian_signal": "DON'T WALK",
        "pedestrian_protected": True,
        "label": "Cross-Street Green (Corridor Held Red)",
    },
    "CROSS_YELLOW": {
        "corridor_signal": "RED",
        "cross_signal": "YELLOW",
        "pedestrian_signal": "DON'T WALK",
        "pedestrian_protected": True,
        "label": "Cross-Street Yellow Warning Interval",
    },
    "PEDESTRIAN_WALK": {
        "corridor_signal": "RED",
        "cross_signal": "RED",
        "pedestrian_signal": "WALK",
        "pedestrian_protected": True,
        "label": "All-Vehicle Red — Pedestrian Crossing Active",
    },
    "PEDESTRIAN_CLEARANCE": {
        "corridor_signal": "RED",
        "cross_signal": "RED",
        "pedestrian_signal": "FLASHING_WAIT",
        "pedestrian_protected": True,
        "label": "Pedestrian Clearance Interval (Flashing Wait)",
    },
    "ALL_RED_CLEARANCE": {
        "corridor_signal": "RED",
        "cross_signal": "RED",
        "pedestrian_signal": "DON'T WALK",
        "pedestrian_protected": True,
        "label": "All-Red Intersection Clearance Interval",
    },
    "EMERGENCY_ALL_RED": {
        "corridor_signal": "RED",
        "cross_signal": "RED",
        "pedestrian_signal": "DON'T WALK",
        "pedestrian_protected": True,
        "label": "EMERGENCY STOP — All Directions Held Red",
    },
}

NORMAL_CYCLE_SEQUENCE: List[Tuple[str, float]] = [
    ("CROSS_GREEN", 8.0),
    ("CROSS_YELLOW", 1.5),
    ("ALL_RED_CLEARANCE", 1.0),
    ("CORRIDOR_GREEN", 8.0),
    ("CORRIDOR_YELLOW", 1.5),
    ("ALL_RED_CLEARANCE", 1.0),
    ("PEDESTRIAN_WALK", 4.0),
    ("PEDESTRIAN_CLEARANCE", 1.5),
    ("ALL_RED_CLEARANCE", 1.0),
]

TRAFFIC_PROFILES: Dict[str, Dict[str, Any]] = {
    "standard": {
        "id": "standard",
        "label": "Standard Urban Corridor (Demo)",
        "ambulance_speed_kmh": 54.0,
        "baseline_wait_s": 42.5,
        "sim_speed_mps": 115.0,  # ~34 seconds full 3.95 km demo run at 1x
    },
    "peak": {
        "id": "peak",
        "label": "Peak Hour Congestion (Demo)",
        "ambulance_speed_kmh": 44.0,
        "baseline_wait_s": 68.0,
        "sim_speed_mps": 90.0,
    },
    "express": {
        "id": "express",
        "label": "Rapid Showcase Mode (1.8x)",
        "ambulance_speed_kmh": 62.0,
        "baseline_wait_s": 42.5,
        "sim_speed_mps": 180.0,
    },
}


class SafetyInterlockError(ValueError):
    """Raised when an operation attempts an unsafe or conflicting signal state."""


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in meters between two WGS84 coordinates."""
    radius_m = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    h = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * radius_m * math.asin(min(1.0, math.sqrt(h)))


def compute_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute initial compass bearing in degrees [0, 360) from point 1 to point 2."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_lambda = math.radians(lon2 - lon1)
    x = math.sin(d_lambda) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def build_cumulative_distances(points: List[Tuple[float, float]]) -> List[float]:
    """Precompute cumulative distance in meters at each route polyline vertex."""
    cumulative = [0.0]
    for idx in range(1, len(points)):
        seg = haversine_m(
            points[idx - 1][0],
            points[idx - 1][1],
            points[idx][0],
            points[idx][1],
        )
        cumulative.append(cumulative[-1] + seg)
    return cumulative


def utc_iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def local_time_label() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _gunicorn_shared_state_path() -> Optional[str]:
    """
    Return a shared state file path when running inside Gunicorn workers (or when
    GREEN_CORRIDOR_STATE_FILE is explicitly configured) on POSIX systems.
    """
    explicit = os.environ.get("GREEN_CORRIDOR_STATE_FILE")
    if explicit:
        return explicit
    if fcntl is None:
        return None

    argv0 = (sys.argv[0] if sys.argv else "").lower()
    server_sw = os.environ.get("SERVER_SOFTWARE", "").lower()
    ppid = os.getppid()
    is_gunicorn_worker = False

    cmdline_path = f"/proc/{ppid}/cmdline"
    if os.path.exists(cmdline_path):
        try:
            with open(cmdline_path, "rb") as fh:
                parent_cmd = fh.read().decode("utf-8", errors="ignore").lower()
            is_gunicorn_worker = "gunicorn" in parent_cmd
        except OSError:
            is_gunicorn_worker = False
    else:
        is_gunicorn_worker = "gunicorn" in argv0 or "gunicorn" in server_sw

    if not is_gunicorn_worker:
        return None

    start_tag = "0"
    stat_path = f"/proc/{ppid}/stat"
    if os.path.exists(stat_path):
        try:
            with open(stat_path, "r", encoding="utf-8") as fh:
                parts = fh.read().rsplit(")", 1)[-1].split()
                if len(parts) >= 20:
                    start_tag = parts[19]
        except OSError:
            pass

    return os.path.join(tempfile.gettempdir(), f"green_corridor_state_{ppid}_{start_tag}.json")


class JunctionController:
    """
    Safe sequential traffic signal state machine for a single junction.

    Enforces:
    - No simultaneous GREEN/YELLOW on conflicting corridor & cross axes.
    - Mandatory yellow warning and all-red clearance intervals between phase changes.
    - Pedestrian crossing clearance before vehicle movement resumes.
    - Immediate Emergency Stop (All-Red Hold) interlock.
    """

    def __init__(self, definition: Dict[str, Any], cum_distances: List[float]) -> None:
        self.id: str = definition["id"]
        self.name: str = definition["name"]
        self.short_name: str = definition["short_name"]
        self.road: str = definition["road"]
        self.route_index: int = definition["route_index"]
        self.lat, self.lon = DEMO_ROUTE_POINTS[self.route_index]
        self.distance_from_start_m: float = cum_distances[self.route_index]
        self.esp32_node_id: str = definition["esp32_node_id"]
        self.initial_phase: str = definition["initial_phase"]

        self.phase_code: str = self.initial_phase
        self.phase_duration_s: float = self._normal_duration_for(self.initial_phase)
        self.phase_elapsed_s: float = 0.0
        self.transition_queue: List[Tuple[str, float, str]] = []
        self.mode: str = "NORMAL"  # NORMAL | PREEMPTING | PRIORITY_ACTIVE | MANUAL_HOLD | EMERGENCY_STOP
        self.priority_status: str = "INACTIVE"  # INACTIVE | PREEMPTING | ACTIVE | CLEARED | EMERGENCY_HOLD
        self.arrival_status: str = "PENDING"  # PENDING | APPROACHING | CROSSING | PASSED
        self.distance_to_ambulance_m: Optional[float] = None
        self.eta_to_junction_s: Optional[float] = None
        self.connection_status: str = "SIMULATED LINK (ESP32 MOCK)"
        self.last_updated: str = local_time_label()
        self.last_transition_reason: str = "Safe default initialization"
        self.interlock_verified_count: int = 1
        self._verify_safety_invariant()

    @staticmethod
    def _normal_duration_for(phase: str) -> float:
        for seq_phase, duration in NORMAL_CYCLE_SEQUENCE:
            if seq_phase == phase:
                return duration
        return 6.0

    def _verify_safety_invariant(self) -> None:
        """Hard runtime safety assertion guaranteeing conflict-free lamp outputs."""
        out = PHASE_OUTPUTS[self.phase_code]
        corridor_active = out["corridor_signal"] in ("GREEN", "YELLOW")
        cross_active = out["cross_signal"] in ("GREEN", "YELLOW")
        ped_active = out["pedestrian_signal"] in ("WALK", "FLASHING_WAIT")
        if corridor_active and cross_active:
            raise SafetyInterlockError(
                f"{self.id}: Conflict interlock tripped (corridor & cross active together)."
            )
        if ped_active and (out["corridor_signal"] != "RED" or out["cross_signal"] != "RED"):
            raise SafetyInterlockError(
                f"{self.id}: Pedestrian protection interlock tripped (ped walk during vehicle movement)."
            )
        self.interlock_verified_count += 1

    def _build_safe_transition_steps(
        self, target_phase: str, target_duration_s: float, target_mode: str
    ) -> List[Tuple[str, float, str]]:
        """
        Compute safe sequential intermediate phases (yellow + all-red clearance)
        from current phase to target_phase. Never skips clearance.
        """
        if target_phase not in PHASE_OUTPUTS:
            raise SafetyInterlockError(f"Unknown signal phase '{target_phase}'")

        if self.phase_code == target_phase and not self.transition_queue:
            return [(target_phase, target_duration_s, target_mode)]

        steps: List[Tuple[str, float, str]] = []
        current = self.phase_code

        # Exit active movement safely through yellow or pedestrian clearance first.
        if current == "CROSS_GREEN" and target_phase != "CROSS_GREEN":
            steps.append(("CROSS_YELLOW", 1.2, target_mode))
            steps.append(("ALL_RED_CLEARANCE", 1.0, target_mode))
        elif current == "CROSS_YELLOW" and target_phase not in ("CROSS_YELLOW", "ALL_RED_CLEARANCE"):
            steps.append(("ALL_RED_CLEARANCE", 1.0, target_mode))
        elif current == "CORRIDOR_GREEN" and target_phase != "CORRIDOR_GREEN":
            steps.append(("CORRIDOR_YELLOW", 1.2, target_mode))
            steps.append(("ALL_RED_CLEARANCE", 1.0, target_mode))
        elif current == "CORRIDOR_YELLOW" and target_phase not in ("CORRIDOR_YELLOW", "ALL_RED_CLEARANCE"):
            steps.append(("ALL_RED_CLEARANCE", 1.0, target_mode))
        elif current == "PEDESTRIAN_WALK" and target_phase != "PEDESTRIAN_WALK":
            steps.append(("PEDESTRIAN_CLEARANCE", 1.4, target_mode))
            steps.append(("ALL_RED_CLEARANCE", 1.0, target_mode))
        elif current == "PEDESTRIAN_CLEARANCE" and target_phase not in ("PEDESTRIAN_CLEARANCE", "ALL_RED_CLEARANCE"):
            steps.append(("ALL_RED_CLEARANCE", 1.0, target_mode))
        elif current == "EMERGENCY_ALL_RED" and target_phase != "EMERGENCY_ALL_RED":
            steps.append(("ALL_RED_CLEARANCE", 0.8, target_mode))

        if target_phase != "ALL_RED_CLEARANCE":
            steps.append((target_phase, target_duration_s, target_mode))
        elif not steps:
            steps.append(("ALL_RED_CLEARANCE", target_duration_s, target_mode))

        return steps

    def command_safe_transition(
        self,
        target_phase: str,
        mode: str,
        priority_status: Optional[str] = None,
        reason: str = "Manual command",
        hold_duration_s: float = 999.0,
    ) -> None:
        """Schedule a conflict-free transition to target_phase."""
        steps = self._build_safe_transition_steps(target_phase, hold_duration_s, mode)
        first_phase, first_dur, first_mode = steps[0]
        self.transition_queue = steps[1:]
        self.phase_code = first_phase
        self.phase_duration_s = first_dur
        self.phase_elapsed_s = 0.0
        self.mode = first_mode
        if priority_status is not None:
            self.priority_status = priority_status
        self.last_transition_reason = reason
        self.last_updated = local_time_label()
        self._verify_safety_invariant()

    def engage_emergency_stop(self) -> None:
        """Immediately halt green movements into safe All-Red Emergency Hold."""
        self.transition_queue.clear()
        self.phase_code = "EMERGENCY_ALL_RED"
        self.phase_duration_s = 9999.0
        self.phase_elapsed_s = 0.0
        self.mode = "EMERGENCY_STOP"
        self.priority_status = "EMERGENCY_HOLD"
        self.last_transition_reason = "Global Emergency Stop (All-Red Hold)"
        self.last_updated = local_time_label()
        self._verify_safety_invariant()

    def return_to_normal(self, reason: str = "Returned to normal operation") -> None:
        """Safely transition back into normal non-priority signal cycling."""
        if self.phase_code == "CORRIDOR_GREEN":
            self.command_safe_transition(
                "CROSS_GREEN",
                mode="NORMAL",
                priority_status="CLEARED" if self.arrival_status == "PASSED" else "INACTIVE",
                reason=reason,
                hold_duration_s=8.0,
            )
        elif self.phase_code == "EMERGENCY_ALL_RED":
            self.command_safe_transition(
                self.initial_phase,
                mode="NORMAL",
                priority_status="INACTIVE",
                reason=reason,
                hold_duration_s=self._normal_duration_for(self.initial_phase),
            )
        else:
            self.mode = "NORMAL"
            if not self.transition_queue:
                self.phase_duration_s = min(
                    self.phase_duration_s, self._normal_duration_for(self.phase_code)
                )
            self.priority_status = "CLEARED" if self.arrival_status == "PASSED" else "INACTIVE"
            self.last_transition_reason = reason
            self.last_updated = local_time_label()

    def reset_default(self) -> None:
        """Reset junction cleanly to initial safe baseline state."""
        self.transition_queue.clear()
        self.phase_code = self.initial_phase
        self.phase_duration_s = self._normal_duration_for(self.initial_phase)
        self.phase_elapsed_s = 0.0
        self.mode = "NORMAL"
        self.priority_status = "INACTIVE"
        self.arrival_status = "PENDING"
        self.distance_to_ambulance_m = None
        self.eta_to_junction_s = None
        self.last_transition_reason = "Simulation reset to safe baseline"
        self.last_updated = local_time_label()
        self._verify_safety_invariant()

    def tick(self, dt_s: float) -> Optional[str]:
        """
        Advance internal signal timer and sequential transitions.
        Returns a descriptive transition message when a priority green completes.
        """
        if self.mode == "EMERGENCY_STOP":
            return None

        self.phase_elapsed_s += dt_s
        if self.phase_elapsed_s < self.phase_duration_s:
            return None

        # Advance queued transition step if present.
        if self.transition_queue:
            next_phase, next_dur, next_mode = self.transition_queue.pop(0)
            self.phase_code = next_phase
            self.phase_duration_s = next_dur
            self.phase_elapsed_s = 0.0
            self.mode = next_mode
            self.last_updated = local_time_label()
            self._verify_safety_invariant()

            if self.mode == "PREEMPTING" and self.phase_code == "CORRIDOR_GREEN":
                self.mode = "PRIORITY_ACTIVE"
                self.priority_status = "ACTIVE"
                self.last_transition_reason = "Safe clearance completed — Priority Green active"
                return f"{self.id}_PRIORITY_ACTIVATED"
            return None

        # Continue automatic cycling when in NORMAL mode.
        if self.mode == "NORMAL":
            idx = 0
            for i, (seq_phase, _) in enumerate(NORMAL_CYCLE_SEQUENCE):
                if seq_phase == self.phase_code:
                    idx = (i + 1) % len(NORMAL_CYCLE_SEQUENCE)
                    break
            next_phase, next_dur = NORMAL_CYCLE_SEQUENCE[idx]
            self.phase_code = next_phase
            self.phase_duration_s = next_dur
            self.phase_elapsed_s = 0.0
            self.last_transition_reason = f"Normal cycle -> {next_phase}"
            self.last_updated = local_time_label()
            self._verify_safety_invariant()

        return None

    def to_dict(self) -> Dict[str, Any]:
        out = PHASE_OUTPUTS[self.phase_code]
        remaining_s = max(0.0, round(self.phase_duration_s - self.phase_elapsed_s, 1))
        if self.phase_duration_s >= 500:
            remaining_s = None
        return {
            "id": self.id,
            "name": self.name,
            "short_name": self.short_name,
            "road": self.road,
            "lat": self.lat,
            "lon": self.lon,
            "route_index": self.route_index,
            "distance_from_start_m": round(self.distance_from_start_m, 1),
            "phase_code": self.phase_code,
            "phase_label": out["label"],
            "corridor_signal": out["corridor_signal"],
            "cross_signal": out["cross_signal"],
            "pedestrian_signal": out["pedestrian_signal"],
            "pedestrian_protected": out["pedestrian_protected"],
            "mode": self.mode,
            "priority_status": self.priority_status,
            "arrival_status": self.arrival_status,
            "distance_to_ambulance_m": (
                round(self.distance_to_ambulance_m, 1)
                if self.distance_to_ambulance_m is not None
                else None
            ),
            "eta_to_junction_s": (
                round(self.eta_to_junction_s, 1)
                if self.eta_to_junction_s is not None
                else None
            ),
            "phase_remaining_s": remaining_s,
            "transition_pending": len(self.transition_queue) > 0,
            "connection_status": self.connection_status,
            "esp32_node_id": self.esp32_node_id,
            "last_updated": self.last_updated,
            "last_transition_reason": self.last_transition_reason,
            "interlock_verified_count": self.interlock_verified_count,
            "data_source": "SIMULATION",
        }

    def export_state(self) -> Dict[str, Any]:
        return {
            "phase_code": self.phase_code,
            "phase_duration_s": self.phase_duration_s,
            "phase_elapsed_s": self.phase_elapsed_s,
            "transition_queue": [list(item) for item in self.transition_queue],
            "mode": self.mode,
            "priority_status": self.priority_status,
            "arrival_status": self.arrival_status,
            "distance_to_ambulance_m": self.distance_to_ambulance_m,
            "eta_to_junction_s": self.eta_to_junction_s,
            "last_updated": self.last_updated,
            "last_transition_reason": self.last_transition_reason,
            "interlock_verified_count": self.interlock_verified_count,
        }

    def import_state(self, data: Dict[str, Any]) -> None:
        phase_code = str(data.get("phase_code", self.initial_phase))
        if phase_code not in PHASE_OUTPUTS:
            return
        self.phase_code = phase_code
        self.phase_duration_s = float(data.get("phase_duration_s", self.phase_duration_s))
        self.phase_elapsed_s = float(data.get("phase_elapsed_s", self.phase_elapsed_s))
        raw_queue = data.get("transition_queue", [])
        self.transition_queue = [
            (str(item[0]), float(item[1]), str(item[2]))
            for item in raw_queue
            if isinstance(item, (list, tuple)) and len(item) == 3 and str(item[0]) in PHASE_OUTPUTS
        ]
        self.mode = str(data.get("mode", self.mode))
        self.priority_status = str(data.get("priority_status", self.priority_status))
        self.arrival_status = str(data.get("arrival_status", self.arrival_status))
        self.distance_to_ambulance_m = data.get("distance_to_ambulance_m")
        self.eta_to_junction_s = data.get("eta_to_junction_s")
        self.last_updated = str(data.get("last_updated", self.last_updated))
        self.last_transition_reason = str(data.get("last_transition_reason", self.last_transition_reason))
        self.interlock_verified_count = int(data.get("interlock_verified_count", self.interlock_verified_count))


class CorridorSimulationEngine:
    """
    Thread-safe Green Corridor simulation coordinator & hardware API isolation store.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.cum_distances = build_cumulative_distances(DEMO_ROUTE_POINTS)
        self.total_route_m: float = self.cum_distances[-1]
        self.junctions: Dict[str, JunctionController] = {
            j["id"]: JunctionController(j, self.cum_distances) for j in JUNCTION_DEFINITIONS
        }

        self.traffic_profile_id: str = "standard"
        self.speed_multiplier: float = 1.0
        self.sim_status: str = "STANDBY"  # STANDBY | RUNNING | STOPPED | EMERGENCY_STOP | COMPLETED
        self.emergency_stop_engaged: bool = False

        # Ambulance simulated state
        self.ambulance_id: str = "TN-01-AMB-108 (DEMO)"
        self.ambulance_distance_m: float = 0.0
        self.ambulance_lat, self.ambulance_lon = DEMO_ROUTE_POINTS[0]
        self.ambulance_heading_deg: float = compute_bearing_deg(
            DEMO_ROUTE_POINTS[0][0],
            DEMO_ROUTE_POINTS[0][1],
            DEMO_ROUTE_POINTS[1][0],
            DEMO_ROUTE_POINTS[1][1],
        )
        self.ambulance_speed_kmh: float = 0.0
        self.detection_verified: bool = False
        self.siren_confidence: float = 0.0
        self.camera_confidence: float = 0.0

        # Demonstration counters & timing
        self.priority_requests_count: int = 0
        self.sim_elapsed_s: float = 0.0
        self.gps_log_milestone: int = 0
        self.preempt_trigger_distance_m: float = 520.0
        self.pass_clearance_distance_m: float = 110.0

        self.alerts: List[Dict[str, Any]] = []
        self._seed_initial_alerts()

        # Isolated hardware integration store (distinct from simulation state)
        self.hardware_data: Dict[str, Any] = {
            "hardware_connected": False,
            "note": (
                "No physical ESP32, GPS, camera, or microphone hardware is connected to "
                "this demo instance. Payloads received via REST API are stored here separately."
            ),
            "last_gps_payload": None,
            "detection_events": [],
            "priority_api_requests": [],
        }

        # Background engine loop & wall-clock / multi-worker sync tracking
        self._last_step_monotonic: float = time.monotonic()
        self._thread_pid: int = os.getpid()
        self._stop_thread = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _seed_initial_alerts(self) -> None:
        self.alerts.clear()
        self._push_alert(
            title="System Ready — Demonstration Mode Active",
            message=(
                "Corridor simulator initialized along Sardar Patel Road (Guindy to Adyar). "
                "All coordinates, junctions, and telemetry are simulated demonstration data."
            ),
            category="SYSTEM",
            severity="info",
            data_source="SIMULATION",
        )

    def _push_alert(
        self,
        title: str,
        message: str,
        category: str,
        severity: str = "info",
        data_source: str = "SIMULATION",
    ) -> None:
        entry = {
            "id": str(uuid.uuid4())[:8],
            "timestamp": local_time_label(),
            "iso_time": utc_iso_now(),
            "title": title,
            "message": message,
            "category": category,
            "severity": severity,  # info | success | warning | critical
            "data_source": data_source,
            "badge": "SIMULATION EVENT" if data_source == "SIMULATION" else "HARDWARE API STUB",
        }
        self.alerts.insert(0, entry)
        if len(self.alerts) > 100:
            self.alerts.pop()

    def _interpolate_position(self, distance_m: float) -> Tuple[float, float, float]:
        """Interpolate exact lat/lon & heading along the polyline for distance_m."""
        clamped = max(0.0, min(self.total_route_m, distance_m))
        for i in range(1, len(self.cum_distances)):
            d0 = self.cum_distances[i - 1]
            d1 = self.cum_distances[i]
            if clamped <= d1 or i == len(self.cum_distances) - 1:
                span = max(1e-6, d1 - d0)
                t = max(0.0, min(1.0, (clamped - d0) / span))
                lat0, lon0 = DEMO_ROUTE_POINTS[i - 1]
                lat1, lon1 = DEMO_ROUTE_POINTS[i]
                lat = lat0 + (lat1 - lat0) * t
                lon = lon0 + (lon1 - lon0) * t
                heading = compute_bearing_deg(lat0, lon0, lat1, lon1)
                return lat, lon, heading
        lat_last, lon_last = DEMO_ROUTE_POINTS[-1]
        return lat_last, lon_last, 0.0

    def _ensure_worker_thread_unlocked(self) -> None:
        """
        Ensure the background ticker thread is alive in the current process.
        Handles Gunicorn pre-fork (--preload) workers where threads created
        before fork() do not survive in child worker processes.
        """
        current_pid = os.getpid()
        if current_pid != self._thread_pid or not self._thread.is_alive():
            self._thread_pid = current_pid
            self._stop_thread = threading.Event()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()

    def _advance_to_now_unlocked(self, min_dt: float = 0.0) -> bool:
        """
        Advance simulation state deterministically to the current monotonic wall clock.
        Guarantees simulation progress even if background threads are throttled or
        unavailable across WSGI worker processes.
        """
        now = time.monotonic()
        dt = now - self._last_step_monotonic
        if dt < 0.0:
            self._last_step_monotonic = now
            return False
        if dt < min_dt:
            return False

        if self.sim_status != "RUNNING" and not any(
            j.transition_queue or j.mode != "NORMAL" for j in self.junctions.values()
        ):
            cycle_duration = sum(dur for _, dur in NORMAL_CYCLE_SEQUENCE)
            if dt > cycle_duration:
                dt = dt % cycle_duration
        elif dt > 120.0:
            dt = 120.0

        step_size = 0.25
        remaining = dt
        did_step = False
        while remaining >= 0.05:
            chunk = min(step_size, remaining)
            self._step_unlocked(chunk)
            remaining -= chunk
            did_step = True

        self._last_step_monotonic = now - remaining
        return did_step

    def _export_state_unlocked(self) -> Dict[str, Any]:
        return {
            "traffic_profile_id": self.traffic_profile_id,
            "speed_multiplier": self.speed_multiplier,
            "sim_status": self.sim_status,
            "emergency_stop_engaged": self.emergency_stop_engaged,
            "ambulance_distance_m": self.ambulance_distance_m,
            "ambulance_lat": self.ambulance_lat,
            "ambulance_lon": self.ambulance_lon,
            "ambulance_heading_deg": self.ambulance_heading_deg,
            "ambulance_speed_kmh": self.ambulance_speed_kmh,
            "detection_verified": self.detection_verified,
            "siren_confidence": self.siren_confidence,
            "camera_confidence": self.camera_confidence,
            "priority_requests_count": self.priority_requests_count,
            "sim_elapsed_s": self.sim_elapsed_s,
            "gps_log_milestone": self.gps_log_milestone,
            "last_step_monotonic": self._last_step_monotonic,
            "alerts": list(self.alerts),
            "hardware_data": self.hardware_data,
            "junctions": {jid: self.junctions[jid].export_state() for jid in ("J1", "J2", "J3")},
        }

    def _import_state_unlocked(self, data: Dict[str, Any]) -> None:
        profile_id = str(data.get("traffic_profile_id", self.traffic_profile_id))
        if profile_id in TRAFFIC_PROFILES:
            self.traffic_profile_id = profile_id
        self.speed_multiplier = float(data.get("speed_multiplier", self.speed_multiplier))
        self.sim_status = str(data.get("sim_status", self.sim_status))
        self.emergency_stop_engaged = bool(data.get("emergency_stop_engaged", self.emergency_stop_engaged))
        self.ambulance_distance_m = float(data.get("ambulance_distance_m", self.ambulance_distance_m))
        self.ambulance_lat = float(data.get("ambulance_lat", self.ambulance_lat))
        self.ambulance_lon = float(data.get("ambulance_lon", self.ambulance_lon))
        self.ambulance_heading_deg = float(data.get("ambulance_heading_deg", self.ambulance_heading_deg))
        self.ambulance_speed_kmh = float(data.get("ambulance_speed_kmh", self.ambulance_speed_kmh))
        self.detection_verified = bool(data.get("detection_verified", self.detection_verified))
        self.siren_confidence = float(data.get("siren_confidence", self.siren_confidence))
        self.camera_confidence = float(data.get("camera_confidence", self.camera_confidence))
        self.priority_requests_count = int(data.get("priority_requests_count", self.priority_requests_count))
        self.sim_elapsed_s = float(data.get("sim_elapsed_s", self.sim_elapsed_s))
        self.gps_log_milestone = int(data.get("gps_log_milestone", self.gps_log_milestone))
        self._last_step_monotonic = float(data.get("last_step_monotonic", self._last_step_monotonic))
        if isinstance(data.get("alerts"), list):
            self.alerts = list(data["alerts"])
        if isinstance(data.get("hardware_data"), dict):
            self.hardware_data = data["hardware_data"]
        junctions_data = data.get("junctions")
        if isinstance(junctions_data, dict):
            for jid in ("J1", "J2", "J3"):
                if isinstance(junctions_data.get(jid), dict):
                    self.junctions[jid].import_state(junctions_data[jid])

    @contextlib.contextmanager
    def _synchronized_state(
        self,
        mutate: bool = True,
        min_step_dt: float = 0.0,
        ensure_thread: bool = True,
    ):
        with self._lock:
            if ensure_thread:
                self._ensure_worker_thread_unlocked()

            state_path = _gunicorn_shared_state_path()
            if state_path is None or fcntl is None:
                self._advance_to_now_unlocked(min_dt=min_step_dt)
                yield
                return

            lock_path = f"{state_path}.lock"
            lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                state_exists = os.path.exists(state_path)
                if state_exists:
                    try:
                        with open(state_path, "r", encoding="utf-8") as fh:
                            raw = fh.read().strip()
                        if raw:
                            loaded = json.loads(raw)
                            if isinstance(loaded, dict):
                                self._import_state_unlocked(loaded)
                    except (OSError, ValueError):
                        pass

                did_step = self._advance_to_now_unlocked(min_dt=min_step_dt)
                yield

                if mutate or did_step or not state_exists:
                    tmp_path = f"{state_path}.tmp.{os.getpid()}"
                    payload = json.dumps(self._export_state_unlocked())
                    with open(tmp_path, "w", encoding="utf-8") as fh:
                        fh.write(payload)
                    os.replace(tmp_path, state_path)
            finally:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                finally:
                    os.close(lock_fd)

    def _run_loop(self) -> None:
        tick_interval = 0.25
        while not self._stop_thread.is_set():
            time.sleep(tick_interval)
            try:
                with self._synchronized_state(mutate=False, min_step_dt=0.20, ensure_thread=False):
                    pass
            except Exception:
                logger.exception("Simulation background tick failed")

    def _step_unlocked(self, dt_s: float) -> None:
        # Advance signal state machines at all junctions continuously.
        for jid in ("J1", "J2", "J3"):
            junction = self.junctions[jid]
            event_code = junction.tick(dt_s)
            if event_code == f"{jid}_PRIORITY_ACTIVATED":
                self._push_alert(
                    title=f"{jid} Priority Activated",
                    message=(
                        f"{junction.name} completed yellow & all-red clearance. "
                        "Corridor axis is GREEN; cross-street & pedestrian crossings locked RED."
                    ),
                    category="SIGNAL_PRIORITY",
                    severity="success",
                )

        if self.sim_status != "RUNNING" or self.emergency_stop_engaged:
            return

        profile = TRAFFIC_PROFILES[self.traffic_profile_id]
        advance_m = profile["sim_speed_mps"] * self.speed_multiplier * dt_s
        self.sim_elapsed_s += dt_s
        self.ambulance_distance_m = min(self.total_route_m, self.ambulance_distance_m + advance_m)
        self.ambulance_lat, self.ambulance_lon, self.ambulance_heading_deg = (
            self._interpolate_position(self.ambulance_distance_m)
        )
        self.ambulance_speed_kmh = round(
            profile["ambulance_speed_kmh"] * min(1.3, max(0.85, self.speed_multiplier)), 1
        )

        # Periodic GPS telemetry simulation alerts at 20%, 45%, 70%, 90%
        progress_pct = (self.ambulance_distance_m / self.total_route_m) * 100.0
        for threshold in (20, 45, 70, 90):
            if progress_pct >= threshold and self.gps_log_milestone < threshold:
                self.gps_log_milestone = threshold
                self._push_alert(
                    title=f"GPS Location Updated ({threshold}% Route)",
                    message=(
                        f"Simulated unit {self.ambulance_id} at "
                        f"{self.ambulance_lat:.5f}° N, {self.ambulance_lon:.5f}° E "
                        f"moving at {self.ambulance_speed_kmh} km/h."
                    ),
                    category="GPS_TRACKING",
                    severity="info",
                )

        # Sequential multi-junction geofence coordination
        effective_speed_mps = max(1.0, profile["sim_speed_mps"] * self.speed_multiplier)
        dynamic_preempt_m = max(self.preempt_trigger_distance_m, effective_speed_mps * 4.2)
        for jid in ("J1", "J2", "J3"):
            junction = self.junctions[jid]
            delta_m = junction.distance_from_start_m - self.ambulance_distance_m
            junction.distance_to_ambulance_m = abs(delta_m)
            junction.eta_to_junction_s = max(0.0, delta_m / effective_speed_mps) if delta_m > 0 else 0.0

            # Approach zone: request priority before arrival
            if 0.0 <= delta_m <= dynamic_preempt_m:
                if junction.arrival_status == "PENDING":
                    junction.arrival_status = "APPROACHING"
                    self.priority_requests_count += 1
                    self._push_alert(
                        title=f"Priority Request Sent — {jid}",
                        message=(
                            f"Ambulance within {round(delta_m)} m of {junction.short_name}. "
                            "Requesting safe sequential corridor green wave."
                        ),
                        category="SIGNAL_PRIORITY",
                        severity="warning",
                    )

                if junction.mode not in ("PREEMPTING", "PRIORITY_ACTIVE"):
                    if junction.phase_code == "CORRIDOR_GREEN":
                        junction.command_safe_transition(
                            "CORRIDOR_GREEN",
                            mode="PRIORITY_ACTIVE",
                            priority_status="ACTIVE",
                            reason="Corridor already green — locked for ambulance",
                            hold_duration_s=999.0,
                        )
                        self._push_alert(
                            title=f"{jid} Priority Activated",
                            message=(
                                f"{junction.name} locked GREEN on corridor axis "
                                "(cross-street & pedestrian crossing protected)."
                            ),
                            category="SIGNAL_PRIORITY",
                            severity="success",
                        )
                    else:
                        junction.command_safe_transition(
                            "CORRIDOR_GREEN",
                            mode="PREEMPTING",
                            priority_status="PREEMPTING",
                            reason="Safe yellow + all-red clearance before corridor green",
                            hold_duration_s=999.0,
                        )

            # Crossing window right at the junction
            elif -self.pass_clearance_distance_m <= delta_m < 0.0:
                if junction.arrival_status != "CROSSING":
                    junction.arrival_status = "CROSSING"
                    junction.last_updated = local_time_label()

            # Passed zone: safely return junction to normal operation
            elif delta_m < -self.pass_clearance_distance_m:
                if junction.arrival_status != "PASSED":
                    junction.arrival_status = "PASSED"
                    junction.eta_to_junction_s = 0.0
                    junction.return_to_normal(
                        reason="Ambulance cleared junction — returning to normal cycle"
                    )
                    self._push_alert(
                        title=f"Ambulance Passed {jid}",
                        message=(
                            f"{junction.short_name} cleared. Executing yellow & all-red "
                            "clearance interval before resuming normal signal timing."
                        ),
                        category="SIGNAL_PRIORITY",
                        severity="info",
                    )

        # Completion check at destination hospital
        if self.ambulance_distance_m >= self.total_route_m:
            self.sim_status = "COMPLETED"
            self.ambulance_speed_kmh = 0.0
            for jid in ("J1", "J2", "J3"):
                j = self.junctions[jid]
                if j.arrival_status != "PASSED":
                    j.arrival_status = "PASSED"
                    j.return_to_normal("Corridor completed — resuming normal cycle")
            self._push_alert(
                title="Corridor Completed — Hospital Arrival",
                message=(
                    "Simulated ambulance arrived at Fortis Malar Hospital (Adyar). "
                    "All 3 corridor junctions restored to safe normal signal operation."
                ),
                category="CORRIDOR",
                severity="success",
            )

    # ------------------------------------------------------------------
    # Public Control Methods
    # ------------------------------------------------------------------
    def start_simulation(self, speed_multiplier: Optional[float] = None) -> Dict[str, Any]:
        with self._synchronized_state(mutate=True):
            if speed_multiplier is not None:
                self.speed_multiplier = max(0.5, min(3.0, float(speed_multiplier)))
            if self.emergency_stop_engaged:
                return {
                    "ok": False,
                    "error": "Emergency Stop (All-Red Hold) is active. Release it or Reset Simulation first.",
                }
            if self.sim_status == "COMPLETED":
                self._reset_unlocked(keep_alerts=False)

            was_fresh = self.ambulance_distance_m == 0.0 and not self.detection_verified
            self.sim_status = "RUNNING"
            self._last_step_monotonic = time.monotonic()
            self.detection_verified = True
            self.siren_confidence = 96.4
            self.camera_confidence = 94.8
            profile = TRAFFIC_PROFILES[self.traffic_profile_id]
            self.ambulance_speed_kmh = profile["ambulance_speed_kmh"]

            if was_fresh:
                self._push_alert(
                    title="Ambulance Detected (Mock Audio-Visual)",
                    message=(
                        f"Simulated crash dispatch assigned to {self.ambulance_id} "
                        "at Little Mount / Sardar Patel Rd."
                    ),
                    category="DETECTION",
                    severity="warning",
                )
                self._push_alert(
                    title="Emergency Vehicle Verified",
                    message=(
                        "Mock AI dual-verification passed (Camera: 94.8%, Siren: 96.4%). "
                        "Initiating Green Corridor route matching."
                    ),
                    category="DETECTION",
                    severity="success",
                )
            else:
                self._push_alert(
                    title="Simulation Resumed",
                    message="Corridor simulation resumed from current route position.",
                    category="SYSTEM",
                    severity="info",
                )
            return {"ok": True, "state": self._snapshot_unlocked()}

    def stop_simulation(self) -> Dict[str, Any]:
        with self._synchronized_state(mutate=True):
            if not self.emergency_stop_engaged:
                self.sim_status = "STOPPED"
            self.ambulance_speed_kmh = 0.0

            # Return all junctions safely to default state on stop.
            for jid in ("J1", "J2", "J3"):
                j = self.junctions[jid]
                if not self.emergency_stop_engaged:
                    j.reset_default()

            self._push_alert(
                title="Simulation Stopped — Safe Default Restored",
                message=(
                    "Ambulance movement and simulation timers halted. "
                    "All simulated junctions returned to safe default signal state."
                ),
                category="SYSTEM",
                severity="warning",
            )
            return {"ok": True, "state": self._snapshot_unlocked()}

    def reset_simulation(self) -> Dict[str, Any]:
        with self._synchronized_state(mutate=True):
            self._reset_unlocked(keep_alerts=False)
            return {"ok": True, "state": self._snapshot_unlocked()}

    def _reset_unlocked(self, keep_alerts: bool = False) -> None:
        self.emergency_stop_engaged = False
        self.sim_status = "STANDBY"
        self.ambulance_distance_m = 0.0
        self.ambulance_lat, self.ambulance_lon = DEMO_ROUTE_POINTS[0]
        self.ambulance_heading_deg = compute_bearing_deg(
            DEMO_ROUTE_POINTS[0][0],
            DEMO_ROUTE_POINTS[0][1],
            DEMO_ROUTE_POINTS[1][0],
            DEMO_ROUTE_POINTS[1][1],
        )
        self.ambulance_speed_kmh = 0.0
        self.detection_verified = False
        self.siren_confidence = 0.0
        self.camera_confidence = 0.0
        self.priority_requests_count = 0
        self.sim_elapsed_s = 0.0
        self.gps_log_milestone = 0
        self._last_step_monotonic = time.monotonic()
        for jid in ("J1", "J2", "J3"):
            self.junctions[jid].reset_default()
        if not keep_alerts:
            self._seed_initial_alerts()

    def set_emergency_stop(self, engage: bool) -> Dict[str, Any]:
        with self._synchronized_state(mutate=True):
            if engage:
                self.emergency_stop_engaged = True
                self.sim_status = "EMERGENCY_STOP"
                self.ambulance_speed_kmh = 0.0
                for jid in ("J1", "J2", "J3"):
                    self.junctions[jid].engage_emergency_stop()
                self._push_alert(
                    title="EMERGENCY STOP ENGAGED (All-Red Interlock)",
                    message=(
                        "Operator engaged global All-Red safety hold. All 3 junctions locked RED "
                        "across vehicular and pedestrian signals."
                    ),
                    category="SAFETY",
                    severity="critical",
                )
            else:
                self.emergency_stop_engaged = False
                self.sim_status = "STOPPED" if self.ambulance_distance_m > 0 else "STANDBY"
                for jid in ("J1", "J2", "J3"):
                    self.junctions[jid].return_to_normal("Emergency Stop released by operator")
                self._push_alert(
                    title="Emergency Stop Released",
                    message="All-Red hold released. Junctions transitioning safely back to normal cycle.",
                    category="SAFETY",
                    severity="info",
                )
            return {"ok": True, "state": self._snapshot_unlocked()}

    def update_scenario(
        self, profile_id: Optional[str] = None, speed_multiplier: Optional[float] = None
    ) -> Dict[str, Any]:
        with self._synchronized_state(mutate=True):
            if profile_id is not None:
                if profile_id not in TRAFFIC_PROFILES:
                    return {"ok": False, "error": f"Unknown profile '{profile_id}'"}
                self.traffic_profile_id = profile_id
            if speed_multiplier is not None:
                self.speed_multiplier = max(0.5, min(3.0, float(speed_multiplier)))
            self._push_alert(
                title="Simulation Scenario Updated",
                message=(
                    f"Scenario set to '{TRAFFIC_PROFILES[self.traffic_profile_id]['label']}' "
                    f"at {self.speed_multiplier:.1f}x speed."
                ),
                category="SYSTEM",
                severity="info",
            )
            return {"ok": True, "state": self._snapshot_unlocked()}

    def manual_junction_control(self, junction_id: str, payload: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        with self._synchronized_state(mutate=True):
            if junction_id not in self.junctions:
                return {"ok": False, "error": f"Unknown junction '{junction_id}'"}, 404

            # Conflict Guard: explicitly reject attempts to command dual-green movements.
            corridor_req = str(payload.get("corridor_signal", "")).upper()
            cross_req = str(payload.get("cross_signal", "")).upper()
            ped_req = str(payload.get("pedestrian_signal", "")).upper()
            if corridor_req in ("GREEN", "YELLOW") and cross_req in ("GREEN", "YELLOW"):
                self._push_alert(
                    title=f"Safety Interlock Blocked Dual-Green ({junction_id})",
                    message=(
                        f"Rejected unsafe command requesting Corridor={corridor_req} and "
                        f"Cross-Street={cross_req} simultaneously. Conflict interlock active."
                    ),
                    category="SAFETY",
                    severity="critical",
                )
                return {
                    "ok": False,
                    "code": "SAFETY_INTERLOCK_VIOLATION",
                    "error": (
                        "Conflicting traffic movements cannot be GREEN or YELLOW simultaneously. "
                        "Use target_phase with sequential yellow + all-red clearance."
                    ),
                }, 409

            if ped_req == "WALK" and (corridor_req in ("GREEN", "YELLOW") or cross_req in ("GREEN", "YELLOW")):
                self._push_alert(
                    title=f"Pedestrian Protection Blocked Conflict ({junction_id})",
                    message="Rejected vehicle green during requested pedestrian WALK phase.",
                    category="SAFETY",
                    severity="critical",
                )
                return {
                    "ok": False,
                    "code": "PEDESTRIAN_SAFETY_VIOLATION",
                    "error": "Pedestrian WALK requires all vehicular movements to be RED.",
                }, 409

            if self.emergency_stop_engaged:
                return {
                    "ok": False,
                    "error": "Emergency Stop is active. Release Emergency Stop before manual phase changes.",
                }, 409

            target_phase = str(payload.get("target_phase", "")).upper().strip()
            junction = self.junctions[junction_id]

            if target_phase == "NORMAL":
                junction.return_to_normal("Manual control: resumed normal signal cycle")
                self._push_alert(
                    title=f"{junction_id} Manual Control — Normal Cycle",
                    message=f"{junction.short_name} returned to normal safe cycling.",
                    category="SIGNAL_PRIORITY",
                    severity="info",
                )
                return {"ok": True, "junction": junction.to_dict(), "state": self._snapshot_unlocked()}, 200

            if target_phase not in PHASE_OUTPUTS:
                return {
                    "ok": False,
                    "error": f"Invalid target_phase '{target_phase}'. Valid: {list(PHASE_OUTPUTS.keys()) + ['NORMAL']}",
                }, 400

            junction.command_safe_transition(
                target_phase,
                mode="MANUAL_HOLD",
                priority_status="ACTIVE" if target_phase == "CORRIDOR_GREEN" else "INACTIVE",
                reason=f"Manual demo control -> {target_phase}",
                hold_duration_s=999.0,
            )
            self._push_alert(
                title=f"{junction_id} Safe Phase Transition Initiated",
                message=(
                    f"{junction.short_name} transitioning safely to {target_phase} "
                    "with mandatory yellow & all-red clearance intervals."
                ),
                category="SIGNAL_PRIORITY",
                severity="info",
            )
            return {"ok": True, "junction": junction.to_dict(), "state": self._snapshot_unlocked()}, 200

    def handle_priority_request(self, junction_id: str, payload: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        with self._synchronized_state(mutate=True):
            if junction_id not in self.junctions:
                return {"ok": False, "error": f"Unknown junction '{junction_id}'"}, 404
            if self.emergency_stop_engaged:
                return {"ok": False, "error": "Emergency Stop engaged — priority blocked."}, 409

            action = str(payload.get("action", "ACTIVATE")).upper()
            source_mode = str(payload.get("source_mode", "SIMULATION")).upper()
            ambulance_id = str(payload.get("ambulance_id", self.ambulance_id))
            junction = self.junctions[junction_id]

            record = {
                "timestamp": local_time_label(),
                "junction_id": junction_id,
                "action": action,
                "ambulance_id": ambulance_id,
                "source_mode": source_mode,
            }
            self.hardware_data["priority_api_requests"].insert(0, record)
            self.hardware_data["priority_api_requests"] = self.hardware_data["priority_api_requests"][:20]

            if action == "ACTIVATE":
                self.priority_requests_count += 1
                junction.command_safe_transition(
                    "CORRIDOR_GREEN",
                    mode="PREEMPTING" if junction.phase_code != "CORRIDOR_GREEN" else "PRIORITY_ACTIVE",
                    priority_status="PREEMPTING" if junction.phase_code != "CORRIDOR_GREEN" else "ACTIVE",
                    reason=f"API Priority Request ({source_mode}) for {ambulance_id}",
                    hold_duration_s=999.0,
                )
                self._push_alert(
                    title=f"Priority Request Received — {junction_id}",
                    message=(
                        f"API priority trigger for {ambulance_id} on {junction.short_name}. "
                        "Safe sequential clearance running."
                    ),
                    category="SIGNAL_PRIORITY",
                    severity="warning",
                    data_source="SIMULATION" if source_mode == "SIMULATION" else "HARDWARE_STUB",
                )
            elif action == "RELEASE":
                junction.return_to_normal(f"API Priority Release ({source_mode})")
                self._push_alert(
                    title=f"Priority Released — {junction_id}",
                    message=f"{junction.short_name} safely released back to normal cycle.",
                    category="SIGNAL_PRIORITY",
                    severity="info",
                    data_source="SIMULATION" if source_mode == "SIMULATION" else "HARDWARE_STUB",
                )
            else:
                return {"ok": False, "error": "Invalid action. Use ACTIVATE or RELEASE."}, 400

            return {"ok": True, "junction": junction.to_dict(), "record": record}, 200

    def ingest_gps_location(self, payload: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        try:
            lat = float(payload["lat"])
            lon = float(payload["lon"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "Valid numeric 'lat' and 'lon' fields are required."}, 400

        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return {"ok": False, "error": "Coordinates out of valid WGS84 bounds."}, 400

        source_mode = str(payload.get("source_mode", "HARDWARE_STUB")).upper()
        unit_id = str(payload.get("unit_id", "EXTERNAL-GPS-UNIT"))
        speed_kmh = float(payload.get("speed_kmh", 0.0))

        with self._synchronized_state(mutate=True):
            nearest_id = min(
                self.junctions.keys(),
                key=lambda jid: haversine_m(lat, lon, self.junctions[jid].lat, self.junctions[jid].lon),
            )
            nearest = self.junctions[nearest_id]
            nearest_dist_m = round(haversine_m(lat, lon, nearest.lat, nearest.lon), 1)

            telemetry = {
                "timestamp": local_time_label(),
                "iso_time": utc_iso_now(),
                "unit_id": unit_id,
                "lat": lat,
                "lon": lon,
                "speed_kmh": speed_kmh,
                "source_mode": source_mode,
                "nearest_junction": nearest_id,
                "nearest_distance_m": nearest_dist_m,
            }
            self.hardware_data["last_gps_payload"] = telemetry
            self._push_alert(
                title=f"GPS API Payload Received ({unit_id})",
                message=(
                    f"Stored in isolated hardware stub buffer: ({lat:.5f}, {lon:.5f}), "
                    f"nearest node {nearest_id} ({nearest_dist_m} m). Simulation route unchanged."
                ),
                category="GPS_TRACKING",
                severity="info",
                data_source="HARDWARE_STUB",
            )
            return {"ok": True, "telemetry": telemetry}, 200

    def ingest_detection_event(self, payload: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        sensor_node = str(payload.get("sensor_node", "ESP32-CAM-MIC-01"))
        visual_detected = bool(payload.get("visual_detected", False))
        siren_detected = bool(payload.get("siren_detected", False))
        visual_conf = float(payload.get("visual_confidence", 0.0))
        siren_conf = float(payload.get("siren_confidence", 0.0))
        verified = visual_detected and siren_detected

        with self._synchronized_state(mutate=True):
            event_record = {
                "id": str(uuid.uuid4())[:8],
                "timestamp": local_time_label(),
                "sensor_node": sensor_node,
                "visual_detected": visual_detected,
                "visual_confidence": round(visual_conf, 1),
                "siren_detected": siren_detected,
                "siren_confidence": round(siren_conf, 1),
                "audio_visual_verified": verified,
                "source_mode": str(payload.get("source_mode", "HARDWARE_STUB")).upper(),
            }
            self.hardware_data["detection_events"].insert(0, event_record)
            self.hardware_data["detection_events"] = self.hardware_data["detection_events"][:20]
            self._push_alert(
                title="Hardware Detection Stub Event Logged",
                message=(
                    f"Node {sensor_node}: Visual={visual_detected} ({visual_conf:.0f}%), "
                    f"Siren={siren_detected} ({siren_conf:.0f}%), Verified={verified}."
                ),
                category="DETECTION",
                severity="success" if verified else "warning",
                data_source="HARDWARE_STUB",
            )
            return {"ok": True, "event": event_record}, 200

    def clear_alerts(self) -> Dict[str, Any]:
        with self._synchronized_state(mutate=True):
            self._seed_initial_alerts()
            return {"ok": True, "alerts": list(self.alerts)}

    def get_snapshot(self) -> Dict[str, Any]:
        with self._synchronized_state(mutate=False):
            return self._snapshot_unlocked()

    def _snapshot_unlocked(self) -> Dict[str, Any]:
        progress_pct = round((self.ambulance_distance_m / self.total_route_m) * 100.0, 1)
        remaining_m = max(0.0, self.total_route_m - self.ambulance_distance_m)
        profile = TRAFFIC_PROFILES[self.traffic_profile_id]

        # Upcoming junction calculation
        upcoming_junction = None
        for jid in ("J1", "J2", "J3"):
            j = self.junctions[jid]
            if j.arrival_status != "PASSED":
                upcoming_junction = {
                    "id": j.id,
                    "name": j.short_name,
                    "distance_m": round(max(0.0, j.distance_from_start_m - self.ambulance_distance_m), 1),
                    "eta_s": round(
                        max(0.0, (j.distance_from_start_m - self.ambulance_distance_m) / max(1.0, profile["sim_speed_mps"] * self.speed_multiplier)),
                        1,
                    ),
                    "signal": PHASE_OUTPUTS[j.phase_code]["corridor_signal"],
                    "priority_status": j.priority_status,
                }
                break

        # Estimated journey time (demonstration seconds scaled to realistic minutes display)
        baseline_total_min = 12.4 if self.traffic_profile_id == "standard" else 16.8
        corridor_total_min = 4.4 if self.traffic_profile_id != "peak" else 5.4
        remaining_eta_min = round(corridor_total_min * (remaining_m / self.total_route_m), 1)

        # Simulated average signal waiting time
        if self.sim_status in ("RUNNING", "COMPLETED") and self.priority_requests_count > 0:
            avg_wait_s = 2.4 if self.traffic_profile_id != "peak" else 3.8
        else:
            avg_wait_s = profile["baseline_wait_s"]

        active_ambulances = 1 if self.sim_status in ("RUNNING", "STOPPED", "EMERGENCY_STOP") else 0

        return {
            "meta": {
                "project_name": "Smart Ambulance Priority and Crash-to-Care Green Corridor System",
                "event": "IIT Madras Road Safety Hackathon 2027",
                "theme": "Emergency Care that Saves Crash Victims",
                "prototype_notice": "PROTOTYPE / SIMULATION MODE — DEMONSTRATION DATA ONLY",
                "server_time": local_time_label(),
                "server_date": datetime.now().strftime("%d %b %Y"),
            },
            "simulation": {
                "status": self.sim_status,
                "emergency_stop_engaged": self.emergency_stop_engaged,
                "traffic_profile": profile,
                "available_profiles": list(TRAFFIC_PROFILES.values()),
                "speed_multiplier": self.speed_multiplier,
                "elapsed_s": round(self.sim_elapsed_s, 1),
            },
            "statistics": {
                "active_ambulances": active_ambulances,
                "junctions_monitored": len(self.junctions),
                "priority_requests": self.priority_requests_count,
                "avg_signal_wait_s": avg_wait_s,
                "baseline_signal_wait_s": profile["baseline_wait_s"],
                "time_saved_pct": round(
                    max(0.0, (1.0 - avg_wait_s / profile["baseline_wait_s"]) * 100.0), 1
                ),
            },
            "ambulance": {
                "id": self.ambulance_id,
                "lat": round(self.ambulance_lat, 6),
                "lon": round(self.ambulance_lon, 6),
                "heading_deg": round(self.ambulance_heading_deg, 1),
                "speed_kmh": self.ambulance_speed_kmh,
                "distance_covered_m": round(self.ambulance_distance_m, 1),
                "detection_verified": self.detection_verified,
                "siren_confidence": self.siren_confidence,
                "camera_confidence": self.camera_confidence,
                "data_source": "SIMULATION",
            },
            "route": {
                "start_location": "Little Mount / Sardar Patel Rd (Simulated Crash Site)",
                "start_coords": {"lat": DEMO_ROUTE_POINTS[0][0], "lon": DEMO_ROUTE_POINTS[0][1]},
                "destination_hospital": "Fortis Malar Hospital, Adyar (Simulated Destination)",
                "hospital_coords": {"lat": DEMO_ROUTE_POINTS[-1][0], "lon": DEMO_ROUTE_POINTS[-1][1]},
                "total_distance_km": round(self.total_route_m / 1000.0, 2),
                "total_distance_m": round(self.total_route_m, 1),
                "estimated_corridor_time_min": corridor_total_min,
                "baseline_time_min": baseline_total_min,
                "remaining_eta_min": remaining_eta_min,
                "progress_pct": progress_pct,
                "upcoming_junction": upcoming_junction,
                "polyline": [[lat, lon] for lat, lon in DEMO_ROUTE_POINTS],
                "data_source": "SIMULATION",
            },
            "junctions": [self.junctions[jid].to_dict() for jid in ("J1", "J2", "J3")],
            "alerts": list(self.alerts),
            "hardware_stubs": self.hardware_data,
        }


engine = CorridorSimulationEngine()


# ---------------------------------------------------------------------------
# Web & REST API Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health", methods=["GET"])
def api_health():
    return jsonify({
        "ok": True,
        "service": "Smart Ambulance Green Corridor Simulation Server",
        "mode": "PROTOTYPE_SIMULATION",
        "hardware_connected": False,
        "timestamp": utc_iso_now(),
    })


@app.route("/api/state", methods=["GET"])
def api_state():
    return jsonify(engine.get_snapshot())


@app.route("/api/simulation/start", methods=["POST"])
def api_sim_start():
    data = request.get_json(silent=True) or {}
    speed = data.get("speed_multiplier")
    result = engine.start_simulation(speed_multiplier=speed)
    status = 200 if result.get("ok") else 409
    return jsonify(result), status


@app.route("/api/simulation/stop", methods=["POST"])
def api_sim_stop():
    return jsonify(engine.stop_simulation())


@app.route("/api/simulation/reset", methods=["POST"])
def api_sim_reset():
    return jsonify(engine.reset_simulation())


@app.route("/api/simulation/emergency-stop", methods=["POST"])
def api_sim_emergency_stop():
    data = request.get_json(silent=True) or {}
    engage = not bool(data.get("release", False))
    return jsonify(engine.set_emergency_stop(engage=engage))


@app.route("/api/simulation/scenario", methods=["POST"])
def api_sim_scenario():
    data = request.get_json(silent=True) or {}
    result = engine.update_scenario(
        profile_id=data.get("profile_id"),
        speed_multiplier=data.get("speed_multiplier"),
    )
    return jsonify(result), (200 if result.get("ok") else 400)


@app.route("/api/junctions/<junction_id>/status", methods=["GET", "POST"])
def api_junction_status(junction_id: str):
    jid = junction_id.upper()
    if request.method == "GET":
        snap = engine.get_snapshot()
        for j in snap["junctions"]:
            if j["id"] == jid:
                return jsonify({"ok": True, "junction": j})
        return jsonify({"ok": False, "error": f"Unknown junction '{jid}'"}), 404

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "JSON body required."}), 400
    body, code = engine.manual_junction_control(jid, payload)
    return jsonify(body), code


@app.route("/api/junctions/<junction_id>/priority", methods=["POST"])
def api_junction_priority(junction_id: str):
    jid = junction_id.upper()
    payload = request.get_json(silent=True) or {}
    body, code = engine.handle_priority_request(jid, payload)
    return jsonify(body), code


@app.route("/api/ambulance/location", methods=["POST"])
def api_ambulance_location():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "JSON body required."}), 400
    body, code = engine.ingest_gps_location(payload)
    return jsonify(body), code


@app.route("/api/detection/event", methods=["POST"])
def api_detection_event():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "JSON body required."}), 400
    body, code = engine.ingest_detection_event(payload)
    return jsonify(body), code


@app.route("/api/alerts/clear", methods=["POST"])
def api_alerts_clear():
    return jsonify(engine.clear_alerts())


@app.errorhandler(404)
def handle_404(_err):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "API endpoint not found."}), 404
    return render_template("index.html"), 404


@app.errorhandler(500)
def handle_500(err):
    logger.exception("Unhandled server error: %s", err)
    return jsonify({"ok": False, "error": "Internal server error."}), 500


if __name__ == "__main__":
    logger.info("Starting Smart Ambulance Green Corridor Dashboard on http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
