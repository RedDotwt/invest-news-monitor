/* Economic calendar page: talks to /api/v1/calendar/events and /api/v1/alerts. */
(function () {
  const { el, $, api, dash, impact } = BW;
  const state = { weekStart: BW.startOfWeek(new Date()), day: null, minImpact: 1, country: "", q: "", data: null, plan: null };
  state.day = BW.defaultDay(state.weekStart);

  const ruler = $("#ruler"), table = $("#table"), notices = $("#notices");

  function rangeParams() {
    return {
      from: state.weekStart.toISOString(),
      to: BW.addDays(state.weekStart, 7).toISOString(),
      min_impact: state.minImpact,
      countries: state.country,
      q: state.q,
    };
  }

  async function load(resetDay) {
    if (resetDay) state.day = BW.defaultDay(state.weekStart);
    try {
      state.data = await api("/calendar/events", rangeParams());
    } catch (error) {
      table.replaceChildren(BW.empty("Could not load the calendar", error.message));
      return;
    }
    render();
    updateExport();
  }

  function bucket(items) {
    const days = [];
    for (let i = 0; i < 7; i++) {
      const date = BW.addDays(state.weekStart, i);
      days.push({ key: BW.dayKey(date), date, total: 0, hot: 0, items: [] });
    }
    const byKey = Object.fromEntries(days.map((d) => [d.key, d]));
    for (const item of items) {
      const when = new Date(item.time);
      const day = byKey[BW.dayKey(when)];
      if (!day) continue;
      day.total += 1;
      if (item.impact === 3) day.hot += 1;
      day.items.push({ ...item, when });
    }
    return days;
  }

  function valueCell(text, cls) {
    return el("td", { class: "num" }, text ? el("span", { class: cls || "", text }) : dash());
  }

  function eventRow(item, isNext) {
    const arrow = item.direction === "above" ? "▲ " : item.direction === "below" ? "▼ " : "";
    return el("tr", { class: "row" + (isNext ? " next" : "") },
      el("td", { class: "time", text: BW.fmtTime(item.when) }),
      el("td", {}, el("span", { class: "cc", text: item.country })),
      el("td", {}, el("span", { class: "title", text: item.title }), item.source === "demo" && " ",
        item.source === "demo" && el("span", { class: "tag demo", text: "demo" })),
      el("td", {}, impact(item.impact)),
      el("td", { class: "num" }, item.actual
        ? el("span", { class: "val " + (item.sentiment || "neutral") }, arrow + item.actual)
        : dash()),
      valueCell(item.forecast),
      valueCell(item.previous));
  }

  function render() {
    const days = bucket(state.data.items);
    BW.renderRuler(ruler, days, state.day, (key) => { state.day = key; render(); }, "high");
    BW.notice(notices, state.data.meta.notes);

    const shown = state.day === "all" ? days : days.filter((d) => d.key === state.day);
    const total = shown.reduce((n, d) => n + d.total, 0);
    if (!total) {
      table.replaceChildren(BW.empty("No events match these filters",
        "Try another day, lower the impact filter or clear the search."));
      return;
    }
    const now = Date.now();
    let nextMarked = false;
    const body = el("tbody");
    for (const day of shown) {
      if (!day.total) continue;
      body.append(el("tr", { class: "day" },
        el("td", { colspan: "7" }, BW.fmtDayLong(day.date), el("small", { text: `${day.total} events` }))));
      for (const item of day.items) {
        const isNext = !nextMarked && item.when.getTime() >= now;
        if (isNext) nextMarked = true;
        body.append(eventRow(item, isNext));
      }
    }
    table.replaceChildren(el("table", { class: "data" },
      el("thead", {}, el("tr", {},
        el("th", { text: "Time" }), el("th", { text: "Country" }), el("th", { text: "Event" }),
        el("th", { text: "Impact" }), el("th", { class: "num", text: "Actual" }),
        el("th", { class: "num", text: "Forecast" }), el("th", { class: "num", text: "Previous" }))),
      body));
  }

  // ---------- controls ----------
  const update = BW.weekNav(state, load);

  document.querySelectorAll("#impact-seg button").forEach((button) =>
    button.addEventListener("click", () => {
      state.minImpact = Number(button.dataset.min);
      document.querySelectorAll("#impact-seg button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      load();
    }));
  $("#country").addEventListener("change", (e) => { state.country = e.target.value; load(); });
  $("#search").addEventListener("input", BW.debounce((e) => { state.q = e.target.value.trim(); load(); }, 300));

  function updateExport() {
    const link = $("#export");
    if (!state.plan) return;
    const params = new URLSearchParams(Object.entries(rangeParams()).filter(([, v]) => v !== "" && v !== null));
    if (state.plan.can_export) {
      link.href = "/api/v1/calendar/export.csv?" + params;
      link.removeAttribute("aria-disabled");
      link.title = "Download this week as CSV";
    } else {
      link.removeAttribute("href");
      link.setAttribute("aria-disabled", "true");
      link.title = "CSV export is part of the Pro and Premium plans";
    }
  }

  async function loadAlerts() {
    const box = $("#alerts");
    try {
      const data = await api("/alerts");
      box.replaceChildren();
      if (data.locked) {
        box.append(el("p", { class: "sub" }, "Result alerts flag big surprises and high-impact releases as they happen. Included in the ",
          el("a", { href: "/plans", text: "Premium plan" }), "."));
        return;
      }
      if (!data.items.length) { box.append(el("p", { class: "sub", text: "No alerts yet. They appear when a result differs strongly from its forecast." })); return; }
      const list = el("ul", { class: "alert-list", style: "list-style:none;margin:0;padding:0" });
      for (const a of data.items.slice(0, 8)) {
        list.append(el("li", { style: "padding:8px 0;border-bottom:1px solid var(--line-soft)" },
          el("span", { class: "tag", text: a.kind }), " ", a.message, " ",
          el("span", { class: "sub", text: BW.timeAgo(a.created_at) })));
      }
      box.append(list);
    } catch (e) { box.replaceChildren(el("p", { class: "sub", text: "Alerts are unavailable right now." })); }
  }

  async function init() {
    const [me, countries] = await Promise.all([api("/me"), api("/calendar/countries").catch(() => [])]);
    state.plan = me.plan;
    const select = $("#country");
    for (const code of countries) select.append(el("option", { value: code, text: code }));
    await load();
    loadAlerts();
    setInterval(() => load(), 60000);
  }
  init();
})();
