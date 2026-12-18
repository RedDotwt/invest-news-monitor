/* News page: talks to /api/v1/news, /news/tags and /news/sources. */
(function () {
  const { el, $, api } = BW;
  const state = { page: 1, q: "", tag: "", source: "" };
  const list = $("#news"), more = $("#more"), count = $("#count");

  function article(item) {
    return el("article", { class: "news-item" },
      el("h3", {}, el("a", { href: item.url, target: "_blank", rel: "noopener noreferrer", text: item.title })),
      item.summary && el("p", { text: item.summary }),
      el("div", { class: "meta" },
        el("span", { text: item.source }),
        el("time", { datetime: item.published_at, text: BW.timeAgo(item.published_at) }),
        item.source.startsWith("Demo") && el("span", { class: "tag demo", text: "demo" }),
        item.tags.map((t) => el("span", { class: "tag", text: t }))));
  }

  async function load(append) {
    if (!append) state.page = 1;
    try {
      const data = await api("/news", { page: state.page, page_size: 20, q: state.q, tag: state.tag, source_id: state.source });
      if (!append) list.replaceChildren();
      if (!data.items.length && !append) {
        list.append(BW.empty("No news found", "Try a different search or clear the filters. If this is a fresh install, run the first sync from the admin panel."));
      }
      data.items.forEach((item) => list.append(article(item)));
      count.textContent = data.total ? `${data.total} articles` : "";
      more.hidden = state.page * data.page_size >= data.total;
    } catch (error) {
      list.replaceChildren(BW.empty("Could not load news", error.message));
    }
  }

  more.addEventListener("click", () => { state.page += 1; load(true); });
  $("#search").addEventListener("input", BW.debounce((e) => { state.q = e.target.value.trim(); load(); }, 300));
  $("#source").addEventListener("change", (e) => { state.source = e.target.value; load(); });

  async function init() {
    const [tags, sources] = await Promise.all([api("/news/tags").catch(() => []), api("/news/sources").catch(() => [])]);
    const chips = $("#tags");
    const make = (label, value) => el("button", {
      type: "button", "aria-pressed": String(state.tag === value),
      onclick: (e) => {
        state.tag = value;
        chips.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget)));
        load();
      },
    }, label);
    chips.append(make("All topics", ""));
    tags.forEach((t) => chips.append(make(`${t.tag} (${t.count})`, t.tag)));
    sources.forEach((s) => $("#source").append(el("option", { value: s.id, text: s.name })));
    load();
  }
  init();
})();
