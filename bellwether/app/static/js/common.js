/* Shared helpers. All external data is inserted with textContent (never innerHTML). */
(function () {
  const BW = (window.BW = {});

  BW.$ = (sel, root = document) => root.querySelector(sel);

  BW.el = function (tag, attrs, ...kids) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false) continue;
      node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return node;
  };
  const el = BW.el;

  BW.csrf = () => document.querySelector('meta[name="csrf-token"]').content;

  BW.api = async function (path, params) {
    const url = new URL("/api/v1" + path, window.location.origin);
    for (const [k, v] of Object.entries(params || {})) {
      if (v !== "" && v !== null && v !== undefined) url.searchParams.set(k, v);
    }
    const response = await fetch(url, { headers: { Accept: "application/json" } });
    if (!response.ok) {
      let detail = response.statusText;
      try { detail = (await response.json()).detail || detail; } catch (_) {}
      throw new Error(detail);
    }
    return response.json();
  };

  BW.debounce = (fn, ms) => {
    let timer;
    return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); };
  };

  // ----- dates (all week maths in the visitor's local time zone) -----
  BW.startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  BW.addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  BW.startOfWeek = (d) => {
    const s = BW.startOfDay(d);
    return BW.addDays(s, -((s.getDay() + 6) % 7)); // Monday first
  };
  BW.dayKey = (d) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  BW.fmtTime = (d) => d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  BW.fmtDayLong = (d) => d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
  BW.fmtWeekRange = (start, end) => {
    const o = { day: "numeric", month: "short" };
    return `${start.toLocaleDateString([], o)} – ${end.toLocaleDateString([], { ...o, year: "numeric" })}`;
  };
  BW.timeAgo = (iso) => {
    const seconds = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
    if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min ago`;
    if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
    return new Date(iso).toLocaleDateString([], { day: "numeric", month: "short" });
  };

  // ----- number formatting -----
  BW.fmtEps = (v) => (v === null || v === undefined ? null : (v < 0 ? "−" : "") + "$" + Math.abs(v).toFixed(2));
  BW.fmtBig = (v) => {
    if (v === null || v === undefined) return null;
    const abs = Math.abs(v);
    const [div, suffix] = abs >= 1e12 ? [1e12, "T"] : abs >= 1e9 ? [1e9, "B"] : abs >= 1e6 ? [1e6, "M"] : [1, ""];
    return "$" + (v / div).toFixed(div === 1 ? 0 : 2) + suffix;
  };

  // ----- small view pieces -----
  BW.dash = () => el("span", { class: "dash", text: "–" });
  BW.impact = (level) =>
    el("span", { class: `impact l${level}`, role: "img", "aria-label": ["", "Low", "Medium", "High"][level] + " impact" },
      el("i"), el("i"), el("i"));

  BW.empty = (title, text) => el("div", { class: "empty" }, el("strong", { text: title }), text);

  BW.notice = (box, notes) => {
    box.replaceChildren();
    for (const note of notes || []) {
      box.append(el("p", { class: "notice" }, note + " ", el("a", { href: "/plans", text: "See plans" })));
    }
  };

  /**
   * Day ruler: one button per day with an event-density bar.
   * days: [{key, date, total, hot}], selected: key | "all"
   */
  BW.renderRuler = function (root, days, selected, onSelect, hotLabel) {
    root.replaceChildren();
    const max = Math.max(1, ...days.map((d) => d.total));
    const sum = days.reduce((n, d) => n + d.total, 0);
    const todayKey = BW.dayKey(new Date());

    root.append(
      el("button", { type: "button", class: "all-week", "aria-pressed": String(selected === "all"),
                     onclick: () => onSelect("all") },
        el("span", { class: "wd", text: "Whole week" }),
        el("span", { class: "num", text: "All" }),
        el("span", { class: "cnt", text: `${sum} ${sum === 1 ? "item" : "items"}` })));

    for (const day of days) {
      const width = (day.total / max) * 100;
      const hotWidth = day.total ? (day.hot / max) * 100 : 0;
      root.append(
        el("button", { type: "button", "aria-pressed": String(selected === day.key), onclick: () => onSelect(day.key),
                       "aria-label": `${BW.fmtDayLong(day.date)}, ${day.total} items` },
          day.key === todayKey && el("span", { class: "today-dot", title: "Today" }),
          el("span", { class: "wd", text: day.date.toLocaleDateString([], { weekday: "short" }) }),
          el("span", { class: "num", text: String(day.date.getDate()) }),
          el("span", { class: "density" },
            el("i", { class: "hot", style: `width:${hotWidth}%` }),
            el("i", { class: "rest", style: `width:${Math.max(0, width - hotWidth)}%` })),
          el("span", { class: "cnt", text: day.total ? `${day.total}${day.hot ? ` · ${day.hot} ${hotLabel}` : ""}` : "none" })));
    }
  };

  /** Week navigation shared by the calendar and earnings pages. */
  BW.weekNav = function (state, onChange) {
    const label = BW.$("#week-label");
    const update = () => {
      label.textContent = BW.fmtWeekRange(state.weekStart, BW.addDays(state.weekStart, 6));
    };
    BW.$("#prev-week").addEventListener("click", () => { state.weekStart = BW.addDays(state.weekStart, -7); update(); onChange(true); });
    BW.$("#next-week").addEventListener("click", () => { state.weekStart = BW.addDays(state.weekStart, 7); update(); onChange(true); });
    BW.$("#this-week").addEventListener("click", () => { state.weekStart = BW.startOfWeek(new Date()); update(); onChange(true); });
    update();
    return update;
  };

  BW.defaultDay = (weekStart) => {
    const today = BW.startOfDay(new Date());
    return today >= weekStart && today < BW.addDays(weekStart, 7) ? BW.dayKey(today) : "all";
  };

  // time-zone label
  const tz = document.getElementById("tz");
  if (tz) tz.textContent = Intl.DateTimeFormat().resolvedOptions().timeZone.replace("_", " ");
})();
