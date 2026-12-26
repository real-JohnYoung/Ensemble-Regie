"use strict";
const $ = (s) => document.querySelector(s),
  dlg = $("dialog"),
  form = $("#form"),
  input = $("#text");
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const labels = {
  demo: "Demo",
  window: "Window / Skill",
  manual: "Manual relay",
  codex: "Codex CLI",
  claude: "Claude Code",
  agy: "Antigravity CLI",
  gemini: "Gemini CLI",
};
let lex = {},
  lang = "en",
  limit = 80;
const t = (s) => (lang === "en" ? s : lex[s]?.[lang === "zh" ? 0 : 1] || s);
function chromeLabels() {
  const profileButton = $("[data-act=profile]");
  profileButton.title = t("Change name or role") + " · /profile";
  profileButton.setAttribute("aria-label", t("Change name or role"));
  document.documentElement.lang = lang;
  document.title = lang === "zh" ? "Ensemble Régie · " + t("Control Room") : "Ensemble Régie";
  $(".new").textContent = "+   " + t("New room");
  $("#roomsTitle").textContent = t("Rooms");
  $(".settings span").textContent = t("Settings");
  $("#host").textContent = t("Workspace owner");
  $("#online").textContent = t("Connected locally");
  $("[data-act=chat]").textContent = t("Chat");
  $("[data-act=cmd]").textContent = t("Task");
  $("[data-act=send]").textContent = t("Send") + "  ↑";
}

const icons = ["✦", "◒", "◆", "✺", "▲", "✿", "☀", "☾", "🤖", "🦊", "🐳", "🪐"];
const token = location.hash.slice(1) || sessionStorage.admin;
if (token) {
  sessionStorage.admin = token;
  history.replaceState(null, "", "/");
}
let R = null,
  S = {},
  version = null,
  which = "",
  dm = "",
  cmd = false,
  seq = 0,
  busy = false,
  submitter,
  timeout;
const retries = new Map();
const drafts = {},
  views = {},
  unread = {},
  privateUnread = {};
const member = (k) => R?.members.find((m) => m.id === k);
const sorted = () => [...R.members].sort((a, b) => b.priority - a.priority);
const avatar = (m) =>
  `<i class="c${Math.max(0, R?.members.findIndex((x) => x.id === m.id) ?? 0) % 5}">${esc(m.icon)}</i>`;
const btn = (act, label, key = "", css = "") =>
  `<button type="button" class="${css}" data-act="${act}" data-id="${esc(key)}">${label}</button>`;
const tip = (t) => `<div class="muted">${t}</div>`;
function toast(s) {
  $("#toast").textContent = s;
  $("#toast").hidden = false;
  clearTimeout(timeout);
  timeout = setTimeout(() => ($("#toast").hidden = true), 3500);
}
async function api(op, data = {}) {
  const r = await fetch("/api", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify({ op, room: which, ...data }),
  });
  const result = await r.json();
  if (!r.ok) throw Error(result.error);
  return result;
}
function storeDraft() {
  if (R) {
    drafts[R.id + dm] = [input.value, cmd];
    views[R.id] = dm;
  }
}
function restoreDraft() {
  [input.value, cmd] = drafts[which + dm] || ["", false];
  segments();
}
function segments() {
  $("[data-act=chat]").classList.toggle("sel", !cmd);
  $("[data-act=cmd]").classList.toggle("sel", cmd);
  $("#hint").textContent = cmd ? t("Assign a task") : t("Enter to send");
  input.placeholder = dm
    ? t("Message") + " " + member(dm)?.name + "…"
    : cmd
      ? t("Assign to everyone or @mention a member…")
      : t("Message the room or @mention a member…");
}
// Request only the suffix of an unchanged archive. Clearing history rotates its generation.
async function sync(force = false) {
  const n = ++seq,
    data = await api("state", {
      known: force ? null : [which, version],
      cursor: R?.id === which ? [R.generation, R.log.length, version] : null,
    });
  if (n !== seq) return;
  const languageChanged = lang !== data.lang || data.zone !== secondZone;
  secondZone = validZone(data.zone) ? data.zone : "auto";
  lang = data.lang;
  if (!dlg.open || !form.elements.theme) applyTheme(data.theme);
  chromeLabels();
  document.body.dataset.ready = "true";
  S = { ...data, prompt: data.room ? data.prompt : S.prompt };
  if (data.room) {
    const old = R,
      changed = old?.id !== data.room.id;
    R = data.room;
    version = data.version;
    which = R.id;
    if (R.offset) {
      R.log = old.log.concat(R.log);
      for (const [id, receipts] of Object.entries(R.patches))
        R.log[id - 1] = { ...R.log[id - 1], receipts };
    }
    if (changed) dm = views[which] || "";
    if (dm && !member(dm)) dm = "";
    if (changed || (views[which] && !member(views[which]))) {
      views[which] = dm;
      restoreDraft();
    }
    if (!changed)
      for (const x of R.log.slice(old.log.length))
        if (x.dm !== dm) privateUnread[which + x.dm] = true;
    render(changed);
  } else if (!data.rooms.length) {
    R = null;
    which = dm = "";
    version = null;
    render(true);
  } else if (languageChanged) render();
  sidebar();
  for (const item of dlg.querySelectorAll("[data-pair]")) {
    pairStatus(item, S.sharing[item.dataset.pair] || "expired");
  }
}
function sidebar() {
  const links = S.rooms
    .map((r) => {
      if (r.id === which) unread[r.id] = r.count;
      const fresh = r.count > (unread[r.id] ?? r.count);
      return btn(
        "room",
        `<em>#</em><span>${esc(r.name)}</span><b>${r.pending ? "!" : r.ended ? "■" : r.paused ? "Ⅱ" : fresh ? "●" : r.busy ? "•••" : ""}</b>`,
        r.id,
        r.id === which ? "on" : "",
      );
    })
    .join("");
  $("#rooms").innerHTML = links + btn("restore", "↳　" + t("Open saved room"), "", "restore");
  if (!R) {
    $("#direct").innerHTML = "";
    return;
  }
  delete privateUnread[which + dm];
  $("#direct").innerHTML =
    `<h5>${t("Channels")}</h5><nav>${btn("group", "<em>◎</em> " + t("Room chat") + (privateUnread[which] ? "<b>●</b>" : ""), "", !dm ? "on" : "")}</nav>
 <h5>${t("Direct messages")}</h5><nav>${sorted()
   .map((m) =>
     btn(
       "dm",
       avatar(m) + `<span>${esc(m.name)}</span>${privateUnread[which + m.id] ? "<b>●</b>" : ""}`,
       m.id,
       dm === m.id ? "on" : "",
     ),
   )
   .join("")}</nav>`;
}
const relationships = () => ({
  Partner: t("Partner"),
  Guide: t("Guide"),
  Review: t("Review"),
  Compete: t("Compete"),
});
const relation = (r) => relationships()[r] || r;
let catalog = {},
  library = {};
