/* CampusTrace — The Lost & Found Detective Frontend Application */

const app = (() => {
  const state = {
    tab: "dashboard",
    zones: [],
    items: [],
    matches: [],
    notifications: [],
    agentLogs: [],
    stats: {},
    geminiConfigured: false,
    demoMode: false,
    demoPresets: [],
    selectedMatchId: null,
    showProofImage: true,
    caseFilter: "all",
    caseSearch: "",
    modalImageData: "",
    modalImagePath: "",
    selectedZoneName: "",
    customLat: null,
    customLng: null,
    dashMap: null,
    modalMap: null,
  };

  const esc = (str) =>
    String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const fmtTime = (iso) => {
    if (!iso) return "—";
    const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  };

  // Server stores UTC; <input type="datetime-local"> is local time.
  const utcToLocalInput = (s) => {
    const d = new Date(String(s).endsWith("Z") ? s : s + "Z");
    d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
    return d.toISOString().slice(0, 16);
  };
  const localInputToUtc = (v) => new Date(v).toISOString().slice(0, 16);

  function toast(msg, kind = "info") {
    const stack = document.getElementById("toast-stack");
    const el = document.createElement("div");
    el.className = "toast";
    const borderMap = { success: "#10b981", warning: "#f59e0b", error: "#fb7185", info: "#38bdf8" };
    el.style.borderColor = borderMap[kind] || borderMap.info;
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }

  async function refresh(keepMatchSelection = true) {
    const data = await api("/api/bootstrap");
    state.zones = data.zones || [];
    state.items = data.items || [];
    state.matches = data.matches || [];
    state.notifications = data.notifications || [];
    state.agentLogs = data.agent_logs || [];
    state.stats = data.stats || {};
    state.geminiConfigured = !!data.gemini_configured;
    state.demoPresets = data.demo_presets || [];
    state.demoMode = !!data.demo_mode;

    if (!keepMatchSelection || !state.matches.some((m) => m.id === state.selectedMatchId)) {
      state.selectedMatchId = state.matches[0]?.id || null;
    }

    updateTopbar();
    render();
  }

  function updateTopbar() {
    const badge = document.getElementById("notif-badge");
    const unread = state.stats.unread_notifications || 0;
    if (unread > 0) {
      badge.textContent = unread;
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }
    const eng = document.getElementById("engine-status");
    eng.innerHTML = `<span class="dot-online"></span><span>${
      state.geminiConfigured
        ? "OpenCV + NLP + Gemini Multimodal Active"
        : "OpenCV + NLP + Spatio-Temporal Engine Active"
    }</span>`;
  }

  function navigate(tab, matchId = null) {
    state.tab = tab;
    if (matchId) state.selectedMatchId = matchId;
    document.querySelectorAll(".nav-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    if (tab === "notifications" && (state.stats.unread_notifications || 0) > 0) {
      api("/api/notifications/read", { method: "POST" }).then(() => {
        state.stats.unread_notifications = 0;
        updateTopbar();
      });
    }
    render();
  }

  function statusBadge(status) {
    const s = (status || "OPEN").toLowerCase();
    const map = {
      open: ["badge-open", "Open"],
      potential_match: ["badge-match", "Potential Match"],
      candidate: ["badge-match", "Candidate"],
      verification_active: ["badge-verification_active", "Verifying Owner"],
      verified: ["badge-verified", "Verified"],
      recovered: ["badge-recovered", "Recovered"],
      rejected: ["badge-rejected", "Blocked / Rejected"],
    };
    const [cls, label] = map[s] || ["badge-open", status];
    return `<span class="status-badge ${cls}">${esc(label)}</span>`;
  }

  function renderGeoMapSVG(clickableZones = false) {
    const width = 960;
    const height = 520;
    const zoneByName = {};
    state.zones.forEach((z) => { zoneByName[z.name] = z; });

    // Aurora University & NIAT Campus paths
    const paths = [
      ["Campus Gate A", "Aurora Block B Canteen"],
      ["Aurora Block B Canteen", "Central Library"],
      ["Aurora Block B Canteen", "Student Union Security Desk"],
      ["Central Library", "Student Union Security Desk"],
      ["Student Union Security Desk", "NIAT Innovation Lab"],
      ["Student Union Security Desk", "Main Auditorium"],
    ];

    const linesSvg = paths
      .map(([a, b]) => {
        const za = zoneByName[a];
        const zb = zoneByName[b];
        if (!za || !zb) return "";
        return `<line x1="${za.map_x}" y1="${za.map_y}" x2="${zb.map_x}" y2="${zb.map_y}" stroke="rgba(148,163,184,0.22)" stroke-width="2" stroke-dasharray="5 5" />`;
      })
      .join("");

    // Match arcs
    const matchArcsSvg = !clickableZones
      ? state.matches
          .map((m) => {
            const zl = zoneByName[m.lost_item?.location_name];
            const zf = zoneByName[m.found_item?.location_name];
            if (!zl || !zf) return "";
            const x1 = zl.map_x - 10;
            const y1 = zl.map_y - 6;
            const x2 = zf.map_x + 10;
            const y2 = zf.map_y + 6;
            const mx = (x1 + x2) / 2;
            const my = (y1 + y2) / 2 - 48;
            const pct = Math.round(m.overall_score * 100);
            const color = m.status === "VERIFIED" || m.status === "RECOVERED" ? "#10b981" : "#38bdf8";
            return `
              <g style="cursor:pointer" onclick="app.navigate('workbench', '${esc(m.id)}')">
                <path d="M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}" fill="none" stroke="${color}" stroke-width="2.6" stroke-dasharray="7 4" opacity="0.9" />
                <rect x="${mx - 22}" y="${my + 10}" width="44" height="20" rx="10" fill="#0b1222" stroke="${color}" stroke-width="1.2" />
                <text x="${mx}" y="${my + 24}" text-anchor="middle" fill="${color}" font-size="11" font-weight="700">${pct}%</text>
              </g>
            `;
          })
          .join("")
      : "";

    const zonesSvg = state.zones
      .map((z) => {
        const lostHere = state.items.filter((i) => i.location_name === z.name && i.report_type === "lost" && i.status !== "RECOVERED").length;
        const foundHere = state.items.filter((i) => i.location_name === z.name && i.report_type === "found" && i.status !== "RECOVERED").length;
        const isSelected = clickableZones && state.selectedZoneName === z.name;
        const nodeColor = isSelected ? "#38bdf8" : z.type === "hub" ? "#10b981" : "#64748b";
        const clickHandler = clickableZones ? `onclick="app.pickZoneOnMap('${esc(z.name)}')"` : "";
        return `
          <g style="cursor:${clickableZones ? "pointer" : "default"}" ${clickHandler}>
            <circle cx="${z.map_x}" cy="${z.map_y}" r="${isSelected ? 18 : 13}" fill="rgba(15,23,42,0.9)" stroke="${nodeColor}" stroke-width="${isSelected ? 3 : 2}" />
            <circle cx="${z.map_x}" cy="${z.map_y}" r="5" fill="${nodeColor}" />
            <text x="${z.map_x}" y="${z.map_y + 28}" text-anchor="middle" fill="#cbd5e1" font-size="12" font-weight="600">${esc(z.short)}</text>
            ${
              !clickableZones && lostHere > 0
                ? `<circle cx="${z.map_x - 16}" cy="${z.map_y - 12}" r="9" fill="#fb7185" /><text x="${z.map_x - 16}" y="${z.map_y - 8}" text-anchor="middle" fill="#fff" font-size="10" font-weight="800">${lostHere}</text>`
                : ""
            }
            ${
              !clickableZones && foundHere > 0
                ? `<circle cx="${z.map_x + 16}" cy="${z.map_y - 12}" r="9" fill="#38bdf8" /><text x="${z.map_x + 16}" y="${z.map_y - 8}" text-anchor="middle" fill="#07101d" font-size="10" font-weight="800">${foundHere}</text>`
                : ""
            }
          </g>
        `;
      })
      .join("");

    return `
      <svg viewBox="0 0 ${width} ${height}" class="map-svg">
        <defs>
          <pattern id="mapgrid" width="40" height="40" patternUnits="userSpaceOnUse">
            <path d="M 40 0 L 0 0 0 40" fill="none" stroke="rgba(56,189,248,0.06)" stroke-width="1"/>
          </pattern>
        </defs>
        <rect width="${width}" height="${height}" fill="url(#mapgrid)" />
        ${linesSvg}
        ${matchArcsSvg}
        ${zonesSvg}
      </svg>
    `;
  }

  function renderDashboard() {
    const s = state.stats;
    return `
      <section class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Active Evidence Cases</div>
          <div class="kpi-value">${s.total_items || 0}</div>
          <div class="kpi-sub">${s.total_lost || 0} Lost • ${s.total_found || 0} Found</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Autonomous Matches</div>
          <div class="kpi-value" style="color:var(--cyan)">${s.active_matches || 0}</div>
          <div class="kpi-sub">Cross-modal AI linked</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Verified &amp; Recovered</div>
          <div class="kpi-value" style="color:var(--emerald)">${s.verified_cases || 0}</div>
          <div class="kpi-sub">${s.recovered_cases || 0} Handover(s) Completed • ${Math.max(0, (s.verified_cases || 0) - (s.recovered_cases || 0))} Awaiting Pickup</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Avg Match Confidence</div>
          <div class="kpi-value" style="color:var(--indigo)">${s.avg_match_confidence || 0}%</div>
          <div class="kpi-sub">CV + NLP + Geo + Time Fusion</div>
        </div>
      </section>

      <section class="dash-grid">
        <div class="card">
          <div class="card-header">
            <div class="card-title">🗺️ Spatio-Temporal Evidence Map</div>
            <span class="muted">Click any confidence arc to investigate</span>
          </div>
          <div class="map-shell"><div id="dash-leaflet-map"></div></div>
          <div class="map-legend">
            <span class="legend-item"><span class="legend-dot" style="background:#fb7185"></span> Lost Report Count</span>
            <span class="legend-item"><span class="legend-dot" style="background:#38bdf8"></span> Found Report Count</span>
            <span class="legend-item"><span class="legend-dot" style="background:#10b981"></span> Safe Handoff Hub / Verified Match</span>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <div class="card-title">🤖 Live Autonomous Agent Trace</div>
            <span class="muted">${state.agentLogs.length} events</span>
          </div>
          <div class="agent-feed">
            ${state.agentLogs
              .slice(0, 18)
              .map(
                (log) => `
                <div class="agent-log-item sev-${esc(log.severity)}">
                  <div class="log-head">
                    <span class="log-agent">${esc(log.agent_name)}</span>
                    <span>${fmtTime(log.created_at)}</span>
                  </div>
                  <div><strong>${esc(log.step_label)}:</strong> ${esc(log.action_summary)}</div>
                </div>
              `
              )
              .join("")}
          </div>
        </div>
      </section>

      <section>
        <div class="card-header">
          <div class="card-title">🔎 Autonomous Match Candidates (${state.matches.length})</div>
          <button class="btn btn-ghost btn-sm" onclick="app.navigate('workbench')">Open Investigation Workbench →</button>
        </div>
        <div class="matches-grid">
          ${
            state.matches.length
              ? state.matches.map((m) => renderMatchCard(m)).join("")
              : `<div class="card muted">No matches yet. Submit a Lost or Found report, or click Run AI Sweep!</div>`
          }
        </div>
      </section>
    `;
  }

  function renderMatchCard(m) {
    const pct = Math.round(m.overall_score * 100);
    const l = m.lost_item || {};
    const f = m.found_item || {};
    return `
      <div class="match-card" onclick="app.navigate('workbench', '${esc(m.id)}')">
        <div class="card-header" style="margin-bottom:6px">
          ${statusBadge(m.status)}
          <span class="score-pill">${pct}% Match</span>
        </div>
        <div class="match-pair-row">
          <div class="mini-item">
            <img src="${esc(l.image_path || "")}" alt="Lost" onerror="this.style.opacity=0.2" />
            <div style="min-width:0">
              <div class="mini-item-meta" style="color:#fda4af">LOST</div>
              <div class="mini-item-title">${esc(l.title)}</div>
              <div class="mini-item-meta">${esc(l.location_name)}</div>
            </div>
          </div>
          <div style="color:var(--cyan);font-weight:800">↔</div>
          <div class="mini-item">
            <img src="${esc(f.image_path || "")}" alt="Found" onerror="this.style.opacity=0.2" />
            <div style="min-width:0">
              <div class="mini-item-meta" style="color:#7dd3fc">FOUND</div>
              <div class="mini-item-title">${esc(f.title)}</div>
              <div class="mini-item-meta">${esc(f.location_name)}</div>
            </div>
          </div>
        </div>
        <div class="signal-mini-bars">
          ${[
            ["Visual", m.image_score, "#38bdf8"],
            ["Text", m.text_score, "#818cf8"],
            ["Geo", m.geo_score, "#10b981"],
            ["Time", m.time_score, "#f59e0b"],
          ]
            .map(
              ([lbl, val, col]) => `
            <div class="sig-mini">
              <div style="display:flex;justify-content:space-between"><span>${lbl}</span><span>${Math.round(val * 100)}%</span></div>
              <div class="sig-track"><div class="sig-fill" style="width:${Math.round(val * 100)}%;background:${col}"></div></div>
            </div>
          `
            )
            .join("")}
        </div>
      </div>
    `;
  }

  function renderCasesBoard() {
    const filtered = state.items.filter((it) => {
      if (state.caseFilter === "lost" && it.report_type !== "lost") return false;
      if (state.caseFilter === "found" && it.report_type !== "found") return false;
      if (state.caseFilter === "open" && it.status !== "OPEN") return false;
      if (state.caseSearch) {
        const q = state.caseSearch.toLowerCase();
        const hay = `${it.title} ${it.description} ${it.location_name} ${it.category}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    return `
      <div class="filter-bar">
        ${[
          ["all", "All Cases"],
          ["lost", "Lost Items"],
          ["found", "Found Items"],
          ["open", "Unmatched / Open"],
        ]
          .map(
            ([k, lbl]) => `
          <button class="btn btn-sm ${state.caseFilter === k ? "btn-primary" : "btn-ghost"}" onclick="app.setCaseFilter('${k}')">${lbl}</button>
        `
          )
          .join("")}
        <input type="text" placeholder="Search title, location, brand..." value="${esc(state.caseSearch)}" oninput="app.setCaseSearch(this.value)" />
      </div>

      <div class="cases-grid">
        ${filtered
          .map((it) => {
            const colors = (it.extracted_features?.dominant_colors || []).slice(0, 3);
            const kws = (it.extracted_features?.entities?.keywords || []).slice(0, 4);
            const relatedMatch = state.matches.find(
              (m) => m.lost_item_id === it.id || m.found_item_id === it.id
            );
            return `
              <div class="case-card">
                <div class="case-img-wrap">
                  ${
                    it.image_path
                      ? `<img src="${esc(it.image_path)}" alt="${esc(it.title)}" />`
                      : `<div style="height:100%;display:grid;place-items:center;color:var(--text-muted)">No Photo Provided</div>`
                  }
                  <div class="case-type-pin">
                    <span class="status-badge ${it.report_type === "lost" ? "badge-lost" : "badge-found"}">${it.report_type}</span>
                  </div>
                  ${
                    it.has_vault_secrets
                      ? `<div class="case-vault-pin">🔒 Vault Clues Sealed</div>`
                      : ""
                  }
                </div>
                <div class="case-body">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                    <span class="muted" style="font-size:0.75rem">${esc(it.category)}</span>
                    ${statusBadge(it.status)}
                  </div>
                  <div class="case-title">${esc(it.title)}</div>
                  <div class="case-desc">${esc(it.description)}</div>
                  <div class="muted" style="font-size:0.77rem">📍 ${esc(it.location_name)} • 🕒 ${fmtTime(it.event_time)}</div>
                  ${
                    colors.length
                      ? `<div class="swatch-row"><span>CV Palette:</span>${colors
                          .map((c) => `<span class="swatch-dot" style="background:${esc(c.hex)}" title="${esc(c.name)}"></span>`)
                          .join("")}</div>`
                      : ""
                  }
                  <div class="tag-row">${kws.map((k) => `<span class="tag-chip">#${esc(k)}</span>`).join("")}</div>
                  ${
                    relatedMatch
                      ? `<button class="btn btn-sm btn-ghost mt-8" onclick="app.navigate('workbench', '${esc(relatedMatch.id)}')">Inspect Match (${Math.round(relatedMatch.overall_score * 100)}%) →</button>`
                      : ""
                  }
                </div>
              </div>
            `;
          })
          .join("")}
      </div>
    `;
  }

  function generateQrSvg(seedText) {
    // Deterministic 21x21 QR-like visual matrix from seedText
    let h = 2166136261;
    for (let i = 0; i < seedText.length; i++) {
      h ^= seedText.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    const n = 21;
    let rects = "";
    const isFinder = (r, c) =>
      (r < 7 && c < 7) || (r < 7 && c >= n - 7) || (r >= n - 7 && c < 7);

    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        let on = false;
        if (isFinder(r, c)) {
          const lr = r >= n - 7 ? r - (n - 7) : r;
          const lc = c >= n - 7 ? c - (n - 7) : c;
          on = lr === 0 || lr === 6 || lc === 0 || lc === 6 || (lr >= 2 && lr <= 4 && lc >= 2 && lc <= 4);
        } else {
          h ^= (r * 31 + c * 17) & 0xff;
          h = Math.imul(h, 16777619);
          on = ((h >>> 0) % 10) < 5;
        }
        if (on) {
          rects += `<rect x="${c * 5}" y="${r * 5}" width="5" height="5" fill="#0f172a" />`;
        }
      }
    }
    return `<svg viewBox="0 0 ${n * 5} ${n * 5}" width="104" height="104">${rects}</svg>`;
  }

  function renderWorkbench() {
    if (!state.matches.length) {
      return `<div class="card"><h3>No Active Matches</h3><p class="muted mt-8">Report matching Lost and Found items to launch an investigation.</p></div>`;
    }
    const m = state.matches.find((x) => x.id === state.selectedMatchId) || state.matches[0];
    const l = m.lost_item || {};
    const f = m.found_item || {};
    const sd = m.score_details || {};
    const ver = m.verification || {};
    const overallPct = Math.round(m.overall_score * 100);
    const matchLogs = state.agentLogs.filter(
      (lg) => lg.match_id === m.id || lg.item_id === l.id || lg.item_id === f.id
    );

    const signals = [
      { label: "Visual Similarity (OpenCV)", val: m.image_score, color: "#38bdf8", note: sd.vision?.note || "" },
      { label: "Semantic & Entity NLP", val: m.text_score, color: "#818cf8", note: sd.text?.note || "" },
      { label: "Geospatial Proximity", val: m.geo_score, color: "#10b981", note: sd.geo?.note || "" },
      { label: "Temporal Plausibility", val: m.time_score, color: "#f59e0b", note: sd.time?.note || "" },
    ];

    return `
      <div class="workbench-layout">
        <aside class="card" style="height:fit-content">
          <div class="card-header">
            <div class="card-title">Case Queue (${state.matches.length})</div>
          </div>
          <div class="match-selector-list">
            ${state.matches
              .map(
                (item) => `
              <div class="match-selector-item ${item.id === m.id ? "active" : ""}" onclick="app.selectMatch('${esc(item.id)}')">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
                  ${statusBadge(item.status)}
                  <strong style="color:var(--cyan);font-size:0.84rem">${Math.round(item.overall_score * 100)}%</strong>
                </div>
                <div style="font-size:0.84rem;font-weight:600">${esc(item.lost_item?.title)}</div>
                <div class="muted" style="font-size:0.74rem">↔ ${esc(item.found_item?.title)}</div>
              </div>
            `
              )
              .join("")}
          </div>
        </aside>

        <div style="display:flex;flex-direction:column;gap:16px">
          <!-- Evidence & CV Proof -->
          <div class="card">
            <div class="card-header">
              <div>
                <div class="card-title">🕵️ Match Investigation: ${esc(m.id)} ${statusBadge(m.status)}</div>
                <div class="muted">Overall Multi-Signal Match Confidence: <strong style="color:var(--cyan)">${overallPct}%</strong></div>
              </div>
              ${
                m.proof_image_path
                  ? `<button class="btn btn-sm btn-ghost" onclick="app.toggleProof()">${
                      state.showProofImage ? "Hide OpenCV Proof" : "Show OpenCV Keypoint Proof"
                    }</button>`
                  : ""
              }
            </div>

            ${
              (m.anomaly_flags || []).length
                ? `<div class="vault-box" style="margin-bottom:12px">⚠️ <strong>Agent Anomaly Alert:</strong> ${esc(m.anomaly_flags.join(" | "))}</div>`
                : ""
            }

            ${
              state.showProofImage && m.proof_image_path
                ? `<div style="margin-bottom:14px">
                    <img class="proof-img" src="${esc(m.proof_image_path)}?t=${Date.now()}" alt="OpenCV Forensic Proof" />
                  </div>`
                : ""
            }

            <div class="evidence-split">
              <div class="evidence-box">
                <div style="display:flex;justify-content:space-between;margin-bottom:8px">
                  <span class="status-badge badge-lost">Lost Report</span>
                  <span class="muted">${fmtTime(l.event_time)}</span>
                </div>
                ${l.image_path ? `<img src="${esc(l.image_path)}" alt="Lost Item" />` : ""}
                <div style="font-weight:700">${esc(l.title)}</div>
                <p class="muted mt-8">${esc(l.description)}</p>
                <div class="muted mt-8">📍 ${esc(l.location_name)} (${esc(l.location_detail || "General area")})</div>
                <div class="muted">👤 ${esc(l.reporter_name)} • ${esc(l.reporter_contact)}</div>
              </div>

              <div class="evidence-box">
                <div style="display:flex;justify-content:space-between;margin-bottom:8px">
                  <span class="status-badge badge-found">Found Report</span>
                  <span class="muted">${fmtTime(f.event_time)}</span>
                </div>
                ${f.image_path ? `<img src="${esc(f.image_path)}" alt="Found Item" />` : ""}
                <div style="font-weight:700">${esc(f.title)}</div>
                <p class="muted mt-8">${esc(f.description)}</p>
                <div class="muted mt-8">📍 ${esc(f.location_name)} (${esc(f.location_detail || "General area")})</div>
                <div class="muted">👤 ${esc(f.reporter_name)} • ${esc(f.reporter_contact)}</div>
                ${
                  f.has_vault_secrets
                    ? `<div class="vault-box mt-8" style="padding:7px 10px;font-size:0.76rem">🔒 Detective Vault Clues: <strong>Sealed &amp; Masked</strong> (Used exclusively by Interrogator Agent)</div>`
                    : ""
                }
              </div>
            </div>

            <div class="signal-detail-grid">
              ${signals
                .map(
                  (sig) => `
                <div class="signal-card">
                  <div class="signal-head">
                    <span>${sig.label}</span>
                    <span style="color:${sig.color}">${Math.round(sig.val * 100)}%</span>
                  </div>
                  <div class="progress-bar"><div class="progress-fill" style="width:${Math.round(sig.val * 100)}%;background:${sig.color}"></div></div>
                  <div class="muted" style="font-size:0.78rem">${esc(sig.note)}</div>
                </div>
              `
                )
                .join("")}
            </div>
          </div>

          <!-- Ownership Verification Console -->
          <div class="card">
            <div class="card-header">
              <div>
                <div class="card-title">🔐 Agent 3: Ownership Verification Interrogation</div>
                <div class="muted">${esc(ver.reasoning || "Answer the non-leading questions below to prove ownership.")}</div>
              </div>
              <div style="display:flex;gap:8px;align-items:center">
                ${
                  ver.overall_verdict && ver.overall_verdict !== "PENDING"
                    ? `<span class="score-pill">${ver.confidence}% • ${esc(ver.overall_verdict)}</span>`
                    : ""
                }
                ${
                  ver.overall_verdict === "REJECTED" || ver.overall_verdict === "NEEDS_MORE_INFO"
                    ? `<button class="btn btn-sm btn-ghost" onclick="app.retryVerification('${esc(m.id)}')">Retry Interrogation</button>`
                    : ""
                }
              </div>
            </div>

            ${renderVerificationSection(m, ver)}
          </div>

          <!-- Digital Recovery Pass (if Verified or Recovered) -->
          ${
            ver.overall_verdict === "VERIFIED"
              ? renderRecoveryPassSection(m, ver)
              : ""
          }

          <!-- Agent Timeline -->
          <div class="card">
            <div class="card-header">
              <div class="card-title">📜 Case Agentic Workflow Trace</div>
            </div>
            <div class="agent-feed" style="max-height:240px">
              ${matchLogs
                .map(
                  (lg) => `
                <div class="agent-log-item sev-${esc(lg.severity)}">
                  <div class="log-head">
                    <span class="log-agent">${esc(lg.agent_name)}</span>
                    <span>${fmtTime(lg.created_at)}</span>
                  </div>
                  <div><strong>${esc(lg.step_label)}:</strong> ${esc(lg.action_summary)}</div>
                </div>
              `
                )
                .join("")}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderVerificationSection(m, ver) {
    const qs = ver.questions || [];
    if (!qs.length) return `<p class="muted">No verification questions prepared yet.</p>`;

    const canSubmit = ver.overall_verdict === "PENDING" || ver.overall_verdict === "NEEDS_MORE_INFO";
    const prevAnswers = ver.claimant_answers || [];
    const breakdown = ver.score_breakdown || [];

    return `
      ${
        canSubmit
          ? `
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
          ${state.demoMode ? `<button type="button" class="btn btn-sm btn-found" onclick="app.fillOwnerDemoAnswers('${esc(m.id)}')">✨ Fill Real Owner Answers</button>` : ""}
          ${state.demoMode ? `<button type="button" class="btn btn-sm btn-danger-outline" onclick="app.fillImposterDemoAnswers('${esc(m.id)}')">🎭 Fill Imposter Answers</button>` : ""}
        </div>
        <form onsubmit="app.submitVerification(event, '${esc(m.id)}')">
          ${qs
            .map(
              (q, idx) => `
            <div class="question-card">
              <label>Q${idx + 1}. ${esc(q.question)}</label>
              <input type="text" class="ver-ans-input" data-idx="${idx}" required value="${esc(prevAnswers[idx] || "")}" placeholder="Enter specific identifying detail..." />
            </div>
          `
            )
            .join("")}
          <button type="submit" class="btn btn-primary">Submit Answers to Interrogator Agent</button>
        </form>
      `
          : ""
      }

      ${
        breakdown.length
          ? `<div class="mt-12">
              ${breakdown
                .map(
                  (b, i) => `
                <div class="question-card" style="border-color:${b.score >= 70 ? "rgba(16,185,129,0.4)" : "rgba(251,113,133,0.35)"}">
                  <div style="display:flex;justify-content:space-between;font-size:0.84rem;font-weight:700">
                    <span>Q${i + 1}: ${esc(b.question)}</span>
                    <span style="color:${b.score >= 70 ? "var(--emerald)" : "var(--rose)"}">${b.score}%</span>
                  </div>
                  <div class="mt-8" style="font-size:0.84rem"><strong>Claimant Answer:</strong> "${esc(b.answer)}"</div>
                  <div class="muted mt-8" style="font-size:0.78rem">🤖 ${esc(b.note)}</div>
                </div>
              `
                )
                .join("")}
            </div>`
          : ""
      }
    `;
  }

  function renderRecoveryPassSection(m, ver) {
    const recovered = m.status === "RECOVERED" || (ver.owner_confirmed && ver.finder_confirmed);
    return `
      <div class="card">
        <div class="card-header">
          <div class="card-title">🤝 Agent 4: Safe Recovery &amp; Handoff Pass</div>
          ${recovered ? `<span class="status-badge badge-recovered">Recovery Completed</span>` : `<span class="status-badge badge-verified">Ready for Handoff</span>`}
        </div>
        <div class="recovery-pass">
          <div>
            <div class="muted" style="font-size:0.75rem;text-transform:uppercase;letter-spacing:0.06em">Digital Recovery Pass</div>
            <div class="pass-code">${esc(ver.recovery_code)}</div>
            <div class="mt-8">Pickup Verification PIN: <span class="pin-chip">${esc(ver.pickup_pin)}</span></div>
            <div class="mt-12" style="font-size:0.86rem">
              <div><strong>Safe Handoff Hub:</strong> ${esc(ver.handoff_zone)}</div>
              <div><strong>Scheduled Window:</strong> ${esc(ver.handoff_time)}</div>
            </div>
            <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:14px">
              <button class="btn btn-sm ${ver.owner_confirmed ? "btn-emerald" : "btn-ghost"}" ${ver.owner_confirmed ? "disabled" : ""} onclick="app.confirmHandoff('${esc(m.id)}', 'owner')">
                ${ver.owner_confirmed ? "✓ Owner Confirmed" : "Confirm as Owner"}
              </button>
              <button class="btn btn-sm ${ver.finder_confirmed ? "btn-emerald" : "btn-ghost"}" ${ver.finder_confirmed ? "disabled" : ""} onclick="app.confirmHandoff('${esc(m.id)}', 'finder')">
                ${ver.finder_confirmed ? "✓ Finder / Desk Confirmed" : "Confirm as Finder/Desk"}
              </button>
              ${
                !recovered
                  ? `<button class="btn btn-sm btn-emerald" onclick="app.confirmHandoff('${esc(m.id)}', 'both')">Complete Dual Handover Now</button>`
                  : ""
              }
            </div>
          </div>
          <div class="qr-box" title="Scan at Safe Handoff Hub">
            ${generateQrSvg(`${ver.recovery_code}:${ver.pickup_pin}`)}
          </div>
        </div>
      </div>
    `;
  }

  function renderNotifications() {
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">📬 Autonomous Notification &amp; Dispatch Log</div>
            <div class="muted">Real-time Push, Email, and SMS dispatches orchestrated by the Recovery Coordinator Agent.</div>
          </div>
        </div>
        <div class="notif-list">
          ${
            state.notifications.length
              ? state.notifications
                  .map(
                    (n) => `
                <div class="notif-card ${n.is_read ? "" : "unread"}">
                  <div>
                    <div style="display:flex;gap:8px;align-items:center;margin-bottom:4px">
                      <span class="status-badge ${n.recipient_role === "owner" ? "badge-lost" : "badge-found"}">${esc(n.recipient_role)}</span>
                      <span class="tag-chip">${esc(n.channel).toUpperCase()}</span>
                      <strong>${esc(n.title)}</strong>
                    </div>
                    <div style="font-size:0.86rem;color:#cbd5e1">${esc(n.message)}</div>
                    <div class="muted mt-8" style="font-size:0.76rem">To: ${esc(n.recipient_name)} (${esc(n.recipient_contact)}) • ${fmtTime(n.created_at)}</div>
                  </div>
                  <div style="display:flex;gap:8px;flex-shrink:0;align-items:center">
                    ${
                      n.match_id &&
                      (() => {
                        const rel = state.matches.find((x) => x.id === n.match_id);
                        return rel && rel.status === "VERIFIED";
                      })()
                        ? `<button class="btn btn-sm btn-emerald" onclick="app.confirmHandoff('${esc(n.match_id)}', 'both')">✓ Confirm Physical Handover</button>`
                        : ""
                    }
                    ${
                      n.match_id
                        ? `<button class="btn btn-sm btn-ghost" onclick="app.navigate('workbench', '${esc(n.match_id)}')">Open Case →</button>`
                        : ""
                    }
                  </div>
                </div>
              `
                  )
                  .join("")
              : `<p class="muted">No notifications yet.</p>`
          }
        </div>
      </div>
    `;
  }

  function render() {
    const main = document.getElementById("main-content");
    if (state.dashMap) {
      state.dashMap.remove();
      state.dashMap = null;
    }
    if (state.tab === "dashboard") {
      main.innerHTML = renderDashboard();
      initDashboardLeafletMap();
    } else if (state.tab === "cases") main.innerHTML = renderCasesBoard();
    else if (state.tab === "workbench") main.innerHTML = renderWorkbench();
    else if (state.tab === "notifications") main.innerHTML = renderNotifications();
  }

  function initDashboardLeafletMap() {
    const el = document.getElementById("dash-leaflet-map");
    if (!el) return;
    if (typeof L === "undefined") {
      el.outerHTML = renderGeoMapSVG(false);
      return;
    }
    if (state.dashMap) {
      state.dashMap.remove();
      state.dashMap = null;
    }
    const map = L.map(el, { zoomControl: true, attributionControl: true }).setView([17.4448, 78.3488], 16);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      attribution: "Tiles &copy; Esri",
    }).addTo(map);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
    }).addTo(map);

    const zoneByName = {};
    state.zones.forEach((z) => { zoneByName[z.name] = z; });

    state.zones.forEach((z) => {
      const lostHere = state.items.filter((i) => i.location_name === z.name && i.report_type === "lost" && i.status !== "RECOVERED").length;
      const foundHere = state.items.filter((i) => i.location_name === z.name && i.report_type === "found" && i.status !== "RECOVERED").length;
      const color = z.type === "hub" ? "#10b981" : lostHere > 0 ? "#fb7185" : foundHere > 0 ? "#38bdf8" : "#94a3b8";

      if (lostHere > 0 || foundHere > 0 || z.type === "hub") {
        L.circle([z.lat, z.lng], {
          radius: z.type === "hub" ? 95 : 70,
          color,
          weight: 1,
          opacity: 0.35,
          fillColor: color,
          fillOpacity: 0.08,
        }).addTo(map);
      }

      const countsHtml =
        (lostHere > 0 ? ` <span style="color:#fb7185">●${lostHere}</span>` : "") +
        (foundHere > 0 ? ` <span style="color:#38bdf8">●${foundHere}</span>` : "");

      const icon = L.divIcon({
        className: "map-node-wrapper",
        iconSize: null,
        iconAnchor: [0, 0],
        html: `<div class="map-node-pin">
          <div class="map-node-dot" style="background:${color};color:${color}"></div>
          <div class="map-node-label">${esc(z.short)}${countsHtml}</div>
        </div>`,
      });

      const marker = L.marker([z.lat, z.lng], { icon }).addTo(map);
      marker.bindPopup(
        `<div style="color:#0f172a;font-size:12px"><strong>${esc(z.name)}</strong><br/>Lost: ${lostHere} • Found: ${foundHere}<br/><small>${esc(z.safe_desk)}</small></div>`
      );
    });

    state.matches.forEach((m) => {
      const zl = zoneByName[m.lost_item?.location_name];
      const zf = zoneByName[m.found_item?.location_name];
      if (!zl || !zf) return;
      const isVer = m.status === "VERIFIED" || m.status === "RECOVERED";
      const color = isVer ? "#10b981" : "#38bdf8";
      const pct = Math.round(m.overall_score * 100);

      // Glowing outer halo
      L.polyline([[zl.lat, zl.lng], [zf.lat, zf.lng]], {
        color,
        weight: 8,
        opacity: 0.2,
      }).addTo(map);

      const line = L.polyline([[zl.lat, zl.lng], [zf.lat, zf.lng]], {
        color,
        weight: 3,
        dashArray: "7 5",
        opacity: 0.95,
      }).addTo(map);
      line.on("click", () => navigate("workbench", m.id));

      const midLat = (zl.lat + zf.lat) / 2;
      const midLng = (zl.lng + zf.lng) / 2;
      const badgeIcon = L.divIcon({
        className: "map-node-wrapper",
        iconSize: null,
        iconAnchor: [0, 0],
        html: `<div class="map-match-pill ${isVer ? "verified" : ""}" style="transform:translate(-50%,-50%)">${pct}%</div>`,
      });
      const badgeMarker = L.marker([midLat, midLng], { icon: badgeIcon }).addTo(map);
      badgeMarker.on("click", () => navigate("workbench", m.id));
    });

    state.dashMap = map;
  }

  function initModalLeafletMap() {
    const wrap = document.getElementById("modal-mini-map");
    if (!wrap) return;
    if (typeof L === "undefined") {
      wrap.innerHTML = renderGeoMapSVG(true);
      return;
    }
    wrap.innerHTML = `<div id="modal-leaflet-map"></div>`;
    const el = document.getElementById("modal-leaflet-map");
    if (state.modalMap) {
      state.modalMap.remove();
      state.modalMap = null;
    }
    const selZone = state.zones.find((z) => z.name === state.selectedZoneName) || state.zones[0];
    const centerLat = state.customLat ?? selZone.lat;
    const centerLng = state.customLng ?? selZone.lng;
    const map = L.map(el, { zoomControl: false, attributionControl: false }).setView([centerLat, centerLng], 16);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19 }).addTo(map);

    state.zones.forEach((z) => {
      const isSel = state.selectedZoneName !== "__custom__" && z.name === state.selectedZoneName;
      const m = L.circleMarker([z.lat, z.lng], {
        radius: isSel ? 10 : 7,
        color: isSel ? "#38bdf8" : "#64748b",
        weight: isSel ? 3 : 2,
        fillColor: isSel ? "#38bdf8" : "#0f172a",
        fillOpacity: 0.85,
      }).addTo(map);
      m.bindTooltip(z.name, { direction: "top" });
      m.on("click", (ev) => {
        L.DomEvent.stopPropagation(ev);
        pickZoneOnMap(z.name);
      });
    });

    if (state.selectedZoneName === "__custom__" && state.customLat != null) {
      L.circleMarker([state.customLat, state.customLng], {
        radius: 10,
        color: "#f59e0b",
        weight: 3,
        fillColor: "#f59e0b",
        fillOpacity: 0.85,
      }).addTo(map).bindTooltip("Custom Pin", { direction: "top" });
    }

    map.on("click", (ev) => {
      state.selectedZoneName = "__custom__";
      state.customLat = ev.latlng.lat;
      state.customLng = ev.latlng.lng;
      document.getElementById("f-location-select").value = "__custom__";
      const customInp = document.getElementById("f-custom-location");
      customInp.classList.remove("hidden");
      if (!customInp.value.trim()) {
        customInp.value = `Custom Spot (${ev.latlng.lat.toFixed(4)}, ${ev.latlng.lng.toFixed(4)})`;
      }
      initModalLeafletMap();
    });

    state.modalMap = map;
    setTimeout(() => map.invalidateSize(), 80);
  }

  // Actions & Modals
  function openReportModal(type) {
    document.getElementById("f-report-type").value = type;
    document.getElementById("report-modal-title").textContent =
      type === "lost" ? "Report Lost Item" : "Report Found Item";
    document.getElementById("vault-field-wrap").classList.toggle("hidden", type !== "found");

    // Populate zones + Custom Location option
    const sel = document.getElementById("f-location-select");
    sel.innerHTML =
      state.zones.map((z) => `<option value="${esc(z.name)}">${esc(z.name)}</option>`).join("") +
      `<option value="__custom__">📍 Other / Custom Place (Type Any Location)</option>`;
    state.selectedZoneName = state.zones[0]?.name || "";
    state.customLat = null;
    state.customLng = null;
    document.getElementById("f-custom-location").classList.add("hidden");
    document.getElementById("f-custom-location").value = "";
    initModalLeafletMap();

    // Default timestamp to now
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    document.getElementById("f-event-time").value = now.toISOString().slice(0, 16);

    // Reset fields & image
    document.getElementById("f-title").value = "";
    document.getElementById("f-description").value = "";
    document.getElementById("f-vault").value = "";
    document.getElementById("f-location-detail").value = "";
    document.getElementById("f-reporter-name").value = "";
    document.getElementById("f-reporter-contact").value = "";
    state.modalImageData = "";
    state.modalImagePath = "";
    document.getElementById("f-image-preview").classList.add("hidden");
    document.getElementById("f-drop-placeholder").classList.remove("hidden");

    // Demo presets matching current type
    const presetBar = document.getElementById("demo-preset-bar");
    const relevantPresets = state.demoPresets.filter((p) => p.report_type === type);
    presetBar.innerHTML = relevantPresets
      .map(
        (p, idx) =>
          `<button type="button" class="btn btn-sm btn-found" onclick="app.applyPreset('${type}', ${idx})">⚡ ${esc(p.label)}</button>`
      )
      .join("");

    document.getElementById("report-modal").classList.remove("hidden");
  }

  function applyPreset(type, idx) {
    const relevant = state.demoPresets.filter((p) => p.report_type === type);
    const p = relevant[idx];
    if (!p) return;
    document.getElementById("f-title").value = p.title;
    document.getElementById("f-category").value = p.category;
    document.getElementById("f-description").value = p.description;
    document.getElementById("f-location-select").value = p.location_name;
    state.selectedZoneName = p.location_name;
    initModalLeafletMap();
    document.getElementById("f-location-detail").value = p.location_detail || "";
    document.getElementById("f-event-time").value = utcToLocalInput(p.event_time);
    document.getElementById("f-reporter-name").value = p.reporter_name;
    document.getElementById("f-reporter-contact").value = p.reporter_contact;
    if (p.vault_secrets) document.getElementById("f-vault").value = p.vault_secrets;
    if (p.image_path) {
      state.modalImagePath = p.image_path;
      state.modalImageData = "";
      const prev = document.getElementById("f-image-preview");
      prev.src = p.image_path;
      prev.classList.remove("hidden");
      document.getElementById("f-drop-placeholder").classList.add("hidden");
    }
    toast("Demo preset loaded! Click Submit to watch all 4 agents execute.", "info");
  }

  function pickZoneOnMap(zoneName) {
    state.selectedZoneName = zoneName;
    state.customLat = null;
    state.customLng = null;
    document.getElementById("f-location-select").value = zoneName;
    document.getElementById("f-custom-location").classList.add("hidden");
    initModalLeafletMap();
  }

  function onZoneSelectChange() {
    state.selectedZoneName = document.getElementById("f-location-select").value;
    const customInp = document.getElementById("f-custom-location");
    if (state.selectedZoneName === "__custom__") {
      customInp.classList.remove("hidden");
      customInp.focus();
    } else {
      customInp.classList.add("hidden");
      state.customLat = null;
      state.customLng = null;
    }
    initModalLeafletMap();
  }

  function handleImageSelect(ev) {
    const file = ev.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      state.modalImageData = reader.result;
      state.modalImagePath = "";
      const prev = document.getElementById("f-image-preview");
      prev.src = reader.result;
      prev.classList.remove("hidden");
      document.getElementById("f-drop-placeholder").classList.add("hidden");
    };
    reader.readAsDataURL(file);
  }

  async function submitReport(ev) {
    ev.preventDefault();
    const btn = document.getElementById("f-submit-btn");
    btn.disabled = true;
    btn.textContent = "Agents Analyzing...";

    try {
      const locVal = document.getElementById("f-location-select").value;
      const customLoc = document.getElementById("f-custom-location").value.trim();
      const zone = state.zones.find((z) => z.name === locVal) || state.zones[0];
      const finalLocName = locVal === "__custom__" ? (customLoc || "Custom Location") : zone.name;
      const finalLat = locVal === "__custom__" && state.customLat != null ? state.customLat : zone.lat;
      const finalLng = locVal === "__custom__" && state.customLng != null ? state.customLng : zone.lng;

      const payload = {
        report_type: document.getElementById("f-report-type").value,
        title: document.getElementById("f-title").value,
        category: document.getElementById("f-category").value,
        description: document.getElementById("f-description").value,
        vault_secrets: document.getElementById("f-vault").value,
        location_name: finalLocName,
        location_detail: document.getElementById("f-location-detail").value,
        lat: finalLat,
        lng: finalLng,
        event_time: localInputToUtc(document.getElementById("f-event-time").value),
        reporter_name: document.getElementById("f-reporter-name").value,
        reporter_contact: document.getElementById("f-reporter-contact").value,
        image_data: state.modalImageData || "",
        image_path: state.modalImagePath || "",
      };

      const res = await api("/api/items", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      closeModal("report-modal");
      await refresh(false);

      if (res.matches && res.matches.length) {
        const top = res.matches[0];
        toast(
          `Autonomous Match Found (${Math.round(top.overall_score * 100)}%)! Opening Investigation Workbench...`,
          "success"
        );
        navigate("workbench", top.id);
      } else {
        toast("Report indexed by Forensics Agent. Continuous matching active.", "info");
      }
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Submit & Deploy Detective Agents";
    }
  }

  async function runSweep() {
    const btn = document.getElementById("btn-sweep");
    btn.disabled = true;
    try {
      const res = await api("/api/sweep", { method: "POST" });
      await refresh(true);
      toast(`Sweep complete: evaluated ${res.scanned_pairs} pairs, ${res.active_matches} match(es) active.`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  }

  function fillOwnerDemoAnswers(matchId) {
    const m = state.matches.find((x) => x.id === matchId);
    if (!m) return;
    const title = (m.found_item?.title || m.lost_item?.title || "").toLowerCase();
    let sample = [];
    if (title.includes("sony") || title.includes("headset") || title.includes("headphones")) {
      sample = [
        "Small silver scratch near the left earcup hinge",
        "Red braided USB-C cable tucked inside the case",
        "My initials AK written on the inner tag",
      ];
    } else if (title.includes("backpack") || title.includes("daypack") || title.includes("herschel")) {
      sample = [
        "An orange climbing carabiner clipped on the side zipper",
        "A Pikachu sticker inside the laptop sleeve",
        "A spiral physics notebook inside the main pocket",
      ];
    } else if (title.includes("wallet")) {
      sample = [
        "A metro transit smart card and around 350 rupees cash inside",
        "Gold embossed initials RS on the inner leather flap",
        "A small coffee stain near the bottom corner",
      ];
    } else if (title.includes("iphone") || title.includes("phone")) {
      sample = [
        "A golden retriever dog sitting on a beach",
        "A green MagSafe sticker on the back",
        "A hairline crack at the top right corner",
      ];
    } else if (title.includes("macbook") || title.includes("laptop")) {
      sample = [
        "A round blue NASA sticker on the bottom left of the lid",
        "Apple MacBook Pro 14 silver with MagSafe 3 charger",
        "Login user shows Harshith",
      ];
    } else {
      sample = ["Gold embossed initials and metro card", "Minor scratch near hinge", "Standard manufacturer mark"];
    }
    document.querySelectorAll(".ver-ans-input").forEach((inp, i) => {
      inp.value = sample[i] || sample[0];
    });
    toast("Populated realistic true-owner responses.", "info");
  }

  function fillImposterDemoAnswers() {
    const fakes = [
      "I think it has a blue superhero sticker on top",
      "No scratches or marks at all, completely brand new",
      "Just an empty pocket with a black cable",
    ];
    document.querySelectorAll(".ver-ans-input").forEach((inp, i) => {
      inp.value = fakes[i] || "Not sure";
    });
    toast("Populated mismatched imposter responses to test security blocking.", "warning");
  }

  async function submitVerification(ev, matchId) {
    ev.preventDefault();
    const answers = Array.from(document.querySelectorAll(".ver-ans-input")).map((el) => el.value);
    try {
      const res = await api(`/api/matches/${matchId}/verify`, {
        method: "POST",
        body: JSON.stringify({ answers }),
      });
      await refresh(true);
      const verdict = res.match?.verification?.overall_verdict;
      if (verdict === "VERIFIED") toast("Ownership Verified! Digital Recovery Pass issued.", "success");
      else if (verdict === "NEEDS_MORE_INFO") toast("Partial match — more specific details needed.", "warning");
      else toast("Claim rejected by Security Guard — hidden clues did not match.", "error");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function retryVerification(matchId) {
    await api(`/api/matches/${matchId}/retry-verify`, { method: "POST" });
    await refresh(true);
    toast("Verification console reset.", "info");
  }

  async function confirmHandoff(matchId, role) {
    try {
      await api(`/api/matches/${matchId}/handoff`, {
        method: "POST",
        body: JSON.stringify({ role }),
      });
      await refresh(true);
      toast("Handoff confirmation recorded!", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function openSettings() {
    document.getElementById("s-gemini-status").textContent = state.geminiConfigured
      ? "Status: Gemini API key configured (Multimodal LLM grading enabled)."
      : "Status: Running on 100% Local OpenCV + NLP Engine (no key required).";
    document.getElementById("settings-modal").classList.remove("hidden");
  }

  async function saveSettings() {
    const input = document.getElementById("s-gemini-key");
    const key = input.value.trim();
    try {
      if (key) {
        await api("/api/settings", { method: "POST", body: JSON.stringify({ gemini_api_key: key }) });
        input.value = "";
        toast("Settings updated.", "success");
      }
      closeModal("settings-modal");
      await refresh(true);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function resetDemo() {
    await api("/api/reset-demo", { method: "POST" });
    closeModal("settings-modal");
    await refresh(false);
    toast("Demo dataset reset to clean showcase state.", "info");
  }

  function openArchitectureModal() {
    document.getElementById("arch-modal").classList.remove("hidden");
  }

  function closeModal(id) {
    document.getElementById(id).classList.add("hidden");
  }

  function selectMatch(id) {
    state.selectedMatchId = id;
    render();
  }

  function toggleProof() {
    state.showProofImage = !state.showProofImage;
    render();
  }

  function setCaseFilter(f) {
    state.caseFilter = f;
    render();
  }

  function setCaseSearch(val) {
    state.caseSearch = val;
    render();
    const el = document.querySelector(".filter-bar input");
    if (el) {
      el.focus();
      el.setSelectionRange(val.length, val.length);
    }
  }

  function toggleTheme() {
    const isLight = document.body.classList.toggle("light-mode");
    localStorage.setItem("campustrace_theme", isLight ? "light" : "dark");
    const btn = document.getElementById("btn-theme");
    if (btn) btn.textContent = isLight ? "☀️" : "🌙";
  }

  // Boot
  if (localStorage.getItem("campustrace_theme") === "light") {
    document.body.classList.add("light-mode");
    const btn = document.getElementById("btn-theme");
    if (btn) btn.textContent = "☀️";
  }
  refresh(false).catch((err) => toast("Could not load data: " + err.message, "error"));

  return {
    navigate,
    openReportModal,
    closeModal,
    applyPreset,
    pickZoneOnMap,
    onZoneSelectChange,
    handleImageSelect,
    submitReport,
    runSweep,
    fillOwnerDemoAnswers,
    fillImposterDemoAnswers,
    submitVerification,
    retryVerification,
    confirmHandoff,
    openSettings,
    openArchitectureModal,
    toggleTheme,
    saveSettings,
    resetDemo,
    selectMatch,
    toggleProof,
    setCaseFilter,
    setCaseSearch,
  };
})();
