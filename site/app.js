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
    tab: "all",
    topic: "all",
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
    cost: document.getElementById("cost-select"),
    sort: document.getElementById("sort-select"),
    hidePast: document.getElementById("hide-past"),
    datedOnly: document.getElementById("dated-only"),
    workshopsOnly: document.getElementById("workshops-only"),
    loadMoreWrap: document.getElementById("load-more-wrap"),
    loadMoreBtn: document.getElementById("load-more-btn"),
    healthToggle: document.getElementById("health-toggle"),
    healthDrawer: document.getElementById("health-drawer"),
    healthSummary: document.getElementById("health-summary"),
    healthGrid: document.getElementById("health-grid"),
  };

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
      .replace(/\\/g, "\\\\")
      .replace(/\n/g, "\\n")
      .replace(/,/g, "\\,")
      .replace(/;/g, "\\;");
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
      `URL:${ev.url || ""}`,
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

  function matchesTab(ev) {
    if (state.tab === "all") return true;
    if (state.tab === "online_global") {
      return (ev.mode === "online" || ev.mode === "hybrid") && ev.region_bucket === "global";
    }
    if (state.tab === "online_india") {
      return (
        (ev.mode === "online" || ev.mode === "hybrid") &&
        (ev.region_bucket === "india_other" ||
          ev.region_bucket === "kolkata_howrah" ||
          ev.region_bucket === "west_bengal")
      );
    }
    if (state.tab === "kolkata_howrah") {
      return ev.region_bucket === "kolkata_howrah";
    }
    if (state.tab === "west_bengal") {
      return ev.region_bucket === "west_bengal";
    }
    return true;
  }

  function filterAndSort() {
    const todayIST = getTodayIST();
    const query = state.search.trim().toLowerCase();

    const filtered = state.workshops.filter((ev) => {
      if (!matchesTab(ev)) return false;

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
        const isWorkshopLike = /(workshop|school|conference|symposium|summit|congress|jwebbinar|forum|course)/.test(title);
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
    });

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
    if (!ev.start_date) return "Date TBA";
    if (ev.end_date && ev.end_date !== ev.start_date) {
      return `${ev.start_date} → ${ev.end_date}`;
    }
    return ev.start_date;
  }

  function renderWorkshops(resetPagination = false) {
    if (resetPagination) {
      state.visibleCount = PAGE_SIZE;
    }
    const items = filterAndSort();
    state.currentItems = items;
    const shown = items.slice(0, state.visibleCount);

    els.meta.textContent = `Showing ${shown.length} of ${items.length} matching (${state.workshops.length} total tracked)`;
    els.badge.textContent = `${state.workshops.length} workshops`;

    if (items.length === 0) {
      els.list.innerHTML =
        '<div class="empty-state">No workshops match your current filters.</div>';
      els.loadMoreWrap.classList.add("hidden");
      return;
    }

    els.list.innerHTML = shown
      .map((ev, idx) => {
        const modeClass =
          ev.mode === "online"
            ? "mode-online"
            : ev.mode === "hybrid"
              ? "mode-hybrid"
              : "";
        const regionLabel = REGION_LABELS[ev.region_bucket] || ev.region_bucket;
        const costTag =
          ev.cost_hint === "free"
            ? '<span class="tag cost-free">Free</span>'
            : ev.cost_hint === "paid"
              ? '<span class="tag cost-paid">Paid</span>'
              : "";
        const topicsHtml = (ev.topics || [])
          .map((t) => `<span class="topic-chip">${escapeHtml(t)}</span>`)
          .join("");
        const deadlineHtml = ev.registration_deadline
          ? `<div>Deadline: ${escapeHtml(ev.registration_deadline)}</div>`
          : "";
        const locationHtml = ev.location_text
          ? `<div>${escapeHtml(ev.location_text)}</div>`
          : "";
        const icsBtn = ev.start_date
          ? `<button class="btn-ics" type="button" data-ics-idx="${idx}">+ .ics</button>`
          : "";

        return `
          <article class="card">
            <div class="card-badges">
              <span class="tag ${modeClass}">${escapeHtml(ev.mode || "offline")}</span>
              <span class="tag region">${escapeHtml(regionLabel)}</span>
              ${costTag}
              <span class="tag">Tier ${escapeHtml(ev.source_tier)}</span>
            </div>
            <h3 class="card-title">
              <a href="${escapeHtml(ev.url)}" target="_blank" rel="noopener noreferrer">
                ${escapeHtml(ev.title)}
              </a>
            </h3>
            <div class="card-details">
              <div><strong>${escapeHtml(formatDates(ev))}</strong> • ${escapeHtml(ev.source_name)}</div>
              ${locationHtml}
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

  function renderHealth() {
    const entries = Object.values(state.health || {});
    if (entries.length === 0) {
      els.healthSummary.textContent = "No health data yet.";
      els.healthGrid.innerHTML = "";
      return;
    }

    const okCount = entries.filter((e) => e.status === "ok").length;
    const skippedCount = entries.filter((e) => e.status === "skipped").length;
    els.healthSummary.textContent = `${okCount} ok • ${skippedCount} skipped • ${entries.length} total`;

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
              Status: ${escapeHtml(h.status)} • Items: ${escapeHtml(h.count)} • Last OK: ${escapeHtml(lastOk)}
            </div>
            ${errLine}
          </div>
        `;
      })
      .join("");
  }

  function bindEvents() {
    document.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab").forEach((b) => {
          b.classList.remove("active");
          b.setAttribute("aria-selected", "false");
        });
        btn.classList.add("active");
        btn.setAttribute("aria-selected", "true");
        state.tab = btn.dataset.tab;
        renderWorkshops(true);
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

    els.healthToggle.addEventListener("click", () => {
      const isHidden = els.healthDrawer.classList.toggle("hidden");
      els.healthToggle.setAttribute("aria-expanded", String(!isHidden));
    });
  }

  async function init() {
    bindEvents();
    try {
      const [wsRes, healthRes] = await Promise.all([
        fetch("./data/workshops.json", { cache: "no-store" }),
        fetch("./data/health.json", { cache: "no-store" }),
      ]);
      if (wsRes.ok) {
        state.workshops = await wsRes.json();
      }
      if (healthRes.ok) {
        state.health = await healthRes.json();
      }
    } catch (err) {
      console.error("Failed to load dashboard data:", err);
    }
    renderWorkshops(true);
    renderHealth();
  }

  init();
})();