function role(r) {
  return Object.hasOwn(library, r) ||
    ["Lead", "Builder", "Reviewer", "Member", "Custom role"].includes(r)
    ? t(r)
    : r;
}
function assignmentFields() {
  const groups = Object.entries(catalog)
    .map(
      ([group, entries]) =>
        '<optgroup label="' +
        esc(t(group)) +
        '">' +
        Object.keys(entries)
          .map((name) => '<option value="' + esc(name) + '">' + esc(t(name)) + "</option>")
          .join("") +
        "</optgroup>",
    )
    .join("");
  return (
    '<div class="assignment"><label>' +
    t("Role") +
    '<select name="preset">' +
    groups +
    '<option value="">' +
    t("Custom role") +
    "</option></select></label>" +
    '<div class="brief-preview"></div><div class="personal-role">' +
    "<label>" +
    t("Role title") +
    '<input name="role" maxlength="32" placeholder="' +
    esc(t("Optional title")) +
    '"></label>' +
    "<label>" +
    t("Describe the responsibilities") +
    '<textarea name="brief" maxlength="1200" rows="3"></textarea></label>' +
    tip(t("Save a description, then ask the connected member to suggest a title in the sidebar.")) +
    "</div></div>"
  );
}
function setupAssignment(person, proposed, changed = () => {}) {
  const { preset, role: title, brief } = form.elements;
  const presetName =
    proposed && Object.keys(library).find((key) => [key, ...(lex[key] || [])].includes(proposed));
  preset.value = proposed ? presetName || "" : person.preset || "";
  title.value = proposed || (person.preset || person.role === "Custom role" ? "" : person.role);
  brief.value = person.brief || "";
  function update() {
    const chosen = preset.value;
    $(".personal-role").hidden = !!chosen;
    $(".brief-preview").hidden = !chosen;
    $(".brief-preview").textContent = chosen ? t(library[chosen]) : "";
    title.disabled = brief.disabled = !!chosen;
    changed();
  }
  preset.onchange = title.oninput = brief.oninput = update;
  update();
}
function assignmentData(v, person) {
  const preset = v.preset || "";
  const brief = preset ? "" : v.brief?.trim() || "";
  const title = preset || v.role?.trim();
  if (!title && !brief) throw Error("Enter a title or describe the role.");
  return { preset, role: title || "Custom role", brief, previousBrief: person.brief || "" };
}
function titleControl(m) {
  if (!m.brief || m.mode === "demo" || !m.ready) return "";
  const button = m.suggestion
    ? btn("review-role", esc(t("Review title") + " · " + m.suggestion), m.id, "link")
    : btn("suggest", t("Suggest a title"), m.id, "link");
  return '<div class="title-request">' + button + "</div>";
}
function askTitle(id) {
  const m = member(id),
    room = R.id;
  if (!m?.brief || !m.ready || R.active || R.paused || R.ended)
    throw Error("Wait until the room is idle and the member is connected.");
  modal(
    t("Suggest a title"),
    "<p><b>@" +
      esc(m.name) +
      '</b></p><div class="profile-example">' +
      esc(m.brief) +
      "</div>" +
      tip(
        t(
          "Ask this member to summarize its responsibilities in a short title? Only the role description and basic profile will be shared. A connected provider may charge for this turn.",
        ),
      ),
    () => api("suggest", { room, id, previousBrief: m.brief }),
    t("Suggest a title"),
  );
}
function reviewTitle(id) {
  const m = member(id),
    room = R.id;
  if (!m?.suggestion) throw Error("This suggestion is out of date.");
  modal(
    t("Review title"),
    "<p><b>@" +
      esc(m.name) +
      '</b></p><div class="profile-example">' +
      esc(m.brief) +
      "</div>" +
      field("role", t("Proposed title"), m.suggestion, 'maxlength="32"'),
    (v) =>
      api("profile", {
        room,
        id,
        name: m.name,
        before: [m.name, m.role],
        role: v.role,
        brief: m.brief,
        preset: "",
        previousBrief: m.brief,
        review: m.suggestion,
      }),
    t("Save"),
  );
}
function graph() {
  const ms = R.members,
    count = ms.length;
  if (!count) return "";
  const size = count > 5 ? 360 : 280,
    center = size / 2,
    rad = count === 1 ? 0 : count === 2 ? 69 : count > 5 ? 125 : 85;
  const pos = {};
  ms.forEach((m, i) => {
    const a = (2 * Math.PI * i) / count - (count === 2 ? Math.PI : Math.PI / 2);
    pos[m.id] = [center + rad * Math.cos(a), center + rad * Math.sin(a)];
  });
  const edges = R.edges
    .map(([a, b, r]) => {
      let [x, y] = pos[a],
        [u, v] = pos[b],
        l = Math.hypot(x - u, y - v),
        dx = (u - x) / l,
        dy = (v - y) / l;
      const arrow = ["Guide", "Review"].includes(r);
      return `<line x1="${x + dx * 23}" y1="${y + dy * 23}" x2="${u - dx * 26}" y2="${v - dy * 26}" class="${r === "Compete" ? "rivalry" : "connection"}" stroke-width="1.15" ${arrow ? 'marker-end="url(#arr)"' : 'stroke-dasharray="4 4"'}/><g transform="translate(${(x + u) / 2},${(y + v) / 2})"><rect x="-25" y="-10" width="50" height="19" rx="4" class="edge-label"/><text y="4" class="edge-text" font-size="11">${relation(r)}</text></g>`;
    })
    .join("");
  return `<div class="graph"><svg viewBox="0 0 ${size} ${size}" text-anchor="middle"><defs><marker id="arr" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" class="arrow"/></marker></defs>${edges}${ms
    .map((m, i) => {
      const [x, y] = pos[m.id],
        label = [...m.name].length > 6 ? [...m.name].slice(0, 5).join("") + "…" : m.name;
      return `<g class="node" transform="translate(${x},${y})" data-act="edit" data-id="${m.id}"><title>${esc(m.name)} · ${t("Edit")}</title><rect x="-19" y="-19" width="38" height="38" rx="7" class="c${i % 5} ${R.active?.who === m.id ? "speaking" : ""}"/><text y="7" font-size="21" class="glyph c${i % 5}">${esc(m.icon)}</text><text y="${y < center - 15 ? -30 : 39}" font-size="12" font-weight="550" class="node-label">${esc(label)}</text></g>`;
    })
    .join("")}</svg></div>`;
}
function removeButton(m) {
  const title = esc(t("Remove member") + " · " + m.name);
  return `<button type="button" class="remove-person" data-act="remove" data-id="${m.id}" title="${title}" aria-label="${title}">
 <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true">
 <circle cx="9" cy="7" r="3.4"/><path d="M2 20v-1c0-7 14-7 14 0v1M16 10h6"/></svg></button>`;
}
function confirmRemoval(k) {
  const m = member(k),
    room = R.id;
  if (!m) return;
  modal(
    t("Remove member"),
    `<div class="removal">${avatar(m)}<div><strong>${esc(m.name)}</strong><small>${esc(R.name)} · ${esc(role(m.role))}</small></div></div>` +
      tip(
        t(
          "This disconnects the member and cancels their turns and relationships in this room. Messages stay in the archive.",
        ),
      ),
    async () => {
      if (R?.id !== room || which !== room || member(k)?.name !== m.name)
        throw Error(t("Member removed"));
      await api("remove", { room, id: k });
      delete drafts[room + k];
      delete privateUnread[room + k];
      if (dm === k) {
        dm = views[room] = "";
        restoreDraft();
      }
    },
    t("Remove"),
  );
  $("#actions .primary").classList.add("destructive");
  $("#actions [data-act=dismiss]").focus();
}

