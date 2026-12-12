/* The Mail panel: the user's Gmail, Superhuman-style -- splits across the top (each with its unread/total over the
whole inbox), the folders beside (and, with two accounts or more, "All inboxes" and each account above them; the
inbox's, Spam's and each label's unread as Gmail counts them), the list or the open thread, the sender beside that;
keyboard-first, with a command palette (⌘K). AI is shown with Galaxia's own mark (galaxia.svg). What a message says is drawn as DOM nodes
from its text, never as HTML; a message's HTML is drawn in a sandboxed frame (srcdoc, no scripts, a strict CSP, remote
pictures blocked until "Show images") on the panel's own background, its colours made to fit the theme (adapt). Links open through Galaxia (galaxia.ui.link). It reaches its backend
(galaxia_mail/backend.py) with galaxia.request, and is told what changed with galaxia.ui.onMessage. */
(async function () {
  "use strict";
  const galaxia = await Galaxia.connect();
  const W = window.MailWhen;
  const $ = (id) => document.getElementById(id);
  const el = (...a) => window.agKit.el(...a);
  const get = (path) => galaxia.request(path);
  const post = (path, body) => galaxia.request(path, body || {});
  const q = (o) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  const keep = {
    get(k, d) { try { const v = localStorage.getItem(`mail:${galaxia.instance.id}:${k}`); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem(`mail:${galaxia.instance.id}:${k}`, JSON.stringify(v)); } catch { /* storage off */ } },
  };
  const mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  const MOD = mac ? "⌘" : "Ctrl+";

  // ---------------------------------------------------------------- icons
  const P = 'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"';
  const SVG = {
    menu: `<path d="M3 4.5h10M3 8h10M3 11.5h10"/>`,
    search: `<circle cx="7" cy="7" r="4.2"/><path d="M10.2 10.2 13.5 13.5"/>`,
    gear: `<circle cx="8" cy="8" r="2.1"/><path d="M8 1.8v1.6M8 12.6v1.6M1.8 8h1.6M12.6 8h1.6M3.6 3.6l1.1 1.1M11.3 11.3l1.1 1.1M3.6 12.4l1.1-1.1M11.3 4.7l1.1-1.1"/>`,
    done: `<path d="M3.2 8.4 6.4 11.4 12.8 4.8"/>`,
    snooze: `<circle cx="8" cy="8.6" r="5.2"/><path d="M8 5.8v2.8l1.9 1.3M3 2.6 4.6 1.4M13 2.6 11.4 1.4"/>`,
    star: `<path d="M8 2.2l1.75 3.6 3.95.55-2.86 2.77.68 3.93L8 11.2l-3.52 1.85.68-3.93L2.3 6.35l3.95-.55z"/>`,
    starOn: `<path d="M8 2.2l1.75 3.6 3.95.55-2.86 2.77.68 3.93L8 11.2l-3.52 1.85.68-3.93L2.3 6.35l3.95-.55z" fill="currentColor"/>`,
    trash: `<path d="M3 4.5h10M6.2 4.5V3h3.6v1.5M4.4 4.5l.6 8.5h6l.6-8.5"/>`,
    label: `<path d="M2.5 3.5v4l6 6 5-5-6-6h-4z"/><circle cx="5.3" cy="5.8" r=".9" fill="currentColor"/>`,
    move: `<path d="M2 4.5h4.2L7.6 6H14v6.5H2z"/><path d="M7 9.2h4M9.5 7.6l1.6 1.6-1.6 1.6"/>`,
    unread: `<rect x="2.2" y="3.5" width="11.6" height="9" rx="1.6"/><path d="M2.8 4.5 8 8.6l5.2-4.1"/>`,
    read: `<path d="M2.2 6.6 8 2.6l5.8 4v6.2a.8.8 0 01-.8.8H3a.8.8 0 01-.8-.8z"/><path d="M2.6 7 8 10.6 13.4 7"/>`,
    back: `<path d="M13 8H3.5M7.5 4 3.5 8l4 4"/>`,
    reply: `<path d="M6.5 4 2.8 7.6l3.7 3.6"/><path d="M3 7.6h6.2c2.6 0 4.3 1.6 4.3 4.4"/>`,
    replyAll: `<path d="M8.5 4 4.8 7.6l3.7 3.6M5.5 4 1.8 7.6l3.7 3.6"/><path d="M5 7.6h5.2c2.6 0 4 1.6 4 4.4"/>`,
    forward: `<path d="M9.5 4l3.7 3.6-3.7 3.6"/><path d="M13 7.6H6.8c-2.6 0-4.3 1.6-4.3 4.4"/>`,
    clip: `<path d="M13 7.4 8 12.4a3.1 3.1 0 01-4.4-4.4l5.4-5.4a2 2 0 012.9 2.9L6.6 10.8a1 1 0 01-1.4-1.4l4.8-4.8"/>`,
    x: `<path d="M4 4l8 8M12 4l-8 8"/>`,
    send: `<path d="M2.5 8 13.5 2.8 10 13.2 7.6 8.6z"/><path d="M7.6 8.6 13.5 2.8"/>`,
    bold: `<path d="M5 3h3.6a2.4 2.4 0 010 4.8H5zM5 7.8h4.2a2.6 2.6 0 010 5.2H5z" stroke-width="1.7"/>`,
    italic: `<path d="M9.8 3H6.6M9.4 13H6.2M8.8 3 7.2 13"/>`,
    link: `<path d="M6.8 9.2a2.6 2.6 0 003.7 0l2-2a2.6 2.6 0 00-3.7-3.7l-.8.8M9.2 6.8a2.6 2.6 0 00-3.7 0l-2 2a2.6 2.6 0 003.7 3.7l.8-.8"/>`,
    ul: `<path d="M6 4.5h7.5M6 8h7.5M6 11.5h7.5"/><circle cx="3" cy="4.5" r=".8" fill="currentColor"/><circle cx="3" cy="8" r=".8" fill="currentColor"/><circle cx="3" cy="11.5" r=".8" fill="currentColor"/>`,
    ol: `<path d="M6.5 4.5H14M6.5 8H14M6.5 11.5H14M2.4 3.6l.9-.5v3M2.3 9.4c.2-.6 1.6-.7 1.6.1 0 .6-1.6 1.2-1.6 1.9h1.7"/>`,
    bell: `<path d="M4 11.2V7.4a4 4 0 018 0v3.8l1.1 1.2H2.9z"/><path d="M6.6 14a1.5 1.5 0 002.8 0"/>`,
    clock: `<circle cx="8" cy="8" r="5.8"/><path d="M8 4.8V8l2.2 1.4"/>`,
    inbox: `<path d="M2 9.2 3.8 3.5h8.4L14 9.2V12.5H2z"/><path d="M2 9.2h3.4l.9 1.6h3.4l.9-1.6H14"/>`,
    sent: `<path d="M2.5 8 13.5 2.8 10 13.2 7.6 8.6z"/>`,
    draft: `<path d="M3 13h2.6l7.2-7.2-2.6-2.6L3 10.4z"/><path d="M9.2 4.2l2.6 2.6"/>`,
    spam: `<path d="M8 1.8 13.5 4v3.6c0 3.3-2.3 5.6-5.5 6.6-3.2-1-5.5-3.3-5.5-6.6V4z"/><path d="M8 5v3.4M8 10.6v.2"/>`,
    archive: `<rect x="2" y="3" width="12" height="3" rx=".8"/><path d="M3 6v6.5h10V6M6.5 8.8h3"/>`,
    chevron: `<path d="M6 4l4 4-4 4"/>`,
    down: `<path d="M8 2.5v8M4.5 7l3.5 3.5L11.5 7M3 13.5h10"/>`,
    plus: `<path d="M8 3v10M3 8h10"/>`,
    undo: `<path d="M4.5 6.5h5.5a3.5 3.5 0 010 7H7"/><path d="M7 3.5l-3 3 3 3"/>`,
    expand: `<path d="M9.5 2.5h4v4M6.5 13.5h-4v-4M13.5 2.5 9 7M2.5 13.5 7 9"/>`,
    person: `<circle cx="8" cy="5.6" r="2.6"/><path d="M3 13.5c.6-2.6 2.6-3.9 5-3.9s4.4 1.3 5 3.9"/>`,
    doc: `<path d="M4 1.8h5.2L12.5 5v9.2H4z"/><path d="M9 1.8V5h3.5"/>`,
    reminder: `<path d="M8 2.2a4.6 4.6 0 104.6 4.6"/><path d="M12.6 2.4v3h-3"/><path d="M8 4.6V7l1.6 1"/>`,
    check: `<path d="M3.5 8.2 6.5 11 12.5 5"/>`,
  };
  function icon(name, size = 16) {
    const t = document.createElement("template");
    t.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 16 16" ${P} aria-hidden="true">${SVG[name] || ""}</svg>`;
    return t.content.firstChild;
  }
  function iconBtn(name, label, onclick, extra = {}) {
    return el("button", { type: "button", class: "icon-btn", "aria-label": label, title: label, onclick, ...extra }, icon(name));
  }
  // Galaxia's mark, wherever AI is shown: its own colours, sized to its line (about 14-16px inline, 18-20px in a header)
  function gx(size = 15) {
    return el("img", { src: "galaxia.svg", alt: "", class: "gx", width: String(size), height: String(size), draggable: "false", "aria-hidden": "true" });
  }

  // ---------------------------------------------------------------- names, faces
  function hue(s) { let h = 7; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h % 360; }
  function nameOf(p) { return !p ? "" : p.name || (p.address || "").split("@")[0]; }
  function initials(name) {
    const p = String(name || "?").replace(/[^\p{L}\p{N} ]/gu, "").trim().split(/\s+/).filter(Boolean);
    return ((p[0] || "?")[0] + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase();
  }
  function face(p, cls = "av") {
    return el("span", { class: cls, "aria-hidden": "true", style: `--h:${hue((p && p.address) || nameOf(p))}` }, initials(nameOf(p)));
  }
  const cap = (x) => (x ? x[0].toUpperCase() + x.slice(1) : x);
  function said(p) { return p ? (p.name ? `${p.name} <${p.address}>` : p.address) : ""; }
  // the user's own addresses: every account's, and each it sends from
  const mine = () => new Set(S.accounts.flatMap((a) => [a.address, ...(a.send_as || []).map((x) => x.address)]).filter(Boolean).map((x) => x.toLowerCase()));
  const isMe = (p) => !!p && mine().has((p.address || "").toLowerCase());
  function bytes(n) { return n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`; }

  // ---------------------------------------------------------------- what the panel holds
  const S = {
    setup: null, settings: { ai: {} }, account: {}, labels: [], splits: [], counts: { splits: {} },
    accounts: [], scope: keep.get("scope", ""),
    drafts: new Map(), activity: [], held: [],
    view: keep.get("view", "split:important"),
    rows: [], cur: 0, picked: new Set(), anchor: null, loading: false, listError: "", most: 100, more: false, behind: 0, paging: false,
    open: null, thread: null, threadError: "", folded: new Set(), shownQuotes: new Set(), shownImages: new Set(),
    triaging: new Set(), asks: [], compose: null, search: "", searches: [],
    navOpen: keep.get("nav", window.innerWidth > 900), screen: null, undos: [], mode: "whole", attached: [],
    reveal: false, frameH: new Map(), imagesFrom: new Set(), inviteReplies: new Map(),
  };
  const isSplit = (v) => v.startsWith("split:");
  // ---------------------------------------------------------------- accounts: all together ("all"), or one (its key)
  const many = () => S.accounts.length > 1;
  const acct = (key) => S.accounts.find((a) => a.key === key) || null;
  const defaultAcct = () => acct(S.setup && S.setup.default) || S.accounts[0] || null;
  const scoped = () => (S.scope && S.scope !== "all" && acct(S.scope) ? S.scope : "");
  const shown = (a) => (a ? a.label || a.address || "Account" : "");
  // the counts of what is in view: every account's, or the scoped one's
  function cnt() {
    const k = scoped();
    return (k && (S.counts.accounts || {})[k]) || S.counts || { splits: {} };
  }
  function acctDot(a, size = 8) {
    return el("span", { class: "adot", style: `--c:${(a && a.color) || "var(--muted)"};width:${size}px;height:${size}px`, "aria-hidden": "true" });
  }
  function scopeTo(key) {
    if (key !== "all" && !acct(key)) return;
    if (S.scope === key) return;
    S.scope = key;
    keep.set("scope", key);
    if (S.view.startsWith("label:") && key !== "all" && !S.view.startsWith(`label:${key}/`)) S.view = "split:important";
    go(S.view);
    toast(key === "all" ? "All inboxes" : shown(acct(key)), { id: "scope" });
  }
  const VIEWS = {
    inbox: ["Inbox", "inbox"], starred: ["Starred", "star"], snoozed: ["Snoozed", "snooze"], reminders: ["Reminders", "reminder"],
    sent: ["Sent", "sent"], drafts: ["Drafts", "draft"], scheduled: ["Scheduled", "clock"], done: ["Done", "archive"],
    spam: ["Spam", "spam"], trash: ["Trash", "trash"],
  };
  function labelOf(v) {
    const [key, id] = v.slice(6).includes("/") ? v.slice(6).split("/") : [(defaultAcct() || {}).key, v.slice(6)];
    const a = acct(key);
    return { a, lb: ((a && a.labels) || S.labels).find((x) => x.id === id) };
  }
  function viewName(v) {
    if (isSplit(v)) { const s = S.splits.find((x) => `split:${x.id}` === v); return s ? s.name : "Important"; }
    if (v.startsWith("label:")) { const { lb } = labelOf(v); return lb ? lb.name : "Label"; }
    if (v.startsWith("search:")) return `“${v.slice(7)}”`;
    return (VIEWS[v] || [v])[0];
  }

  // ---------------------------------------------------------------- the bar and the folders
  // no account yet (Mail on Google, not signed in): only what can work -- the folders' button, settings, the sign-in
  const none = () => !S.accounts.length;
  function noAccount() {
    if (S.setup && S.setup.provider === "sample") showSettings("accounts"); else showScreen(setupScreen);
  }
  // the inbox and its splits: their counts are of the whole inbox, and their lists are read a page at a time
  const paged = (v) => v === "inbox" || isSplit(v);
  const ZERO = { total: 0, unread: 0 };
  // a list's counts, of what is in view (every account's, or the scoped one's): a split's (over the whole inbox),
  // the inbox's or a folder's (Gmail's own numbers), a label's (Gmail's); null where there are none
  function viewCount(v) {
    const c = cnt();
    if (isSplit(v)) return (c.splits || {})[v.slice(6)] || ZERO;
    if (v === "inbox") return (c.folders || {}).inbox || { total: Object.values(c.splits || {}).reduce((a, x) => a + (x.total || 0), 0), unread: Object.values(c.splits || {}).reduce((a, x) => a + (x.unread || 0), 0) };
    const folder = { starred: "starred", sent: "sent", drafts: "drafts", spam: "spam", trash: "trash" }[v];
    if (folder) return (c.folders || {})[folder] || null;
    if (v.startsWith("label:")) { const { a, lb } = labelOf(v); return a && lb ? (((S.counts.accounts || {})[a.key] || {}).labels || {})[lb.id] || null : null; }
    return null;
  }
  const num = (n) => Number(n || 0).toLocaleString("en-US");
  const countWords = (c) => (c.total ? `${num(c.unread)} unread of ${num(c.total)} conversations` : "no conversations");
  function drawBar() {
    const box = $("splits");
    $("search-btn").hidden = none();
    if (none()) { window.agKit.patch(box, []); $("ask-btn").hidden = true; return; }
    // each split's tab: its name, then unread/total over the whole inbox ("3/25": the unread in the accent colour
    // when any; nothing when the split is empty). Its accessible name starts with its name and says the counts in words.
    const kids = S.splits.map((s) => {
      const v = `split:${s.id}`, c = viewCount(v);
      return el("button", {
        type: "button", role: "tab", class: `split${c.unread ? " has-unread" : ""}`, "aria-selected": String(S.view === v && !S.screen), "data-split": s.id,
        "aria-label": `${s.name}, ${countWords(c)}`, title: `${s.name}: ${countWords(c)} in your inbox (Tab / Shift+Tab)`, onclick: () => go(v),
      }, s.name, el("span", { class: "n" }, c.total ? [el("span", { class: "u" }, num(c.unread)), el("span", { class: "of" }, `/${num(c.total)}`)] : ""));
    });
    kids.push(el("button", { type: "button", class: "split add", title: "Add a split", "aria-label": "Add a split", onclick: () => showSettings("splits") }, icon("plus", 14)));
    window.agKit.patch(box, kids);
    // the tab in view kept in sight when the bar scrolls (a narrow panel)
    const on = box.querySelector('[aria-selected="true"]');
    if (on) {
      const b = box.getBoundingClientRect(), t = on.getBoundingClientRect();
      if (t.left < b.left) box.scrollLeft -= b.left - t.left + 8;
      else if (t.right > b.right - 18) box.scrollLeft += t.right - b.right + 18;
    }
    $("ask-btn").hidden = !(S.settings.ai || {}).ask;      // (Ask AI turned off in settings: its button gone)
  }

  function drawNav() {
    $("app").classList.toggle("nav-closed", !S.navOpen);
    $("nav-btn").setAttribute("aria-expanded", String(S.navOpen));
    const c = cnt();
    // as Gmail shows them: the inbox's unread (Gmail's own number, the whole inbox), Spam's unread, Drafts'; then
    // Mail's own: snoozed, reminders due, scheduled
    const n = { inbox: viewCount("inbox").unread, spam: ((c.folders || {}).spam || {}).unread, snoozed: c.snoozed, reminders: c.reminders,
      drafts: c.drafts, scheduled: c.scheduled };
    const closeNarrow = () => { if (window.innerWidth <= 760) toggleNav(false); };
    const item = (v, name, ic, count, extra = {}) => el("button", {
      type: "button", class: "nav-item", "aria-current": String(S.view === v && !S.screen), onclick: () => { go(v); closeNarrow(); }, ...extra,
    }, ic, el("span", { class: "nm" }, name), el("span", { class: "n" }, count ? num(count) : ""));
    const kids = none() ? [] : [
      el("div", { class: "nav-head" }, el("button", { type: "button", class: "compose-btn", onclick: () => openCompose({ mode: "new" }) }, icon("draft", 14), "Compose", el("kbd", {}, "C"))),
    ];
    if (many()) {      // All inboxes, then each account: its colour, its unread count; Ctrl+0..9
      const k = scoped();
      const per = S.counts.accounts || {};
      const one = (key, name, dot, unread, i) => el("button", {
        type: "button", class: "nav-item acct", "aria-current": String(key === "all" ? !k : k === key), "data-account": key,
        title: `${name} (Ctrl+${i})`, onclick: () => { scopeTo(key); closeNarrow(); },
      }, dot, el("span", { class: "nm" }, name), el("span", { class: "n" }, unread ? num(unread) : ""));
      kids.push(el("div", { class: "accts", role: "group", "aria-label": "Accounts" },
        one("all", "All inboxes", icon("inbox"), Object.values(per).reduce((t, x) => t + (x.unread || 0), 0), 0),
        ...S.accounts.map((a, i) => one(a.key, shown(a), acctDot(a, 9), (per[a.key] || {}).unread, i + 1))));
    }
    if (!none()) kids.push(...Object.entries(VIEWS).map(([v, [name, ic]]) => item(v, name, icon(ic), n[v])));
    const withLabels = S.accounts.filter((a) => (a.labels || []).length && (!scoped() || a.key === scoped()));
    if (withLabels.length) {
      kids.push(el("div", { class: "nav-sec" }, "Labels"));
      for (const a of withLabels) {      // each account's labels under it
        if (many()) kids.push(el("div", { class: "nav-sub" }, acctDot(a, 7), shown(a)));
        const own = ((S.counts.accounts || {})[a.key] || {}).labels || {};      // (each label's unread, as Gmail counts it)
        for (const lb of a.labels) kids.push(item(`label:${a.key}/${lb.id}`, lb.name, el("span", { class: "sw", style: lb.color ? `--c:${lb.color}` : "" }), (own[lb.id] || {}).unread));
      }
    } else if (!S.accounts.length && S.labels.length) {
      kids.push(el("div", { class: "nav-sec" }, "Labels"));
      for (const lb of S.labels) kids.push(item(`label:${lb.id}`, lb.name, el("span", { class: "sw", style: lb.color ? `--c:${lb.color}` : "" }), 0));
    }
    const foot = el("div", { class: "nav-foot" });
    if (S.activity.length) {
      foot.append(el("div", { class: "nav-sec", style: "padding:0 0 4px" }, "Done by agents"));
      foot.append(el("div", { class: "activity" }, S.activity.slice(0, 4).map((a) => el("div", { class: `act-item${a.undone ? " undone" : ""}` },
        el("span", { class: "tx" }, a.text), a.undone ? "" : el("button", { type: "button", onclick: () => undoAgent(a.n) }, "Undo")))));
    }
    const words = (st, last) => ({ connected: last ? `Synced ${window.agKit.ago(last)}` : "Connected", connecting: "Connecting…",
      offline: "Offline: showing what's kept", expired: "Signed out: sign in again", error: "Can't reach Gmail", off: "Not connected" }[st] || st);
    if (many()) {      // each account's state, said when it isn't fine; else when the last sync was
      const bad = S.accounts.filter((a) => a.status !== "connected" && a.status !== "connecting");
      for (const a of bad) foot.append(el("button", { type: "button", class: `conn ${a.status}`, title: a.error || "", onclick: () => showSettings("accounts") },
        el("span", { class: "dot" }), `${shown(a)}: ${words(a.status)}`));
      if (!bad.length) foot.append(el("span", { class: "conn connected" }, el("span", { class: "dot" }), words("connected", S.setup && S.setup.last_sync)));
    } else {
      const a = S.accounts[0];
      const st = (a && a.status) || (S.setup && S.setup.status) || "off";
      foot.append(el("span", { class: `conn ${st}`, title: (a && a.error) || (S.setup && S.setup.error) || "" }, el("span", { class: "dot" }), words(st, a ? a.last_sync : S.setup && S.setup.last_sync)));
      if (a && a.address) foot.append(el("span", {}, a.address));
    }
    kids.push(foot);
    window.agKit.patch($("nav"), kids);
  }
  function toggleNav(open = !S.navOpen) { S.navOpen = open; keep.set("nav", open); drawNav(); }

  // ---------------------------------------------------------------- the list
  const removesFrom = (action, view) => {
    if (isSplit(view) || view === "inbox") return ["done", "trash", "spam", "snooze", "move"].includes(action);
    return ({ starred: ["unstar", "trash"], spam: ["not_spam", "trash"], trash: ["untrash"], done: ["inbox", "trash", "spam"],
      snoozed: ["unsnooze", "trash"], reminders: ["done", "trash"] }[view] || ["trash"]).includes(action);
  };
  function placeholders() {
    return Array.from({ length: 9 }, (_, i) => el("div", { class: "ph", "aria-hidden": "true" },
      el("i", { style: `width:${120 + (i * 37) % 60}px` }), el("i", { style: `width:${140 + (i * 53) % 160}px` }), el("i", { style: "flex:1;opacity:.6" })));
  }

  function rowEl(r, i) {
    const cur = i === S.cur;
    const ai = S.settings.ai || {};
    const useSummary = S.settings.summary_in_list && ai.summaries;
    const thinking = useSummary && (S.triaging.has(r.id) || r.triaging) && !r.summary;
    const snip = thinking ? el("span", { class: "shimmer", "aria-label": "AI is summarizing" })
      : useSummary && r.summary ? el("span", { class: "snip ai", title: "AI summary" }, gx(13), r.summary) : el("span", { class: "snip" }, r.snippet);
    const chips = [];
    for (const m of r.marks || []) if (m !== "fyi") chips.push(el("span", { class: `chip mark ${m}` }, MARK[m] || m));
    if (r.snoozed && S.view === "snoozed") chips.push(el("span", { class: "chip snz" }, icon("snooze", 11), W.short(r.snoozed)));
    if (r.reminder && S.view === "reminders") chips.push(el("span", { class: "chip snz" }, icon("reminder", 11), W.short(r.reminder)));
    for (const lb of r.labels || []) if (!S.view.startsWith("label:") || S.view !== `label:${r.account}/${lb.id}`) chips.push(el("span", { class: "chip lb", style: lb.color ? `--c:${lb.color}` : "" }, lb.name));
    const agentDraft = [...S.drafts.values()].some((d) => d.thread === r.id);
    const who = r.who && r.who.length ? r.who.join(", ") : nameOf(r.from);
    const quick = el("span", { class: "quick" },
      ...(r.trash ? [quickBtn("undo", "Restore (#)", () => act("untrash", [r.id]))] : r.spam ? [quickBtn("inbox", "Not spam (!)", () => act("not_spam", [r.id]))]
        : r.snoozed ? [quickBtn("inbox", "Unsnooze (Shift+H)", () => act("unsnooze", [r.id]))]
          : r.inbox ? [quickBtn("done", "Done (E)", () => act("done", [r.id]))] : [quickBtn("inbox", "Move to inbox (Shift+E)", () => act("inbox", [r.id]))]),
      r.unread ? quickBtn("read", "Mark read (U)", () => act("read", [r.id])) : quickBtn("unread", "Mark unread (U)", () => act("unread", [r.id])),
      quickBtn("snooze", "Snooze (H)", (e) => snoozePicker([r.id], e.currentTarget)),
      quickBtn(r.starred ? "starOn" : "star", r.starred ? "Unstar (S)" : "Star (S)", () => act(r.starred ? "unstar" : "star", [r.id])),
      quickBtn("trash", "Trash (#)", () => act("trash", [r.id])));
    return el("div", {
      class: `row${r.unread ? " unread" : ""}${cur ? " cur" : ""}${S.picked.has(r.id) ? " picked" : ""}`,
      role: "option", "aria-selected": String(S.picked.has(r.id) || cur), "data-id": r.id, id: `row-${r.id}`,
      onclick: (e) => { const k = rowAt(r.id); if (k >= 0) rowClick(e, S.rows[k], k); },
    },
    el("span", { class: "lead" }, r.unread ? el("span", { class: "unread-dot", title: "Unread" }) : "",
      el("span", { class: "check", role: "checkbox", "aria-checked": String(S.picked.has(r.id)), "aria-label": "Select", onclick: (e) => { e.stopPropagation(); const k = rowAt(r.id); if (k >= 0) pick(r.id, k, e.shiftKey); } }, S.picked.has(r.id) ? icon("check", 11) : "")),
    el("span", { class: "who", title: who }, who, r.count > 1 ? el("span", { class: "cnt" }, String(r.count)) : ""),
    el("span", { class: "mid" }, el("span", { class: "subj" }, r.subject), chips.slice(0, 2), snip),
    el("span", { class: "end" }, r.draft || agentDraft ? el("span", { class: `chip ${agentDraft ? "ai-d" : "draft"}` }, agentDraft ? [gx(12), "AI draft"] : "Draft") : "",
      r.attachments ? el("span", { class: "ic", title: "Attachments" }, icon("clip", 13)) : "",
      r.starred ? el("span", { class: "ic", style: "color:var(--s4)", title: "Starred" }, icon("starOn", 13)) : "",
      many() && !scoped() && acct(r.account) ? el("span", { class: "ic acct-ic", title: shown(acct(r.account)) }, acctDot(acct(r.account), 8)) : "",
      el("span", { class: "t" }, W.rowTime(r.last)), quick));
  }
  // A row drawn again keeps its node -- its thread's -- and each part of it whose own markup is unchanged. The list is
  // drawn again whenever the backend tells of a change (the AI's sorting started or done, new mail, a sync); a row
  // whose markup changed was a new node then, and a click being made on it -- pressed on the old row, let go on the
  // new -- went nowhere: its quick buttons stay now, and the hover with them. A row's own listeners look it up by its
  // id when used (rowAt), so a kept node does what a new one would; a button's action is in its label, so a button
  // kept is one that does the same.
  function rowAt(id) { return S.rows.findIndex((x) => x.id === id); }
  function keepRows(box, kids) {
    const had = new Map();
    for (const n of box.children) if (n.classList.contains("row") && n.dataset.id) had.set(n.dataset.id, n);
    return kids.map((n) => {
      const old = n.nodeType === 1 && n.classList.contains("row") && n.dataset.id ? had.get(n.dataset.id) : null;
      if (!old) return n;
      for (const a of [...old.attributes]) if (!n.hasAttribute(a.name)) old.removeAttribute(a.name);
      for (const a of n.attributes) if (old.getAttribute(a.name) !== a.value) old.setAttribute(a.name, a.value);
      morph(old, n);
      return old;
    });
  }
  // a box's children made `fresh`, each child the same as one of them -- its data-key, else its markup -- kept, and none
  // moved that need not be: an email's frame taken out and put back is loaded again (drawn small, then grown: what is
  // below it jumps), a field taken out loses the user's focus
  function keepKids(box, fresh) {
    const id = (n) => (n.nodeType !== 1 ? `t:${n.textContent}` : n.dataset.key ? `k:${n.dataset.key}` : n.outerHTML);
    const had = new Map();
    for (const n of box.childNodes) had.set(id(n), [...(had.get(id(n)) || []), n]);
    placeKids(box, fresh.map((n) => { const same = had.get(id(n)); return (same && same.shift()) || n; }));
  }
  function placeKids(box, out) {     // (the ones gone taken out first: what stays, in its order, is never moved)
    const keep = new Set(out);
    for (const n of [...box.childNodes]) if (!keep.has(n)) n.remove();
    let at = box.firstChild;
    for (const n of out) {
      if (n === at) at = at.nextSibling;
      else box.insertBefore(n, at);
    }
  }
  function sameNode(a, b) {          // (the same tag and attributes, or the same text: its children aside)
    if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName) return false;
    if (a.nodeType !== 1) return a.nodeValue === b.nodeValue;
    if (a.attributes.length !== b.attributes.length) return false;
    for (const x of b.attributes) if (a.getAttribute(x.name) !== x.value) return false;
    return true;
  }
  function morph(old, fresh) {       // (old's children made fresh's, each the same kept in its place)
    const want = [...fresh.childNodes], have = [...old.childNodes];
    want.forEach((n, k) => {
      const o = have[k];
      if (o && sameNode(o, n)) { if (o.nodeType === 1) morph(o, n); }
      else if (o) old.replaceChild(n, o);
      else old.append(n);
    });
    for (const o of have.slice(want.length)) o.remove();
  }
  function quickBtn(ic, label, fn) {
    return el("button", { type: "button", "aria-label": label, title: label, onclick: (e) => { e.stopPropagation(); fn(e); } }, icon(ic, 15));
  }
  const MARK = { needs_reply: "Needs reply", waiting: "Waiting", meeting: "Meeting", fyi: "FYI", no_reply: "No reply yet" };

  function rowClick(e, r, i) {
    if (e.shiftKey) { pick(r.id, i, true); return; }
    if (e.metaKey || e.ctrlKey) { pick(r.id, i, false); return; }
    if (S.picked.size) { pick(r.id, i, false); return; }
    S.cur = i;
    openRow(r);
  }
  function pick(id, i, range) {
    if (range && S.anchor !== null) {
      const [a, b] = [Math.min(S.anchor, i), Math.max(S.anchor, i)];
      for (let k = a; k <= b; k++) if (S.rows[k]) S.picked.add(S.rows[k].id);
    } else {
      if (S.picked.has(id)) S.picked.delete(id); else S.picked.add(id);
      S.anchor = i;
    }
    S.cur = i;
    drawList();
  }

  function drawList() {
    const box = $("list");
    box.classList.toggle("selecting", S.picked.size > 0);
    const head = el("div", { class: "list-head" }, el("h2", {}, viewName(S.view)),
      S.view === "scheduled" || S.loading ? "" : el("span", { class: "sub" }, headCount()),
      el("span", { class: "grow" }), S.picked.size ? selBar() : "");
    if (S.view === "scheduled") { drawScheduled(box, head); return; }
    if (S.loading && !S.rows.length) { window.agKit.patch(box, [head, ...placeholders()]); return; }
    // the cursor's row scrolled to only when the user moved it (a key, a view opened, a thread left): a list drawn again
    // as the backend tells a change (a sync, new mail, the AI's sorting) stays where the user scrolled it
    const reveal = S.reveal;
    S.reveal = false;
    if (S.listError && !S.rows.length) { window.agKit.patch(box, [head, el("div", { class: "empty" }, S.listError)]); return; }
    const extra = [];
    if (S.view === "drafts") {
      const loose = [...S.drafts.values()].filter((d) => !d.thread);
      for (const d of loose) extra.push(agentDraftRow(d));
    }
    if (!S.rows.length && !extra.length) {
      window.agKit.patch(box, [head, isSplit(S.view) || S.view === "inbox" ? zero() : el("div", { class: "empty" }, emptyWords())]);
      return;
    }
    const kids = [head, ...extra, ...S.rows.map(rowEl)];
    const n = left();
    if (n || S.paging) {      // (more of the list's threads than read: the next page, also read as it's scrolled to its end)
      kids.push(el("div", { class: "more", "aria-live": "polite" }, el("span", {}, `${num(S.rows.length)} of ${num(S.rows.length + n)}`),
        el("button", { type: "button", class: "btn quiet", disabled: !!S.paging, onclick: () => more() }, S.paging ? "Loading…" : `Show ${num(Math.min(PAGE, n))} more`)));
    }
    window.agKit.patch(box, keepRows(box, kids));
    const c = reveal && $(`row-${S.rows[S.cur] && S.rows[S.cur].id}`);
    if (c) c.scrollIntoView({ block: "nearest" });
  }
  // the list's head: how many conversations it has (Gmail's own numbers, or the splits' over the whole inbox), and how
  // many are shown when that's fewer; else, where nothing counts it, the rows read
  function headCount() {
    if (S.view === "drafts") return "";          // (the folders' Drafts says how many)
    const c = viewCount(S.view);
    if (!c) return `${S.rows.length}${S.rows.length >= 100 ? "+" : ""}`;
    if (!c.total) return "";
    const n = S.rows.length;
    return `${n && n < c.total ? `${num(n)} of ` : ""}${num(c.total)}${c.unread && !isSplit(S.view) ? ` · ${num(c.unread)} unread` : ""}`;
  }
  function emptyWords() {
    return { starred: "No starred mail.", snoozed: "Nothing snoozed. Press H on a thread to bring it back later.",
      reminders: "No reminders. When you send, pick “Remind me” to get a thread back if no one replies.",
      sent: "Nothing sent yet.", drafts: "No drafts.", done: "Nothing marked done yet.", spam: "No spam. Nice.",
      trash: "Trash is empty." }[S.view] || (S.view.startsWith("search:") ? "No mail matches." : "Nothing here.");
  }
  function selBar() {
    const ids = [...S.picked];
    return el("span", { class: "sel-bar" }, el("span", { class: "lbl" }, `${ids.length} selected`),
      quickBtn("done", "Done (E)", () => act("done", ids)), quickBtn("snooze", "Snooze (H)", (e) => snoozePicker(ids, e.currentTarget)),
      quickBtn("label", "Label (L)", (e) => labelPicker(ids, "label", e.currentTarget)), quickBtn("unread", "Read / unread (U)", () => toggleRead(ids)),
      quickBtn("trash", "Trash (#)", () => act("trash", ids)), quickBtn("x", "Clear selection (Esc)", () => { S.picked.clear(); drawList(); }));
  }
  function agentDraftRow(d) {
    const open = () => openCompose({ mode: "new", prefill: d, agentDraft: d.id });
    return el("div", { class: "row", role: "button", tabindex: "0", "aria-label": `Draft by ${d.by_name || "an agent"}: ${d.subject || "(no subject)"}`, onclick: open,
      onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); open(); } } },
      el("span", { class: "lead" }), el("span", { class: "who" }, `To: ${(d.to || []).map(nameOf).join(", ") || "—"}`),
      el("span", { class: "mid" }, el("span", { class: "subj" }, d.subject || "(no subject)"), el("span", { class: "snip" }, d.text)),
      el("span", { class: "end" }, el("span", { class: "chip ai-d" }, `Draft by ${d.by_name || "an agent"}`)));
  }
  function drawScheduled(box, head) {
    const items = S.held.filter((h) => h.kind === "later" && h.state === "waiting");
    if (!items.length) { window.agKit.patch(box, [head, el("div", { class: "empty" }, "Nothing scheduled. In a message, the clock button sends it later.")]); return; }
    window.agKit.patch(box, [head, ...items.map((h) => {
      const c = h.data.compose;
      return el("div", { class: "row", role: "option" }, el("span", { class: "lead" }, icon("clock", 14)),
        el("span", { class: "who" }, `To: ${(c.to || []).map(nameOf).join(", ")}`),
        el("span", { class: "mid" }, el("span", { class: "subj" }, c.subject || "(no subject)"), el("span", { class: "snip" }, c.text || "")),
        el("span", { class: "end" }, el("span", { class: "chip snz" }, W.ahead(h.at)),
          el("button", { type: "button", class: "btn quiet", onclick: async () => {
            try { const got = await post("scheduled/cancel", { id: h.id }); S.held = S.held.filter((x) => x.id !== h.id); drawList(); openCompose({ mode: "new", prefill: got.compose }); toast("Unscheduled: it's back in a draft."); } catch (e) { toast(why(e)); }
          } }, "Edit")));
    })]);
  }

  function zero() {
    const total = Object.values(S.counts.splits || {}).reduce((a, x) => a + (x.total || 0), 0);
    const art = `<svg viewBox="0 0 340 190" role="img" aria-label="A calm sunrise over hills">
      <defs><linearGradient id="zs" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--s4)" stop-opacity=".9"/><stop offset="1" stop-color="var(--s2)" stop-opacity=".75"/></linearGradient>
      <linearGradient id="zk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--s1)" stop-opacity=".08"/><stop offset="1" stop-color="var(--s4)" stop-opacity=".10"/></linearGradient></defs>
      <rect x="0" y="0" width="340" height="190" rx="22" fill="url(#zk)"/>
      <g class="sun"><circle cx="170" cy="118" r="38" fill="url(#zs)"/></g>
      <path d="M0 132 C60 108 110 112 170 128 C230 144 280 120 340 110 L340 190 L0 190 Z" style="fill:color-mix(in srgb, var(--s3) 32%, var(--surface))"/>
      <path d="M0 150 C70 132 130 150 190 152 C250 154 300 138 340 136 L340 190 L0 190 Z" style="fill:color-mix(in srgb, var(--s3) 52%, var(--surface))"/>
      <path d="M0 168 C90 158 160 172 240 168 C290 166 320 160 340 158 L340 190 L0 190 Z" style="fill:color-mix(in srgb, var(--s6) 55%, var(--surface))"/>
      <path d="M58 52 q6 -5 12 0 q6 -5 12 0" fill="none" stroke="var(--ink-2)" stroke-width="1.4" stroke-linecap="round" opacity=".45"/>
      <path d="M252 40 q5 -4 10 0 q5 -4 10 0" fill="none" stroke="var(--ink-2)" stroke-width="1.3" stroke-linecap="round" opacity=".35"/></svg>`;
    const t = document.createElement("template");
    t.innerHTML = art.trim();
    const others = total ? `${total} in your other splits.` : "Every split is clear.";
    return el("div", { class: "zero" }, t.content.firstChild, el("h2", {}, "Inbox zero"),
      el("p", {}, isSplit(S.view) ? `Nothing left in ${viewName(S.view)}. ${others}` : "You're all caught up."));
  }

  // a list opened: drawn from what is kept first, then asked again
  let listAsk = 0;
  // All and the splits (what the tabs count) are read a page at a time: more as the list is scrolled to its end
  const PAGE = 100;
  async function go(view, opts = {}) {
    if (none()) { noAccount(); return; }
    if (S.compose && !S.compose.inline && opts.keepCompose !== true) { /* a new message stays open over the list */ }
    S.screen = null;
    $("screen").hidden = true;
    closeThread(false);
    $("list").hidden = false;              // (from a screen -- settings, sign-in -- the list shown again)
    if (view !== S.view) { S.picked.clear(); S.cur = 0; S.rows = []; $("list").scrollTop = 0; }
    S.reveal = true;
    S.most = PAGE; S.more = false; S.behind = 0; S.paging = false;
    S.view = view;
    if (!view.startsWith("search:")) keep.set("view", view);
    $("searchbar").hidden = !view.startsWith("search:");
    drawBar(); drawNav();
    await loadList(opts);
    reportView();
  }
  async function loadList(opts = {}) {
    const ask = ++listAsk, view = S.view;
    S.loading = true; S.listError = "";
    drawList();
    try {
      const most = paged(view) ? S.most : undefined;
      let got = await get(`list?${q({ view, account: scoped(), most })}`);
      if (ask !== listAsk) return;
      if (paged(view) && got.behind && (got.rows || []).length < most) {
        // short of a page, with more of it in the mailbox than kept: what's kept drawn, then the next ones fetched
        S.rows = got.rows || []; S.loading = false; S.paging = true; S.behind = got.behind; S.more = true;
        drawList();
        got = await get(`list?${q({ view, account: scoped(), most, past: 1 })}`);
        if (ask !== listAsk) return;
      }
      if (view === "scheduled") S.held = (S.held || []).filter((h) => h.kind !== "later").concat(got.held || []);
      else S.rows = got.rows || [];
      S.behind = got.behind || 0;
      S.more = !!most && (S.rows.length >= most || S.behind > 0);      // (a whole page came, or the mailbox has more)
      S.loading = false; S.paging = false;
      if (S.cur >= S.rows.length) S.cur = Math.max(0, S.rows.length - 1);
      drawList();
      if (!isSplit(view) && !["inbox", "scheduled", "reminders"].includes(view) && !opts.cachedOnly) {
        const fresh = await get(`list?${q({ view, fresh: 1, account: scoped() })}`);
        if (ask !== listAsk) return;
        S.rows = fresh.rows || [];
        if (S.cur >= S.rows.length) S.cur = Math.max(0, S.rows.length - 1);
        drawList();
      }
    } catch (e) {
      if (ask !== listAsk) return;
      S.loading = false; S.paging = false; S.listError = why(e);
      drawList();
    }
  }
  // how many of the inbox's or a split's conversations aren't in the list yet (its count less the rows read, or at
  // least those the mailbox has past what's kept), when there may be more
  function left() {
    if (!S.more || !paged(S.view)) return 0;
    return Math.max(0, viewCount(S.view).total - S.rows.length, S.behind || 0);
  }
  // the next page read, the rows already there kept (the cursor and the scroll stay)
  function more() {
    if (S.paging || !left()) return;
    S.paging = true;
    S.most += PAGE;
    drawList();
    loadList({ cachedOnly: true });
  }
  $("list").addEventListener("scroll", () => {
    const box = $("list");
    if (box.scrollTop + box.clientHeight > box.scrollHeight - 600) more();
  }, { passive: true });
  function belongs(r) {
    const v = S.view;
    if (scoped() && r.account && r.account !== scoped()) return false;
    if (isSplit(v)) return r.inbox && !r.spam && !r.trash && `split:${r.split}` === v;
    if (v === "inbox") return r.inbox && !r.spam && !r.trash;
    if (v === "starred") return r.starred && !r.trash;
    if (v === "spam") return r.spam;
    if (v === "trash") return r.trash;
    if (v === "done") return !r.inbox && !r.spam && !r.trash;
    if (v === "snoozed") return !!r.snoozed;
    if (v.startsWith("label:")) { const { a, lb } = labelOf(v); return !!lb && (!a || r.account === a.key) && (r.labels || []).some((x) => x.id === lb.id) && !r.trash; }
    return null;    // (sent, drafts, a search: as the list was read)
  }
  // rows the backend told: put in place, taken out, or added (in time order) where they belong now
  function mergeRows(rows) {
    if (!rows || !rows.length) return;
    const curId = S.rows[S.cur] && S.rows[S.cur].id;
    for (const r of rows) {
      const at = S.rows.findIndex((x) => x.id === r.id);
      const b = belongs(r);
      if (at >= 0) {
        if (b === false) S.rows.splice(at, 1); else S.rows[at] = r;
      } else if (b === true) {
        let k = S.rows.findIndex((x) => x.last < r.last);
        if (k < 0) k = S.rows.length;
        S.rows.splice(k, 0, r);
      }
      if (S.thread && S.thread.thread.id === r.id) Object.assign(S.thread.thread, r);
    }
    const k = S.rows.findIndex((x) => x.id === curId);
    if (k >= 0) S.cur = k;
    else if (S.cur >= S.rows.length) S.cur = Math.max(0, S.rows.length - 1);
  }

  // ---------------------------------------------------------------- a thread
  function openRow(r) {
    if (S.view === "drafts" && r.count === 0) { openDraftThread(r.id); return; }
    openThread(r.id);
  }
  async function openDraftThread(id) {
    try {
      const got = await get(`thread?${q({ id })}`);
      if (got.own_draft) openCompose({ mode: "new", prefill: got.own_draft, draftId: got.own_draft.draft_id });
    } catch (e) { toast(why(e)); }
  }
  let threadAsk = 0;
  async function openThread(id, opts = {}) {
    const ask = ++threadAsk;
    if (S.open !== id) pendingReply = null;
    // a reply being written stays while its own thread is read again (the backend told of a change in it)
    if (S.compose && S.compose.inline && S.open !== id) closeCompose(true);
    S.open = id; S.threadError = "";
    const again = !!opts.keep && S.open === id && S.thread && S.thread.thread.messages;   // (the same thread, read again)
    const known = S.rows.find((r) => r.id === id);
    if (!again) {
      S.thread = known ? { thread: { ...known, messages: null }, ai: {}, drafts: [] } : null;
      $("list").hidden = true; $("thread").hidden = false; $("searchbar").hidden = true;
      drawThread();
      $("thread").scrollTop = 0;
    }
    try {
      const got = await get(`thread?${q({ id, fresh: opts.fresh ? 1 : null })}`);
      if (ask !== threadAsk || S.open !== id) return;
      S.thread = got;
      S.open = got.thread.id;
      const msgs = got.thread.messages;
      // earlier messages folded, unless read again: then as the user left them (new ones open)
      S.folded = again ? new Set([...S.folded].filter((x) => msgs.slice(0, -1).some((m) => m.id === x)))
        : new Set(msgs.slice(0, -1).filter((m) => !m.unread).map((m) => m.id));
      drawThread();
      if (opts.message) { const m = document.querySelector(`[data-mid="${CSS.escape(opts.message)}"]`); if (m) m.scrollIntoView({ block: "start" }); }
      if (got.thread.unread && !again) { act("read", [got.thread.id], { quiet: true }); }
      drawSide();
      if (pendingReply) openCompose(pendingReply);
      else if (got.own_draft && !S.compose) openCompose({ mode: "reply", prefill: got.own_draft, draftId: got.own_draft.draft_id, quietOpen: true });
    } catch (e) {
      if (ask !== threadAsk) return;
      S.threadError = why(e);
      drawThread();
    }
    reportView();
  }
  function closeThread(redraw = true) {
    pendingReply = null;
    if (!S.open) return;
    if (S.compose && S.compose.inline) closeCompose(true);
    S.open = null; S.thread = null; S.reveal = true;     // (back in the list: on the thread's row)
    $("thread").hidden = true; $("side").hidden = true; $("list").hidden = false;
    $("searchbar").hidden = !S.view.startsWith("search:");
    if (redraw) { drawList(); reportView(); }
    $("main").focus({ preventScroll: true });
  }

  function chipsOf(t) {
    const out = [];
    if (many() && acct(t.account)) out.push(el("span", { class: "chip acct-chip", title: acct(t.account).address }, acctDot(acct(t.account), 7), shown(acct(t.account))));
    for (const m of t.marks || []) out.push(el("span", { class: `chip mark ${m}` }, MARK[m] || m));
    if (t.snoozed) out.push(el("span", { class: "chip snz" }, icon("snooze", 11), `Snoozed until ${W.ahead(t.snoozed)}`));
    if (t.reminder) out.push(el("span", { class: "chip snz" }, icon("reminder", 11), `Remind ${W.ahead(t.reminder)} if no reply`));
    for (const lb of t.labels || []) out.push(el("span", { class: "chip lb", style: lb.color ? `--c:${lb.color}` : "" }, lb.name));
    if (t.spam) out.push(el("span", { class: "chip" }, "Spam"));
    if (t.trash) out.push(el("span", { class: "chip" }, "Trash"));
    return out;
  }
  // what had the keyboard's focus in a box redrawn: found again after (by its message, its kind and its name), so a
  // thread drawn again as the backend tells something never takes the user's place away
  function focusKey(box) {
    const a = document.activeElement;
    if (!a || a === box || !box.contains(a)) return null;
    const mid = a.closest("[data-mid]");
    return { mid: mid ? mid.dataset.mid : "", tag: a.tagName, cls: a.className, name: a.getAttribute("aria-label") || a.getAttribute("title") || "" };
  }
  function refocus(box, k) {
    if (!k || box.contains(document.activeElement) && document.activeElement !== box) return;
    const scope = k.mid ? box.querySelector(`[data-mid="${CSS.escape(k.mid)}"]`) : box;
    if (!scope) return;
    const same = [...scope.querySelectorAll(k.tag)].filter((n) => n.className === k.cls);
    const n = same.find((x) => (x.getAttribute("aria-label") || x.getAttribute("title") || "") === k.name) || (k.mid ? same[0] : null);
    if (n) n.focus({ preventScroll: true });
  }
  function drawThread() {
    const box = $("thread");
    if (!S.thread) {
      window.agKit.patch(box, [el("div", { class: "t-head" }, backBtn()), S.threadError ? el("div", { class: "empty" }, S.threadError) : el("div", { class: "t-body" }, placeholders())]);
      return;
    }
    const k = focusKey(box);
    TH = frameTheme();
    const t = S.thread.thread;
    const acts = el("div", { class: "t-actions" },
      t.trash ? tBtn("undo", "Restore (#)", () => act("untrash", [t.id])) : t.spam ? tBtn("inbox", "Not spam (!)", () => act("not_spam", [t.id]))
        : t.snoozed ? tBtn("inbox", "Unsnooze (Shift+H)", () => act("unsnooze", [t.id]))
          : t.inbox ? tBtn("done", "Done (E)", () => act("done", [t.id])) : tBtn("inbox", "Move to inbox (Shift+E)", () => act("inbox", [t.id])),
      tBtn("snooze", "Snooze (H)", (e) => snoozePicker([t.id], e.currentTarget)),
      tBtn(t.starred ? "starOn" : "star", t.starred ? "Unstar (S)" : "Star (S)", () => act(t.starred ? "unstar" : "star", [t.id]), { "aria-pressed": String(!!t.starred) }),
      tBtn("label", "Label (L)", (e) => labelPicker([t.id], "label", e.currentTarget), { class: "wide" }),
      tBtn("move", "Move (V)", (e) => labelPicker([t.id], "move", e.currentTarget), { class: "wide" }),
      tBtn("unread", "Mark unread (U)", () => { act("unread", [t.id]); closeThread(); }, { class: "wide" }),
      t.trash ? "" : tBtn("trash", "Trash (#)", () => act("trash", [t.id])));
    const head = el("div", { class: `t-head${box.scrollTop > 4 ? " stuck" : ""}` }, backBtn(), el("div", { class: "t-title" }, el("h1", {}, t.subject || "(no subject)"),
      el("div", { class: "t-chips" }, chipsOf(t))), acts);
    const main = [];
    const ai = S.thread.ai || {};
    const aiOn = S.settings.ai || {};
    if (aiOn.summaries && (ai.summary || S.triaging.has(t.id))) {
      main.push(el("div", { class: "summary", role: "note", "aria-label": "AI summary" }, gx(16),
        ai.summary ? el("span", {}, ai.summary) : el("span", { class: "shimmer", "aria-label": "AI is summarizing" })));
    }
    const msgs = t.messages;
    let reply = null;
    if (!msgs) main.push(...placeholders().slice(0, 3));
    else {
      // the messages drawn before kept where they are when they are the same (msgKey): only a new or changed one drawn
      const list = box.querySelector(":scope > .t-body.live > .t-main > .msgs") || el("div", { class: "msgs", "data-key": "msgs" });
      const had = new Map([...list.children].map((n) => [n.dataset.key, n]));
      placeKids(list, msgs.map((m, i) => { const last = i === msgs.length - 1, mk = msgKey(m, last); return had.get(mk) || msgEl(m, last, mk); }));
      main.push(list);
      for (const d of S.thread.drafts || []) main.push(agentDraftCard(d));
      if (aiOn.replies && (ai.replies || []).length && !(S.thread.drafts || []).length && !(S.compose && S.compose.inline)) {
        main.push(el("div", { class: "replies", "aria-label": "Suggested replies" }, ai.replies.map((txt) =>
          el("button", { type: "button", class: "reply-chip", onclick: () => openCompose({ mode: "reply", text: txt }) }, gx(14), txt))));
      }
      reply = S.compose && S.compose.inline ? S.compose.node : el("button", { type: "button", class: "reply-box", onclick: () => openCompose({ mode: "reply" }) },
        icon("reply", 15), el("span", { class: "grow" }, `Reply to ${nameOf(lastInbound(msgs).from) || "this thread"}…`),
        el("kbd", {}, "R"), el("kbd", {}, "A"), el("kbd", {}, "F"));
    }
    // the head and what is read drawn again; the reply below kept where it is (a reply being written never moved)
    let body = box.querySelector(":scope > .t-body.live");
    if (!body) {
      body = el("div", { class: "t-body live" }, el("div", { class: "t-main" }), el("div", { class: "t-reply" }));
      box.replaceChildren(head, body);
    } else box.querySelector(":scope > .t-head").replaceWith(head);
    keepKids(body.querySelector(".t-main"), main);
    const slot = body.querySelector(".t-reply");
    if (!reply) slot.replaceChildren();
    else if (slot.firstChild !== reply || slot.childNodes.length !== 1) slot.replaceChildren(reply);
    box.onscroll = () => { const h = box.querySelector(":scope > .t-head"); if (h) h.classList.toggle("stuck", box.scrollTop > 4); };
    refocus(box, k);
  }
  function backBtn() {
    return el("button", { type: "button", class: "icon-btn back", "aria-label": "Back to the list (Esc)", title: "Back (Esc)", onclick: () => closeThread() }, icon("back"));
  }
  function tBtn(ic, label, fn, extra = {}) {
    return el("button", { type: "button", "aria-label": label, title: label, onclick: fn, ...extra }, icon(ic));
  }
  function lastInbound(msgs) {
    const them = (msgs || []).filter((m) => !m.mine);
    return them[them.length - 1] || (msgs || [])[msgs.length - 1] || {};
  }

  // what a message is drawn from: drawn again with the same, it is kept as it is -- its email's frame never loaded again,
  // so a thread read again (a sync; the reply being written, saved to Drafts, changes the thread) never moves under the user.
  // A kept message's controls act by its id (S.shownImages, S.imagesFrom, S.folded ...), never on the message object they
  // were drawn from: a thread read again brings new ones
  function msgKey(m, last) {
    const folded = S.folded.has(m.id) && !last;
    return hash(JSON.stringify([m.id, folded, last, S.shownQuotes.has(m.id), imagesShown(m), (TH || frameTheme()).key, !!m.mine, m.from || null,
      m.to || [], m.cc || [], W.fullTime(m.date), (m.attachments || []).map((a) => [a.id || a.cid || "", a.name || "", !!a.inline]),
      m.remote_images ? 1 : 0, m.html || "", m.text || ""]));
  }
  function hash(s) {                  // (FNV-1a, 32 bits)
    let h = 0x811c9dc5;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193); }
    return (h >>> 0).toString(36);
  }
  const imagesShown = (m) => !!(m.images_ok || S.shownImages.has(m.id) || S.imagesFrom.has(((m.from || {}).address || "").toLowerCase()) || S.settings.images === "always");
  function msgEl(m, last, key) {
    const folded = S.folded.has(m.id) && !last;
    const to = [...(m.to || []), ...(m.cc || [])].map((p) => (isMe(p) ? "me" : nameOf(p))).join(", ");
    const fold = () => { if (S.folded.has(m.id)) S.folded.delete(m.id); else if (!last) S.folded.add(m.id); drawThread(); const h = document.querySelector(`[data-mid="${CSS.escape(m.id)}"] .msg-head`); if (h) h.focus({ preventScroll: true }); };
    const head = el("div", { class: "msg-head", ...(last ? {} : { role: "button", tabindex: "0", "aria-expanded": String(!folded), "aria-label": `${folded ? "Show" : "Fold"} the message from ${nameOf(m.from)}` }),
      onclick: fold, onkeydown: (e) => { if (!last && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.stopPropagation(); fold(); } } },
      face(m.from), el("div", { class: "msg-who" }, el("span", { class: "nm" }, m.mine ? "Me" : nameOf(m.from)),
        folded ? "" : el("span", { class: "ad" }, m.from && m.from.address ? `<${m.from.address}>` : ""),
        el("div", { class: "to" }, `to ${to || "—"}`)),
      folded ? el("span", { class: "snip" }, (m.text || "").replace(/\s+/g, " ").slice(0, 140)) : "",
      folded && (m.attachments || []).some((a) => !a.inline) ? el("span", { class: "ic", title: (m.attachments || []).filter((a) => !a.inline).map((a) => a.name).join(", ") }, icon("clip", 13)) : "",
      el("span", { class: "t", title: new Date(m.date * 1000).toLocaleString() }, W.fullTime(m.date)));
    const node = el("article", { class: `msg${folded ? " folded" : ""}`, "data-mid": m.id, "data-key": key || msgKey(m, last), "aria-label": `Message from ${nameOf(m.from)}` }, head);
    if (folded) return node;
    const body = el("div", { class: "msg-body" });
    if (m.html) body.append(...htmlBody(m));
    else body.append(...plainBody(m));
    const atts = (m.attachments || []).filter((a) => !a.inline);
    if (atts.length) body.append(el("div", { class: "atts" }, atts.map((a) => attEl(m, a))));
    node.append(body);
    return node;
  }

  // plain text: its own words, then what it quotes folded behind "•••"
  function plainBody(m) {
    const lines = (m.text || "").replace(/\s+$/, "").split("\n");
    let cut = lines.findIndex((ln, i) => /^On .{4,200}wrote:\s*$/.test(ln.trim()) && (lines[i + 1] || "").trim().startsWith(">"));
    if (cut < 0) cut = lines.findIndex((ln, i) => ln.trim().startsWith(">") && lines.slice(i).every((x) => !x.trim() || x.trim().startsWith(">")));
    if (cut < 0) cut = lines.findIndex((ln) => ln.trim() === "---------- Forwarded message ---------");
    const own = cut >= 0 ? lines.slice(0, cut) : lines;
    const out = [el("div", { class: "plain" }, linkify(own.join("\n").replace(/\s+$/, "")))];
    if (cut >= 0) {
      const shown = S.shownQuotes.has(m.id);
      out.push(el("button", { type: "button", class: "fold-btn", "aria-expanded": String(shown), "aria-label": shown ? "Hide quoted text" : "Show quoted text",
        onclick: () => { if (shown) S.shownQuotes.delete(m.id); else S.shownQuotes.add(m.id); drawThread(); } }, "•••"));
      if (shown) out.push(el("div", { class: "plain quoted" }, linkify(lines.slice(cut).join("\n"))));
    }
    return out;
  }
  const URLISH = /(https?:\/\/[^\s<>"')\]]+[^\s<>"')\].,;:!?])|(mailto:[^\s<>"']+)|([\w.+-]+@[\w-]+\.[\w.-]+\w)/g;
  function linkify(text) {
    const out = [];
    let at = 0;
    for (const m of text.matchAll(URLISH)) {
      if (m.index > at) out.push(text.slice(at, m.index));
      const href = m[1] || m[2] || `mailto:${m[3]}`;
      out.push(el("a", { href, rel: "noopener noreferrer", onclick: (e) => { e.preventDefault(); openUrl(href); } }, m[0]));
      at = m.index + m[0].length;
    }
    if (at < text.length) out.push(text.slice(at));
    return out;
  }
  function openUrl(href) {
    if (/^mailto:/i.test(href)) {
      const addr = decodeURIComponent(href.slice(7).split("?")[0]);
      openCompose({ mode: "new", prefill: { to: [{ name: "", address: addr }] } });
      return;
    }
    if (!/^https?:\/\//i.test(href)) return;
    galaxia.ui.link(href).catch(() => { window.open(href, "_blank", "noopener,noreferrer"); });
  }

  function inviteReply(href) {
    let url;
    try { url = new URL(href); } catch { return null; }
    if (!["https://calendar.google.com", "https://www.google.com"].includes(url.origin) || url.username || url.password ||
        !/^\/calendar\/(?:u\/[0-9]+\/)?event$/.test(url.pathname)) return null;
    const values = (name) => url.searchParams.getAll(name);
    const [action] = values("action"), [eid] = values("eid"), [choice] = values("rst");
    if ([values("action"), values("eid"), values("rst")].some((v) => v.length !== 1) || action !== "RESPOND" ||
        !/^[A-Za-z0-9_-]{1,2048}={0,2}$/.test(eid) || !["1", "2", "3"].includes(choice)) return null;
    return { eid, choice };
  }

  const inviteChoices = [["1", "accepted", "Yes"], ["3", "tentative", "Maybe"], ["2", "declined", "No"]];
  function paintInvite(row, reply) {
    const event = reply.event;
    row.querySelector(".invite-event").replaceChildren(event ?
      el("strong", {}, event.title) : "", event ? el("span", {}, `Organized by ${event.organizer} · Google Calendar`) : "");
    row.querySelector(".invite-choices").hidden = !event;
    for (const button of row.querySelectorAll("[data-response]")) {
      button.disabled = !event || !!reply.sending;
      button.setAttribute("aria-pressed", String(button.dataset.response === event?.response));
    }
    const status = row.querySelector(".invite-status");
    status.replaceChildren(reply.text || "");
    if (reply.fallback) status.append(el("button", { type: "button", onclick: () => openUrl(reply.fallback) }, "Respond in Google Calendar"));
    if (reply.retry) status.append(el("button", { type: "button", onclick: reply.retry }, "Check invitation again"));
  }

  function showInvite(key, reply) {
    S.inviteReplies.set(key, reply);
    const row = document.querySelector(`[data-invite="${CSS.escape(key)}"]`);
    if (row) paintInvite(row, reply);
  }

  async function checkInvite(key, message, { link, href }) {
    showInvite(key, { text: "Checking Google Calendar…" });
    try {
      const event = await post("invite/preview", { message, ...link });
      showInvite(key, { event });
    } catch (err) {
      showInvite(key, { text: why(err), fallback: href, retry: () => checkInvite(key, message, { link, href }) });
    }
  }

  async function sendInviteReply(key, message, { link, href }) {
    const previous = S.inviteReplies.get(key);
    if (!previous?.event || previous.sending) return;
    const { event } = previous;
    showInvite(key, { event, sending: true, text: "Sending RSVP…" });
    try {
      const saved = await post("invite/respond", { message, ...link, etag: event.etag });
      const label = inviteChoices.find(([, value]) => value === saved.response)?.[2];
      showInvite(key, { event: saved, text: `RSVP sent · ${label}` });
    } catch (err) {
      showInvite(key, { text: why(err), fallback: href, retry: () => checkInvite(key, message, { link, href }) });
    }
  }

  function inviteControls(doc, message) {
    const links = [];
    for (const a of doc.querySelectorAll("a[href]")) {
      if (a.closest(".mx-q")) continue;
      const href = a.getAttribute("href");
      const link = inviteReply(href);
      if (link) links.push({ a, href, link });
    }
    if (new Set(links.map(({ link }) => link.eid)).size !== 1) return null;
    const key = `${message}:${links[0].link.eid}`;
    const choices = [];
    for (const [choice, response, label] of inviteChoices) {
      const match = links.find(({ link }) => link.choice === choice);
      if (match) choices.push(el("button", { type: "button", "data-response": response,
        onclick: () => sendInviteReply(key, message, match) }, label));
    }
    for (const { a } of links) a.remove();
    const eventId = `invite-event-${key}`;
    const row = el("div", { class: "invite-reply", "data-invite": key },
      el("div", { class: "invite-event", id: eventId }),
      el("div", { class: "invite-choices", role: "group", "aria-label": "Respond to Calendar invitation", "aria-describedby": eventId },
        el("span", {}, "Going?"), ...choices),
      el("div", { class: "invite-status", role: "status" }));
    if (!S.inviteReplies.has(key)) checkInvite(key, message, links[0]);
    paintInvite(row, S.inviteReplies.get(key));
    return row;
  }

  // HTML mail, in a sandboxed frame: no scripts (no allow-scripts), a strict CSP, remote pictures only once allowed. It
  // sits on the panel's own background, in the panel's theme -- no white card: its text in the panel's ink, its links in
  // the accent, and its colours made to fit (adapt). Its own <style>s come with it (a newsletter's layout, its own dark
  // mode); hidden until adapted (a second at most), so a white page never flashes in the dark theme.
  let TH = null;                      // (the theme the thread is drawn in: frameTheme, once a draw)
  function frameTheme() {
    let surface = null;
    for (let n = $("thread"); n && !surface; n = n.parentElement) { const c = rgb(getComputedStyle(n).backgroundColor); if (c && c[3] > 0.5) surface = c; }
    surface = surface || [255, 255, 255, 1];
    const ink = rgb(getComputedStyle(document.body).color) || [29, 29, 27, 1];
    const root = getComputedStyle(document.documentElement);
    const accent = root.getPropertyValue("--accent").trim() || cssOf(ink);
    const scheme = root.colorScheme || "normal";
    return { surface, ink, accent, scheme, dark: lum(surface) < 0.3, key: [surface, ink, accent, scheme].join("|") };
  }
  const frameCss = (th) => `:root{color-scheme:${th.scheme}}html,body{background:transparent}` +
    `body{margin:0;padding:2px 0;font:14px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:${cssOf(th.ink)};overflow-wrap:anywhere;overflow-x:auto}` +
    `html:not(.mx-ready) body{opacity:0;animation:mx-show 0s 1s forwards}@keyframes mx-show{to{opacity:1}}` +
    `img{max-width:100%;height:auto}table{max-width:100%}a{color:${th.accent}}.mx-q{display:none}pre{white-space:pre-wrap}`;
  // colours: [r, g, b, a] from a computed colour (rgb() and rgba() only: any other left as it is)
  function rgb(s) {
    const x = /^rgba?\(([^)]+)\)$/.exec((s || "").trim());
    if (!x) return null;
    const p = x[1].split(/[\s,/]+/).filter(Boolean);
    const n = p.map(parseFloat);
    if (n.length < 3 || !n.slice(0, 3).every(Number.isFinite)) return null;
    const a = n.length > 3 && Number.isFinite(n[3]) ? (p[3].endsWith("%") ? n[3] / 100 : n[3]) : 1;
    return [n[0], n[1], n[2], a];
  }
  const cssOf = (c) => `rgb(${Math.round(c[0])}, ${Math.round(c[1])}, ${Math.round(c[2])})`;
  function lum(c) {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  }
  const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  function toHsl(c) {
    const [r, g, b] = c.slice(0, 3).map((v) => v / 255);
    const hi = Math.max(r, g, b), lo = Math.min(r, g, b), l = (hi + lo) / 2;
    if (hi === lo) return [0, 0, l];
    const d = hi - lo, s = l > 0.5 ? d / (2 - hi - lo) : d / (hi + lo);
    const h = hi === r ? (g - b) / d + (g < b ? 6 : 0) : hi === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [h / 6, s, l];
  }
  function fromHsl(h, s, l) {
    if (!s) return [l * 255, l * 255, l * 255, 1];
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    const t = (x) => { x = (x + 1) % 1; return x < 1 / 6 ? p + (q - p) * 6 * x : x < 1 / 2 ? q : x < 2 / 3 ? p + (q - p) * (2 / 3 - x) * 6 : p; };
    return [t(h + 1 / 3) * 255, t(h) * 255, t(h - 1 / 3) * 255, 1];
  }
  // an email's colours made to sit on the panel's background: its own page -- white, a light grey, the panel's colour --
  // let through to the panel's; in the dark theme its other light backgrounds and borders darkened (their hue kept); then
  // any text too faint on what is now under it turned over (its lightness: dark grey to light grey, a dark blue link to a
  // light blue), else in the panel's ink. A coloured band of its own (a header, a button) and pictures stay as they are.
  function adapt(d, th) {
    const win = d.defaultView;
    const all = [d.documentElement, ...d.querySelectorAll("body, body *")];
    const set = (e, prop, v) => e.style.setProperty(prop, v, "important");
    const page = (c) => {               // (no hue to speak of and light, or the panel's own colour)
      const near = c.slice(0, 3).every((v, i) => Math.abs(v - th.surface[i]) <= 8);
      return near || (Math.max(c[0], c[1], c[2]) - Math.min(c[0], c[1], c[2]) <= 16 && toHsl(c)[2] >= 0.86);
    };
    const darker = (c, floor) => { const [h, s, l] = toHsl(c); return fromHsl(h, s * 0.75, floor + (1 - l) * 0.45); };
    for (const e of all) {
      const cs = win.getComputedStyle(e);
      if (cs.backgroundImage === "none") {
        const bg = rgb(cs.backgroundColor);
        if (bg && bg[3] > 0.05) {
          if (page(bg)) set(e, "background-color", "transparent");
          else if (th.dark && toHsl(bg)[2] > 0.55) set(e, "background-color", cssOf(darker(bg, 0.09)));
        }
      }
      if (th.dark) {
        for (const side of ["top", "right", "bottom", "left"]) {
          if (parseFloat(cs.getPropertyValue(`border-${side}-width`)) <= 0 || /none|hidden/.test(cs.getPropertyValue(`border-${side}-style`))) continue;
          const bc = rgb(cs.getPropertyValue(`border-${side}-color`));
          if (bc && bc[3] > 0.05 && toHsl(bc)[2] > 0.55) set(e, `border-${side}-color`, cssOf(darker(bc, 0.2)));
        }
      }
    }
    const under = new Map();
    const bgOf = (e) => {               // the colour under e's text: its own background, else its parent's, else the panel's
      if (!e) return th.surface;
      if (under.has(e)) return under.get(e);
      const cs = win.getComputedStyle(e);
      let got = null;                   // (a picture under it: its colour can't be known, so its text is left as it is)
      if (cs.backgroundImage === "none") { const bg = rgb(cs.backgroundColor); got = bg && bg[3] > 0.5 ? bg : bgOf(e.parentElement); }
      under.set(e, got);
      return got;
    };
    for (const e of all) {
      if (![...e.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim())) continue;
      const c = rgb(win.getComputedStyle(e).color), bg = bgOf(e);
      if (!c || !bg || contrast(c, bg) >= 3) continue;
      const [h, s, l] = toHsl(c);
      let to = fromHsl(h, s, 1 - l);
      if (contrast(to, bg) < 3) to = th.ink;
      set(e, "color", cssOf(to));
    }
  }
  function htmlBody(m) {
    const imgs = imagesShown(m);
    const out = [];
    if (m.remote_images && !imgs) {
      out.push(el("div", { class: "imgs-note" }, "Pictures from the web are hidden in this message.",
        el("button", { type: "button", onclick: () => { S.shownImages.add(m.id); drawThread(); } }, "Show images"),
        el("button", { type: "button", onclick: async () => { await post("images", { sender: m.from.address, always: true }).catch(() => {}); S.imagesFrom.add(m.from.address.toLowerCase()); drawThread(); } },
          `Always from ${nameOf(m.from)}`)));
    }
    const doc = new DOMParser().parseFromString(m.html, "text/html");
    for (const img of doc.querySelectorAll("img[src^='cid:'], img[src^='CID:']")) {
      const cid = img.getAttribute("src").slice(4);
      const a = (m.attachments || []).find((x) => x.cid === cid);
      if (a) img.setAttribute("src", galaxia.url("attachment", { m: m.id, a: a.id || a.cid }));
    }
    let quoted = false;
    for (const qn of doc.querySelectorAll(".gmail_quote, blockquote[type=cite], #divRplyFwdMsg, .yahoo_quoted")) { qn.classList.add("mx-q"); quoted = true; }
    const reply = inviteControls(doc, m.id);
    if (reply) out.push(reply);
    const showQ = S.shownQuotes.has(m.id);
    const csp = `default-src 'none'; img-src data: ${location.origin}${imgs ? " https: http:" : ""}; style-src 'unsafe-inline'; font-src data:; script-src 'none'; form-action 'none'; base-uri 'none'`;
    const th = TH || frameTheme();
    const own = [...doc.head.querySelectorAll("style")].map((s) => s.outerHTML).join("");
    const f = el("iframe", { class: "mailframe", sandbox: "allow-same-origin", referrerpolicy: "no-referrer", title: `Message from ${nameOf(m.from)}`, scrolling: "no" });
    const tall = S.frameH.get(m.id);
    if (tall) f.style.height = `${tall}px`;       // (drawn again -- the theme switched: as tall as it was, nothing below it jumps)
    f.srcdoc = `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${csp}"><meta name="referrer" content="no-referrer"><style>${frameCss(th)}${showQ ? ".mx-q{display:block}" : ""}</style>${own}</head><body>${doc.body.innerHTML}</body></html>`;
    // set up once its page is read (adapted before it is shown), else when it has loaded
    let size = null, tries = 0;
    const setup = () => {
      const d = f.contentDocument;
      if (size || !d || d.URL !== "about:srcdoc" || d.readyState === "loading" || !d.body) return !!size;
      try { adapt(d, th); } catch { /* its own colours */ }
      d.documentElement.classList.add("mx-ready");
      size = () => { const h = Math.max(20, d.documentElement.scrollHeight); f.style.height = `${h}px`; S.frameH.set(m.id, h); };
      size();
      try { new ResizeObserver(() => size()).observe(d.body); } catch { /* sized on load */ }
      d.addEventListener("click", (e) => {
        const a = e.target.closest && e.target.closest("a[href]");
        if (!a) return;
        e.preventDefault();
        openUrl(a.getAttribute("href"));
      });
      d.addEventListener("keydown", (e) => document.dispatchEvent(new KeyboardEvent("keydown", e)));
      return true;
    };
    const poll = () => { if (!setup() && f.isConnected && ++tries < 300) requestAnimationFrame(poll); };
    requestAnimationFrame(poll);
    f.addEventListener("load", () => { setup(); if (size) size(); });
    out.push(f);
    if (quoted) out.push(el("button", { type: "button", class: "fold-btn", "aria-expanded": String(showQ), "aria-label": showQ ? "Hide quoted text" : "Show quoted text",
      onclick: () => { if (showQ) S.shownQuotes.delete(m.id); else S.shownQuotes.add(m.id); drawThread(); } }, "•••"));
    return out;
  }

  function attUrl(m, a, dl) { return galaxia.url("attachment", { m: m.id, a: a.id || a.cid, dl: dl ? 1 : null }); }
  function attEl(m, a) {
    const img = /^image\/(png|jpe?g|gif|webp)$/.test(a.mime || "");
    const pdf = a.mime === "application/pdf";
    const ext = (a.name.split(".").pop() || "file").slice(0, 4).toUpperCase();
    return el("div", { class: "att" },
      el("button", { type: "button", class: "pv", "aria-label": `Preview ${a.name}`, onclick: () => viewAtt(m, a) },
        img ? el("img", { src: attUrl(m, a), alt: "", loading: "lazy" }) : el("span", { class: "ext" }, pdf ? "PDF" : ext)),
      el("div", { class: "meta" }, el("span", { class: "nm", title: a.name }, a.name), el("span", { class: "sz" }, bytes(a.size || 0)),
        el("a", { class: "dl", href: attUrl(m, a, true), download: a.name, "aria-label": `Download ${a.name}`, title: "Download" }, icon("down", 14))));
  }
  function viewAtt(m, a) {
    const box = $("viewer");
    const img = /^image\//.test(a.mime || "");
    const pdf = a.mime === "application/pdf";
    const close = () => { box.hidden = true; box.replaceChildren(); };
    const inner = img ? el("img", { src: attUrl(m, a), alt: a.name }) : pdf ? el("iframe", { src: attUrl(m, a), title: a.name })
      : el("div", { style: "color:#eee" }, "No preview for this file. Download it to open it.");
    box.replaceChildren(el("div", { class: "v-bar" }, el("span", { class: "nm" }, a.name),
      el("a", { class: "icon-btn", href: attUrl(m, a, true), download: a.name, "aria-label": "Download", title: "Download" }, icon("down")),
      el("button", { type: "button", class: "icon-btn", "aria-label": "Close (Esc)", onclick: close }, icon("x"))), el("div", { class: "v-in", onclick: (e) => { if (e.target === e.currentTarget) close(); } }, inner));
    box.hidden = false;
    box.querySelector("button").focus();
  }

  function agentDraftCard(d) {
    const sending = d.status === "sending";
    return el("div", { class: "agent-draft", "aria-label": `Draft by ${d.by_name || "an agent"}` },
      el("div", { class: "hd" }, gx(15), el("span", {}, d.why === "follow-up" ? "Follow-up drafted by " : "Drafted by ", el("b", {}, d.by_name || "an agent")),
        el("span", { style: "margin-left:auto" }, sending ? "Sending…" : "Not sent")),
      el("div", { class: "to" }, `To ${(d.to || []).map(said).join(", ")}`, d.data && d.data.from && (many() || (acct(d.data.account) || {}).send_as && acct(d.data.account).send_as.length > 1) ? ` · from ${d.data.from}` : ""),
      el("div", { class: "tx" }, d.text),
      el("div", { class: "acts" },
        el("button", { type: "button", class: "btn primary", disabled: sending, onclick: () => settleDraft(d, "send") }, icon("send", 13), "Send"),
        el("button", { type: "button", class: "btn", disabled: sending, onclick: () => { const now = S.drafts.get(d.id) || d; openCompose({ mode: now.thread ? "reply" : "new", prefill: now, agentDraft: now.id }); } }, "Edit"),
        el("button", { type: "button", class: "btn quiet", disabled: sending, onclick: () => settleDraft(d, "discard") }, "Discard")));
  }
  async function settleDraft(d, action) {
    try {
      const got = await post("draft/settle", { id: d.id, action });
      if (action === "discard") toast("Draft discarded. The agent was told.");
      S.drafts.set(got.draft.id, got.draft);
      if (got.draft.status !== "pending" && got.draft.status !== "sending") S.drafts.delete(got.draft.id);
      refreshThreadDrafts();
    } catch (e) { toast(why(e)); }
  }
  function refreshThreadDrafts() {
    if (!S.thread) return;
    S.thread.drafts = [...S.drafts.values()].filter((d) => d.thread === S.thread.thread.id);
    drawThread();
  }

  // the sender, beside the thread (Superhuman's contact panel)
  let sideAsk = 0;
  async function drawSide() {
    const box = $("side");
    if (!S.thread || !S.thread.thread.messages || window.innerWidth <= 1080) { box.hidden = true; return; }
    const m = lastInbound(S.thread.thread.messages);
    const p = m.from;
    if (!p || !p.address) { box.hidden = true; return; }
    const ask = ++sideAsk;
    box.hidden = false;
    box.replaceChildren(el("div", { class: "who-big" }, face(p, "av big"), el("div", { class: "nm" }, nameOf(p)), el("div", { class: "ad" }, p.address)));
    try {
      const c = await get(`contact?${q({ address: p.address })}`);
      if (ask !== sideAsk) return;
      const recent = (c.recent || []).filter((r) => r.id !== S.open).slice(0, 5);
      box.replaceChildren(
        el("div", { class: "who-big" }, face(p, "av big"), el("div", { class: "nm" }, c.name || nameOf(p)), el("div", { class: "ad" }, c.address),
          el("div", { class: "facts" }, [c.vip ? "VIP" : "", c.wrote ? `You've written ${c.wrote}×` : "", c.seen ? `${c.seen} message${c.seen === 1 ? "" : "s"} from them` : ""].filter(Boolean).join(" · "))),
        el("h3", {}, "Recent"),
        recent.length ? el("div", { class: "recent" }, recent.map((r) => el("button", { type: "button", class: "rec", onclick: () => openThread(r.id) },
          el("span", { class: "s" }, r.subject), el("span", { class: "d" }, W.rowTime(r.last))))) : el("div", { class: "facts" }, "Nothing else with them yet."),
        el("div", { class: "links" },
          el("button", { type: "button", onclick: () => startSearch(`from:${c.address} OR to:${c.address}`) }, `All mail with ${c.name || nameOf(p)}`),
          el("button", { type: "button", onclick: () => openCompose({ mode: "new", prefill: { to: [{ name: c.name, address: c.address }] } }) }, "Write to them"),
          el("button", { type: "button", onclick: () => toggleVip(c.address, !c.vip) }, c.vip ? "Remove from VIPs" : "Mark as VIP")));
    } catch { /* (the name and address stay) */ }
  }
  async function toggleVip(address, on) {
    const vips = new Set(S.settings.vips || []);
    if (on) vips.add(address); else vips.delete(address);
    try { const got = await post("settings", { vips: [...vips] }); S.settings = got.settings; drawSide(); toast(on ? "Added to VIPs: you'll be notified of their mail." : "Removed from VIPs."); } catch (e) { toast(why(e)); }
  }

  // what is open, said to the backend: told to the attached agents once it stays open 2 s
  let viewSaid = "";
  function reportView() {
    const v = JSON.stringify({ thread: S.open || "", view: S.view });
    if (v === viewSaid) return;
    viewSaid = v;
    post("view", { thread: S.open || "", view: viewName(S.view) }).catch(() => {});
  }

  // ---------------------------------------------------------------- actions: at once in the list, undone if refused
  const DID = { done: "Marked done", inbox: "Moved to inbox", trash: "Moved to trash", untrash: "Restored", star: "Starred", unstar: "Unstarred",
    read: "Marked read", unread: "Marked unread", spam: "Marked as spam", not_spam: "Not spam", snooze: "Snoozed", unsnooze: "Unsnoozed",
    label: "Labelled", unlabel: "Label removed", move: "Moved" };
  function why(e) { return (e && e.message) || "Something went wrong."; }
  function targets() {
    if (S.open) return [S.open];
    if (S.picked.size) return [...S.picked];
    const r = S.rows[S.cur];
    return r ? [r.id] : [];
  }
  // the counts moved at once by an action on a row -- its split's, the inbox's, Starred's and its labels', in every
  // account's and its own -- until the backend's (Gmail's) come with its answer
  const MOVES = { read: { unread: false }, unread: { unread: true }, star: { starred: true }, unstar: { starred: false },
    done: { inbox: false }, snooze: { inbox: false }, move: { inbox: false }, trash: { inbox: false }, spam: { inbox: false },
    inbox: { inbox: true }, unsnooze: { inbox: true }, untrash: { inbox: true }, not_spam: { inbox: true } };
  function moveCounts(r, action) {
    const to = MOVES[action];
    if (!to) return;
    const was = { inbox: !!r.inbox && !r.spam && !r.trash, unread: !!r.unread, starred: !!r.starred };
    const now = { ...was, ...to };
    const shift = (o, a, b) => {
      if (!o) return;
      o.total = Math.max(0, (o.total || 0) + (b ? 1 : 0) - (a ? 1 : 0));
      o.unread = Math.max(0, (o.unread || 0) + (b && now.unread ? 1 : 0) - (a && was.unread ? 1 : 0));
    };
    const own = (S.counts.accounts || {})[r.account];
    for (const c of [S.counts, own]) {
      if (!c) continue;
      shift((c.splits || {})[r.split], was.inbox, now.inbox);
      shift((c.folders || {}).inbox, was.inbox, now.inbox);
      shift((c.folders || {}).starred, was.starred, now.starred);
      for (const lb of r.labels || []) shift((c.labels || {})[c === own ? lb.id : `${r.account}/${lb.id}`], true, true);
    }
    if (own && own.folders && own.folders.inbox) own.unread = own.folders.inbox.unread;
  }
  async function act(action, ids, opts = {}) {
    if (!ids.length) return;
    const before = S.rows.slice(), cur = S.cur, wasOpen = S.open;
    const countsBefore = JSON.parse(JSON.stringify(S.counts));
    const gone = removesFrom(action, S.view);
    const local = { star: { starred: true }, unstar: { starred: false }, read: { unread: false }, unread: { unread: true },
      done: { inbox: false }, inbox: { inbox: true } }[action];
    const moved = new Set();
    for (const r of [...S.rows, ...(S.thread ? [S.thread.thread] : [])]) {
      if (ids.includes(r.id) && !moved.has(r.id) && r.split !== undefined) { moved.add(r.id); moveCounts(r, action); }
    }
    for (const r of S.rows) if (ids.includes(r.id) && local) Object.assign(r, local);
    if (S.thread && ids.includes(S.thread.thread.id) && local) Object.assign(S.thread.thread, local);
    if (gone) {
      const firstAt = S.rows.findIndex((r) => ids.includes(r.id));
      S.rows = S.rows.filter((r) => !ids.includes(r.id));
      S.picked.clear();
      if (firstAt >= 0) { S.cur = Math.min(firstAt, Math.max(0, S.rows.length - 1)); S.reveal = true; }
      if (wasOpen && ids.includes(wasOpen)) {
        const next = S.rows[S.cur];
        if (next && !opts.stay) openThread(next.id); else closeThread(false);
      }
    }
    drawBar(); drawNav(); drawList(); if (S.open) drawThread();
    const asked = post("act", { action, threads: ids, label: opts.label || "", until: opts.until || null });
    // its Undo offered at once, as the list changed at once (it waits for the change itself to be done)
    const n = ids.length > 1 ? ` ${ids.length} threads` : "";
    const word = action === "snooze" ? `Snoozed until ${W.ahead(new Date(opts.until * 1000))}` : action === "label" || action === "move" ? `${DID[action]} ${opts.labelName || ""}` : DID[action];
    const entry = opts.quiet ? null : pushUndo(`${word}${n}`, async () => {
      const u = (await asked).undo;
      if (!u || !u.action) return;
      await post("act", { action: u.action, threads: u.threads, label: u.label || "", until: u.until || null });
      await loadList({ cachedOnly: !isSplit(S.view) });
    });
    let got;
    try {
      got = await asked;
    } catch (e) {
      S.rows = before; S.cur = cur; S.counts = countsBefore;
      drawBar(); drawNav();
      if (entry) { S.undos = S.undos.filter((x) => x !== entry); const t = document.querySelector('#toasts [data-id="undo"]'); if (t) t.remove(); }
      drawList();
      toast(`Couldn't do that: ${why(e)}`);
      return;
    }
    if (got.rows) { mergeRows(got.rows.filter((r) => !gone || !ids.includes(r.id) || belongs(r) !== false)); drawList(); if (S.open) drawThread(); }
  }
  function pushUndo(text, run) {
    const entry = { text, run };
    S.undos.push(entry);
    if (S.undos.length > 20) S.undos.shift();
    toast(text, { id: "undo", action: "Undo", key: "Z", run: () => undo() });   // (one at a time: the latest)
    return entry;
  }
  async function undo() {
    const u = S.undos.pop();
    if (!u) { toast("Nothing to undo."); return; }
    try { await u.run(); toast(`Undone: ${u.text.toLowerCase()}`); } catch (e) { toast(`Couldn't undo: ${why(e)}`); }
  }
  function toggleRead(ids) {
    const rows = S.rows.filter((r) => ids.includes(r.id));
    const anyUnread = rows.some((r) => r.unread) || (S.thread && ids.includes(S.thread.thread.id) && S.thread.thread.unread);
    act(anyUnread ? "read" : "unread", ids);
  }
  async function undoAgent(n) {
    try { await post("undo_agent", { n }); toast("Undone."); await loadList({ cachedOnly: true }); } catch (e) { toast(why(e)); }
  }

  // ---------------------------------------------------------------- toasts (aria-live)
  function toast(text, opts = {}) {
    const box = $("toasts");
    const t = el("div", { class: "toast" }, el("span", { class: "tx" }, text));
    if (opts.action) t.append(el("button", { type: "button", onclick: () => { t.remove(); opts.run(); } }, opts.action, opts.key ? el("kbd", { style: "margin-left:6px" }, opts.key) : ""));
    if (opts.id) { const old = box.querySelector(`[data-id="${opts.id}"]`); if (old) old.remove(); t.dataset.id = opts.id; }
    box.append(t);
    while (box.children.length > 3) box.firstChild.remove();
    const ms = opts.ms || (opts.action ? 6500 : 3200);
    if (ms !== Infinity) setTimeout(() => t.remove(), ms);
    return t;
  }

  // ---------------------------------------------------------------- popovers: snooze, labels
  let popClose = null;
  function closePop() { if (popClose) { const f = popClose; popClose = null; f(); } }
  function placePop(box, anchor) {
    const app = $("app").getBoundingClientRect();
    const r = anchor && anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : { left: app.width / 2 - 140, bottom: 90, top: 90, right: app.width / 2 + 140 };
    box.hidden = false;
    const w = box.offsetWidth, h = box.offsetHeight;
    let left = Math.min(Math.max(8, r.right - w), app.width - w - 8);
    let top = r.bottom + 6;
    if (top + h > app.height - 8) top = Math.max(8, r.top - h - 6);
    box.style.left = `${left}px`; box.style.top = `${top}px`;
  }
  function openPop(build, anchor) {
    closePop();
    const box = $("pop");
    const back = document.activeElement;
    box.replaceChildren(...build());
    placePop(box, anchor);
    const away = (e) => { if (!box.contains(e.target)) closePop(); };
    setTimeout(() => document.addEventListener("pointerdown", away, true), 0);
    popClose = () => { box.hidden = true; box.replaceChildren(); document.removeEventListener("pointerdown", away, true); if (back && back.focus) back.focus({ preventScroll: true }); };
    const input = box.querySelector("input");
    if (input) input.focus();
  }
  function listNav(input, opts, choose) {
    let i = 0;
    const mark = () => opts().forEach((o, k) => o.setAttribute("aria-selected", String(k === i)));
    input.addEventListener("keydown", (e) => {
      const all = opts();
      if (e.key === "ArrowDown") { e.preventDefault(); i = Math.min(all.length - 1, i + 1); mark(); all[i] && all[i].scrollIntoView({ block: "nearest" }); }
      else if (e.key === "ArrowUp") { e.preventDefault(); i = Math.max(0, i - 1); mark(); all[i] && all[i].scrollIntoView({ block: "nearest" }); }
      else if (e.key === "Enter") { e.preventDefault(); choose(all[i], i); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePop(); }
    });
    return { reset: () => { i = 0; mark(); } };
  }

  function snoozePicker(ids, anchor, opts = {}) {
    const forSending = !!opts.send;
    openPop(() => {
      const input = el("input", { type: "text", placeholder: forSending ? "Send at… “tomorrow 9am”, “mon 8:30”" : "Snooze until… “tomorrow 3pm”, “in 2 days”", "aria-label": "When, in words" });
      const parsed = el("div", { class: "parsed", "aria-live": "polite" });
      const presets = W.presets(new Date(), forSending);
      const opt = (p, k) => el("button", { type: "button", class: "opt", "aria-selected": String(k === 0), onclick: () => pickTime(p.at) },
        el("span", { class: "k" }, String(k + 1)), el("span", { class: "nm" }, p.label), el("span", { class: "w" }, W.ahead(p.at)));
      const list = el("div", { class: "opts" }, presets.map(opt));
      const pickTime = (d) => {
        closePop();
        const at = Math.floor(d.getTime() / 1000);
        if (opts.onPick) opts.onPick(at); else act("snooze", ids, { until: at });
      };
      const nav = listNav(input, () => [...list.querySelectorAll(".opt")], (o) => {
        const d = W.parse(input.value);
        if (input.value.trim() && d) pickTime(d);
        else if (o) o.click();
      });
      input.addEventListener("input", () => {
        const d = W.parse(input.value);
        parsed.classList.toggle("bad", !!input.value.trim() && !d);
        parsed.textContent = !input.value.trim() ? "" : d ? `↵ ${W.ahead(d)}` : "Say a time: “friday 2pm”, “next week”, “dec 12”";
        nav.reset();
      });
      input.addEventListener("keydown", (e) => { if (/^[1-4]$/.test(e.key) && !input.value) { e.preventDefault(); const p = presets[Number(e.key) - 1]; if (p) pickTime(p.at); } });
      return [el("h3", {}, forSending ? "Send later" : "Snooze until"), input, parsed, list];
    }, anchor);
  }

  function labelPicker(ids, mode, anchor) {
    openPop(() => {
      const input = el("input", { type: "text", placeholder: mode === "move" ? "Move to…" : "Label as…", "aria-label": mode === "move" ? "Move to" : "Label" });
      const list = el("div", { class: "opts", role: "listbox" });
      const rows = S.rows.filter((r) => ids.includes(r.id));
      const open = S.thread && ids.includes(S.thread.thread.id) ? S.thread.thread : null;
      // the labels of the threads' accounts, by name (a label is named, not by its id, so it fits threads of two accounts)
      const keys = new Set([...rows.map((r) => r.account), open && open.account].filter(Boolean));
      const pool = S.accounts.filter((a) => !keys.size || keys.has(a.key));
      const labels = [];
      for (const lb of pool.length ? pool.flatMap((a) => a.labels || []) : S.labels) if (!labels.some((x) => x.name.toLowerCase() === lb.name.toLowerCase())) labels.push(lb);
      const has = (lb) => (open ? open.labels : rows.flatMap((r) => r.labels || [])).some((x) => x.name.toLowerCase() === lb.name.toLowerCase());
      const draw = () => {
        const f = input.value.trim().toLowerCase();
        const items = labels.filter((lb) => !f || lb.name.toLowerCase().includes(f)).map((lb, k) =>
          el("button", { type: "button", class: "opt", role: "option", "aria-selected": String(k === 0), onclick: () => choose(lb) },
            el("span", { class: "sw", style: `width:9px;height:9px;border-radius:3px;background:${lb.color || "var(--muted)"}` }),
            el("span", { class: "nm" }, lb.name), mode === "label" && has(lb) ? el("span", { class: "on" }, icon("check", 14)) : ""));
        if (f && !labels.some((lb) => lb.name.toLowerCase() === f))
          items.push(el("button", { type: "button", class: "opt", role: "option", "aria-selected": String(!items.length), onclick: () => choose({ id: "", name: input.value.trim() }) },
            icon("plus", 14), el("span", { class: "nm" }, `Create “${input.value.trim()}”`)));
        if (mode === "move" && (!f || "inbox".includes(f)))
          items.unshift(el("button", { type: "button", class: "opt", role: "option", "aria-selected": "true", onclick: () => { closePop(); act("inbox", ids); } }, icon("inbox", 14), el("span", { class: "nm" }, "Inbox")));
        list.replaceChildren(...items);
        nav.reset();
      };
      const choose = (lb) => {          // (a new one is made by the backend, in each account that hasn't it)
        closePop();
        const on = mode === "label" && !!lb.id && has(lb);
        act(mode === "move" ? "move" : on ? "unlabel" : "label", ids, { label: lb.name, labelName: lb.name });
      };
      const nav = listNav(input, () => [...list.querySelectorAll(".opt")], (o) => o && o.click());
      input.addEventListener("input", draw);
      draw();
      return [el("h3", {}, mode === "move" ? "Move to" : "Label"), input, list];
    }, anchor);
  }

  // ---------------------------------------------------------------- compose
  // what a message's HTML may keep in the compose box: simple formatting, as nodes (never the HTML itself)
  const KEEP_TAGS = new Set(["P", "BR", "B", "STRONG", "I", "EM", "U", "A", "UL", "OL", "LI", "DIV", "SPAN", "BLOCKQUOTE"]);
  function safeNodes(html) {
    const doc = new DOMParser().parseFromString(html || "", "text/html");
    const walk = (n) => {
      if (n.nodeType === 3) return document.createTextNode(n.textContent);
      if (n.nodeType !== 1) return null;
      const kids = [...n.childNodes].map(walk).filter(Boolean);
      if (!KEEP_TAGS.has(n.tagName)) return kids.length ? (() => { const f = document.createDocumentFragment(); f.append(...kids); return f; })() : null;
      const out = document.createElement(n.tagName.toLowerCase());
      if (n.tagName === "A") { const h = n.getAttribute("href") || ""; if (/^(https?:|mailto:)/i.test(h)) out.setAttribute("href", h); }
      out.append(...kids);
      return out;
    };
    return [...doc.body.childNodes].map(walk).filter(Boolean);
  }
  function textNodes(text) {
    return String(text || "").replace(/\s+$/, "").split(/\n{2,}/).map((para) => {
      const p = document.createElement("p");
      para.split("\n").forEach((ln, i) => { if (i) p.append(document.createElement("br")); p.append(ln); });
      return p;
    });
  }
  function personOf(s) {
    s = String(s || "").trim().replace(/[,;]+$/, "");
    const m = s.match(/^(.*?)\s*<([^>]+)>$/);
    return m ? { name: m[1].replace(/^"|"$/g, "").trim(), address: m[2].trim().toLowerCase() } : { name: "", address: s.toLowerCase() };
  }
  const VALID = /^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$/;

  function replyDefaults(mode) {
    const t = S.thread && S.thread.thread;
    if (!t || !t.messages) return {};
    const msgs = t.messages, last = msgs[msgs.length - 1], li = lastInbound(msgs);
    // from the account the thread came to, and the address it was sent to (the backend's reply_from)
    const out = { thread: t.id, in_reply_to: last.message_id || "", subject: t.subject, account: t.account || "", from: t.reply_from || "" };
    if (mode === "forward") {
      const sub = /^fwd?:/i.test(t.subject) ? t.subject : `Fwd: ${t.subject}`;
      const fw = `\n\n---------- Forwarded message ---------\nFrom: ${said(last.from)}\nDate: ${new Date(last.date * 1000).toLocaleString()}\nSubject: ${last.subject || t.subject}\nTo: ${(last.to || []).map(said).join(", ")}\n\n${last.text || ""}`;
      return { ...out, in_reply_to: "", subject: sub, text: fw, forward_of: last.id, to: [], forwardFiles: (last.attachments || []).filter((a) => !a.inline) };
    }
    out.subject = /^re:/i.test(t.subject) ? t.subject : `Re: ${t.subject}`;
    out.to = li && !li.mine ? [li.from] : (last.to || []);
    if (mode === "reply_all") {
      const seen = new Set(out.to.map((p) => p.address));
      out.cc = [...(li.to || []), ...(li.cc || [])].filter((p) => !isMe(p) && !seen.has(p.address) && seen.add(p.address));
    }
    return out;
  }

  function defaultFrom(key) {
    const a = acct(key);
    if (!a) return "";
    const x = (a.send_as || []).find((y) => y.default) || (a.send_as || [])[0];
    return (x ? x.address : a.address) || "";
  }
  function fromOptions(a) {
    return a.send_as && a.send_as.length ? a.send_as : a.address ? [{ address: a.address, name: a.name }] : [];
  }
  let pendingReply = null;
  function openCompose(opts) {
    if (none()) { noAccount(); return; }
    const mode = opts.mode || "new";
    // a reply asked for while its thread is still loading: opened once it has (its recipients and From come from it)
    if (mode !== "new" && S.open && !(S.thread && S.thread.thread.messages) && !opts.prefill) { pendingReply = opts; return; }
    pendingReply = null;
    if (S.compose) closeCompose(true);
    const inline = mode !== "new" && !!S.open && !!(S.thread && S.thread.thread.messages);
    const base = mode === "new" ? {} : replyDefaults(mode);
    const pre = opts.prefill || {};
    // From: what it was (a draft's), else the thread's account and address, else the account in view, else the default
    const preAcct = pre.account || (pre.data && pre.data.account) || "";
    const account = acct(preAcct) ? preAcct : acct(base.account) ? base.account : scoped() || (defaultAcct() || {}).key || "";
    const from = (acct(preAcct) && (pre.from || (pre.data && pre.data.from))) || (account === base.account && base.from) || defaultFrom(account);
    const C = {
      account, from, draft_account: pre.draft_account || (pre.draft_id || opts.draftId ? preAcct || account : ""),
      mode, inline, to: (pre.to || base.to || []).map((p) => (typeof p === "string" ? personOf(p) : p)),
      cc: pre.cc || base.cc || [], bcc: pre.bcc || [], subject: pre.subject || base.subject || "",
      thread: pre.thread || base.thread || "", in_reply_to: pre.in_reply_to || base.in_reply_to || "", references: pre.references || "",
      forward_of: pre.forward_of || base.forward_of || "", forwardFiles: base.forwardFiles || [],
      draft_id: opts.draftId || pre.draft_id || "", agent_draft: opts.agentDraft || "", attachments: [], remind: 0, sendAt: null,
      ai: { open: false, waiting: null, since: 0 }, dirty: false, saveTimer: null, saved: "",
    };
    C.showCc = C.cc.length > 0 || C.bcc.length > 0;
    S.compose = C;
    const editor = el("div", { class: "editor", contenteditable: "true", role: "textbox", "aria-multiline": "true", "aria-label": "Message",
      "data-placeholder": mode === "new" ? "Write your message…  (⌘J: write with AI)" : "Write your reply…  (⌘J: write with AI)" });
    const startText = opts.text !== undefined ? opts.text : pre.text !== undefined && !pre.html ? pre.text : base.text;
    if (pre.html && opts.text === undefined) editor.append(...safeNodes(pre.html));
    else if (startText) editor.append(...textNodes(startText));
    if (base.text && mode === "forward" && opts.text !== undefined) editor.append(...textNodes(base.text));
    C.editor = editor;
    editor.addEventListener("input", () => changed());
    editor.addEventListener("keydown", composeKeys);
    editor.addEventListener("paste", (e) => {        // pasted as text, so a page's styles and scripts never come in
      e.preventDefault();
      const t = (e.clipboardData && e.clipboardData.getData("text/plain")) || "";
      document.execCommand("insertText", false, t);
    });
    C.node = inline ? el("section", { class: "compose inline", "aria-label": "Reply" }) : $("compose");
    C.node.onkeydown = (e) => {          // Esc in any of its fields: closed (the draft kept); a picker's own Esc comes first
      if (e.key === "Escape" && !e.defaultPrevented && S.compose === C && $("pop").hidden) { e.preventDefault(); e.stopPropagation(); closeCompose(true); }
    };
    drawCompose();
    if (inline) { $("compose").hidden = true; drawThread(); }
    else C.node.hidden = false;
    // focused now, not at a later turn: a key typed straight after C (or R, A, F) is the box's, never a list key. (A
    // focus left to a timer lost that race on a busy page, where keys come before timers: "leo" typed after C opened
    // the label picker with "eo" in it, and Esc after R closed the thread instead of the reply.)
    if (!opts.quietOpen) {
      if (mode === "new" && !C.to.length) C.node.querySelector(".c-field input").focus();
      else { editor.focus(); placeCaret(editor, mode === "forward" || mode === "new" ? "start" : "end"); }
      if (inline) C.node.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }
  function placeCaret(node, where) {
    const r = document.createRange();
    r.selectNodeContents(node);
    r.collapse(where === "start");
    const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
  }
  function changed() {
    const C = S.compose;
    if (!C) return;
    C.dirty = true;
    clearTimeout(C.saveTimer);
    C.saveTimer = setTimeout(() => saveDraft(), 2500);
  }
  async function saveDraft() {
    const C = S.compose;
    if (!C || !C.dirty) return;
    C.dirty = false;
    const compose = gather(false);
    try {
      if (C.agent_draft) await post("draft/settle", { id: C.agent_draft, action: "edit", compose });
      else {
        const got = await post("draft/save", { compose, draft_id: C.draft_id, draft_account: C.draft_account });
        C.draft_id = got.draft_id; C.draft_account = got.account || C.account;
        if (!C.thread && got.thread) C.thread = got.thread;
      }
      C.saved = "Saved to Drafts";
    } catch { C.saved = "Not saved"; }
    const s = C.node && C.node.querySelector(".saved");
    if (s) s.textContent = C.saved;
  }

  function peopleField(C, key, label) {
    const box = el("div", { class: "ppl" });
    const input = el("input", { type: "text", "aria-label": label, autocomplete: "off", spellcheck: "false" });
    let sug = null, items = [], at = 0, timer = null;
    // the chips drawn before the box's input, which is never moved (moving it would take its focus)
    const draw = () => {
      if (input.parentNode !== box) box.append(input);
      for (const n of [...box.childNodes]) if (n !== input && n !== sug) n.remove();
      for (const [i, p] of C[key].entries()) box.insertBefore(el("span", { class: `pchip${VALID.test(p.address) ? "" : " bad"}`, title: said(p) }, p.name || p.address,
        el("button", { type: "button", class: "x", "aria-label": `Remove ${p.name || p.address}`, onclick: () => { C[key].splice(i, 1); changed(); draw(); input.focus(); } }, icon("x", 10))), input);
      if (sug && sug.parentNode !== box) box.append(sug);
    };
    const commit = (p, focus = true) => {
      if (!p || !p.address) return;
      if (!C[key].some((x) => x.address === p.address)) C[key].push(p);
      input.value = ""; closeSug(); changed(); draw();
      if (focus) input.focus();
    };
    const closeSug = () => { if (sug) sug.remove(); sug = null; items = []; };
    const showSug = async () => {
      const v = input.value.trim();
      if (!v) { closeSug(); return; }
      let got = [];
      try { got = (await get(`contacts?${q({ q: v })}`)).contacts || []; } catch { /* none */ }
      if (input.value.trim() !== v || document.activeElement !== input) return;   // (typed on, or gone elsewhere)
      items = got.filter((c) => !C[key].some((x) => x.address === c.address)).slice(0, 6);
      at = 0;
      if (!items.length) { closeSug(); return; }
      if (sug) sug.remove();
      sug = el("div", { class: "suggest", role: "listbox" }, items.map((c, k) => el("button", { type: "button", role: "option", "aria-selected": String(k === at),
        onmousedown: (e) => { e.preventDefault(); commit({ name: c.name, address: c.address }); } }, el("span", {}, c.name || c.address), c.name ? el("span", { class: "a" }, c.address) : "")));
      draw();
    };
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(showSug, 120); });
    input.addEventListener("keydown", (e) => {
      if (sug && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault();
        at = (at + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        [...sug.children].forEach((b, k) => b.setAttribute("aria-selected", String(k === at)));
      } else if ((e.key === "Enter" || e.key === "Tab" || e.key === ",") && (input.value.trim() || sug)) {
        if (e.key === "Tab" && !input.value.trim()) return;
        e.preventDefault();
        if (sug && items[at]) commit({ name: items[at].name, address: items[at].address });
        else commit(personOf(input.value));
      } else if (e.key === "Backspace" && !input.value && C[key].length) {
        C[key].pop(); changed(); draw();
      } else if (e.key === "Escape" && sug) { e.preventDefault(); e.stopPropagation(); closeSug(); draw(); }
    });
    // an address typed but not yet made a chip: one when the box is sent or saved (Send pressed straight from here)
    const flush = () => { if (input.isConnected && input.value.trim()) commit(personOf(input.value), false); };
    flush.input = input;
    C.flush.push(flush);
    input.addEventListener("blur", () => setTimeout(() => {
      if (document.activeElement === input) return;
      if (input.value.trim()) commit(personOf(input.value), false);
      closeSug();
    }, 150));
    input.addEventListener("paste", (e) => {
      const t = e.clipboardData && e.clipboardData.getData("text/plain");
      if (t && /[,;\n]/.test(t)) { e.preventDefault(); t.split(/[,;\n]+/).map(personOf).filter((p) => p.address).forEach((p) => { if (!C[key].some((x) => x.address === p.address)) C[key].push(p); }); changed(); draw(); }
    });
    draw();
    return box;
  }

  function drawCompose() {
    const C = S.compose;
    if (!C) return;
    C.flush = C.flush || [];
    const n = C.node;
    const title = { new: "New message", reply: "Reply", reply_all: "Reply all", forward: "Forward" }[C.mode];
    const head = el("div", { class: "c-head" }, el("span", {}, C.agent_draft ? `${title} · draft by an agent` : title), el("span", { class: "grow" }),
      iconBtn("x", C.inline ? "Close, keeping the draft (Esc)" : "Close (Esc)", () => closeCompose(true)));
    const fields = [];
    const froms = S.accounts.flatMap((a) => fromOptions(a).map((x) => [a, x]));
    if (froms.length > 1) {      // From: each account's addresses (Gmail's sendAs), grouped by account
      const opt = (a, x) => el("option", { value: `${a.key} ${x.address}`, ...(a.key === C.account && x.address === C.from ? { selected: true } : {}) }, x.name ? `${x.name} <${x.address}>` : x.address);
      const sel = el("select", { class: "from-sel", "aria-label": "From" }, many()
        ? S.accounts.map((a) => el("optgroup", { label: shown(a) }, fromOptions(a).map((x) => opt(a, x)))) : froms.map(([a, x]) => opt(a, x)));
      sel.addEventListener("change", () => { const [k, addr] = sel.value.split(" "); C.account = k; C.from = addr; changed(); drawCompose(); });
      fields.push(el("div", { class: "c-field from" }, el("label", {}, "From"), many() ? acctDot(acct(C.account), 8) : "", sel));
    }
    fields.push(el("div", { class: "c-field" }, el("label", {}, "To"), peopleField(C, "to", "To"),
      C.showCc ? "" : el("button", { type: "button", class: "tog", onclick: () => { C.showCc = true; drawCompose(); } }, "Cc Bcc")));
    if (C.showCc) fields.push(el("div", { class: "c-field" }, el("label", {}, "Cc"), peopleField(C, "cc", "Cc")),
      el("div", { class: "c-field" }, el("label", {}, "Bcc"), peopleField(C, "bcc", "Bcc")));
    if (C.mode === "new" || C.mode === "forward") {
      const subj = el("input", { type: "text", value: C.subject, "aria-label": "Subject", placeholder: "Subject" });
      subj.addEventListener("input", () => { C.subject = subj.value; changed(); });
      fields.push(el("div", { class: "c-field" }, el("label", {}, "Subject"), subj));
    }
    const tool = (ic, label, cmd) => el("button", { type: "button", "aria-label": label, title: label, onmousedown: (e) => e.preventDefault(), onclick: cmd }, icon(ic, 15));
    const toolbar = el("div", { class: "toolbar", role: "toolbar", "aria-label": "Formatting" },
      tool("bold", `Bold (${MOD}B)`, () => format("bold")), tool("italic", `Italic (${MOD}I)`, () => format("italic")),
      tool("link", "Link", (e) => linkPop(e.currentTarget)), tool("ul", "Bulleted list", () => format("insertUnorderedList")),
      tool("ol", "Numbered list", () => format("insertOrderedList")));
    const parts = [head, ...fields, toolbar];
    if (C.ai.waiting) parts.push(el("div", { class: "ai-working", role: "status" }, gx(16), el("span", {}, "Writing in your voice…"), el("span", { class: "shimmer" }),
      el("button", { type: "button", class: "btn quiet", onclick: () => { C.ai.waiting = null; C.editor.classList.remove("thinking"); drawCompose(); } }, "Cancel")));
    C.editor.classList.toggle("thinking", !!C.ai.waiting);
    parts.push(C.editor);
    const sig = sigOf(C);
    if (sig) parts.push(el("div", { class: "sig", "aria-label": "Signature" }, sig));
    const files = [...C.forwardFiles.map((a) => ({ ...a, fw: true })), ...C.attachments];
    if (files.length) parts.push(el("div", { class: "c-atts" }, files.map((a, i) => el("span", { class: "pchip" }, icon("clip", 11), ` ${a.name}`,
      a.fw ? "" : el("button", { type: "button", class: "x", "aria-label": `Remove ${a.name}`, onclick: () => { C.attachments.splice(i - C.forwardFiles.length, 1); drawCompose(); } }, icon("x", 10))))));
    if (C.ai.open) parts.push(aiRow(C));
    const fileIn = el("input", { type: "file", multiple: true, hidden: true, onchange: (e) => upload([...e.target.files]) });
    const sendLabel = C.sendAt ? `Send ${W.short(new Date(C.sendAt * 1000))}` : "Send";
    parts.push(el("div", { class: "c-foot" },
      el("button", { type: "button", class: "btn primary", "aria-label": sendLabel, title: `${sendLabel} (${mac ? "⌘" : "Ctrl+"}Enter)`, onclick: () => sendCompose() }, icon("send", 13), sendLabel, el("kbd", {}, `${mac ? "⌘" : "Ctrl"}↵`)),
      iconBtn("clock", C.sendAt ? "Change when it sends" : "Send later", (e) => snoozePicker([], e.currentTarget, { send: true, onPick: (at) => { C.sendAt = at; drawCompose(); } }), { class: `icon-btn${C.sendAt ? " on" : ""}` }),
      iconBtn("bell", C.remind ? `Remind me if no reply in ${C.remind} day${C.remind === 1 ? "" : "s"}` : "Remind me if no reply", (e) => remindPop(e.currentTarget), { class: `icon-btn${C.remind ? " on" : ""}` }),
      iconBtn("clip", "Attach files", () => fileIn.click()), fileIn,
      (S.settings.ai || {}).write ? el("button", { type: "button", class: "icon-btn ai", "aria-label": `Write with AI (${MOD}J)`, title: `Write with AI (${MOD}J)`, "aria-pressed": String(C.ai.open), onclick: () => toggleAi() }, gx(18)) : "",
      el("span", { class: "grow" }),
      C.sendAt ? el("span", { class: "c-note" }, `Sends ${W.ahead(new Date(C.sendAt * 1000))}`, el("button", { type: "button", "aria-label": "Send now instead", onclick: () => { C.sendAt = null; drawCompose(); } }, icon("x", 11))) : "",
      C.remind ? el("span", { class: "c-note" }, icon("bell", 12), `${C.remind}d`) : "",
      el("span", { class: "saved", "aria-live": "polite" }, C.saved),
      iconBtn("trash", "Discard draft", () => discardCompose())));
    // drawn again in place (an account's state told, a From changed): what is the same kept -- the message being written
    // never taken out, an address being typed kept -- and the focus where it was, so the user's typing never reaches the
    // panel's keys (e archives, j and k move, # trashes)
    if (n.drawnFor !== C) { n.replaceChildren(); n.drawnFor = C; }   // ($("compose"): another message's never kept)
    keepFocused(n, () => keepKids(n, parts));
    C.flush = C.flush.filter((f) => !f.input || f.input.isConnected);
  }
  function keepFocused(box, draw) {
    const a = document.activeElement;
    const mine = !!a && a !== box && box.contains(a);
    const sel = window.getSelection();
    const range = mine && sel && sel.rangeCount ? sel.getRangeAt(0).cloneRange() : null;
    const pos = mine && typeof a.selectionStart === "number" ? [a.selectionStart, a.selectionEnd] : null;
    draw();
    if (!mine || !a.isConnected || document.activeElement === a) return;
    a.focus({ preventScroll: true });
    try {
      if (pos) a.setSelectionRange(pos[0], pos[1]);
      else if (range) { sel.removeAllRanges(); sel.addRange(range); }
    } catch { /* the focus alone */ }
  }
  function format(cmd) { S.compose.editor.focus(); document.execCommand(cmd, false, null); changed(); }
  function linkPop(anchor) {
    const sel = window.getSelection();
    const range = sel.rangeCount ? sel.getRangeAt(0).cloneRange() : null;
    openPop(() => {
      const input = el("input", { type: "url", placeholder: "https://…", "aria-label": "Link address" });
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          const url = input.value.trim();
          closePop();
          if (!/^(https?:\/\/|mailto:)/i.test(url)) { toast("A link starts with https:// or mailto:"); return; }
          S.compose.editor.focus();
          if (range) { const s = window.getSelection(); s.removeAllRanges(); s.addRange(range); }
          if (range && !range.collapsed) document.execCommand("createLink", false, url);
          else document.execCommand("insertHTML", false, `<a href="${url.replace(/"/g, "%22").replace(/</g, "%3C")}">${url.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</a>`);
          changed();
        } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePop(); }
      });
      return [el("h3", {}, "Link"), input];
    }, anchor);
  }
  function remindPop(anchor) {
    const C = S.compose;
    openPop(() => {
      const opts = [[1, "1 day"], [2, "2 days"], [3, "3 days"], [7, "1 week"], [0, "Don't remind me"]];
      const input = el("input", { type: "text", placeholder: "Remind me if no reply in… “4 days”, “2 weeks”", "aria-label": "Remind me if no reply in" });
      const list = el("div", { class: "opts" });
      const pick = (d) => { closePop(); C.remind = d; drawCompose(); };
      // what is typed: a number of days or weeks ("4", "4 days", "2 weeks"), or the presets it matches
      const typed = () => {
        const v = input.value.trim().toLowerCase();
        const n = v.match(/^(\d{1,3})\s*(d|day|days|w|wk|week|weeks)?$/);
        return n ? Number(n[1]) * (/^w/.test(n[2] || "") ? 7 : 1) : null;
      };
      const draw = () => {
        const v = input.value.trim().toLowerCase(), n = typed();
        const shown = opts.filter(([, label]) => !v || n !== null || label.toLowerCase().includes(v));
        if (n !== null && n > 0 && n <= 90 && !opts.some(([d]) => d === n)) shown.unshift([n, `${n} day${n === 1 ? "" : "s"}`]);
        if (n !== null) shown.sort((a, b) => (a[0] === n ? -1 : b[0] === n ? 1 : 0));
        list.replaceChildren(...shown.map(([d, label], k) => el("button", { type: "button", class: "opt", "aria-selected": String(k === 0), onclick: () => pick(d) },
          el("span", { class: "nm" }, label), C.remind === d && d ? el("span", { class: "on" }, icon("check", 14)) : "")));
        nav.reset();
      };
      const nav = listNav(input, () => [...list.querySelectorAll(".opt")], (o) => o && o.click());
      input.addEventListener("input", draw);
      draw();
      return [el("h3", {}, "Remind me if no reply"), input, list];
    }, anchor);
  }
  async function upload(files) {
    const C = S.compose;
    for (const f of files) {
      try {
        const got = await galaxia.request(`upload?${q({ name: f.name, type: f.type })}`, f);
        C.attachments.push(got);
      } catch (e) { toast(`Couldn't attach ${f.name}: ${why(e)}`); }
    }
    drawCompose();
  }

  function aiRow(C) {
    const input = el("input", { type: "text", placeholder: C.editor.textContent.trim() ? "Tell AI how to change it, or what to write…" : "Tell AI what to say: “yes to Tuesday, ask for the agenda”", "aria-label": "What to write" });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && input.value.trim()) { e.preventDefault(); askWrite(input.value.trim(), ""); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); toggleAi(false); }
    });
    setTimeout(() => input.focus(), 0);
    const has = C.editor.textContent.trim().length > 0;
    return el("div", { class: "ai-row" }, gx(16), input,
      has ? el("span", { class: "changes" }, [["shorter", "Shorter"], ["friendlier", "Friendlier"], ["formal", "More formal"], ["grammar", "Fix grammar"]].map(([k, label]) =>
        el("button", { type: "button", onclick: () => askWrite("", k) }, label))) : "");
  }
  function toggleAi(open = !S.compose.ai.open) {
    if (!(S.settings.ai || {}).write) { toast("Write with AI is off in settings."); return; }
    S.compose.ai.open = open; drawCompose();
    if (!open) S.compose.editor.focus();
  }
  async function askWrite(instruction, change) {
    const C = S.compose;
    try {
      const got = await post("ai/write", { compose: gather(false), instruction, change });
      C.ai.waiting = got.request; C.ai.since = Date.now(); C.ai.open = false;
      drawCompose();
    } catch (e) { toast(why(e)); }
  }
  function written(x) {
    const C = S.compose;
    if (!C || C.ai.waiting !== x.request) return;
    C.ai.waiting = null;
    C.editor.replaceChildren(...textNodes(x.text));
    if (x.subject && !C.subject && (C.mode === "new" || C.mode === "forward")) C.subject = x.subject;
    C.ai.open = true;
    changed(); drawCompose();
    C.editor.focus(); placeCaret(C.editor, "end");
  }

  // what the compose box holds, as the backend takes it
  function sigOf(C) {
    const a = acct(C.account);
    return ((a ? a.signature : S.settings.signature) || "").trim();
  }
  function gather(withSig = true) {
    const C = S.compose;
    for (const f of C.flush || []) f();
    let html = C.editor.innerHTML, text = C.editor.innerText.replace(/\n{3,}/g, "\n\n").trim();
    const sig = sigOf(C);
    if (withSig && sig) {
      text += `\n\n${sig}`;
      const d = document.createElement("div"); d.textContent = sig;
      html += `<br><div style="color:#555;white-space:pre-wrap">${d.innerHTML}</div>`;
    }
    return { to: C.to, cc: C.cc, bcc: C.bcc, subject: C.subject, text, html, thread: C.thread, in_reply_to: C.in_reply_to,
      references: C.references, draft_id: C.draft_id, forward_of: C.forward_of, attachments: C.attachments,
      account: C.account, from: C.from, draft_account: C.draft_account };
  }
  function composeKeys(e) {
    const mod = e.metaKey || e.ctrlKey;
    if (mod && e.key === "Enter") { e.preventDefault(); sendCompose(); }
    else if (mod && (e.key === "j" || e.key === "J")) { e.preventDefault(); toggleAi(); }
    else if (mod && !e.shiftKey && (e.key === "b" || e.key === "i" || e.key === "u")) { e.preventDefault(); format({ b: "bold", i: "italic", u: "underline" }[e.key]); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeCompose(true); }
  }

  async function sendCompose() {
    const C = S.compose;
    if (!C) return;
    const compose = gather(true);
    if (!compose.to.length && !compose.cc.length && !compose.bcc.length) { toast("Add someone to send it to."); return; }
    const bad = [...compose.to, ...compose.cc, ...compose.bcc].filter((p) => !VALID.test(p.address));
    if (bad.length) { toast(`Not an email address: ${bad.map((p) => p.address).join(", ")}`); return; }
    if (C.ai.waiting) C.ai.waiting = null;
    clearTimeout(C.saveTimer);
    const at = C.sendAt, agent = C.agent_draft;
    let held;
    try {
      if (agent) held = (await post("draft/settle", { id: agent, action: "send", compose })).draft.held;
      else held = (await post("send", { compose, at, remind_days: C.remind || null })).held;
    } catch (e) { toast(`Not sent: ${why(e)}`); return; }
    closeCompose(false);
    if (!held) { toast("Sent."); return; }
    S.held = S.held.filter((h) => h.id !== held.id).concat([held]);
    const run = async () => {
      try {
        const got = await post("unsend", { id: held.id });
        openCompose({ mode: got.compose.thread && S.open === got.compose.thread ? "reply" : "new", prefill: got.compose, agentDraft: got.agent_draft, draftId: got.compose.draft_id });
      } catch (err) { toast(why(err)); }
    };
    if (at) { S.undos.push({ text: "Scheduled", run }); toast(`Scheduled for ${W.ahead(new Date(at * 1000))}`, { action: "Undo", key: "Z", run: () => { S.undos.pop(); run(); } }); drawNav(); return; }
    S.undos.push({ text: "Sending", run });
    let left = Math.max(0, Math.round(held.at - Date.now() / 1000));
    const t = toast(`Sending in ${left}s…`, { id: `send-${held.id}`, action: "Undo", key: "Z", ms: Infinity, run: () => { S.undos.pop(); run(); } });
    const tick = setInterval(() => {
      left -= 1;
      const tx = t.querySelector(".tx");
      if (!t.isConnected || left < 0) { clearInterval(tick); return; }
      if (tx) tx.textContent = left > 0 ? `Sending in ${left}s…` : "Sending…";
    }, 1000);
  }
  function sentToast(h) {
    const t = document.querySelector(`[data-id="send-${h.id}"]`);
    if (t) t.remove();
    S.undos = S.undos.filter((u) => u.text !== "Sending");
    toast(h.state === "failed" ? `Not sent: ${h.error}` : "Sent", { id: `sent-${h.id}` });
  }
  function closeCompose(save) {
    const C = S.compose;
    if (!C) return;
    clearTimeout(C.saveTimer);
    if (save && C.dirty) saveDraft();
    S.compose = null;
    closePop();
    if (C.inline) drawThread();
    else { $("compose").hidden = true; $("compose").replaceChildren(); }
    if (S.open) $("thread").focus({ preventScroll: true }); else $("main").focus({ preventScroll: true });
  }
  async function discardCompose() {
    const C = S.compose;
    if (!C) return;
    const { agent_draft: agent, draft_id: did, draft_account: dacct } = C;
    S.compose.dirty = false;
    closeCompose(false);
    try {
      if (agent) { await post("draft/settle", { id: agent, action: "discard" }); toast("Draft discarded. The agent was told."); }
      else if (did) { await post("draft/delete", { draft_id: did, account: dacct }); toast("Draft discarded."); }
    } catch (e) { toast(why(e)); }
  }

  // ---------------------------------------------------------------- search
  function startSearch(query = "") {
    if (none()) { noAccount(); return; }
    closeThread(false);
    S.screen = null; $("screen").hidden = true;
    const bar = $("searchbar");
    const input = el("input", { type: "search", value: query, placeholder: "Search mail: from:maya budget, has:attachment, newer_than:7d", "aria-label": "Search mail", autocomplete: "off" });
    const recent = el("div", { class: "recent-q" });
    const drawRecent = () => recent.replaceChildren(...(S.searches || []).slice(0, 6).map((sq) => el("button", { type: "button", onclick: () => { input.value = sq; run(); } }, sq)));
    const run = () => {
      const v = input.value.trim();
      if (!v) return;
      S.search = v;
      S.searches = [v, ...(S.searches || []).filter((x) => x !== v)].slice(0, 8);
      go(`search:${v}`);
      input.blur();
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); run(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); bar.hidden = true; if (S.view.startsWith("search:")) go(keep.get("view", "split:important")); else $("main").focus(); }
      else if (e.key === "ArrowDown") { e.preventDefault(); input.blur(); $("main").focus(); }
    });
    bar.replaceChildren(icon("search", 16), input, el("span", { class: "hint" }, "Enter to search · Esc to close"));
    bar.hidden = false;
    if (!query) { drawRecent(); bar.after(recent); recent.dataset.recent = "1"; }
    document.querySelectorAll("[data-recent]").forEach((n) => { if (n !== recent) n.remove(); });
    if (query) { input.value = query; run(); } else input.focus();
    input.addEventListener("input", () => { if (!input.value) drawRecent(); else recent.replaceChildren(); });
  }

  // ---------------------------------------------------------------- the command palette (⌘K)
  function commands() {
    const t = () => targets();
    const open = !!S.open;
    const cmds = [
      { name: "Compose", key: "C", run: () => openCompose({ mode: "new" }) },
      { name: "Search", key: "/", run: () => startSearch() },
      { name: "Ask AI about your mail", key: "?", run: () => openAsk(), ai: true, when: () => (S.settings.ai || {}).ask },
      { name: "Mark done", key: "E", run: () => act("done", t()), when: () => t().length },
      { name: "Move to inbox (not done)", key: "Shift E", run: () => act("inbox", t()), when: () => t().length },
      { name: "Snooze", key: "H", run: () => snoozePicker(t(), null), when: () => t().length },
      { name: "Star / unstar", key: "S", run: () => toggleStar(), when: () => t().length },
      { name: "Mark read / unread", key: "U", run: () => toggleRead(t()), when: () => t().length },
      { name: "Label", key: "L", run: () => labelPicker(t(), "label", null), when: () => t().length },
      { name: "Move to label", key: "V", run: () => labelPicker(t(), "move", null), when: () => t().length },
      { name: "Trash", key: "#", run: () => act("trash", t()), when: () => t().length && !rowsOf(t()).every((r) => r.trash) },
      { name: "Restore from Trash", key: "#", run: () => act("untrash", t()), when: () => t().length && rowsOf(t()).some((r) => r.trash) },
      { name: "Mark as spam", key: "!", run: () => act("spam", t()), when: () => t().length && !rowsOf(t()).every((r) => r.spam) },
      { name: "Not spam", key: "!", run: () => act("not_spam", t()), when: () => t().length && rowsOf(t()).some((r) => r.spam) },
      { name: "Unsnooze", key: "Shift H", run: () => act("unsnooze", t()), when: () => t().length && rowsOf(t()).some((r) => r.snoozed) },
      { name: "Reply", key: "R", run: () => openCompose({ mode: "reply" }), when: () => open },
      { name: "Reply all", key: "A", run: () => openCompose({ mode: "reply_all" }), when: () => open },
      { name: "Forward", key: "F", run: () => openCompose({ mode: "forward" }), when: () => open },
      { name: "Undo", key: "Z", run: () => undo() },
      { name: "Select thread", key: "X", run: () => { const r = S.rows[S.cur]; if (r) pick(r.id, S.cur, false); }, when: () => !open },
      { name: "Next split", key: "Tab", run: () => nextSplit(1) },
      { name: "Previous split", key: "Shift Tab", run: () => nextSplit(-1) },
      { name: "Show or hide folders", key: "", run: () => toggleNav() },
      { name: "Settings", key: "", run: () => showSettings() },
      { name: "Sync now", key: "", run: () => { post("sync").catch(() => {}); toast("Syncing…"); } },
    ];
    for (const [v, [name]] of Object.entries(VIEWS)) cmds.push({ name: `Go to ${name}`, key: { inbox: "G I", starred: "G S", sent: "G T", drafts: "G D", done: "G E", snoozed: "G H", spam: "G !" }[v] || "", run: () => go(v) });
    for (const s of S.splits) cmds.push({ name: `Go to ${s.name}`, key: "", run: () => go(`split:${s.id}`) });
    if (many()) {
      cmds.push({ name: "Switch to All inboxes", key: "Ctrl 0", run: () => scopeTo("all") });
      S.accounts.forEach((a, i) => cmds.push({ name: `Switch to ${shown(a)}${a.label ? ` (${a.address})` : ""}`, key: i < 9 ? `Ctrl ${i + 1}` : "", run: () => scopeTo(a.key) }));
    }
    for (const a of S.accounts) for (const lb of a.labels || []) cmds.push({ name: `Go to label ${lb.name}${many() ? ` · ${shown(a)}` : ""}`, key: "", run: () => { if (scoped() && scoped() !== a.key) scopeTo("all"); go(`label:${a.key}/${lb.id}`); } });
    cmds.push({ name: "Add an account", key: "", run: () => addAccount() });
    return cmds.filter((c) => !c.when || c.when());
  }
  function fuzzy(name, f) {
    name = name.toLowerCase();
    if (!f) return 1;
    if (name.includes(f)) return 3 - name.indexOf(f) / 100;
    let i = 0;
    for (const ch of name) if (ch === f[i]) i++;
    return i === f.length ? 1 : 0;
  }
  function openPalette() {
    closePop();
    const box = $("palette");
    const back = document.activeElement;
    const input = el("input", { type: "text", placeholder: "Type a command, or ask AI a question…", "aria-label": "Command" });
    const list = el("div", { class: "cmds", role: "listbox" });
    let at = 0, shown = [];
    const close = () => { box.hidden = true; box.replaceChildren(); if (back && back.focus) back.focus({ preventScroll: true }); };
    const draw = () => {
      const f = input.value.trim().toLowerCase();
      shown = commands().map((c) => [fuzzy(c.name, f), c]).filter(([sc]) => sc > 0).sort((a, b) => b[0] - a[0]).map(([, c]) => c);
      if (f && (S.settings.ai || {}).ask) shown.push({ name: `Ask AI: “${input.value.trim()}”`, key: "↵", ask: true, run: () => openAsk(input.value.trim()) });
      at = Math.min(at, Math.max(0, shown.length - 1));
      list.replaceChildren(...shown.map((c, k) => el("button", { type: "button", role: "option", class: `cmd${c.ask || c.ai ? " ask" : ""}`, "aria-selected": String(k === at),
        onclick: () => { close(); c.run(); } }, el("span", { class: "ic" }, c.ask || c.ai ? gx(16) : icon("chevron", 14)), el("span", { class: "nm" }, c.name),
        c.key ? el("kbd", {}, c.key) : "")));
    };
    input.addEventListener("input", () => { at = 0; draw(); });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); at = Math.min(shown.length - 1, at + 1); draw(); list.children[at] && list.children[at].scrollIntoView({ block: "nearest" }); }
      else if (e.key === "ArrowUp") { e.preventDefault(); at = Math.max(0, at - 1); draw(); list.children[at] && list.children[at].scrollIntoView({ block: "nearest" }); }
      else if (e.key === "Enter") { e.preventDefault(); const c = shown[at]; close(); if (c) c.run(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
      else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); close(); }
    });
    box.replaceChildren(el("div", { class: "pal" }, input, list));
    box.onclick = (e) => { if (e.target === box) close(); };
    box.hidden = false;
    draw();
    input.focus();
  }

  // ---------------------------------------------------------------- Ask AI
  function openAsk(question) {
    if (none()) { noAccount(); return; }
    if (!(S.settings.ai || {}).ask) { toast("Ask AI is off in settings."); return; }
    const pane = $("askpane");
    pane.hidden = false;
    $("ask-btn").setAttribute("aria-pressed", "true");
    drawAsk();
    if (question) ask(question);
    else pane.querySelector("input").focus();
  }
  function closeAsk() { $("askpane").hidden = true; $("ask-btn").setAttribute("aria-pressed", "false"); $("main").focus({ preventScroll: true }); }
  async function ask(question) {
    const item = { question, request: null, answer: null, rows: [], error: "" };
    S.asks.push(item);
    drawAsk();
    try { item.request = (await post("ai/ask", { question })).request; } catch (e) { item.error = why(e); }
    drawAsk();
  }
  function drawAsk() {
    const pane = $("askpane");
    if (pane.hidden) return;
    const input = el("input", { type: "text", placeholder: "Ask about your mail…", "aria-label": "Ask AI about your mail" });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && input.value.trim()) { e.preventDefault(); ask(input.value.trim()); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeAsk(); }
    });
    const log = el("div", { class: "ask-log", "aria-live": "polite" });
    if (!S.asks.length) log.append(el("div", { class: "ask-try" }, "Try:", ...["When is my flight to Denver?", "What did Maya say about the budget?", "Which threads need a reply from me?"].map((x) =>
      el("button", { type: "button", onclick: () => ask(x) }, x))));
    for (const a of S.asks) {
      log.append(el("div", { class: "ask-q" }, a.question));
      const ans = el("div", { class: "ask-a" });
      if (a.error) ans.append(el("div", { class: "err" }, a.error));
      else if (!a.answer) ans.append(el("span", { class: "shimmer", style: "width:80%", "aria-label": "AI is looking" }), el("span", { class: "shimmer", style: "width:55%" }));
      else {
        ans.append(el("div", { class: "tx" }, a.answer));
        if (a.rows.length) ans.append(el("div", { class: "src" }, a.rows.map((r) => el("button", { type: "button", onclick: () => openThread(r.id) },
          `${r.subject} · ${(r.who || []).join(", ")}`))));
      }
      log.append(ans);
    }
    pane.replaceChildren(el("div", { class: "ask-head" }, gx(20), "Ask AI", el("span", { class: "grow" }),
      iconBtn("x", "Close (Esc)", () => closeAsk())), log, el("div", { class: "ask-in" }, input));
    log.scrollTop = log.scrollHeight;
    input.focus();
  }

  // ---------------------------------------------------------------- screens: Google sign-in, settings
  function showScreen(build) {
    closeThread(false);
    S.screen = build;
    $("list").hidden = true; $("searchbar").hidden = true;
    const box = $("screen");
    box.hidden = false;
    box.replaceChildren(build());
    drawBar(); drawNav();
  }
  function hideScreen() { if (none()) return; S.screen = null; $("screen").hidden = true; $("list").hidden = false; drawBar(); drawNav(); drawList(); }

  const CONSOLE = "https://console.cloud.google.com";
  // the sign-in screen: Mail's first account (the OAuth client set up, step by step), another account (the client
  // kept), or an account signed in again (`again`: its key)
  const MANUAL = [
    ["Make a Google Cloud project", `${CONSOLE}/projectcreate`, "Any name works, such as “Galaxia Mail and Calendar”."],
    ["Turn on the Gmail API", `${CONSOLE}/apis/library/gmail.googleapis.com`, "Press Enable. (For Calendar too: the Google Calendar API.)"],
    ["Set up the consent screen", `${CONSOLE}/auth/overview`, "Choose External; then publish the app for your own use, or add your addresses as test users."],
    ["Create an OAuth client", `${CONSOLE}/auth/clients/create`, "Application type: Desktop app. Download its JSON, then paste or drop it below."],
  ];
  function setupScreen(again) {
    const st = (S.setup && S.setup.status) || "off";
    const kept = !!(S.setup && S.setup.client);
    const re = acct(again) || (!many() && st === "expired" && kept ? S.accounts[0] : null);
    const adding = !re && kept && S.accounts.length > 0;
    if (!re && !adding && S.setup && S.setup.google) {          // Mail's first account: the setup both apps share
      const box = el("div", { id: "google-setup" });
      const said = S.setup.sign_error || (!S.setup.google_ready ? "Google's sign-in libraries aren't installed for Mail. Reinstall the app from Galaxia's Apps page." : "");
      window.GoogleSetup.draw(box, { app: "Mail", google: S.setup.google, signing: S.setup.signing_in, error: said, post,
        signIn: googleSignIn, open: openUrl, openLinks: openUrl, manual: MANUAL,
        lead: "Mail signs in to Google with a client of your own, so your mail goes straight from Google to this computer. You make it once in Google Cloud; Calendar uses it too." });
      return el("div", { class: "scr" }, el("div", { style: "display:flex;align-items:center;gap:8px" }, el("h2", {}, "Connect Gmail")), box);
    }
    const area = el("textarea", { placeholder: "Paste the client JSON here, or drop the file you downloaded", "aria-label": "OAuth client JSON", spellcheck: "false" });
    const said = (S.setup && (S.setup.sign_error || (!S.accounts.length && st !== "connecting" && S.setup.error))) || "";
    const err = el("div", { class: "err", role: "alert" }, said);
    const drop = el("div", { class: "drop" }, area);
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop.addEventListener("drop", async (e) => { e.preventDefault(); drop.classList.remove("over"); const f = e.dataTransfer.files[0]; if (f) area.value = await f.text(); });
    const signing = S.setup && S.setup.signing_in;
    // (while Google's page is open, the button stays: a tab closed by mistake is signed in again from here)
    const btn = el("button", { type: "button", class: "btn primary", onclick: () => signIn(area.value, err, re ? re.address : "") }, "Sign in with Google");
    const waiting = el("span", { class: "okline", role: "status" }, signing ? "Waiting for Google: finish in the tab that opened." : "");
    const link = (href, text) => el("a", { href, onclick: (e) => { e.preventDefault(); openUrl(href); } }, text);
    const steps = el("ol", { class: "steps" },
      el("li", {}, el("div", {}, el("b", {}, "Make a Google Cloud project. "), link(`${CONSOLE}/projectcreate`, "New project"), el("div", { class: "s" }, "Any name works, such as “Mail in Galaxia”."))),
      el("li", {}, el("div", {}, el("b", {}, "Turn on the Gmail API. "), link(`${CONSOLE}/apis/library/gmail.googleapis.com`, "Gmail API"), el("div", { class: "s" }, "Press Enable."))),
      el("li", {}, el("div", {}, el("b", {}, "Set up the consent screen. "), link(`${CONSOLE}/auth/overview`, "Google Auth Platform"),
        el("div", { class: "s" }, "Choose External. Under Audience, add your own address as a test user (and each account you'll add), or publish the app for your own use."))),
      el("li", {}, el("div", {}, el("b", {}, "Create an OAuth client. "), link(`${CONSOLE}/auth/clients/create`, "Create client"),
        el("div", { class: "s" }, "Application type: Desktop app. Then download its JSON."))),
      el("li", {}, el("div", {}, el("b", {}, "Paste the JSON below and sign in. "), el("div", { class: "s" }, "Mail asks only to read, organize, draft and send your mail. Agents never send: only you do. The JSON and your sign-in stay on this computer, readable only by you."))));
    if (S.setup && !S.setup.google_ready) err.textContent = "Google's sign-in libraries aren't installed for Mail. Reinstall the app from Galaxia's Apps page.";
    const other = el("details", { class: "other-client" }, el("summary", {}, "Use a different OAuth client"), drop);
    const title = re ? `Sign in to ${re.address || "Google"} again` : adding ? "Add a Google account" : "Connect Gmail";
    const lead = re ? `The sign-in for ${re.address || "this account"} expired or was turned off. Sign in again, choosing that account on Google's page, to keep its mail in sync.`
      : adding ? "Sign in with another Google account. Mail uses the OAuth client you set up before, so this takes a moment. Choose the account on Google's page."
        : "Mail uses your own Google Cloud OAuth client, so your mail goes straight from Google to this computer. Setting it up takes about five minutes.";
    return el("div", { class: "scr" },
      el("div", { style: "display:flex;align-items:center;gap:8px" }, S.accounts.length ? iconBtn("back", "Back (Esc)", () => showSettings("accounts")) : "", el("h2", {}, title)),
      el("p", { class: "lead" }, lead),
      re || adding ? "" : steps, re || adding ? (adding ? other : "") : drop, err,
      el("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" }, btn, kept ? el("span", { class: "d", style: "color:var(--muted);font-size:12px" }, `Client ${S.setup.client}`) : ""), waiting);
  }
  // Google's consent page opened by the page, in a tab of its own (as every link of the panel's is: galaxia.ui.link);
  // the backend's loopback listener takes Google's answer
  async function googleSignIn(json, address) {      // (the shared setup screen's: it says what failed)
    const got = await post("connect", { client_json: json || "", address: address || "" });
    S.setup = got.setup;
    openUrl(got.auth_url);
  }
  async function signIn(json, err, address) {
    err.textContent = "";
    try {
      const got = await post("connect", { client_json: json || "", address: address || "" });
      S.setup = got.setup;
      openUrl(got.auth_url);
      showScreen(() => setupScreen(S.screenAgain));
    } catch (e) {
      err.textContent = why(e);
    }
  }
  // another account: on Google, its sign-in; on the sample mailbox, the next made-up account at once
  async function addAccount(again) {
    if (S.setup && S.setup.provider === "sample") {
      try {
        const got = await post("connect", {});
        S.setup = got.setup; S.accounts = got.setup.accounts || S.accounts;
        toast(`Added ${shown(acct(got.added))}`);
        if (S.screen) showScreen(() => settingsScreen("keep"));   // (everything is read again on the backend's word)
      } catch (e) { toast(why(e)); }
      return;
    }
    S.screenAgain = again || "";
    showScreen(() => setupScreen(again));
  }

  // "Also sort older mail": new mail is always sorted; this sorts a period of the inbox from before, in the
  // background, after new mail -- its cost said beside it (one AI request per 25 conversations), and how far it is
  const OLDER = [["off", "Off"], ["week", "Last week"], ["2weeks", "Last 2 weeks"], ["month", "Last month"], ["all", "Everything in the inbox"]];
  function olderRow(s, setRow, sel, save) {
    return el("div", { class: "older" },
      setRow("Also sort older mail", "New mail is always sorted. This sorts the inbox from before too, a batch at a time: one AI request per 25 conversations.",
        sel(s.sort_older || "off", OLDER, (v) => save({ sort_older: v }), "Also sort older mail")),
      olderLine());
  }
  function olderLine() {
    const o = S.older || {};
    const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
    let text = "";
    if (o.period && o.period !== "off") {
      if (o.listing) text = "Counting the conversations to sort…";
      else if (!o.total) text = "Nothing to sort in that period.";
      else if (o.done >= o.total) text = `Older mail sorted: ${plural(o.total, "conversation")}.`;
      else text = `Sorting older mail: ${o.done} of ${o.total} · about ${plural(o.requests, "AI request")} to go`;
    }
    return el("div", { id: "older-progress", class: "d older-line", role: "status", "aria-live": "polite", hidden: !text }, text);
  }

  function showSettings(focus) { removing = ""; showScreen(() => settingsScreen(focus)); }
  function settingsScreen(focus) {
    const s = S.settings;
    const save = async (patch) => {
      try { const got = await post("settings", patch); S.settings = got.settings; S.splits = got.splits || S.splits; drawBar(); showScreen(() => settingsScreen()); }
      catch (e) { toast(why(e)); }
    };
    const sw = (on, label, fn) => el("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(!!on), "aria-label": label, onclick: fn });
    const setRow = (label, desc, ctl) => el("div", { class: "set-row" }, el("div", {}, el("div", {}, label), desc ? el("div", { class: "d" }, desc) : ""), ctl);
    const account = accountsCard();
    // splits
    const builtIn = S.splits.filter((x) => x.builtin);
    const mine = (s.splits || []);
    const name = el("input", { type: "text", placeholder: "Name, e.g. Team", "aria-label": "Split name" });
    const kind = el("select", { "aria-label": "Takes mail by" }, el("option", { value: "sender" }, "Sender"), el("option", { value: "domain" }, "Domain"), el("option", { value: "query" }, "Gmail search"));
    const value = el("input", { type: "text", placeholder: "maya@example.com · example.com · from:(a OR b)", "aria-label": "Which mail" });
    const splits = el("div", { class: "card", id: "set-splits" }, el("h3", {}, "Splits"),
      el("p", { class: "d", style: "color:var(--muted);font-size:12px" }, "Your inbox, split into tabs. New mail is sorted by AI (or by Gmail's categories when AI sorting is off); your own splits come first."),
      el("div", { class: "split-list" }, builtIn.map((x) => el("div", { class: "split-item" }, el("span", {}, x.name), el("span", { class: "k" }, "built in"))),
        mine.map((x, i) => el("div", { class: "split-item" }, el("span", {}, x.name), el("span", { class: "k" }, `${{ sender: "from", domain: "domain", query: "search" }[x.kind]}: ${x.value}`), el("span", { class: "grow" }),
          el("button", { type: "button", class: "btn quiet", "aria-label": `Remove the split ${x.name}`, onclick: () => save({ splits: mine.filter((_, k) => k !== i) }) }, "Remove")))),
      el("div", { class: "add-split" }, name, kind, value, el("button", { type: "button", class: "btn", onclick: () => {
        if (!name.value.trim() || !value.value.trim()) { toast("A split needs a name and which mail it takes."); return; }
        save({ splits: [...mine, { name: name.value.trim(), kind: kind.value, value: value.value.trim() }] });
      } }, "Add")));
    const sel = (val, opts, fn, label) => { const x = el("select", { "aria-label": label }, opts.map(([v, t]) => el("option", { value: String(v), ...(String(v) === String(val) ? { selected: true } : {}) }, t))); x.addEventListener("change", () => fn(x.value)); return x; };
    const ai = s.ai || {};
    const aiRowSet = (k, label, desc) => setRow(label, desc, sw(ai[k], label, () => save({ ai: { [k]: !ai[k] } })));
    const aiCard = el("div", { class: "card" }, el("h3", { class: "with-mark" }, gx(18), "AI"),
      el("p", { class: "d", style: "color:var(--muted);font-size:12px" }, "Mail's own agent does this work, in batches, a few minutes apart. It drafts; it never sends."),
      aiRowSet("labels", "Sort into splits and mark", "Important, Other, News, Notifications; Needs reply, Waiting, Meeting, FYI"),
      olderRow(s, setRow, sel, save),
      aiRowSet("summaries", "Summaries", "A one-line summary above each thread"),
      setRow("Summaries in the list", "In place of the first words of the message", sw(s.summary_in_list, "Summaries in the list", () => save({ summary_in_list: !s.summary_in_list }))),
      aiRowSet("replies", "Instant replies", "2–3 short replies for threads that need one"),
      aiRowSet("write", "Write with AI", `${MOD}J in a message`),
      aiRowSet("ask", "Ask AI", "Questions about your mail, from ⌘K or ?"),
      aiRowSet("autodrafts", "Follow-up drafts", "A draft when no one replied to a “Remind me”"),
      S.setup && S.setup.ai_error ? el("div", { class: "err" }, S.setup.ai_error) : "");
    const vipIn = el("input", { type: "text", placeholder: "Add an address", "aria-label": "Add a VIP", style: "height:28px;border-radius:7px;border:1px solid var(--ring);background:var(--surface);padding:0 8px" });
    vipIn.addEventListener("keydown", (e) => { if (e.key === "Enter" && vipIn.value.trim()) { e.preventDefault(); save({ vips: [...(s.vips || []), vipIn.value.trim()] }); } });
    const general = el("div", { class: "card" }, el("h3", {}, "Sending and agents"),
      setRow("Undo send", "How long a sent message waits, so you can take it back", sel(s.undo_seconds, [[0, "Off"], [5, "5 seconds"], [10, "10 seconds"], [20, "20 seconds"], [30, "30 seconds"]], (v) => save({ undo_seconds: Number(v) }), "Undo send")),
      setRow("Tell agents about new mail", "Agents working with Mail get new mail as context", sel(s.tell_agents, [["important", "Important only"], ["all", "All new mail"], ["none", "None"]], (v) => save({ tell_agents: v }), "Tell agents")),
      setRow("Pictures in messages", "Pictures from the web can tell senders you opened a message", sel(s.images, [["ask", "Ask first"], ["always", "Always show"]], (v) => save({ images: v }), "Pictures")),
      setRow("Notifications", "For important mail, VIPs, snoozes and reminders", sw(s.notify, "Notifications", () => save({ notify: !s.notify }))),
      el("div", {}, el("div", { style: "margin-bottom:6px" }, "VIPs ", el("span", { class: "d", style: "color:var(--muted);font-size:12px" }, "— always notified")),
        el("div", { class: "vips" }, (s.vips || []).map((v) => el("span", { class: "pchip" }, v, el("button", { type: "button", class: "x", "aria-label": `Remove ${v}`, onclick: () => save({ vips: s.vips.filter((x) => x !== v) }) }, icon("x", 10)))), vipIn)));
    const out = el("div", { class: "scr" }, el("div", { style: "display:flex;align-items:center;gap:8px" }, iconBtn("back", "Back (Esc)", () => hideScreen()), el("h2", {}, "Settings")),
      account, splits, aiCard, general,
      el("p", { style: "color:var(--muted);font-size:12px" }, `Keys: J/K move · Enter open · E done · H snooze · S star · # trash · L label · V move · U unread · Z undo · / search · C compose · R reply · A reply all · F forward · ⌘K commands · ? Ask AI${many() ? " · Ctrl+1…9 an account · Ctrl+0 All inboxes" : ""}`));
    if (focus === "splits") setTimeout(() => { const n = document.getElementById("set-splits"); if (n) { n.scrollIntoView({ block: "start" }); name.focus(); } }, 0);
    if (focus === "accounts") setTimeout(() => { const n = document.getElementById("set-accounts"); if (n) n.scrollIntoView({ block: "start" }); }, 0);
    return out;
  }

  // the accounts: each one's name, colour, signature and state; the default; add, sign in again, remove
  const COLORS = [["#1a73e8", "Blue"], ["#e8710a", "Orange"], ["#188038", "Green"], ["#9334e6", "Purple"], ["#d93025", "Red"],
    ["#b06000", "Brown"], ["#12839a", "Teal"], ["#c5221f", "Crimson"]];
  let removing = "";
  async function acctPost(path, body, okText) {
    try {
      const got = await post(path, body);
      S.setup = got.setup; S.accounts = got.setup.accounts || [];
      if (okText) toast(okText);
      drawBar(); drawNav(); showScreen(() => settingsScreen("keep"));
      return got;
    } catch (e) { toast(why(e)); return null; }
  }
  function accountsCard() {
    const sample = S.setup && S.setup.provider === "sample";
    const stWords = { connected: "Connected", connecting: "Connecting…", offline: "Offline", expired: "Signed out", error: "Can't reach Gmail" };
    const rows = S.accounts.map((a) => {
      const nameIn = el("input", { type: "text", class: "acct-name", value: a.label || "", placeholder: a.address || "Name", "aria-label": `Name for ${a.address}`, maxlength: "40" });
      nameIn.addEventListener("change", () => acctPost("account/update", { account: a.key, name: nameIn.value }, "Saved."));
      const sig = el("textarea", { class: "sig-box", "aria-label": `Signature for ${a.address}`, placeholder: `Signature for ${a.address}, added to what you send from it` }, a.signature || "");
      sig.addEventListener("change", () => acctPost("account/update", { account: a.key, signature: sig.value }, "Signature saved."));
      const swatches = el("div", { class: "swatches", role: "radiogroup", "aria-label": `Colour of ${shown(a)}` }, COLORS.map(([c, n]) =>
        el("button", { type: "button", role: "radio", class: "swatch", style: `--c:${c}`, "aria-checked": String((a.color || "").toLowerCase() === c), "aria-label": n, title: n,
          onclick: () => acctPost("account/update", { account: a.key, color: c }) })));
      const status = el("span", { class: `conn ${a.status}`, title: a.error || "" }, el("span", { class: "dot" }), stWords[a.status] || a.status,
        a.last_sync && a.status === "connected" ? ` · synced ${window.agKit.ago(a.last_sync)}` : "");
      const confirm = removing === a.key ? el("div", { class: "acct-confirm", role: "alert" },
        el("span", {}, `Remove ${a.address} from Mail? What Mail keeps of it here is deleted; nothing changes in Gmail. ` +
          ((a.others || []).length ? `${a.others.join(" and ")} still uses its Google sign-in.` : "Its Google sign-in is turned off, since no other app uses it.")),
        el("button", { type: "button", class: "btn danger", onclick: async () => {
          removing = "";
          const got = await acctPost("account/remove", { account: a.key }, `Removed ${a.address}.`);
          if (got && !(got.setup.accounts || []).length) { S.rows = []; showScreen(setupScreen); return; }
          if (got && S.scope === a.key) S.scope = "all";
        } }, "Remove"),
        el("button", { type: "button", class: "btn quiet", onclick: () => { removing = ""; showScreen(() => settingsScreen("keep")); } }, "Cancel")) : "";
      return el("div", { class: "acct-row", "data-account": a.key },
        el("div", { class: "acct-top" }, acctDot(a, 12), el("div", { class: "acct-id" }, nameIn, el("div", { class: "acct-addr" }, a.address, " · ", status)),
          many() ? el("button", { type: "button", role: "radio", class: "btn quiet def", "aria-checked": String(!!a.default), title: "New messages go from the default account",
            onclick: () => { if (!a.default) acctPost("account/default", { account: a.key }, `${shown(a)} is the default now.`); } }, a.default ? "Default" : "Make default") : "",
          !sample && (a.status === "expired") ? el("button", { type: "button", class: "btn primary", onclick: () => addAccount(a.key) }, "Sign in again") : "",
          el("button", { type: "button", class: "btn quiet danger", "aria-label": `Remove ${a.address}`, onclick: () => { removing = a.key; showScreen(() => settingsScreen("keep")); } }, "Remove")),
        swatches, sig, confirm);
    });
    const more = !sample || (S.setup.sample_more || []).length;
    const offers = ((S.setup.google && S.setup.google.offers) || []).map((addr) => el("div", { class: "acct-row offer", "data-offer": addr },
      el("div", { class: "acct-top" }, el("div", { class: "acct-id" }, el("div", {}, addr), el("div", { class: "acct-addr" }, "Signed in for another app")),
        el("button", { type: "button", class: "btn primary", onclick: async () => { try { await googleSignIn("", addr); } catch (e) { toast(why(e)); } } }, `Connect ${addr}`))));
    return el("div", { class: "card", id: "set-accounts" }, el("h3", {}, "Accounts"),
      sample ? el("p", { class: "d", style: "color:var(--muted);font-size:12px" }, "Made-up accounts on the sample mailbox, for trying Mail.") : "",
      ...rows, ...offers,
      el("div", { class: "acct-add" }, more ? el("button", { type: "button", class: "btn", onclick: () => addAccount() }, icon("plus", 13), sample ? "Add a sample account" : "Add an account") : "",
        many() ? el("span", { class: "d", style: "color:var(--muted);font-size:12px" }, "New messages go from the account in view, else the default; replies from the account the mail came to.") : ""));
  }

  // ---------------------------------------------------------------- keys (only when not typing; others pass to the page)
  const typing = (t) => t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  // Tab / Shift+Tab: the next or previous split, round again; from a folder, the first split or the last
  function nextSplit(d) {
    if (!S.splits.length) return;
    const i = S.splits.findIndex((s) => `split:${s.id}` === S.view);
    const n = i >= 0 ? S.splits[(i + d + S.splits.length) % S.splits.length] : S.splits[d > 0 ? 0 : S.splits.length - 1];
    go(`split:${n.id}`);
  }
  function move(d) {
    if (S.open) {
      const i = S.rows.findIndex((r) => r.id === S.open);
      const r = S.rows[i + d];
      if (r) { S.cur = i + d; openThread(r.id); }
      return;
    }
    if (!S.rows.length) return;
    S.cur = Math.max(0, Math.min(S.rows.length - 1, S.cur + d));
    S.reveal = true;
    drawList();
    if (d > 0 && S.cur >= S.rows.length - 5) more();     // (near the end of what's read: the next page)
  }
  // # and ! undo themselves on a thread already in Trash or Spam: Restore, Not spam
  function rowsOf(ids) { return [...S.rows.filter((r) => ids.includes(r.id)), ...(S.thread && ids.includes(S.thread.thread.id) ? [S.thread.thread] : [])]; }
  function toggleTrash(ids) { const rs = rowsOf(ids); act(rs.length && rs.every((r) => r.trash) ? "untrash" : "trash", ids); }
  function toggleSpam(ids) { const rs = rowsOf(ids); act(rs.length && rs.every((r) => r.spam) ? "not_spam" : "spam", ids); }
  function toggleStar() {
    const ids = targets();
    const rows = S.rows.filter((r) => ids.includes(r.id));
    const starred = S.open && S.thread ? S.thread.thread.starred : rows.every((r) => r.starred);
    act(starred ? "unstar" : "star", ids);
  }
  let gPending = 0;
  document.addEventListener("keydown", (e) => {
    if (e.defaultPrevented) return;                          // (taken already: the compose box's ⌘↵, a picker's keys)
    const mod = e.metaKey || e.ctrlKey;
    if (mod && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); if ($("palette").hidden) openPalette(); return; }
    if (mod && e.key === "Enter" && S.compose) { e.preventDefault(); sendCompose(); return; }
    // Ctrl+1..9: an account; Ctrl+0: All inboxes (with two accounts or more; else the page's)
    if (e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey && /^Digit[0-9]$/.test(e.code) && many() && $("palette").hidden) {
      const n = Number(e.code.slice(5));
      const to = n === 0 ? "all" : (S.accounts[n - 1] || {}).key;
      if (to) { e.preventDefault(); scopeTo(to); }
      return;
    }
    if (typing(e.target) || mod || e.altKey) return;
    if (!$("palette").hidden) return;
    if (e.key === "Escape") {
      if (!$("viewer").hidden) { e.preventDefault(); $("viewer").hidden = true; $("viewer").replaceChildren(); return; }
      if (!$("pop").hidden) { e.preventDefault(); closePop(); return; }
      if (S.compose && !S.compose.inline) { e.preventDefault(); closeCompose(true); return; }
      if (!$("askpane").hidden) { e.preventDefault(); closeAsk(); return; }
      if (S.screen) { e.preventDefault(); hideScreen(); return; }
      if (S.open) { e.preventDefault(); closeThread(); return; }
      if (S.picked.size) { e.preventDefault(); S.picked.clear(); drawList(); return; }
      if (S.view.startsWith("search:")) { e.preventDefault(); go(keep.get("view", "split:important")); return; }
      return;                                                // (the page's: Esc passes on)
    }
    if (S.screen && e.key !== "?") return;
    const k = e.key;
    // a focused button, link or control keeps Tab (focus moves on), Enter and Space (it is pressed): not the list's keys
    const control = e.target && e.target.closest && e.target.closest("button, a[href], select, summary, [role=button], [role=switch], [role=radio], [tabindex]:not(#main):not(#list):not(#thread)");
    if (control && (k === "Tab" || k === "Enter" || k === " ")) return;
    if (gPending && Date.now() - gPending < 1200) {
      gPending = 0;
      const to = { i: "inbox", s: "starred", t: "sent", d: "drafts", e: "done", h: "snoozed", "!": "spam" }[k.toLowerCase()];
      if (to) { e.preventDefault(); go(to); return; }
    }
    const t = targets();
    const run = {
      j: () => move(1), ArrowDown: () => move(1), k: () => move(-1), ArrowUp: () => move(-1),
      Enter: () => { if (!S.open && S.rows[S.cur]) openRow(S.rows[S.cur]); }, o: () => { if (!S.open && S.rows[S.cur]) openRow(S.rows[S.cur]); },
      e: () => act("done", t), E: () => act("inbox", t), "#": () => toggleTrash(t), "!": () => toggleSpam(t), H: () => act("unsnooze", t),
      s: () => toggleStar(), u: () => { toggleRead(t); }, U: () => toggleRead(t),
      h: () => snoozePicker(t, null), l: () => labelPicker(t, "label", null), v: () => labelPicker(t, "move", null),
      z: () => undo(), "/": () => startSearch(), c: () => openCompose({ mode: "new" }),
      r: () => { if (S.open) openCompose({ mode: "reply" }); }, a: () => { if (S.open) openCompose({ mode: "reply_all" }); },
      R: () => { if (S.open) openCompose({ mode: "reply_all" }); }, f: () => { if (S.open) openCompose({ mode: "forward" }); },
      x: () => { const r = S.rows[S.cur]; if (r && !S.open) pick(r.id, S.cur, false); },
      "?": () => openAsk(), g: () => { gPending = Date.now(); },
      Tab: () => nextSplit(e.shiftKey ? -1 : 1),
      "[": () => toggleNav(),
    }[k];
    if (!run) return;
    if (["e", "E", "#", "!", "s", "u", "U", "h", "H", "l", "v"].includes(k) && !t.length) return;
    e.preventDefault();
    run();
  });
  $("nav-btn").append(icon("menu"));
  $("nav-btn").addEventListener("click", () => toggleNav());
  $("search-btn").querySelector(".sb-icon").append(icon("search", 14));
  $("search-btn").addEventListener("click", () => startSearch());
  $("ask-btn").append(gx(20));
  $("ask-btn").addEventListener("click", () => ($("askpane").hidden ? openAsk() : closeAsk()));
  $("settings-btn").append(icon("gear"));
  $("settings-btn").addEventListener("click", () => (S.screen ? hideScreen() : showSettings()));
  window.addEventListener("resize", () => { if (S.open) drawSide(); });
  // narrow: the folders lie over the list; a click beside them closes them
  $("body").addEventListener("pointerdown", (e) => {
    if (window.innerWidth <= 760 && S.navOpen && !$("nav").contains(e.target) && !$("nav-btn").contains(e.target)) toggleNav(false);
  });

  // ---------------------------------------------------------------- what the backend tells
  galaxia.ui.onMessage((x) => {
    if (x.counts) S.counts = x.counts;
    switch (x.kind) {
      case "status": {
        const was = S.setup && S.setup.status;
        const had = S.accounts.map((a) => a.key).join(" ");
        S.setup = x.setup;
        S.accounts = x.setup.accounts || [];
        const now = S.accounts.map((a) => a.key).join(" ");
        if (S.scope && S.scope !== "all" && !acct(S.scope)) S.scope = "all";
        // an account added or removed, or the mail first reached: everything read again. The mail reached again (an
        // account back from offline, or failing no more) with mail already drawn: read again where it is -- the open
        // thread, the reply being written in it, the list's page and its scroll all kept
        if (had !== now) { reload(S.screen && now ? "accounts" : ""); return; }
        if (x.setup.status === "connected" && was !== "connected") {
          if (!S.rows.length && !S.open) { reload(); return; }
          refresh();
        }
        if (S.screen === setupScreen && x.setup.signing_in) showScreen(setupScreen);
        else if (!S.accounts.length && x.setup.provider !== "sample") showScreen(setupScreen);
        else if (S.screen && x.setup.sign_error) showScreen(setupScreen);
        drawBar(); drawNav();
        if (S.compose) drawCompose();
        break;
      }
      case "synced": if (S.setup) S.setup.last_sync = x.at; drawNav(); if (x.counts) { drawBar(); drawList(); } break;
      case "threads": case "activity": {
        mergeRows(x.rows);
        if (x.triaged) for (const id of x.triaged) S.triaging.delete(id);
        if (x.kind === "activity" && x.item) {
          S.activity = [x.item, ...S.activity.filter((a) => a.n !== x.item.n)].slice(0, 10);
          if (!x.item.undone) toast(x.item.text, { action: "Undo", run: () => undoAgent(x.item.n) });
        }
        if (x.toast) toast(x.toast);
        drawBar(); drawNav(); drawList();
        if (S.open && x.rows && x.rows.some((r) => r.id === S.open)) openThread(S.open, { keep: true });
        break;
      }
      case "new": drawBar(); drawNav(); if (isSplit(S.view) || S.view === "inbox") loadList({ cachedOnly: true }); if (S.open === x.thread) openThread(S.open, { keep: true }); break;
      case "triaging": S.triaging = new Set(x.threads || []); drawList(); if (S.open) drawThread(); break;
      case "older": { S.older = x.older || null; const n = document.getElementById("older-progress"); if (n) n.replaceWith(olderLine()); break; }
      case "draft": {
        const d = x.draft;
        if (d.status === "pending" || d.status === "sending") S.drafts.set(d.id, d); else S.drafts.delete(d.id);
        refreshThreadDrafts(); drawNav(); drawList();
        if (d.status === "pending" && !S.compose && (!S.open || S.open !== d.thread)) toast(`${cap(d.by_name || "an agent")} drafted “${d.subject || "a message"}”`, { action: "Open", run: () => (d.thread ? openThread(d.thread) : openCompose({ mode: "new", prefill: d, agentDraft: d.id })) });
        break;
      }
      case "held": {
        const h = x.held;
        S.held = S.held.filter((y) => y.id !== h.id).concat(h.state === "waiting" ? [h] : []);
        if (h.state === "failed") sentToast(h);
        if (x.toast && h.state !== "failed") toast(x.toast);
        drawNav(); if (S.view === "scheduled") drawList();
        break;
      }
      case "sent": {
        S.held = S.held.filter((y) => y.id !== x.held.id);
        sentToast(x.held);
        mergeRows(x.rows); drawNav(); drawList();
        if (S.open && x.rows && x.rows.some((r) => r.id === S.open)) openThread(S.open, { keep: true });
        break;
      }
      case "written": written(x); break;
      case "answer": {
        const a = S.asks.find((y) => y.request === x.request);
        if (a) { a.answer = x.answer; a.rows = x.rows || []; drawAsk(); }
        break;
      }
      case "settings": S.settings = x.settings; if (x.splits) S.splits = x.splits; drawBar(); drawList(); if (S.open) drawThread(); if (!(S.settings.ai || {}).ask && !$("askpane").hidden) closeAsk(); break;
      case "labels": S.labels = x.labels || []; if (x.setup) { S.setup = x.setup; S.accounts = x.setup.accounts || S.accounts; } drawNav(); break;
      case "agents": S.attached = x.attached || []; break;
      case "reset": S.rows = []; S.drafts.clear(); S.held = []; S.undos = []; S.scope = ""; closeThread(false); reload(); break;
    }
    drawCompact();
  });

  // a notification clicked: its thread opened; a link to Mail clicked in Chat: a thread, a message or a search
  galaxia.notices.onOpen((where) => {
    if (where && where.thread) { openThread(where.thread); post("notified", { thread: where.thread }).catch(() => {}); }
    else if (where && where.signin && acct(where.signin)) addAccount(where.signin);     // a sign-in lapsed: "Sign in again"
  });
  galaxia.links.onOpen((form, values) => {
    const v = values || {};
    if (form.startsWith("thread/")) openThread(v.id);
    else if (form.startsWith("message/")) openThread(v.id, { message: v.id });
    else if (form.startsWith("search/")) startSearch(decodeURIComponent(v.query || ""));
  });

  // minimized: the unread count in Important and the latest two senders
  function drawCompact() {
    if (S.mode !== "compact") return;
    const imp = (S.counts.splits || {}).important || { unread: 0 };
    const senders = [];
    for (const r of S.view === "split:important" ? S.rows : []) { const n = nameOf(r.from); if (r.unread && n && !senders.includes(n)) senders.push(n); if (senders.length >= 2) break; }
    window.agKit.patch($("compact"), [icon("unread", 15), el("span", { class: "n" }, imp.unread ? `${imp.unread} unread` : "Inbox zero"),
      el("span", { class: "who" }, imp.unread ? `in Important${senders.length ? ` · ${senders.join(", ")}` : ""}` : "Important is clear")]);
  }
  // the small form pressed (or Enter on it): whole again, as Galaxia's own small forms are
  const whole = () => { if (S.mode === "compact") galaxia.ui.setMode("whole").catch(() => {}); };
  $("compact").setAttribute("role", "button");
  $("compact").setAttribute("tabindex", "0");
  $("compact").setAttribute("aria-label", "Show Mail whole");
  $("compact").addEventListener("click", whole);
  $("compact").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); whole(); } });
  // the theme switched: an open thread's emails drawn again in its colours (each as tall as it was: msgKey has the theme)
  new MutationObserver(() => { if (S.open && S.thread && S.thread.thread.messages && TH && frameTheme().key !== TH.key) drawThread(); })
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-ag-theme", "style", "class"] });
  galaxia.ui.mode((mode) => {
    S.mode = mode;
    $("app").classList.toggle("is-compact", mode === "compact");
    if (mode === "compact") { drawCompact(); galaxia.ui.compactHeight(34).catch(() => {}); }
  });

  // ---------------------------------------------------------------- start
  // the mail reached again: what reload reads, read again and drawn where it is (no view opened again, no thread closed)
  async function refresh() {
    let got;
    try { got = await get("state"); } catch { return; }
    S.setup = got.setup || S.setup;
    S.settings = got.settings || S.settings;
    S.account = got.account || S.account;
    S.labels = got.labels || S.labels;
    S.splits = got.splits || S.splits;
    S.counts = got.counts || S.counts;
    S.drafts = new Map((got.drafts || []).map((d) => [d.id, d]));
    S.held = got.held || S.held;
    S.triaging = new Set(got.triaging || []);
    S.older = got.older || null;
    drawBar(); drawNav();
    if (!S.screen) await loadList();
    if (S.open) openThread(S.open, { keep: true });
    drawCompact();
  }
  async function reload(then) {
    let got;
    try { got = await get("state"); } catch (e) { got = { setup: { status: "error", error: why(e) } }; }
    S.setup = got.setup || S.setup;
    S.settings = got.settings || S.settings;
    S.account = got.account || {};
    S.accounts = got.accounts || (got.setup && got.setup.accounts) || [];
    // what is in view: All inboxes with two accounts or more (unless one was picked), else the one account
    if (!S.scope || (S.scope !== "all" && !acct(S.scope)) || !many()) S.scope = many() ? "all" : "";
    S.labels = got.labels || [];
    S.splits = got.splits || S.splits;
    S.counts = got.counts || S.counts;
    S.drafts = new Map((got.drafts || []).map((d) => [d.id, d]));
    S.activity = got.activity || [];
    S.held = got.held || [];
    S.searches = got.searches || [];
    S.triaging = new Set(got.triaging || []);
    S.older = got.older || null;
    drawBar(); drawNav();
    if (S.setup.provider !== "sample" && !S.accounts.length) { showScreen(setupScreen); return; }
    if (!S.accounts.length) { showSettings("accounts"); return; }      // (the sample, every account removed)
    if (!S.splits.some((s) => `split:${s.id}` === S.view) && isSplit(S.view)) S.view = "split:important";
    if (S.view.startsWith("label:") && !labelOf(S.view).lb) S.view = "split:important";
    await go(S.view);
    if (then === "accounts") showSettings("accounts");
    drawCompact();
  }
  await reload();
})();
