(function () {
  "use strict";

  const PAGE_SIZE = 24;

  const REGION_LABELS = {
    kolkata_howrah: "Kolkata / Howrah",
    west_bengal: "West Bengal",
    india_other: "India",
    global: "Global",
  };

  const state = {
    workshops: [],
    health: {},
    loadError: false,
    tab: "all",
    topic: "all",
    mode: "all",
    cost: "all",
    search: "",
    sort: "upcoming",
    hidePast: true,
    datedOnly: false,
    workshopsOnly: false,
    visibleCount: PAGE_SIZE,
    currentItems: [],
  };

  const els = {
    list: document.getElementById("workshop-list"),
    meta: document.getElementById("results-meta"),
    badge: document.getElementById("summary-badge"),
    search: document.getElementById("search-input"),
    mode: document.getElementById("mode-select"),
    cost: document.getElementById("cost-select"),
    sort: document.getElementById("sort-select"),
    hidePast: document.getElementById("hide-past"),
    datedOnly: document.getElementById("dated-only"),
    workshopsOnly: document.getElementById("workshops-only"),
    resetBtn: document.getElementById("reset-filters"),
    loadMoreWrap: document.getElementById("load-more-wrap"),
    loadMoreBtn: document.getElementById("load-more-btn"),
    healthJump: document.getElementById("health-jump"),
    sourcesPanel: document.getElementById("sources-panel"),
    ledgerRows: document.getElementById("ledger-rows"),
    healthSummary: document.getElementById("health-summary"),
    healthGrid: document.getElementById("health-grid"),
  };

  const CALENDAR_SVG =
    '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>';

  function getTodayIST() {
    const now = new Date();
    const istOffsetMs = 5.5 * 60 * 60 * 1000;
    const utcMs = now.getTime() + now.getTimezoneOffset() * 60000;
    const istDate = new Date(utcMs + istOffsetMs);
    return istDate.toISOString().slice(0, 10);
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escapeIcsText(str) {
    return String(str || "")
      .replace(/\r/g, "")
      .replace(/\\/g, "\\\\")
      .replace(/\n/g, "\\n")
      .replace(/,/g, "\\,")
      .replace(/;/g, "\\;");
  }

  function safeHref(url) {
    const raw = String(url || "").trim();
    return /^https?:\/\//i.test(raw) ? escapeHtml(raw) : "#";
  }

  function nextIsoDate(isoDate) {
    const [y, m, d] = isoDate.split("-").map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d + 1));
    return dt.toISOString().slice(0, 10);
  }

  function downloadIcs(ev) {
    if (!ev || !ev.start_date) return;
    const dtStart = ev.start_date.replace(/-/g, "");
    const endSrc = ev.end_date || ev.start_date;
    const dtEnd = nextIsoDate(endSrc).replace(/-/g, "");
    const uid = `${ev.id || dtStart}@phy_alert`;
    const dtStamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");

    const lines = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//phy_alert//Workshop Tracker//EN",
      "BEGIN:VEVENT",
      `UID:${uid}`,
      `DTSTAMP:${dtStamp}`,
      `DTSTART;VALUE=DATE:${dtStart}`,
      `DTEND;VALUE=DATE:${dtEnd}`,
      `SUMMARY:${escapeIcsText(ev.title)}`,
      `LOCATION:${escapeIcsText(ev.location_text || ev.source_name || "")}`,
      `DESCRIPTION:${escapeIcsText(`Source: ${ev.source_name || ""}\\nURL: ${ev.url || ""}`)}`,
      `URL:${/^https?:\/\//i.test(String(ev.url || "").trim()) ? String(ev.url).trim() : ""}`,
      "END:VEVENT",
      "END:VCALENDAR",
    ];

    const blob = new Blob([lines.join("\r\n")], { type: "text/calendar;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const slug = (ev.title || "workshop")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 40);
    a.download = `${slug || "workshop"}.ics`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function matchesTab(ev, tabName) {
    if (tabName === "all") return true;
    if (tabName === "india") {
      return (
        ev.region_bucket === "india_other" ||
        ev.region_bucket === "west_bengal" ||
        ev.region_bucket === "kolkata_howrah"
      );
    }
    if (tabName === "west_bengal") {
      return ev.region_bucket === "west_bengal" || ev.region_bucket === "kolkata_howrah";
    }
    if (tabName === "kolkata_howrah") {
      return ev.region_bucket === "kolkata_howrah";
    }
    if (tabName === "global") {
      return ev.region_bucket === "global";
    }
    return true;
  }

  function matchesNonTabFilters(ev, todayIST, query) {
    if (state.mode === "online") {
      if (ev.mode !== "online" && ev.mode !== "hybrid") return false;
    } else if (state.mode === "offline") {
      if (ev.mode !== "offline") return false;
    }

    if (state.topic !== "all") {
      const topics = Array.isArray(ev.topics) ? ev.topics : [];
      if (!topics.includes(state.topic)) return false;
    }

    if (state.cost !== "all") {
      if ((ev.cost_hint || "unknown") !== state.cost) return false;
    }

    if (state.datedOnly && !ev.start_date) {
      return false;
    }

    if (state.workshopsOnly) {
      const src = (ev.source_name || "").toLowerCase();
      const title = (ev.title || "").toLowerCase();
      const isWorkshopLike =
        /(workshop|school|conference|symposium|summit|congress|jwebbinar|forum|course)/.test(title);
      const isSeminarLike = src.includes("seminar") || /(seminar|colloquium|^espos:)/.test(title);
      if (isSeminarLike && !isWorkshopLike) return false;
    }

    if (state.hidePast) {
      const refDate = ev.end_date || ev.start_date;
      if (refDate && refDate < todayIST) return false;
    }

    if (query) {
      const haystack = [
        ev.title,
        ev.source_name,
        ev.location_text,
        ...(ev.topics || []),
      ]
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(query)) return false;
    }

    return true;
  }

  function updateTabCounts(todayIST, query) {
    const counts = {
      all: 0,
      india: 0,
      west_bengal: 0,
      kolkata_howrah: 0,
      global: 0,
    };
    for (const ev of state.workshops) {
      if (!matchesNonTabFilters(ev, todayIST, query)) continue;
      for (const tab of Object.keys(counts)) {
        if (matchesTab(ev, tab)) counts[tab] += 1;
      }
    }
    document.querySelectorAll("[data-count-for]").forEach((el) => {
      const key = el.getAttribute("data-count-for");
      el.textContent = key in counts ? String(counts[key]) : "";
    });
  }

  function setTab(tabName) {
    state.tab = tabName;
    document.querySelectorAll("[data-tab]").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("active", active);
      if (btn.hasAttribute("aria-selected")) {
        btn.setAttribute("aria-selected", String(active));
      }
    });
    renderWorkshops(true);
  }

  function hasActiveFilters() {
    return (
      state.tab !== "all" ||
      state.topic !== "all" ||
      state.mode !== "all" ||
      state.cost !== "all" ||
      state.search.trim() !== "" ||
      !state.hidePast ||
      state.datedOnly ||
      state.workshopsOnly
    );
  }

  function resetAllFilters() {
    state.topic = "all";
    state.mode = "all";
    state.cost = "all";
    state.search = "";
    state.hidePast = true;
    state.datedOnly = false;
    state.workshopsOnly = false;

    els.search.value = "";
    els.mode.value = "all";
    els.cost.value = "all";
    els.hidePast.checked = true;
    els.datedOnly.checked = false;
    els.workshopsOnly.checked = false;

    document.querySelectorAll(".pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.topic === "all");
    });

    setTab("all");
  }

  function filterAndSort() {
    const todayIST = getTodayIST();
    const query = state.search.trim().toLowerCase();
    updateTabCounts(todayIST, query);

    const filtered = state.workshops.filter(
      (ev) => matchesTab(ev, state.tab) && matchesNonTabFilters(ev, todayIST, query)
    );

    filtered.sort((a, b) => {
      if (state.sort === "newest") {
        return (b.first_seen_utc || "").localeCompare(a.first_seen_utc || "");
      }
      const da = a.start_date || "9999-12-31";
      const db = b.start_date || "9999-12-31";
      if (da !== db) return da.localeCompare(db);
      return (a.title || "").localeCompare(b.title || "");
    });

    return filtered;
  }

  function formatDates(ev) {
    if (!ev.start_date) return "DATE TBA";
    if (ev.end_date && ev.end_date !== ev.start_date) {
      return `${ev.start_date} → ${ev.end_date}`;
    }
    return ev.start_date;
  }

  function renderWorkshops(resetPagination = false) {
    if (resetPagination) {
      state.visibleCount = PAGE_SIZE;
    }

    if (state.loadError) {
      els.badge.textContent = "OFFLINE";
      els.meta.textContent = "";
      els.list.innerHTML =
        '<div class="empty-state"><p>Could not load workshop data. Refresh the page or check the local server.</p></div>';
      els.loadMoreWrap.classList.add("hidden");
      return;
    }

    const items = filterAndSort();
    state.currentItems = items;
    const shown = items.slice(0, state.visibleCount);

    els.meta.textContent = `SHOWING ${shown.length} OF ${items.length} MATCHING (${state.workshops.length} TRACKED)`;
    els.badge.textContent = `${state.workshops.length} TRACKED`;
    els.resetBtn.classList.toggle("hidden", !hasActiveFilters());

    if (items.length === 0) {
      els.list.innerHTML = `
        <div class="empty-state">
          <p>No workshops match the current filters.</p>
          <button class="btn-secondary" type="button" id="empty-reset-btn">Reset filters</button>
        </div>
      `;
      const emptyBtn = document.getElementById("empty-reset-btn");
      if (emptyBtn) emptyBtn.addEventListener("click", resetAllFilters);
      els.loadMoreWrap.classList.add("hidden");
      return;
    }

    els.list.innerHTML = shown
      .map((ev, idx) => {
        const num = String(idx + 1).padStart(2, "0");
        const modeClass =
          ev.mode === "online"
            ? "flag-online"
            : ev.mode === "hybrid"
              ? "flag-hybrid"
              : "flag-offline";
        const regionLabel = REGION_LABELS[ev.region_bucket] || ev.region_bucket;
        const costFlag =
          ev.cost_hint === "free"
            ? '<span class="flag flag-free">Free</span>'
            : ev.cost_hint === "paid"
              ? '<span class="flag flag-paid">Paid</span>'
              : "";
        const topicsHtml = (ev.topics || [])
          .map((t) => `<span class="topic-chip">${escapeHtml(t)}</span>`)
          .join("");
        const deadlineHtml = ev.registration_deadline
          ? `<div class="card-deadline">DEADLINE ${escapeHtml(ev.registration_deadline)}</div>`
          : "";
        const locPart = ev.location_text ? ` · ${escapeHtml(ev.location_text)}` : "";
        const icsBtn = ev.start_date
          ? `<button class="btn-ics" type="button" data-ics-idx="${idx}" title="Add to calendar">${CALENDAR_SVG}<span>.ICS</span></button>`
          : "";

        return `
          <article class="card">
            <div class="card-index-row">
              <span class="card-num">${num}</span>
              <div class="card-flags">
                <span class="flag ${modeClass}">${escapeHtml(ev.mode || "offline")}</span>
                ${costFlag}
              </div>
            </div>
            <span class="card-date ${ev.start_date ? "" : "tba"}">${escapeHtml(formatDates(ev))}</span>
            <h3 class="card-title">
              <a href="${safeHref(ev.url)}" target="_blank" rel="noopener noreferrer">
                ${escapeHtml(ev.title)}
              </a>
            </h3>
            <div class="card-meta">
              <div>${escapeHtml(ev.source_name)}${locPart} · ${escapeHtml(regionLabel)}</div>
              ${deadlineHtml}
            </div>
            ${
              topicsHtml || icsBtn
                ? `<div class="card-actions"><div class="card-topics">${topicsHtml}</div>${icsBtn}</div>`
                : ""
            }
          </article>
        `;
      })
      .join("");

    const remaining = items.length - shown.length;
    if (remaining > 0) {
      els.loadMoreBtn.textContent = `Show more (${remaining} remaining)`;
      els.loadMoreWrap.classList.remove("hidden");
    } else {
      els.loadMoreWrap.classList.add("hidden");
    }
  }

  function renderCoverageAndHealth() {
    const ws = state.workshops;
    const dated = ws.filter((w) => w.start_date).length;
    const india = ws.filter((w) => matchesTab(w, "india")).length;
    const wb = ws.filter((w) => matchesTab(w, "west_bengal")).length;
    const kolkata = ws.filter((w) => w.region_bucket === "kolkata_howrah").length;
    const globalCount = ws.filter((w) => w.region_bucket === "global").length;
    const onlineCount = ws.filter((w) => w.mode === "online" || w.mode === "hybrid").length;
    const freeCount = ws.filter((w) => w.cost_hint === "free").length;

    const ledgerData = [
      ["Total Tracked", ws.length],
      ["With Confirmed Dates", dated],
      ["India (All)", india],
      ["West Bengal (All)", wb],
      ["Kolkata & Howrah", kolkata],
      ["Global", globalCount],
      ["Online / Hybrid", onlineCount],
      ["Free / Open Access", freeCount],
    ];

    els.ledgerRows.innerHTML = ledgerData
      .map(
        ([label, val]) =>
          `<div class="ledger-row"><span>${escapeHtml(label)}</span><span>${escapeHtml(val)}</span></div>`
      )
      .join("");

    const entries = Object.values(state.health || {});
    if (entries.length === 0) {
      els.healthSummary.textContent = "No health data yet.";
      els.healthGrid.innerHTML = "";
      return;
    }

    const okCount = entries.filter((e) => e.status === "ok").length;
    const skippedCount = entries.filter((e) => e.status === "skipped").length;
    const errorCount = entries.length - okCount - skippedCount;
    els.healthSummary.textContent = `${okCount} OK · ${skippedCount} SKIPPED · ${errorCount} ERROR`;

    els.healthGrid.innerHTML = entries
      .sort((a, b) => (a.source_name || "").localeCompare(b.source_name || ""))
      .map((h) => {
        const dotClass =
          h.status === "ok" ? "ok" : h.status === "skipped" ? "skipped" : "error";
        const lastOk = h.last_ok_utc ? h.last_ok_utc.replace("T", " ").replace("Z", " UTC") : "never";
        const errLine = h.error ? `<div class="health-meta">${escapeHtml(h.error)}</div>` : "";
        return `
          <div class="health-card">
            <div class="health-card-top">
              <span class="dot ${dotClass}" aria-hidden="true"></span>
              <span>${escapeHtml(h.source_name)}</span>
            </div>
            <div class="health-meta">
              ${escapeHtml(h.status)} · ${escapeHtml(h.count)} items · ${escapeHtml(lastOk)}
            </div>
            ${errLine}
          </div>
        `;
      })
      .join("");
  }

  function bindEvents() {
    document.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setTab(btn.dataset.tab);
      });
    });

    document.querySelectorAll(".pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".pill").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.topic = btn.dataset.topic;
        renderWorkshops(true);
      });
    });

    els.search.addEventListener("input", (e) => {
      state.search = e.target.value;
      renderWorkshops(true);
    });

    els.mode.addEventListener("change", (e) => {
      state.mode = e.target.value;
      renderWorkshops(true);
    });

    els.cost.addEventListener("change", (e) => {
      state.cost = e.target.value;
      renderWorkshops(true);
    });

    els.sort.addEventListener("change", (e) => {
      state.sort = e.target.value;
      renderWorkshops(true);
    });

    els.hidePast.addEventListener("change", (e) => {
      state.hidePast = e.target.checked;
      renderWorkshops(true);
    });

    els.datedOnly.addEventListener("change", (e) => {
      state.datedOnly = e.target.checked;
      renderWorkshops(true);
    });

    els.workshopsOnly.addEventListener("change", (e) => {
      state.workshopsOnly = e.target.checked;
      renderWorkshops(true);
    });

    els.resetBtn.addEventListener("click", resetAllFilters);

    els.loadMoreBtn.addEventListener("click", () => {
      state.visibleCount += PAGE_SIZE;
      renderWorkshops(false);
    });

    els.list.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-ics-idx]");
      if (!btn) return;
      const idx = Number(btn.getAttribute("data-ics-idx"));
      const ev = state.currentItems[idx];
      if (ev) downloadIcs(ev);
    });

    els.healthJump.addEventListener("click", () => {
      els.sourcesPanel.scrollIntoView({ behavior: "smooth" });
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && document.activeElement !== els.search) {
        const tag = (document.activeElement && document.activeElement.tagName) || "";
        if (tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") {
          e.preventDefault();
          els.search.focus();
        }
      }
    });
  }

  async function init() {
    bindEvents();
    try {
      const [wsRes, healthRes] = await Promise.all([
        fetch("./data/workshops.json", { cache: "no-store" }),
        fetch("./data/health.json", { cache: "no-store" }),
      ]);
      if (!wsRes.ok) {
        state.loadError = true;
      } else {
        state.workshops = await wsRes.json();
      }
      if (healthRes.ok) {
        state.health = await healthRes.json();
      }
    } catch (err) {
      console.error("Failed to load dashboard data:", err);
      state.loadError = true;
    }
    renderWorkshops(true);
    renderCoverageAndHealth();
  }

  init();
})();