function render(reset = false) {
  const feed = $("#feed");
  if (reset) limit = 80;
  $("#bottom").hidden = !R || R.ended;
  if (!R) {
    $("#ctrl").innerHTML = $("#activity").innerHTML = "";
    $("#title").textContent = t("Control Room");
    $("#desc").textContent = t("Local conversations");
    feed.innerHTML = `<div class="empty"><div class="identity"><h1 class="signature">Ensemble Régie</h1><p class="motto" lang="fr">L'intelligence en harmonie.</p></div><p>${t("Start a private room with your own assistants, or try three demo members offline.")}</p>${btn("create", "＋　" + t("New room"), "", "primary")}${btn("restore", t("Open saved room"), "", "link")}</div>`;
    $("#side").innerHTML = `<h3>${t("Connection options")}</h3>${[
      [t("App window"), t("Join with a local Skill or MCP tool.")],
      ["CLI", t("Run a signed-in assistant automatically.")],
      [t("Manual relay"), t("Copy a request and paste the answer.")],
    ]
      .map(([a, b], i) => `<div class="welcome"><span>0${i + 1}</span><b>${a}</b><p>${b}</p></div>`)
      .join("")}`;
    return;
  }
  const m = member(dm),
    active = member(R.active?.who);
  $("#title").textContent = m ? m.name : R.name;
  const status = R.ended
    ? t("Ended")
    : R.paused
      ? t("Paused")
      : active
        ? t("In progress")
        : t("Ready");
  $("#desc").innerHTML =
    `<span class="dot ${R.ended || R.paused ? "inactive" : ""}"></span>${status}　·　${m ? esc(R.name) + " / " + t("Private") : R.members.length + " " + t("members")}`;
  $("#ctrl").innerHTML =
    (R.ended
      ? btn("start", "▷  " + t("Start conversation"), "", "primary")
      : btn("pause", R.paused ? t("Resume") : t("Pause")) + btn("stop", t("End"), "", "stop")) +
    btn("details", Object.keys(S.sharing).length ? "● •••" : "•••");
  const near = feed.scrollHeight - feed.clientHeight - feed.scrollTop < 80,
    top = feed.scrollTop;
  localZone = deviceZone();
  const history = R.log.filter((x) => x.dm === dm);
  let day = "";
  const locale = { zh: "zh-CN", en: "en-US", fr: "fr-FR" }[lang];
  feed.innerHTML =
    (history.length > limit ? btn("older", t("Earlier messages"), "", "link") : "") +
      history
        .slice(-limit)
        .map((x) => {
          const mine = x.sender === "admin",
            date = new Date(x.time),
            d = date.toLocaleDateString(locale, {
              timeZone: roomZone,
              month: "short",
              day: "numeric",
              year: "numeric",
            }),
            sep = d === day ? "" : `<div class="day">${d}</div>`;
          day = d;
          return (
            sep +
            `<div class="msg ${mine ? "me" : ""}">${mine ? "<i>H</i>" : avatar({ id: x.sender, icon: x.icon })}<div><div class="meta"><b>${mine ? t("You") : esc(x.name)}</b>${x.kind === "command" ? '<span class="tag">' + t("Task") + "</span>" : x.mode === "demo" ? '<span class="tag">' + t("Demo") + "</span>" : ""}<small title="${esc(londonStamp(x.time, lang))}">${esc(dualTime(x.time))}</small></div><div class="bubble">${esc(x.mode === "demo" ? x.text.replace(/^(?:(@[^ ]+ )?)(.*)$/, (_, mention, body) => (mention || "") + t(body)) : x.text)}</div>${receiptLine(x, t, esc, lang)}</div></div>`
          );
        })
        .join("") ||
    `<div class="empty"><div class="mark">${(m ? [m] : R.members.slice(0, 3)).map(avatar).join("") || '<i class="c0">＋</i>'}</div><h2>${m ? t("Private") : R.members.length ? t("Start a discussion") : t("Invite a member")}</h2><p>${m ? t("Only you and this member receive these messages.") : t("Members reply in priority order. Mention someone to choose who answers.")}</p>${R.ended ? "" : R.members.length ? btn("sample", t("Ask for introductions"), "", "outline") : btn("edit", t("Add member"), "", "primary")}</div>`;
  feed.scrollTop = reset || near ? feed.scrollHeight : top;
  $("#activity").innerHTML =
    Object.entries(R.pending)
      .map(
        ([k, v]) =>
          `<div class="alert">${esc(member(k)?.name)} · ${esc(v === "approved" ? t("Approved. Waiting for client.") : v)} ${v !== "approved" ? btn("approve", t("Approve"), k, "link") : ""}${btn("reject", t("Reject"), k, "danger")}</div>`,
      )
      .join("") +
    (active
      ? `<div>●　${esc(active.name)} · ${active.mode === "manual" ? btn("manual", t("Manual relay"), "", "link") : active.mode === "window" && !R.active.claimed ? t("Waiting for window") : t("Replying")} · ${R.waiting} ${t("queued")} ${btn("skip", t("Skip"), "", "link")}</div>`
      : "") +
    (R.ended
      ? `<div class="ended">${t("Conversation ended. Start again to continue.")}</div>`
      : R.paused
        ? tip(t("Queue paused. A turn already in progress can finish."))
        : "") +
    (R.note ? tip(esc(t(R.note))) : "");
  $("#side").innerHTML =
    `<div class="row"><h3>${t("Relationships")}</h3>${btn("edge", t("Edit"), "", "link")}</div>${graph()}<div class="relations">${R.edges.map(([a, b, r], i) => btn("edge", esc(member(a).name) + "　" + relation(r) + (["Partner", "Compete"].includes(r) ? " ↔ " : " → ") + esc(member(b).name), i)).join("")}</div>
 <div class="row members"><h3>${t("Members")} · ${R.members.length}</h3>${btn("edit", "＋ " + t("Add"), "", "link add-person")}</div>${!R.members.length ? tip(t("No members yet.")) : ""}
 ${sorted()
   .map(
     (m) =>
       `<div class="member">${btn("edit", avatar(m) + `<span><b>${esc(m.name)}</b><small>${esc(role(m.role))} · ${m.muted ? t("Muted") : m.ready ? t(labels[m.mode]) : t("Offline")}</small></span>`, m.id, "person")}<span class="priority" title="${t("Priority")}">${m.priority}</span>${m.mode === "window" && !m.ready && !m.muted ? btn("invite", t("Invite"), m.id) : btn("at", "@", m.id)}${removeButton(m)}</div>${titleControl(m)}${m.error ? `<div class="error">${esc(t(m.error))}</div>` : ""}`,
   )
   .join("")}
 <div class="help">${t("Higher numbers speak first.")}<br>${btn("details", t("Manage room"), "", "link")} · ${btn("mobile", t("Mobile access") + (Object.keys(S.sharing).length ? " ●" : ""), "", "link")}</div>`;
  $("#foot").textContent =
    (dm ? t("Private") : t("Mentions are visible to everyone")) +
    "  ·  " +
    t("Shift + Enter for a new line");
  segments();
  sidebar();
}
let panelVersion = 0;
function modal(title, body, handler = null, submit = t("Confirm"), extra = "") {
  panelVersion++;
  $("#heading").textContent = title;
  $("#fields").innerHTML = body;
  $("#error").textContent = "";
  $("#actions").innerHTML =
    extra +
    btn("dismiss", handler ? t("Cancel") : t("Close")) +
    (handler ? `<button class="primary" type="submit">${submit}</button>` : "");
  submitter = handler;
  if (!dlg.open) dlg.showModal();
}
const field = (name, title, value = "", attrs = "") =>
  `<label>${title}<input name="${name}" required value="${esc(value)}" ${attrs}></label>`;
