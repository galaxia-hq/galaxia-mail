/* Mail's times: a time in words ("tomorrow 3pm", "next monday", "in 2 hours", "dec 12") made a Date, the picker's
presets (later today, tomorrow, this weekend, next week), and times as the list and the thread say them. Plain script:
window.MailWhen. */
(() => {
  "use strict";
  const DAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  const MORNING = 8, AFTERNOON = 13, EVENING = 18;

  function at(d, h, m = 0) { const x = new Date(d); x.setHours(h, m, 0, 0); return x; }
  function addDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x; }

  // "3pm", "3:30 pm", "15:00", "noon", "9" (a bare hour: the next one ahead in working hours) -> [h, m] or null
  function clock(s) {
    s = s.trim();
    if (s === "noon") return [12, 0];
    if (s === "midnight") return [0, 0];
    if (s === "morning") return [MORNING, 0];
    if (s === "afternoon") return [AFTERNOON + 1, 0];
    if (s === "evening" || s === "tonight") return [EVENING, 0];
    const m = s.match(/^(\d{1,2})(?::(\d{2}))?\s*(am|pm|a|p)?$/);
    if (!m) return null;
    let h = Number(m[1]);
    const min = Number(m[2] || 0);
    if (h > 23 || min > 59) return null;
    const ap = m[3];
    if (ap && ap.startsWith("p") && h < 12) h += 12;
    if (ap && ap.startsWith("a") && h === 12) h = 0;
    if (!ap && !m[2] && h >= 1 && h <= 7) h += 12;          // "at 3": the afternoon
    return [h, min];
  }

  // A time in words -> a Date in the future, or null when it says none
  function parse(text, now = new Date()) {
    let s = String(text || "").toLowerCase().replace(/[,.]/g, " ").replace(/\s+/g, " ").trim();
    if (!s) return null;
    s = s.replace(/^(on|at|until|till|for)\s+/, "");
    let m = s.match(/^in\s+(an?|\d+(?:\.\d+)?)\s*(min(?:ute)?s?|h(?:ou)?rs?|hours?|days?|weeks?|months?)$/);
    if (m) {
      const n = m[1].startsWith("a") ? 1 : Number(m[1]);
      const u = m[2][0] === "m" && m[2].startsWith("mo") ? "mo" : m[2][0];
      const d = new Date(now);
      if (u === "m") d.setMinutes(d.getMinutes() + n);
      else if (u === "h") d.setMinutes(d.getMinutes() + Math.round(n * 60));
      else if (u === "d") return at(addDays(now, n), MORNING);
      else if (u === "w") return at(addDays(now, 7 * n), MORNING);
      else if (u === "mo") { d.setMonth(d.getMonth() + n); return at(d, MORNING); }
      return d;
    }
    let day = null, rest = s;
    const take = (re) => { const x = rest.match(re); if (x) rest = rest.replace(re, " ").replace(/\s+/g, " ").trim(); return x; };
    if (take(/\b(later today|later)\b/)) {
      const d = new Date(now.getTime() + 3 * 3600e3);
      return d.getDate() === now.getDate() ? new Date(Math.ceil(d.getTime() / 900e3) * 900e3) : at(now, 23, 0);
    }
    if (take(/\btoday\b/)) day = new Date(now);
    else if (take(/\btonight\b/)) { day = new Date(now); rest = (rest + " evening").trim(); }
    else if (take(/\b(tomorrow|tmrw|tmr)\b/)) day = addDays(now, 1);
    else if (take(/\b(this )?weekend\b/)) { const n = (6 - now.getDay() + 7) % 7 || (now.getDay() === 6 ? 7 : 0); day = addDays(now, n || 7); }
    else if (take(/\bnext week\b/)) { const n = ((1 - now.getDay() + 7) % 7) || 7; day = addDays(now, n); }
    else {
      const dm = take(/\b(next |this )?(sun|mon|tue|tues|wed|thu|thur|thurs|fri|sat)[a-z]*\b/);
      if (dm) {
        const want = DAYS.findIndex((x) => x.startsWith(dm[2].slice(0, 3)));
        let n = (want - now.getDay() + 7) % 7;
        if (n === 0) n = 7;
        if (dm[1] === "next " && n < 7) n += 0;
        day = addDays(now, n);
      } else {
        const md = take(/\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b/) ||
          take(/\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b/);
        const sl = !md && take(/\b(\d{1,2})\/(\d{1,2})\b/);
        if (md || sl) {
          let mon, dd;
          if (sl) { mon = Number(sl[1]) - 1; dd = Number(sl[2]); }
          else if (isNaN(Number(md[1]))) { mon = MONTHS.indexOf(md[1]); dd = Number(md[2]); }
          else { mon = MONTHS.indexOf(md[2]); dd = Number(md[1]); }
          day = new Date(now.getFullYear(), mon, dd);
          if (at(day, 23, 59) < now) day.setFullYear(day.getFullYear() + 1);
        }
      }
    }
    rest = rest.replace(/^at\s+/, "").replace(/\s+at\s+/, " ").trim();
    let hm = null;
    if (rest) {
      hm = clock(rest);
      if (!hm) return null;
    }
    if (!day && !hm) return null;
    if (!day) {
      const d = at(now, hm[0], hm[1]);
      return d > now ? d : addDays(d, 1);
    }
    const d = at(day, ...(hm || [MORNING, 0]));
    return d > now ? d : null;
  }

  // The picker's choices: [{key, label, at: Date}]
  function presets(now = new Date(), forSending = false) {
    const out = [];
    const later = parse("later today", now);
    if (later && later.getDate() === now.getDate() && later.getHours() < 22)
      out.push({ key: "later", label: "Later today", at: later });
    out.push({ key: "tomorrow", label: "Tomorrow", at: at(addDays(now, 1), MORNING) });
    if (!forSending) {
      const wd = now.getDay();
      if (wd >= 1 && wd <= 4) out.push({ key: "weekend", label: "This weekend", at: parse("this weekend", now) });
    } else out.push({ key: "afternoon", label: "Tomorrow afternoon", at: at(addDays(now, 1), AFTERNOON) });
    out.push({ key: "week", label: "Next week", at: parse("next week", now) });
    return out;
  }

  const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  const hm = (d) => d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  // A list's time: "3:40 PM" today, "Mon" this week, "Dec 3" this year, "Dec 3, 2025" before
  function rowTime(ts, now = new Date()) {
    if (!ts) return "";
    const d = new Date(ts * 1000);
    if (sameDay(d, now)) return hm(d);
    const days = (now - d) / 864e5;
    if (days < 6.5 && days > 0) return d.toLocaleDateString([], { weekday: "short" });
    return d.toLocaleDateString([], { month: "short", day: "numeric", ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
  }
  // A thread's time: "Today, 3:40 PM", "Yesterday, 9:02 AM", "Mon, Dec 7, 9:02 AM"
  function fullTime(ts, now = new Date()) {
    const d = new Date(ts * 1000);
    if (sameDay(d, now)) return `Today, ${hm(d)}`;
    if (sameDay(d, addDays(now, -1))) return `Yesterday, ${hm(d)}`;
    return d.toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
      ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
  }
  // A time ahead: "Tomorrow, 8:00 AM", "Sat, Dec 12, 9:00 AM", "Today, 6:15 PM"
  function ahead(d, now = new Date()) {
    if (!(d instanceof Date)) d = new Date(d * 1000);
    if (sameDay(d, now)) return `Today, ${hm(d)}`;
    if (sameDay(d, addDays(now, 1))) return `Tomorrow, ${hm(d)}`;
    return d.toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }
  function short(d, now = new Date()) {
    if (!(d instanceof Date)) d = new Date(d * 1000);
    if (sameDay(d, now)) return hm(d);
    if (sameDay(d, addDays(now, 1))) return `Tmrw ${hm(d)}`;
    return d.toLocaleDateString([], { weekday: "short", hour: "numeric" });
  }

  window.MailWhen = Object.freeze({ parse, presets, rowTime, fullTime, ahead, short });
})();
