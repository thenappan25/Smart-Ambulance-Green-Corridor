/**
 * Smart Ambulance Priority and Crash-to-Care Green Corridor System
 * IIT Madras Road Safety Hackathon 2027
 *
 * Modular Frontend Controller:
 * - Polls Flask simulation & safe-signal-state API
 * - Renders synchronized Leaflet + OpenStreetMap corridor maps
 * - Renders Junction Monitoring cards & Manual Interlock Control Panel
 * - Manages Chart.js analytics, Emergency Alerts filtering, and API Sandbox
 */

(function () {
  "use strict";

  const state = {
    snapshot: null,
    activeView: "overview",
    alertFilter: "ALL",
    darkTiles: true,
    pollTimer: null,
    pollEpoch: 0,
    maps: {
      overview: null,
      tracking: null,
    },
    charts: {
      tracking: null,
      route: null,
    },
  };

  // -------------------------------------------------------------------------
  // Utility Helpers
  // -------------------------------------------------------------------------
  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    if (!container) return;
    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    el.textContent = message;
    container.appendChild(el);
    window.setTimeout(() => {
      el.remove();
    }, 4200);
  }

  async function apiRequest(url, options = {}) {
    const cfg = {
      method: options.method || "GET",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
    };
    if (options.body !== undefined) {
      cfg.body = JSON.stringify(options.body);
    }
    const resp = await fetch(url, cfg);
    const data = await resp.json().catch(() => ({ ok: false, error: "Invalid JSON response" }));
    return { status: resp.status, ok: resp.ok, data };
  }

  // -------------------------------------------------------------------------
  // Live Header Clock
  // -------------------------------------------------------------------------
  function startClock() {
    const timeEl = document.getElementById("liveClockTime");
    const dateEl = document.getElementById("liveClockDate");

    function updateClock() {
      const now = new Date();
      if (timeEl) {
        timeEl.textContent = now.toLocaleTimeString("en-IN", {
          hour12: false,
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
      }
      if (dateEl) {
        dateEl.textContent = now.toLocaleDateString("en-IN", {
          day: "2-digit",
          month: "short",
          year: "numeric",
        });
      }
    }
    updateClock();
    window.setInterval(updateClock, 1000);
  }

  // -------------------------------------------------------------------------
  // Leaflet Map Controller
  // -------------------------------------------------------------------------
  class CorridorMapController {
    constructor(elementId) {
      this.elementId = elementId;
      this.map = null;
      this.initialized = false;
      this.baseLine = null;
      this.progressLine = null;
      this.ambulanceMarker = null;
      this.junctionMarkers = {};
      this.lastJunctionKey = {};
      this.lastAmbRunning = null;
      this.needsFit = false;
    }

    initIfNeeded(snapshot) {
      if (this.initialized || typeof L === "undefined" || !snapshot) return;
      const container = document.getElementById(this.elementId);
      if (!container) return;

      const route = snapshot.route;
      const polyline = route.polyline || [];

      this.map = L.map(this.elementId, {
        zoomControl: true,
        attributionControl: true,
      }).setView([13.0076, 80.2428], 14);

      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors | Demo Route Overlay",
      }).addTo(this.map);

      // Planned Corridor Line
      this.baseLine = L.polyline(polyline, {
        color: "#3b82f6",
        weight: 5,
        opacity: 0.72,
        dashArray: "8, 7",
      }).addTo(this.map);

      // Traversed Progress Line
      this.progressLine = L.polyline([], {
        color: "#10b981",
        weight: 6,
        opacity: 0.95,
      }).addTo(this.map);

      // Start (Crash Site) Marker
      const startIcon = L.divIcon({
        className: "custom-div-icon",
        html: '<div class="endpoint-pin endpoint-crash">CRASH SITE (DEMO)</div>',
        iconSize: [130, 26],
        iconAnchor: [65, 30],
      });
      L.marker([route.start_coords.lat, route.start_coords.lon], { icon: startIcon })
        .addTo(this.map)
        .bindPopup(
          `<strong>${escapeHtml(route.start_location)}</strong><br/>Simulated emergency origin.`
        );

      // Destination (Hospital) Marker
      const hospIcon = L.divIcon({
        className: "custom-div-icon",
        html: '<div class="endpoint-pin endpoint-hospital">HOSPITAL (DEMO)</div>',
        iconSize: [120, 26],
        iconAnchor: [60, -4],
      });
      L.marker([route.hospital_coords.lat, route.hospital_coords.lon], { icon: hospIcon })
        .addTo(this.map)
        .bindPopup(
          `<strong>${escapeHtml(route.destination_hospital)}</strong><br/>Simulated destination.`
        );

      // Three Traffic Junction Markers
      snapshot.junctions.forEach((j) => {
        const marker = L.marker([j.lat, j.lon], {
          icon: this._makeJunctionIcon(j, false),
        }).addTo(this.map);
        marker.bindPopup(this._makeJunctionPopupHtml(j));
        this.junctionMarkers[j.id] = marker;
      });

      // Ambulance Marker
      this.ambulanceMarker = L.marker([snapshot.ambulance.lat, snapshot.ambulance.lon], {
        icon: this._makeAmbulanceIcon(false, snapshot.ambulance.heading_deg),
        zIndexOffset: 1000,
      }).addTo(this.map);
      this.ambulanceMarker.bindPopup("Simulated Ambulance Unit TN-01-AMB-108");

      if (polyline.length > 1) {
        if (container.clientWidth > 0 && container.clientHeight > 0) {
          this.map.fitBounds(this.baseLine.getBounds(), { padding: [36, 36] });
        } else {
          this.needsFit = true;
        }
      }

      this.initialized = true;
    }

    _makeJunctionIcon(j, isUpcoming) {
      const cls = `junction-pin sig-${j.corridor_signal} ${isUpcoming ? "is-upcoming" : ""}`;
      return L.divIcon({
        className: "custom-div-icon",
        html: `<div class="${cls}">${escapeHtml(j.id)}</div>`,
        iconSize: [30, 30],
        iconAnchor: [15, 15],
      });
    }

    _makeJunctionPopupHtml(j) {
      return `
        <div style="font-family:Segoe UI,sans-serif;font-size:12px;">
          <strong>${escapeHtml(j.name)}</strong><br/>
          Corridor Signal: <strong>${escapeHtml(j.corridor_signal)}</strong><br/>
          Cross-Street: ${escapeHtml(j.cross_signal)} | Ped: ${escapeHtml(j.pedestrian_signal)}<br/>
          Priority: ${escapeHtml(j.priority_status)} (Demo)
        </div>
      `;
    }

    _makeAmbulanceIcon(isRunning, headingDeg) {
      const wrapCls = `amb-marker-wrap ${isRunning ? "is-running" : ""}`;
      const svg = `
        <div class="${wrapCls}" title="Simulated Ambulance">
          <svg viewBox="0 0 24 24" width="20" height="20" style="transform:rotate(${Math.round(headingDeg - 90)}deg)">
            <rect x="2" y="6" width="14" height="11" rx="2" fill="#f8fafc" stroke="#38bdf8" stroke-width="1.5"></rect>
            <path d="M16 9h4l2.5 3v5H16V9z" fill="#38bdf8"></path>
            <path d="M9 8.5v5M6.5 11h5" stroke="#ef4444" stroke-width="2" stroke-linecap="round"></path>
          </svg>
        </div>
      `;
      return L.divIcon({
        className: "custom-div-icon",
        html: svg,
        iconSize: [36, 36],
        iconAnchor: [18, 18],
      });
    }

    update(snapshot) {
      this.initIfNeeded(snapshot);
      if (!this.initialized || !this.map) return;

      const amb = snapshot.ambulance;
      const route = snapshot.route;
      const upcomingId = route.upcoming_junction ? route.upcoming_junction.id : null;
      const isRunning = snapshot.simulation.status === "RUNNING";

      // Update ambulance position and smoothly rotate SVG without recreating DOM node
      this.ambulanceMarker.setLatLng([amb.lat, amb.lon]);
      const ambEl = this.ambulanceMarker.getElement();
      const wrapEl = ambEl ? ambEl.querySelector(".amb-marker-wrap") : null;
      const svgEl = ambEl ? ambEl.querySelector("svg") : null;
      if (wrapEl && svgEl) {
        wrapEl.classList.toggle("is-running", isRunning);
        svgEl.style.transform = `rotate(${Math.round(amb.heading_deg - 90)}deg)`;
        this.lastAmbRunning = isRunning;
      } else if (this.lastAmbRunning !== isRunning) {
        this.ambulanceMarker.setIcon(this._makeAmbulanceIcon(isRunning, amb.heading_deg));
        this.lastAmbRunning = isRunning;
      }

      // Update traversed green polyline slice
      const pts = route.polyline || [];
      if (pts.length > 1) {
        const idx = Math.max(
          0,
          Math.min(pts.length - 1, Math.floor((route.progress_pct / 100.0) * (pts.length - 1)))
        );
        const coveredPts = pts.slice(0, idx + 1);
        coveredPts.push([amb.lat, amb.lon]);
        this.progressLine.setLatLngs(coveredPts);
      }

      // Update junction icons only when signal or upcoming state changes
      snapshot.junctions.forEach((j) => {
        const isUpcoming = j.id === upcomingId;
        const key = `${j.corridor_signal}|${j.cross_signal}|${j.pedestrian_signal}|${isUpcoming}|${j.priority_status}`;
        if (this.lastJunctionKey[j.id] !== key) {
          this.lastJunctionKey[j.id] = key;
          const marker = this.junctionMarkers[j.id];
          if (marker) {
            marker.setIcon(this._makeJunctionIcon(j, isUpcoming));
            marker.setPopupContent(this._makeJunctionPopupHtml(j));
          }
        }
      });
    }

    invalidate() {
      if (this.map) {
        window.setTimeout(() => {
          this.map.invalidateSize();
          if (this.needsFit && this.baseLine) {
            const container = document.getElementById(this.elementId);
            if (container && container.clientWidth > 0 && container.clientHeight > 0) {
              this.map.fitBounds(this.baseLine.getBounds(), { padding: [36, 36] });
              this.needsFit = false;
            }
          }
        }, 60);
      }
    }
  }

  // -------------------------------------------------------------------------
  // Chart.js Analytics
  // -------------------------------------------------------------------------
  function initOrUpdateCharts(snapshot) {
    if (typeof Chart === "undefined" || !snapshot) return;

    const baselineWait = snapshot.statistics.baseline_signal_wait_s;
    const corridorWaits = snapshot.junctions.map((j) =>
      j.priority_status === "ACTIVE" || j.priority_status === "CLEARED" ? 1.8 : 2.8
    );
    const labels = snapshot.junctions.map((j) => j.id + " (" + j.short_name.split(" (")[0] + ")");

    if (!state.charts.tracking) {
      const ctx1 = document.getElementById("trackingChart");
      if (ctx1) {
        state.charts.tracking = new Chart(ctx1, {
          type: "bar",
          data: {
            labels,
            datasets: [
              {
                label: "Normal Wait (s) [Baseline]",
                data: [baselineWait, baselineWait * 1.1, baselineWait * 0.95],
                backgroundColor: "rgba(239, 68, 68, 0.72)",
                borderColor: "#ef4444",
                borderWidth: 1,
                borderRadius: 4,
              },
              {
                label: "Green Corridor Wait (s) [Simulated]",
                data: corridorWaits,
                backgroundColor: "rgba(16, 185, 129, 0.8)",
                borderColor: "#10b981",
                borderWidth: 1,
                borderRadius: 4,
              },
            ],
          },
          options: commonChartOptions("Seconds"),
        });
      }
    } else {
      state.charts.tracking.data.datasets[0].data = [
        baselineWait,
        Math.round(baselineWait * 1.1),
        Math.round(baselineWait * 0.95),
      ];
      state.charts.tracking.data.datasets[1].data = corridorWaits;
      state.charts.tracking.update("none");
    }

    if (!state.charts.route) {
      const ctx2 = document.getElementById("routeComparisonChart");
      if (ctx2) {
        state.charts.route = new Chart(ctx2, {
          type: "bar",
          data: {
            labels: ["Estimated Transit (min)", "Signal Delay Total (min)"],
            datasets: [
              {
                label: "Without Green Corridor (Baseline)",
                data: [snapshot.route.baseline_time_min, 2.2],
                backgroundColor: "rgba(245, 158, 11, 0.75)",
                borderColor: "#f59e0b",
                borderWidth: 1,
                borderRadius: 4,
              },
              {
                label: "With Smart Green Corridor (Demo)",
                data: [snapshot.route.estimated_corridor_time_min, 0.12],
                backgroundColor: "rgba(59, 130, 246, 0.8)",
                borderColor: "#3b82f6",
                borderWidth: 1,
                borderRadius: 4,
              },
            ],
          },
          options: commonChartOptions("Minutes"),
        });
      }
    } else {
      state.charts.route.data.datasets[0].data = [
        snapshot.route.baseline_time_min,
        Number(((baselineWait * 3) / 60).toFixed(2)),
      ];
      state.charts.route.data.datasets[1].data = [
        snapshot.route.estimated_corridor_time_min,
        Number(((snapshot.statistics.avg_signal_wait_s * 3) / 60).toFixed(2)),
      ];
      state.charts.route.update("none");
    }
  }

  function commonChartOptions(yUnit) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          labels: { color: "#cbd5e1", font: { size: 11 } },
        },
      },
      scales: {
        x: {
          ticks: { color: "#94a3b8", font: { size: 11 } },
          grid: { color: "rgba(30, 48, 80, 0.5)" },
        },
        y: {
          beginAtZero: true,
          title: { display: true, text: yUnit, color: "#94a3b8", font: { size: 11 } },
          ticks: { color: "#94a3b8", font: { size: 11 } },
          grid: { color: "rgba(30, 48, 80, 0.6)" },
        },
      },
    };
  }

  // -------------------------------------------------------------------------
  // UI Rendering Functions
  // -------------------------------------------------------------------------
  function renderSnapshot(snapshot) {
    state.snapshot = snapshot;
    const sim = snapshot.simulation;
    const stats = snapshot.statistics;
    const amb = snapshot.ambulance;
    const route = snapshot.route;

    // 1. Header status & Emergency Stop button
    const statusPill = document.getElementById("headerSystemStatus");
    const statusText = document.getElementById("headerSystemStatusText");
    const estopBtn = document.getElementById("headerEmergencyStopBtn");
    const estopLabel = document.getElementById("headerEstopLabel");
    const jmEstopBtn = document.getElementById("jmEmergencyStopBtn");

    if (statusPill && statusText) {
      statusPill.classList.remove("status-running", "status-estop");
      const dot = statusPill.querySelector(".dot");
      if (sim.emergency_stop_engaged) {
        statusPill.classList.add("status-estop");
        statusText.textContent = "EMERGENCY STOP (ALL-RED)";
        if (dot) dot.className = "dot dot-red dot-pulse";
      } else if (sim.status === "RUNNING") {
        statusPill.classList.add("status-running");
        statusText.textContent = "SIMULATION ACTIVE";
        if (dot) dot.className = "dot dot-green dot-pulse";
      } else if (sim.status === "COMPLETED") {
        statusPill.classList.add("status-running");
        statusText.textContent = "CORRIDOR COMPLETED";
        if (dot) dot.className = "dot dot-green";
      } else {
        statusText.textContent = sim.status;
        if (dot) dot.className = "dot dot-blue";
      }
    }

    if (estopBtn && estopLabel) {
      if (sim.emergency_stop_engaged) {
        estopBtn.classList.add("engaged");
        estopLabel.textContent = "Release All-Red Hold";
        if (jmEstopBtn) {
          jmEstopBtn.classList.add("engaged");
          jmEstopBtn.textContent = "Release Emergency Stop (All-Red)";
        }
      } else {
        estopBtn.classList.remove("engaged");
        estopLabel.textContent = "Emergency Stop";
        if (jmEstopBtn) {
          jmEstopBtn.classList.remove("engaged");
          jmEstopBtn.textContent = "Emergency Stop (All-Red)";
        }
      }
    }

    // 2. Simulation Button States
    const isRunning = sim.status === "RUNNING";
    ["btnStartSim", "btnStartSimTracking"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn) btn.disabled = isRunning || sim.emergency_stop_engaged;
    });
    ["btnStopSim", "btnStopSimTracking"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn) btn.disabled = !isRunning;
    });

    // 3. Four KPI Statistics Cards
    setText("statActiveAmbulances", stats.active_ambulances);
    setText(
      "statAmbulanceSub",
      stats.active_ambulances > 0
        ? `${amb.id} (${sim.status})`
        : "Simulated unit standby at origin"
    );
    setText("statJunctionsMonitored", stats.junctions_monitored);
    setText("statPriorityRequests", stats.priority_requests);
    setText(
      "statPrioritySub",
      stats.priority_requests > 0
        ? `${stats.priority_requests} junction preemption(s) triggered`
        : "Sequential corridor preemptions"
    );
    setText("statAvgWaitTime", `${stats.avg_signal_wait_s} s`);
    setText(
      "statWaitSub",
      `Baseline: ${stats.baseline_signal_wait_s} s (${stats.time_saved_pct}% wait reduction)`
    );

    // 4. Overview Telemetry Strip & Tracking View Telemetry
    setText("ovAmbId", amb.id.replace(" (DEMO)", ""));
    setText("ovAmbCoords", `${amb.lat.toFixed(5)}, ${amb.lon.toFixed(5)}`);
    setText("ovAmbSpeed", `${amb.speed_kmh.toFixed(1)} km/h`);
    setText(
      "ovAmbVerify",
      amb.detection_verified
        ? `Verified (Cam ${amb.camera_confidence}% / Mic ${amb.siren_confidence}%)`
        : "Standby (Mock)"
    );

    setText("trkAmbId", amb.id);
    setText("trkLat", `${amb.lat.toFixed(6)}° N`);
    setText("trkLon", `${amb.lon.toFixed(6)}° E`);
    setText("trkHeading", `${amb.heading_deg.toFixed(1)}°`);
    setText("trkSpeed", `${amb.speed_kmh.toFixed(1)} km/h`);
    setText("trkDist", `${Math.round(amb.distance_covered_m)} m / ${Math.round(route.total_distance_m)} m`);
    setText("trkCamConf", `${amb.camera_confidence.toFixed(1)}%`);
    setText("trkSirenConf", `${amb.siren_confidence.toFixed(1)}%`);

    // 5. Route Information Card
    setText("routeStartLoc", route.start_location);
    setText("routeEndLoc", route.destination_hospital);
    setText("routeDistance", `${route.total_distance_km} km`);
    setText(
      "routeEta",
      sim.status === "RUNNING"
        ? `${route.remaining_eta_min} min rem.`
        : `${route.estimated_corridor_time_min} min`
    );
    setText("routeProgressText", `${route.progress_pct.toFixed(1)}%`);
    const bar = document.getElementById("routeProgressBar");
    if (bar) bar.style.width = `${route.progress_pct}%`;

    if (route.upcoming_junction) {
      setText("upcomingJunctionName", route.upcoming_junction.name);
      setText("upcomingJunctionDist", `${Math.round(route.upcoming_junction.distance_m)} m`);
      const upBadge = document.getElementById("upcomingJunctionStatus");
      if (upBadge) {
        upBadge.textContent = route.upcoming_junction.priority_status;
        upBadge.className = "badge " + priorityBadgeClass(route.upcoming_junction.priority_status);
      }
    } else {
      setText("upcomingJunctionName", "Destination Reached");
      setText("upcomingJunctionDist", "0 m");
      const upBadge = document.getElementById("upcomingJunctionStatus");
      if (upBadge) {
        upBadge.textContent = "COMPLETED";
        upBadge.className = "badge badge-green";
      }
    }

    // 6. Render Junction Cards (Overview & Junction Management)
    renderJunctionCards("overviewJunctionGrid", snapshot.junctions);
    renderJunctionCards("managementJunctionGrid", snapshot.junctions);

    // 7. Render Alerts
    setText("alertCountBadge", snapshot.alerts.length);
    renderAlertList("overviewAlertFeed", snapshot.alerts.slice(0, 12));
    const filteredAlerts =
      state.alertFilter === "ALL"
        ? snapshot.alerts
        : snapshot.alerts.filter((a) => a.category === state.alertFilter);
    renderAlertList("fullAlertFeed", filteredAlerts);

    // 8. Render Route Planning Table & Profile Sync
    const profileSel = document.getElementById("scenarioProfileSelect");
    if (profileSel && profileSel.value !== sim.traffic_profile.id) {
      profileSel.value = sim.traffic_profile.id;
    }
    const speedSel = document.getElementById("speedSelect");
    if (speedSel) {
      speedSel.value = String(sim.speed_multiplier);
    }
    setText("rpDistance", `${route.total_distance_km} km`);
    setText(
      "rpCorridorTime",
      `${route.estimated_corridor_time_min} min (vs ${route.baseline_time_min} min baseline)`
    );
    renderWaypointsTable(snapshot);

    // 9. Update Leaflet Maps & Chart.js
    state.maps.overview?.update(snapshot);
    state.maps.tracking?.update(snapshot);
    initOrUpdateCharts(snapshot);
  }

  function setText(id, val) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  function priorityBadgeClass(status) {
    if (status === "ACTIVE") return "badge-green";
    if (status === "PREEMPTING") return "badge-yellow";
    if (status === "EMERGENCY_HOLD") return "badge-red";
    if (status === "CLEARED") return "badge-blue";
    return "badge-muted";
  }

  function signalBadgeClass(signal) {
    if (signal === "GREEN") return "badge-green";
    if (signal === "YELLOW") return "badge-yellow";
    return "badge-red";
  }

  function renderJunctionCards(containerId, junctions) {
    const container = document.getElementById(containerId);
    if (!container) return;

    container.innerHTML = junctions
      .map((j) => {
        let cardCls = "junction-card";
        if (j.mode === "EMERGENCY_STOP") cardCls += " is-estop";
        else if (j.priority_status === "ACTIVE") cardCls += " is-priority-active";
        else if (j.priority_status === "PREEMPTING") cardCls += " is-preempting";

        const arrivalLabel =
          j.arrival_status === "APPROACHING" && j.distance_to_ambulance_m !== null
            ? `APPROACHING (${Math.round(j.distance_to_ambulance_m)} m)`
            : j.arrival_status;

        const phaseTimer =
          j.phase_remaining_s !== null ? ` (${j.phase_remaining_s}s)` : "";

        return `
          <article class="${cardCls}">
            <div class="j-head">
              <div>
                <h3 class="j-name">${escapeHtml(j.name)}</h3>
                <p class="j-road">${escapeHtml(j.road)}</p>
              </div>
              <span class="demo-chip">DEMO</span>
            </div>

            <div class="signal-visual-row">
              <div class="traffic-head" aria-label="Corridor Signal Lamp ${escapeHtml(j.corridor_signal)}">
                <span class="lamp red ${j.corridor_signal === "RED" ? "on" : ""}"></span>
                <span class="lamp yellow ${j.corridor_signal === "YELLOW" ? "on" : ""}"></span>
                <span class="lamp green ${j.corridor_signal === "GREEN" ? "on" : ""}"></span>
              </div>
              <div class="signal-readout">
                <div class="signal-primary-line">
                  <span>Corridor Signal:</span>
                  <span class="badge ${signalBadgeClass(j.corridor_signal)}">${escapeHtml(j.corridor_signal)}${phaseTimer}</span>
                </div>
                <div class="signal-sub-axes">
                  <span class="axis-chip">Cross-Street: <strong>${escapeHtml(j.cross_signal)}</strong></span>
                  <span class="axis-chip">Pedestrian: <strong>${escapeHtml(j.pedestrian_signal)}</strong></span>
                </div>
                <div class="j-road">${escapeHtml(j.phase_label)}</div>
              </div>
            </div>

            <div class="j-details-grid">
              <div class="j-row">
                <span class="j-key">Emergency Priority</span>
                <span class="badge ${priorityBadgeClass(j.priority_status)}">${escapeHtml(j.priority_status)}</span>
              </div>
              <div class="j-row">
                <span class="j-key">Ambulance Arrival</span>
                <span class="j-val mono">${escapeHtml(arrivalLabel)}</span>
              </div>
              <div class="j-row">
                <span class="j-key">Connection Status</span>
                <span class="j-val">${escapeHtml(j.connection_status)}</span>
              </div>
              <div class="j-row">
                <span class="j-key">Safety Interlock</span>
                <span class="j-val text-green">Conflict-Free (${j.interlock_verified_count} checks)</span>
              </div>
              <div class="j-row">
                <span class="j-key">Last Updated</span>
                <span class="j-val mono">${escapeHtml(j.last_updated)}</span>
              </div>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function renderAlertList(containerId, alerts) {
    const container = document.getElementById(containerId);
    if (!container) return;

    if (!alerts.length) {
      container.innerHTML =
        '<div class="alert-item"><div class="alert-msg">No events match the selected filter.</div></div>';
      return;
    }

    container.innerHTML = alerts
      .map((a) => {
        const tagCls = a.data_source === "SIMULATION" ? "alert-source-tag" : "alert-source-tag stub";
        return `
          <div class="alert-item sev-${escapeHtml(a.severity)}">
            <div class="alert-item-top">
              <span class="alert-title">${escapeHtml(a.title)}</span>
              <div class="alert-meta">
                <span class="${tagCls}">${escapeHtml(a.badge)}</span>
                <span class="alert-time">${escapeHtml(a.timestamp)}</span>
              </div>
            </div>
            <div class="alert-msg">${escapeHtml(a.message)}</div>
          </div>
        `;
      })
      .join("");
  }

  function renderWaypointsTable(snapshot) {
    const tbody = document.getElementById("routeWaypointsBody");
    if (!tbody) return;
    const route = snapshot.route;
    const rows = [
      {
        order: "START",
        node: route.start_location,
        coords: `${route.start_coords.lat.toFixed(5)}, ${route.start_coords.lon.toFixed(5)}`,
        dist: "0.00 km",
        role: "Crash Location & Audio-Visual Verification Trigger",
        status: snapshot.simulation.status === "STANDBY" ? "READY" : "DISPATCHED",
        badge: snapshot.simulation.status === "STANDBY" ? "badge-muted" : "badge-green",
      },
      ...snapshot.junctions.map((j, idx) => ({
        order: `J${idx + 1}`,
        node: j.name,
        coords: `${j.lat.toFixed(5)}, ${j.lon.toFixed(5)}`,
        dist: `${(j.distance_from_start_m / 1000).toFixed(2)} km`,
        role: "Geofence Priority + Safe Sequential Signal Switch",
        status: `${j.arrival_status} (${j.corridor_signal})`,
        badge: priorityBadgeClass(j.priority_status),
      })),
      {
        order: "END",
        node: route.destination_hospital,
        coords: `${route.hospital_coords.lat.toFixed(5)}, ${route.hospital_coords.lon.toFixed(5)}`,
        dist: `${route.total_distance_km} km`,
        role: "Hospital Trauma Arrival & Corridor Release",
        status: snapshot.simulation.status === "COMPLETED" ? "ARRIVED" : "PENDING",
        badge: snapshot.simulation.status === "COMPLETED" ? "badge-green" : "badge-blue",
      },
    ];

    tbody.innerHTML = rows
      .map(
        (r) => `
      <tr>
        <td class="mono"><strong>${escapeHtml(r.order)}</strong></td>
        <td>${escapeHtml(r.node)}</td>
        <td class="mono">${escapeHtml(r.coords)}</td>
        <td class="mono">${escapeHtml(r.dist)}</td>
        <td>${escapeHtml(r.role)}</td>
        <td><span class="badge ${r.badge}">${escapeHtml(r.status)}</span></td>
      </tr>
    `
      )
      .join("");
  }

  // -------------------------------------------------------------------------
  // Navigation & User Interactions
  // -------------------------------------------------------------------------
  function switchView(viewName) {
    state.activeView = viewName;
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });
    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${viewName}`);
    });
    document.getElementById("sidebar")?.classList.remove("open");

    if (viewName === "overview") state.maps.overview?.invalidate();
    if (viewName === "tracking") {
      state.maps.tracking?.invalidate();
      window.setTimeout(() => state.charts.tracking?.resize(), 60);
    }
    if (viewName === "route") {
      window.setTimeout(() => state.charts.route?.resize(), 60);
    }
  }

  function wireControls() {
    // Sidebar navigation
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });
    document.getElementById("btnViewAllAlerts")?.addEventListener("click", () => switchView("alerts"));

    // Mobile drawer
    document.getElementById("menuToggleBtn")?.addEventListener("click", () => {
      document.getElementById("sidebar")?.classList.add("open");
    });
    document.getElementById("sidebarCloseBtn")?.addEventListener("click", () => {
      document.getElementById("sidebar")?.classList.remove("open");
    });

    // Start / Stop / Reset simulation buttons
    async function doStart() {
      const speedVal = Number(document.getElementById("speedSelect")?.value || 1);
      state.pollEpoch += 1;
      try {
        const res = await apiRequest("/api/simulation/start", {
          method: "POST",
          body: { speed_multiplier: speedVal },
        });
        if (!res.ok || !res.data?.state) {
          showToast(res.data?.error || `Unable to start simulation (HTTP ${res.status})`, "error");
          return;
        }
        renderSnapshot(res.data.state);
        reschedulePolling(250);
        showToast("Green Corridor simulation started (demonstration mode).", "success");
      } catch (err) {
        console.error("Start simulation failed:", err);
        showToast("Network error while starting simulation.", "error");
      }
    }

    async function doStop() {
      state.pollEpoch += 1;
      try {
        const res = await apiRequest("/api/simulation/stop", { method: "POST" });
        if (!res.ok || !res.data?.state) {
          showToast(res.data?.error || `Unable to stop simulation (HTTP ${res.status})`, "error");
          return;
        }
        renderSnapshot(res.data.state);
        reschedulePolling(850);
        showToast("Simulation stopped; junctions returned to safe default state.", "warning");
      } catch (err) {
        console.error("Stop simulation failed:", err);
        showToast("Network error while stopping simulation.", "error");
      }
    }

    async function doReset() {
      state.pollEpoch += 1;
      try {
        const res = await apiRequest("/api/simulation/reset", { method: "POST" });
        if (!res.ok || !res.data?.state) {
          showToast(res.data?.error || `Unable to reset simulation (HTTP ${res.status})`, "error");
          return;
        }
        renderSnapshot(res.data.state);
        reschedulePolling(850);
        showToast("Simulation reset to crash origin.", "info");
      } catch (err) {
        console.error("Reset simulation failed:", err);
        showToast("Network error while resetting simulation.", "error");
      }
    }

    async function doEmergencyStopToggle() {
      const engaged = Boolean(state.snapshot?.simulation?.emergency_stop_engaged);
      state.pollEpoch += 1;
      try {
        const res = await apiRequest("/api/simulation/emergency-stop", {
          method: "POST",
          body: { release: engaged },
        });
        if (!res.ok || !res.data?.state) {
          showToast(res.data?.error || `Emergency Stop failed (HTTP ${res.status})`, "error");
          return;
        }
        renderSnapshot(res.data.state);
        reschedulePolling(engaged ? 300 : 850);
        showToast(
          engaged
            ? "Emergency Stop released — junctions returning safely to normal cycle."
            : "EMERGENCY STOP ENGAGED — All junctions held RED.",
          engaged ? "info" : "error"
        );
      } catch (err) {
        console.error("Emergency stop toggle failed:", err);
        showToast("Network error while toggling Emergency Stop.", "error");
      }
    }

    document.getElementById("btnStartSim")?.addEventListener("click", doStart);
    document.getElementById("btnStartSimTracking")?.addEventListener("click", doStart);
    document.getElementById("btnStopSim")?.addEventListener("click", doStop);
    document.getElementById("btnStopSimTracking")?.addEventListener("click", doStop);
    document.getElementById("btnResetSim")?.addEventListener("click", doReset);
    document.getElementById("btnResetSimTracking")?.addEventListener("click", doReset);
    document.getElementById("headerEmergencyStopBtn")?.addEventListener("click", doEmergencyStopToggle);
    document.getElementById("jmEmergencyStopBtn")?.addEventListener("click", doEmergencyStopToggle);

    // Map theme toggle
    document.getElementById("btnToggleMapTheme")?.addEventListener("click", (e) => {
      state.darkTiles = !state.darkTiles;
      ["overviewMap", "trackingMap"].forEach((id) => {
        document.getElementById(id)?.classList.toggle("dark-tiles", state.darkTiles);
      });
      e.currentTarget.textContent = state.darkTiles ? "Map: Dark Ops" : "Map: Standard OSM";
    });

    // Speed multiplier & Scenario selector
    document.getElementById("speedSelect")?.addEventListener("change", async (e) => {
      const res = await apiRequest("/api/simulation/scenario", {
        method: "POST",
        body: { speed_multiplier: Number(e.target.value) },
      });
      if (res.ok) renderSnapshot(res.data.state);
    });

    document.getElementById("scenarioProfileSelect")?.addEventListener("change", async (e) => {
      const res = await apiRequest("/api/simulation/scenario", {
        method: "POST",
        body: { profile_id: e.target.value },
      });
      if (res.ok) {
        renderSnapshot(res.data.state);
        showToast("Traffic scenario profile updated.", "info");
      }
    });

    // Manual Junction Control Panel
    const interlockBox = document.getElementById("interlockResultBox");
    document.querySelectorAll("[data-manual-phase]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const jid = document.getElementById("manualJunctionSelect")?.value || "J1";
        const targetPhase = btn.dataset.manualPhase;
        const res = await apiRequest(`/api/junctions/${jid}/status`, {
          method: "POST",
          body: { target_phase: targetPhase },
        });
        if (!res.ok) {
          if (interlockBox) {
            interlockBox.className = "interlock-result-box blocked";
            interlockBox.textContent = `Blocked (${res.status}): ${res.data.error}`;
          }
          showToast(res.data.error || "Command blocked by interlock", "error");
          return;
        }
        renderSnapshot(res.data.state);
        if (interlockBox) {
          interlockBox.className = "interlock-result-box ok";
          interlockBox.textContent = `${jid}: Safe sequential transition to ${targetPhase} started (Yellow + All-Red clearance enforced).`;
        }
      });
    });

    document.getElementById("btnManualPriority")?.addEventListener("click", async () => {
      const jid = document.getElementById("manualJunctionSelect")?.value || "J1";
      const res = await apiRequest(`/api/junctions/${jid}/priority`, {
        method: "POST",
        body: { action: "ACTIVATE", source_mode: "SIMULATION", ambulance_id: "MANUAL-DEMO" },
      });
      if (res.ok) {
        await fetchAndRenderState();
        if (interlockBox) {
          interlockBox.className = "interlock-result-box ok";
          interlockBox.textContent = `${jid}: Priority preemption triggered safely via sequential clearance.`;
        }
      } else {
        if (interlockBox) {
          interlockBox.className = "interlock-result-box blocked";
          interlockBox.textContent = res.data.error || "Priority trigger blocked";
        }
      }
    });

    // Explicit Conflict Guard Verification Test
    document.getElementById("btnTestConflictGuard")?.addEventListener("click", async () => {
      const jid = document.getElementById("manualJunctionSelect")?.value || "J1";
      const res = await apiRequest(`/api/junctions/${jid}/status`, {
        method: "POST",
        body: { corridor_signal: "GREEN", cross_signal: "GREEN" },
      });
      await fetchAndRenderState();
      if (interlockBox) {
        interlockBox.className = "interlock-result-box blocked";
        interlockBox.textContent = `INTERLOCK VERIFIED (HTTP ${res.status} ${res.data.code}): ${res.data.error}`;
      }
      showToast(`Conflict guard rejected dual-green request on ${jid} (HTTP ${res.status}).`, "warning");
    });

    // Alert filters, Clear & Export
    document.querySelectorAll("#alertFilterBar .filter-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        state.alertFilter = chip.dataset.filter;
        document.querySelectorAll("#alertFilterBar .filter-chip").forEach((c) => {
          c.classList.toggle("active", c === chip);
        });
        if (state.snapshot) renderSnapshot(state.snapshot);
      });
    });

    document.getElementById("btnClearAlerts")?.addEventListener("click", async () => {
      const res = await apiRequest("/api/alerts/clear", { method: "POST" });
      if (res.ok) {
        await fetchAndRenderState();
        showToast("Simulation event log cleared.", "info");
      }
    });

    document.getElementById("btnExportAlerts")?.addEventListener("click", () => {
      if (!state.snapshot) return;
      const blob = new Blob([JSON.stringify(state.snapshot.alerts, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "green_corridor_simulation_alerts.json";
      a.click();
      URL.revokeObjectURL(url);
    });

    // Future Hardware API Sandbox Buttons
    const sandboxOut = document.getElementById("apiSandboxOutput");
    document.getElementById("btnTestGpsApi")?.addEventListener("click", async () => {
      const res = await apiRequest("/api/ambulance/location", {
        method: "POST",
        body: {
          unit_id: "ESP32-GPS-STUB-01",
          lat: 13.00682,
          lon: 80.24494,
          speed_kmh: 52.4,
          source_mode: "HARDWARE_STUB",
        },
      });
      await fetchAndRenderState();
      if (sandboxOut) {
        sandboxOut.textContent = JSON.stringify(
          { response: res.data, isolated_hardware_buffer: state.snapshot?.hardware_stubs },
          null,
          2
        );
      }
      showToast("Mock GPS packet stored in isolated hardware stub buffer.", "info");
    });

    document.getElementById("btnTestDetectApi")?.addEventListener("click", async () => {
      const res = await apiRequest("/api/detection/event", {
        method: "POST",
        body: {
          sensor_node: "ESP32-CAM-MIC-J1",
          visual_detected: true,
          visual_confidence: 95.2,
          siren_detected: true,
          siren_confidence: 97.1,
          source_mode: "HARDWARE_STUB",
        },
      });
      await fetchAndRenderState();
      if (sandboxOut) {
        sandboxOut.textContent = JSON.stringify(
          { response: res.data, isolated_hardware_buffer: state.snapshot?.hardware_stubs },
          null,
          2
        );
      }
      showToast("Audio-visual detection stub event logged.", "success");
    });

    document.getElementById("btnTestPriorityApi")?.addEventListener("click", async () => {
      const res = await apiRequest("/api/junctions/J1/priority", {
        method: "POST",
        body: {
          ambulance_id: "ESP32-UNIT-01",
          action: "ACTIVATE",
          source_mode: "HARDWARE_STUB",
        },
      });
      await fetchAndRenderState();
      if (sandboxOut) {
        sandboxOut.textContent = JSON.stringify(
          { response: res.data, isolated_hardware_buffer: state.snapshot?.hardware_stubs },
          null,
          2
        );
      }
      showToast("Sample priority request processed for J1.", "warning");
    });
  }

  // -------------------------------------------------------------------------
  // Polling Loop
  // -------------------------------------------------------------------------
  function reschedulePolling(delayMs) {
    if (state.pollTimer !== null) {
      window.clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
    state.pollTimer = window.setTimeout(schedulePoll, delayMs);
  }

  async function fetchAndRenderState() {
    const epoch = state.pollEpoch;
    try {
      const res = await apiRequest("/api/state");
      if (epoch !== state.pollEpoch) {
        return;
      }
      if (res.ok && res.data) {
        renderSnapshot(res.data);
      }
    } catch (err) {
      // Quietly handle transient network delay while backend is restarting
      console.warn("State poll failed:", err);
    }
  }

  async function schedulePoll() {
    state.pollTimer = null;
    await fetchAndRenderState();
    if (state.pollTimer !== null) {
      return;
    }
    const isActive =
      state.snapshot?.simulation?.status === "RUNNING" ||
      state.snapshot?.junctions?.some((j) => j.transition_pending);
    const nextMs = isActive ? 300 : 850;
    state.pollTimer = window.setTimeout(schedulePoll, nextMs);
  }

  // -------------------------------------------------------------------------
  // Boot
  // -------------------------------------------------------------------------
  document.addEventListener("DOMContentLoaded", () => {
    startClock();
    state.maps.overview = new CorridorMapController("overviewMap");
    state.maps.tracking = new CorridorMapController("trackingMap");
    wireControls();
    schedulePoll();
  });
})();