const check = (key, title, yes = false, attrs = "") =>
  `<label><input type="checkbox" name="${key}" ${yes ? "checked" : ""} ${attrs}> ${title}</label>`;
const select = (name, title, opts, val) =>
  `<label>${title}<select name="${name}">${Object.entries(opts)
    .map(([k, v]) => `<option value="${esc(k)}" ${k === val ? "selected" : ""}>${esc(v)}</option>`)
    .join("")}</select></label>`;
form.onsubmit = async (e) => {
  e.preventDefault();
  if (!submitter || busy) return;
  busy = true;
  const f = submitter;
  try {
    await f(Object.fromEntries(new FormData(form)));
    if (f === submitter) dlg.close();
    await sync(true);
  } catch (e) {
    $("#error").textContent = t(e.message);
  } finally {
    busy = false;
  }
};
dlg.onclose = () => {
  if (form.elements.theme) applyTheme(S.theme);
  $("#fields").innerHTML = "";
  submitter = null;
};
function folder() {
  return (
    field("path", t("Storage folder"), S.path) +
    (window.webkit?.messageHandlers?.selectFolder
      ? btn("browse", t("Choose folder…"), "", "link")
      : "")
  );
}
window.folderSelected = (path) => {
  if (dlg.open && form.elements.path) form.elements.path.value = path;
};
const themes = {
  american: "American Elite",
  french: "French Reason & Romance",
  british: "British Reserve",
};

