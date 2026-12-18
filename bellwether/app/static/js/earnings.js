/* Earnings page: talks to /api/v1/earnings. */
(function () {
  const { el, $, api, dash } = BW;
  const state = { weekStart: BW.startOfWeek(new Date()), day: null, filter: "all", q: "", data: null };
  state.day = BW.defaultDay(state.weekStart);
  const ruler = $("#ruler"), table = $("#table"), notices = $("#notices");

  async function load(resetDay) {
    if (resetDay) state.day = BW.defaultDay(state.weekStart);
    try {
      state.data = await api("/earnings", {
        from: BW.dayKey(state.weekStart), to: BW.dayKey(BW.addDays(state.weekStart, 6)), q: state.q,
      });
    } catch (error) {
      table.replaceChildren(BW.empty("Could not load earnings", error.message));
      return;
    }
    render();
  }

  function visible(items) {
    if (state.filter === "all") return items;
    if (state.filter === "pending") return items.filter((i) => i.eps_actual === null);
    return items.filter((i) => i.result === state.filter);
  }

  function bucket(items) {
    const days = [];
    for (let i = 0; i < 5; i++) {   // companies do not report on weekends
      const date = BW.addDays(state.weekStart, i);
      days.push({ key: BW.dayKey(date), date, total: 0, hot: 0, items: [] });
    }
    const byKey = Object.fromEntries(days.map((d) => [d.key, d]));
    for (const item of visible(items)) {
      const day = byKey[item.date];
      if (!day) continue;
      day.total += 1;
      if (item.result === "beat") day.hot += 1;
      day.items.push(item);
    }
    return days;
  }

  function num(text, extra) {
    return el("td", { class: "num" }, text ? el("span", { class: extra || "", text }) : dash());
  }

  function surpriseCell(item) {
    if (item.eps_actual === null) return el("td", {}, el("span", { class: "pill pending", text: "Not reported" }));
    if (item.eps_surprise_pct === null) return el("td", {}, el("span", { class: "pill inline", text: "Reported" }));
    const label = { beat: "Beat", miss: "Miss", inline: "In line" }[item.result];
    const sign = item.eps_surprise_pct > 0 ? "+" : "";
    return el("td", {}, el("span", { class: "pill " + item.result, text: `${label} ${sign}${item.eps_surprise_pct.toFixed(1)}%` }));
  }

  function row(item) {
    const when = { bmo: "Before open", amc: "After close" }[item.time_of_day] || "–";
    const revClass = item.revenue_surprise_pct === null ? "" : item.revenue_surprise_pct >= 0 ? "val good" : "val bad";
    return el("tr", { class: "row" },
      el("td", {}, el("span", { class: "title", text: item.symbol }), " ",
        item.source === "demo" && el("span", { class: "tag demo", text: "demo" }),
        el("div", { class: "sub", text: item.company || "" })),
      el("td", { class: "sub", text: [when, item.fiscal_quarter].filter(Boolean).join(" · ") }),
      num(BW.fmtEps(item.eps_actual), "val"),
      num(BW.fmtEps(item.eps_forecast)),
      surpriseCell(item),
      num(BW.fmtBig(item.revenue_actual), revClass),
      num(BW.fmtBig(item.revenue_forecast)),
      num(BW.fmtEps(item.eps_prev_year)),
      num(BW.fmtBig(item.market_cap)));
  }

  function render() {
    const days = bucket(state.data.items);
    BW.renderRuler(ruler, days, state.day, (key) => { state.day = key; render(); }, "beat");
    BW.notice(notices, state.data.meta.notes);
    const shown = state.day === "all" ? days : days.filter((d) => d.key === state.day);
    if (!shown.some((d) => d.total)) {
      table.replaceChildren(BW.empty("No reports found", "Try another day or filter. Reports are loaded for the coming two weeks and the last few days."));
      return;
    }
    const body = el("tbody");
    for (const day of shown) {
      if (!day.total) continue;
      body.append(el("tr", { class: "day" }, el("td", { colspan: "9" }, BW.fmtDayLong(day.date),
        el("small", { text: `${day.total} companies` }))));
      day.items.forEach((item) => body.append(row(item)));
    }
    table.replaceChildren(el("table", { class: "data", style: "min-width:980px" },
      el("thead", {}, el("tr", {},
        el("th", { text: "Company" }), el("th", { text: "Reports" }),
        el("th", { class: "num", text: "EPS actual" }), el("th", { class: "num", text: "EPS forecast" }),
        el("th", { text: "Result" }),
        el("th", { class: "num", text: "Revenue actual" }), el("th", { class: "num", text: "Revenue forecast" }),
        el("th", { class: "num", text: "EPS last year" }), el("th", { class: "num", text: "Market cap" }))),
      body));
  }

  BW.weekNav(state, load);
  document.querySelectorAll("#result-seg button").forEach((button) =>
    button.addEventListener("click", () => {
      state.filter = button.dataset.filter;
      document.querySelectorAll("#result-seg button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      render();
    }));
  $("#search").addEventListener("input", BW.debounce((e) => { state.q = e.target.value.trim(); load(); }, 300));
  load();
  setInterval(() => load(), 60000);
})();