function applyTheme(name) {
  const root = document.documentElement;
  if (!Object.hasOwn(themes, name) || root.dataset.theme === name) return;
  root.dataset.theme = name;
  window.webkit?.messageHandlers?.appearance?.postMessage(name === "american" ? "dark" : "light");
}

// The preview only changes presentation. Persistence happens on form submission.
function themePicker() {
  const options = Object.entries(themes).map(
    ([name, title]) =>
      `<label class="choice ${name}">
      <input type="radio" name="theme" value="${name}" ${S.theme === name ? "checked" : ""}>
      <span class="mini" aria-hidden="true"><span>Aa</span><b></b></span>
      <span class="caption">${esc(t(title))}</span>
    </label>`,
  );
  return `<fieldset class="themes"><legend>${t("Appearance")}</legend><div>${options.join("")}</div></fieldset>`;
}
form.addEventListener("change", (event) => {
  if (event.target.name === "theme") applyTheme(event.target.value);
});

function pairStatus(item, state) {
  if (!item.isConnected || item.dataset.state === state) return;
  const paired = state === "paired";
  item.dataset.state = state;
  item.innerHTML = paired
    ? `<div class="joined">✓ ${t("Phone paired")}</div>`
    : tip(t(state === "expired" ? "Join code expired" : "Refresh to see the current code."));
  item.nextElementSibling.textContent = t(paired ? "New code · revoke previous phone" : "New code");
}

async function mobilePanel(action = "list", kind = "", params = {}) {
  if (!R) return;
  const room = R.id;
  const version = ++panelVersion,
    wasOpen = dlg.open;
  const { choices, shares } = await api("mobile", { action, kind, ...params });
  // A slow network change must not reopen a dismissed or replaced panel.
  if (room !== R?.id || version !== panelVersion || (wasOpen && !dlg.open)) return;
  const block = (network, title, missing) => {
    const lan = network === "lan",
      active = shares[network];
    const addresses = Object.keys(choices).filter((ip) => choices[ip].kind === network);
    const button = active
      ? btn("unshare", t("Turn off"), network, "danger")
      : addresses.length
        ? btn("enable-share", t("Turn on"), network, "primary")
        : "";
    let content = "";
    if (active) {
      const { urls, code, paired, state } = active;
      const card = paired
        ? `<div class="joined">✓ ${t("Phone paired")}</div>`
        : code
          ? `<div class="join-card">
          <canvas role="img" aria-label="${t("Scan to join")}"></canvas>
          <div><b>${t("Scan to join")}</b>
          <div class="muted">${t("Or open in Safari")}</div>
          <div class="address">${esc(urls[0])}</div>
          <div class="muted">${t("Join code")}</div>
          <div class="paircode">${esc(code)}</div>
          <div class="validity">${t("Single use")} · <time></time></div></div>
        </div>`
          : tip(t("Join code expired"));
      content =
        `<div data-pair="${network}" data-state="${state}">${card}</div>` +
        btn(
          "renew-share",
          t(paired ? "New code · revoke previous phone" : "New code"),
          network,
          "link",
        ) +
        (urls.length > 1
          ? `<details><summary>${t("Other addresses")}</summary>${urls
              .slice(1)
              .map((url) => `<div class="address">${esc(url)}</div>`)
              .join("")}</details>`
          : "");
    } else if (addresses.length) {
      content =
        tip(
          t(
            lan
              ? "HTTP is unencrypted. Only use a trusted private network. Never forward this port."
              : "Connect both devices to the same Tailscale network.",
          ),
        ) +
        `<details><summary>${t("Advanced")}</summary>
        ${select("addr-" + network, t("Network address"), Object.fromEntries(addresses.map((ip) => [ip, ip])), addresses[0])}
        <label>${t("Port")}<input name="port-${network}" type="number" min="1024" max="65535" placeholder="${t("Automatic")}"></label>
        <label>${t("Hostname (optional)")}<input name="alias-${network}" value="${esc(choices[addresses[0]].alias)}" maxlength="253" ${lan ? "" : "readonly"}></label>
        ${tip(t(lan ? "Use the existing Bonjour or DNS name. This does not rename the Mac." : "Use the Tailscale IP or an existing MagicDNS name."))}
        </details>`;
    } else content = tip(t(missing));
    return `<section class="network"><div class="row"><b>${title}</b>${button}</div>${content}</section>`;
  };
  const sections = {
    lan: block(
      "lan",
      t("Local network"),
      "Connect your Mac to a private Wi-Fi or Ethernet network.",
    ),
    tail: block(
      "tail",
      "Tailscale",
      "Install and connect Tailscale on both devices. The Mac needs the Tailscale CLI.",
    ),
  };
  const order =
    (kind === "tail" && shares.tail) || (!shares.lan && shares.tail)
      ? ["tail", "lan"]
      : ["lan", "tail"];
  modal(
    t("Mobile access"),
    `<div class="share-room">${esc(R.name)}</div>` +
      tip(
        t("A paired phone can read this room’s private chats and send messages and tasks as you."),
      ) +
      order.map((k) => sections[k]).join(""),
    null,
    undefined,
    btn("mobile", t("Refresh"), "", "link"),
  );
  dlg.scrollTop = 0;
  for (const item of dlg.querySelectorAll("[data-pair]")) {
    const share = shares[item.dataset.pair];
    if (!share.code) continue;
    const end = Date.now() + share.seconds * 1000;
    const clock = item.querySelector("time");
    function tick() {
      if (!clock.isConnected) return;
      const left = Math.ceil((end - Date.now()) / 1000);
      if (left <= 0) return pairStatus(item, "expired");
      clock.textContent = Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
      setTimeout(tick, 1000);
    }
    drawJoinCode(item.querySelector("canvas"), share.urls[0], share.code);
    tick();
  }
}

function settings() {
  let zones;
  modal(
    t("Settings"),
    themePicker() +
      select(
        "lang",
        t("Interface language"),
        { en: "English", zh: t("Chinese (Simplified)"), fr: t("French") },
        lang,
      ) +
      '<div id="zonePicker"></div>' +
      folder() +
      tip(t("New rooms use this folder. Existing archives stay where they are.")),
    async (v) => {
      const saved = await api("settings", { ...v, zone: zones.value() });
      S.theme = saved.theme;
      applyTheme(saved.theme);
    },
    t("Save"),
    R ? btn("mobile", t("Mobile access"), "", "link") : "",
  );
  zones = initZones($("#zonePicker"), secondZone, t);
}
function create(restore = false) {
  modal(
    restore ? t("Open saved room") : t("New room"),
    field("name", t("Room name"), "", 'maxlength="32"') +
      field(
        "password",
        t("Password · 6+ characters"),
        "",
        'type="password" autocomplete="off" minlength="6"',
      ) +
      folder() +
      (restore ? "" : check("demo", t("Add three offline demo members"), true)) +
      tip(t("The password verifies access. The archive is not encrypted.")) +
      check("confirm", t("Confirm room and storage folder"), false, "required"),
    async (v) => {
      const result = await api("create", { ...v, restore, demo: !!v.demo });
      storeDraft();
      which = result.id;
      version = null;
    },
    restore ? t("Open") : t("Start conversation"),
  );
}
// Only the local host composer proposes profile edits. Messages are never replayed as controls.
function profileRequest(text) {
  const line = text.trim();
  const slash = /^\/(rename|role|profile)(?:\s|$)/i.exec(line);
  if (slash) {
    const parts = /^\/\w+\s+@([^\s]+)\s+(.+)$/u.exec(line);
    if (!parts) return {};
    const [, target, value] = parts;
    switch (slash[1].toLowerCase()) {
      case "rename":
        return { target, name: value };
      case "role":
        return { target, role: value };
      case "profile": {
        const pair = /^(\S+)\s+(.+)$/.exec(value);
        return pair ? { target, name: pair[1], role: pair[2] } : {};
      }
    }
  }
  const match =
    /^@([^\s]+)\s+\u6539\u540d\u4e3a\s*([^\uff0c,\s]+)(?:\s*[,\uff0c]\s*(?:\u804c\u8d23|\u8eab\u4efd|\u89d2\u8272)(?:\u6539\u4e3a|\u8bbe\u4e3a|\u4e3a)\s*(.+))?$/u.exec(
      line,
    );
  if (match) return { target: match[1], name: match[2], role: match[3] };
  const roleOnly =
    /^@([^\s]+)\s+(?:\u804c\u8d23|\u8eab\u4efd|\u89d2\u8272)(?:\u6539\u4e3a|\u8bbe\u4e3a|\u4e3a)\s*(.+)$/u.exec(
      line,
    );
  return roleOnly ? { target: roleOnly[1], role: roleOnly[2] } : null;
}

function profileEditor(proposal = null) {
  if (!R?.members.length) return toast(t("Invite a member"));
  const people = sorted(),
    room = R.id,
    channel = dm,
    draft = input.value;
  const m = proposal?.target
    ? people.find((p) => p.name === proposal.target)
    : member(dm) || people[0];
  if (!m) return toast(t("Member not found. Check the name after @."));
  if (channel && m.id !== channel)
    return toast(t("Open the matching direct thread or use room chat."));
  const selectable = channel || proposal?.target ? [m] : people;
  modal(
    t("Change name or role"),
    select(
      "person",
      t("Member"),
      Object.fromEntries(selectable.map((p) => [p.id, "@" + p.name + " · " + role(p.role)])),
      m.id,
    ) +
      field("name", t("Name"), proposal?.name || m.name, 'maxlength="16"') +
      assignmentFields() +
      tip(
        t(
          "Only you can change this profile. The next read uses the new details. No message will be sent.",
        ),
      ) +
      '<div class="profile-example"></div>',
    async (v) => {
      const original = selectable.find((p) => p.id === v.person);
      if (!original || which !== room || R?.id !== room) throw Error("Member changed. Try again.");
      const details = assignmentData(v, original);
      await api("profile", {
        room,
        id: original.id,
        before: [original.name, original.role],
        name: v.name,
        ...details,
      });
      if (proposal && which === room && dm === channel && input.value === draft) {
        input.value = "";
        delete drafts[room + channel];
      }
      toast(t("Profile saved") + " · @" + v.name.trim() + " · " + role(details.role));
    },
    t("Save"),
  );
  const preview = () => {
    const person = selectable.find((x) => x.id === form.elements.person.value);
    $(".profile-example").textContent = [
      "/profile",
      "@" + person.name,
      form.elements.name.value.trim(),
      form.elements.preset.value || form.elements.role.value.trim() || t("Custom role"),
    ].join(" ");
  };
  form.elements.name.oninput = preview;
  setupAssignment(m, proposal?.role, preview);
  form.elements.person.onchange = () => {
    const p = selectable.find((x) => x.id === form.elements.person.value);
    form.elements.name.value = p.name;
    setupAssignment(p, null, preview);
  };
}

function edit(k) {
  const m = member(k) || {
    name: "",
    role: "Research Lead",
    preset: "Research Lead",
    priority: 50,
    icon: icons[R.members.length % icons.length],
    mode: "window",
  };
  const modes = Object.fromEntries(
    Object.entries(labels).map(([x, l]) => [
      x,
      t(l) +
        (!["demo", "manual", "window"].includes(x) && !S.cli.includes(x)
          ? " · " + t("Not installed")
          : ""),
    ]),
  );
  modal(
    k ? t("Edit member") : t("Add member"),
    `${field("name", t("Name"), m.name, 'maxlength="16"')}${assignmentFields()}
 <div class="grid">${field("priority", t("Priority") + " · 0–100", m.priority, 'type="number" min="0" max="100"')}${field("icon", t("Icon"), m.icon, 'maxlength="8"')}</div>
 <div class="icons">${icons.map((i) => btn("icon", i, i)).join("")}</div>${select("mode", t("Connection"), modes, m.mode)}<div id="adapter"></div>${check("muted", t("Mute and cancel queued turns"), m.muted)}`,
    async (v) => {
      await api("edit", {
        ...v,
        ...assignmentData(v, m),
        id: k,
        enable: !!v.enable,
        muted: !!v.muted,
        confirmed: !!v.confirmed,
      });
      if (v.mode === "window" && !v.muted && !m.ready)
        toast(t("Select Invite to pair this member."));
    },
    k ? t("Save") : t("Add member"),
    k
      ? btn("remove", t("Remove"), k, "danger") +
          (m.mode === "window"
            ? btn("invite", t("Invite"), k, "link") +
              (m.ready ? btn("disconnect", t("Disconnect"), k, "link") : "")
            : "")
      : "",
  );
  function update() {
    const v = form.elements.mode.value;
    $("#adapter").innerHTML = tip(
      {
        demo: t("Scripted responses. No model calls."),
        manual: t("Copy a request and paste the answer."),
        window: t("Use a separate member and invitation for each window, even for the same model."),
      }[v] || t("The CLI may send channel content to a cloud provider and use credits."),
    );
    if (S.cli.includes(v)) {
      $("#adapter").insertAdjacentHTML(
        "beforeend",
        check("enable", t("Enable automatic replies"), m.ready && v === m.mode) +
          check("confirmed", t("I authorize this CLI to process messages")),
      );
      const updateCheck = () => (form.elements.confirmed.required = form.elements.enable.checked);
      form.elements.enable.onchange = updateCheck;
      updateCheck();
    }
  }
  setupAssignment(m);
  form.elements.mode.onchange = update;
  update();
}
function edge(k) {
  if (R.members.length < 2) return toast(t("Add at least two members."));
  const [a, b, r] = R.edges[k] || [R.members[0].id, R.members[1].id, "Partner"];
  const opts = Object.fromEntries(R.members.map((m) => [m.id, m.name]));
  modal(
    t("Relationships"),
    select("a", t("From"), opts, a) +
      select("rel", t("Relationship"), { ...relationships(), "": t("Remove") }, r) +
      select("b", t("To"), opts, b) +
      tip(t("One relationship per pair. Competition does not hide room history.")),
    (v) => api("edge", { edge: [v.a, v.b, v.rel] }),
    t("Save"),
  );
}
async function invite(k) {
  if (member(k).ready && !confirm(t("Disconnect the previous session?"))) return;
  const result = await api("invite", { id: k });
  const text = `Use the local ai-room skill (skills/ai-room/SKILL.md in the project) to join "${R.name}" as "${member(k).name}". Use only this window and its own link. Confirm before joining. One-time invitation: ${result.invite}`;
  modal(
    t("Invite") + " " + member(k).name,
    tip(
      t("Share only with the intended assistant. Valid for 10 minutes. Approve its request here."),
    ) +
      `<textarea readonly rows="5">${esc(text)}</textarea>` +
      tip(t("Load the local skill first") + " · " + esc(S.skill)),
    null,
    "",
    btn("copy", t("Copy"), "", "primary"),
  );
}
function forget(id) {
  for (const map of [drafts, privateUnread, views, unread])
    for (const key of Object.keys(map)) if (key.startsWith(id)) delete map[key];
  which = dm = input.value = "";
  version = R = null;
  S.prompt = null;
  cmd = false;
}
function manage() {
  const size =
    R.bytes < 1048576
      ? (R.bytes / 1024).toFixed(1) + " KB"
      : (R.bytes / 1048576).toFixed(2) + " MB";
  modal(
    t("Manage room"),
    tip(esc(R.name) + " · " + size) +
      `<p class="path">${esc(R.path)}</p>` +
      tip(t("Local archive · not encrypted")) +
      `<div class="options">${btn("mobile", t("Mobile access") + (Object.keys(S.sharing).length ? " ●" : ""))}${btn("close", t("Close room and keep history"))}${btn("clear", dm ? t("Clear direct messages") : t("Clear room chat"), "", "danger")}${btn("delete", t("Delete room permanently"), "", "danger")}</div>`,
  );
}
function confirmDeletion(all) {
  const id = R.id,
    channel = dm,
    name = R.name;
  const note = all
    ? t(
        "This removes all messages, direct messages and members from the local archive. Type the room name to confirm.",
      )
    : t("Only this channel will be cleared. This cannot be undone.");
  modal(
    all ? t("Delete room permanently") : t("Clear history"),
    tip(note) +
      (all ? field("confirm", esc(name)) : `<p>${esc(channel ? member(channel).name : name)}</p>`),
    async (v) => {
      if (id !== R?.id) throw Error("Room changed");
      if (all) {
        await api("delete", { room: id, confirm: v.confirm });
        forget(id);
      } else {
        await api("clear", { room: id, dm: channel, confirm: id });
        delete drafts[id + channel];
        input.value = "";
      }
    },
    all ? t("Delete") : t("Clear"),
  );
  $("#actions .primary").classList.add("destructive");
}
async function act(a, k) {
  switch (a) {
    case "suggest":
      return askTitle(k);
    case "review-role":
      return reviewTitle(k);
    case "mobile":
      if (form.elements.theme) applyTheme(S.theme);
      return mobilePanel();
    case "enable-share": {
      const port = form.elements["port-" + k];
      if (!port.reportValidity()) return;
      const button = dlg.querySelector(`[data-act=enable-share][data-id="${k}"]`);
      button.disabled = true;
      try {
        await mobilePanel("on", k, {
          addr: form.elements["addr-" + k].value,
          port: port.value,
          alias: form.elements["alias-" + k].value,
        });
        return sync(true);
      } finally {
        button.disabled = false;
      }
    }
    case "unshare":
    case "renew-share":
      await mobilePanel(a === "unshare" ? "off" : "renew", k);
      return sync(true);
    case "settings":
      return settings();
    case "browse":
      return window.webkit.messageHandlers.selectFolder.postMessage("select");
    case "create":
      return create();
    case "restore":
      return create(true);
    case "older":
      limit += 80;
      return render();
    case "dismiss":
      return dlg.close();
    case "room":
      storeDraft();
      if (which === k) views[k] = "";
      which = k;
      version = null;
      if (R?.id === k) {
        dm = "";
        restoreDraft();
        render(true);
      }
      return sync(true);
    case "dm":
    case "group":
      storeDraft();
      dm = k;
      views[which] = k;
      restoreDraft();
      render(true);
      return input.focus();
    case "chat":
    case "cmd":
      cmd = a === "cmd";
      segments();
      return input.focus();
    case "sample":
      input.value = t("Please introduce your role.");
      return input.focus();
    case "at":
      if (dm && dm !== k) await act("group", "");
      if (!dm) input.value = "@" + member(k).name + " " + input.value;
      dlg.close();
      return input.focus();
    case "profile":
      return profileEditor();
    case "mention":
      return modal(
        t("Members"),
        tip(t("Mentions are visible to everyone")) +
          sorted()
            .map((m) => btn("at", "@" + esc(m.name), m.id))
            .join(""),
      );
    case "send": {
      if (!input.value.trim() || busy || !R || R.id !== which || R.ended) return;
      const proposal = profileRequest(input.value);
      if (proposal) return profileEditor(proposal);
      busy = true;
      const key = which + dm,
        value = input.value,
        prior = retries.get(key),
        nonce = prior?.value === value && prior.command === cmd ? prior.nonce : postKey();
      retries.set(key, { value, command: cmd, nonce });
      try {
        await api("post", { dm, command: cmd, text: value, nonce });
        retries.delete(key);
        if (which + dm === key && input.value === value) input.value = "";
        if (drafts[key]?.[0] === value) delete drafts[key];
        await sync(true);
        input.focus();
        $("#feed").scrollTop = $("#feed").scrollHeight;
      } finally {
        busy = false;
      }
      return;
    }
    case "edit":
      return edit(k);
    case "edge":
      return edge(k);
    case "icon":
      form.elements.icon.value = k;
      return;
    case "invite":
      return invite(k);
    case "remove":
      return confirmRemoval(k);
    case "stop":
      if (!confirm(t("End this room session and cancel queued turns? History will be kept.")))
        return;
      break;
    case "close":
      if (!confirm(t("Close this room? History will be kept."))) return;
      break;
    case "details":
      return manage();
    case "delete":
    case "clear":
      return confirmDeletion(a === "delete");
    case "manual": {
      const turn = R.active.id;
      return modal(
        t("Manual relay"),
        `<textarea rows="6" readonly>${esc(S.prompt)}</textarea>${btn("copy", t("Copy"), "", "link")}<label>${t("Paste the reply")}<textarea name="text" rows="5" required maxlength="12000"></textarea></label>`,
        (v) => api("manual", { turn, text: v.text }),
        t("Send"),
      );
    }
    case "copy": {
      const el = $("dialog textarea");
      el.select();
      try {
        await navigator.clipboard.writeText(el.value);
        $("#error").textContent = t("Copied");
      } catch {
        $("#error").textContent = t("Press Command + C");
      }
      return;
    }
  }
  const id = which;
  await api(a, { id: k, turn: R.active?.id });
  if (a === "close") forget(id);
  dlg.close();
  await sync(true);
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (b)
    act(b.dataset.act, b.dataset.id || "").catch((e) =>
      dlg.open ? ($("#error").textContent = t(e.message)) : toast(t(e.message)),
    );
});
input.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    act("send", "").catch((e) => toast(t(e.message)));
  }
};
// One blocking request sleeps until a room changes. Mutations still refresh immediately.
async function watch() {
  lex = await (await fetch("/locales.json")).json();
  catalog = await (await fetch("/roles.json")).json();
  library = Object.assign({}, ...Object.values(catalog));
  while (true) {
    try {
      await sync();
      await api("watch", { revision: S.revision });
    } catch (e) {
      $("#online").textContent = t("Disconnected · retrying");
      await new Promise((r) => setTimeout(r, 1600));
    }
  }
}
watch();
