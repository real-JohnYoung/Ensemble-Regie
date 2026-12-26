"use strict";
const $ = (id) => document.getElementById(id);
// QR fragments are local to the browser. Remove them before contacting the room.
function takeJoinCode() {
  const match = /^#p=([0-9]{8})$/.exec(location.hash);
  if (location.hash) history.replaceState(null, "", location.pathname);
  return match?.[1];
}
let scannedCode = takeJoinCode();
const storageKey = "ensemble.mobile.appearance";
let zones;
const prefs = $("preferences");
const appearance = $("appearance");
function readSettings() {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem(storageKey));
  } catch {
    // Restricted storage still permits in-memory preferences.
  }
  return {
    zone: validZone(saved?.zone) ? saved.zone : "auto",
    language: ["en", "zh", "fr"].includes(saved?.language) ? saved.language : "auto",
    theme: ["american", "french", "british"].includes(saved?.theme) ? saved.theme : "american",
  };
}
// When browser storage is disabled the live page can still hold its session.
function sessionToken(value) {
  try {
    if (value === undefined) return sessionStorage.getItem("phone") || "";
    if (value) sessionStorage.setItem("phone", value);
    else sessionStorage.removeItem("phone");
  } catch {
    return "";
  }
}
let saved = readSettings(),
  lang;
document.documentElement.dataset.theme = saved.theme;
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
let lex = {},
  token = sessionToken(),
  dm = "",
  task = false,
  online = false,
  current,
  timer,
  cycle = 0,
  pending,
  controller;
const drafts = new Map();
const t = (s) => (lang === "zh" ? lex[s]?.[0] || s : lang === "fr" ? lex[s]?.[1] || s : s);
function applySettings({ language, theme, zone }) {
  secondZone = validZone(zone) ? zone : saved.zone;
  const selected = language === "auto" ? navigator.language.slice(0, 2).toLowerCase() : language;
  lang = ["zh", "fr"].includes(selected) ? selected : "en";
  document.documentElement.lang = lang;
  document.documentElement.dataset.theme = theme;
  for (const el of document.querySelectorAll("[data-label]")) el.textContent = t(el.dataset.label);
  for (const el of document.querySelectorAll("[data-access]"))
    el.setAttribute("aria-label", t(el.dataset.access));
  if (!$("toast").hidden) $("toast").textContent = t($("toast").dataset.message);
  if (zones) zones.update();
  if (current) render(current, online);
}
function selectedSettings() {
  return {
    language: $("language").value,
    zone: zones.value(),
    theme: appearance.elements.theme.value,
  };
}
for (const button of document.querySelectorAll(".open-prefs")) {
  button.onclick = () => {
    $("language").value = saved.language;
    appearance.elements.theme.value = saved.theme;
    zones = initZones($("zonePicker"), saved.zone, t);
    prefs.showModal();
  };
}
appearance.onchange = () => applySettings(selectedSettings());
$("cancel").onclick = () => prefs.close();
prefs.onclose = () => applySettings(saved);
appearance.onsubmit = (e) => {
  e.preventDefault();
  saved = selectedSettings();
  prefs.close();
  try {
    localStorage.setItem(storageKey, JSON.stringify(saved));
  } catch {
    notify("Settings saved for this tab only.");
  }
};
window.addEventListener("languagechange", () => {
  if (lex["Settings"]) applySettings(prefs.open ? selectedSettings() : saved);
});
function notify(s) {
  $("toast").dataset.message = s;
  $("toast").textContent = t(s);
  $("toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("toast").hidden = true), 4000);
}
async function call(op, data = {}, signal) {
  const r = await fetch("/phone", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
    body: JSON.stringify({ op, ...data }),
    signal,
  });
  if (signal?.aborted) throw Error("Disconnected");
  if (r.status === 401) {
    forget();
    throw Error("Request a new code on the Mac");
  }
  const result = await r.json();
  if (!r.ok) throw Error(result.error || "Invalid request");
  return result;
}
function forget() {
  token = "";
  sessionToken("");
  cycle++;
  controller?.abort();
  $("feed").replaceChildren();
  $("room").textContent = "";
  $("channel").replaceChildren();
  $("message").value = "";
  $("pin").value = "";
  drafts.clear();
  current = pending = null;
  dm = "";
  mode(false);
  $("pair").hidden = false;
  $("chat").hidden = true;
}
function mode(value) {
  task = value;
  $("task").classList.toggle("sel", task);
  $("talk").classList.toggle("sel", !task);
}
function status(connected) {
  online = connected;
  $("status").textContent = !online
    ? t("Disconnected · retrying")
    : current?.ended
      ? t("Ended")
      : current?.paused
        ? t("Paused")
        : current?.active
          ? current.active + " …"
          : t("Ready");
  $("submit").disabled = !online || current?.ended || current?.paused || !!pending?.busy;
}
function render(data, connected = true) {
  localZone = deviceZone();
  const feed = $("feed"),
    bottom = !current || feed.scrollHeight - feed.scrollTop - feed.clientHeight < 80;
  current = data;
  $("pair").hidden = true;
  $("chat").hidden = false;
  $("room").textContent = data.name;
  const options = [
    new Option(t("Room chat"), ""),
    ...Object.entries(data.members).map(
      ([k, name]) => new Option(t("Private") + " · " + name + " · " + t(data.roles[k]), k),
    ),
  ];
  $("channel").replaceChildren(...options);
  $("channel").value = dm;
  $("mention").hidden = !!dm;
  $("message").placeholder = dm
    ? t("Message") + " " + data.members[dm]
    : t("Message the room or @mention a member…");
  const oldTop = feed.scrollTop;
  feed.innerHTML =
    (data.more ? '<div class="muted">' + t("Latest 60 messages") + "</div>" : "") +
      data.log
        .map((x) => {
          const mine = x.sender === "admin",
            time = dualTime(x.time);
          const tag = x.kind === "command" ? t("Task") : x.mode === "demo" ? t("Demo") : "";
          const body =
            x.mode === "demo"
              ? x.text.replace(/^(@[^ ]+ )?(.*)$/, (_, m, s) => (m || "") + t(s))
              : x.text;
          return `<div class="msg ${mine ? "me" : ""}"><div><div class="meta"><b>${esc(mine ? t("You") : x.name)}</b>${tag ? '<span class="tag">' + tag + "</span>" : ""}<small title="${esc(londonStamp(x.time, lang))}">${esc(time)}</small></div><div class="bubble">${esc(body)}</div>${receiptLine(x, t, esc, lang)}</div></div>`;
        })
        .join("") || '<div class="muted">' + t("Start a discussion") + "</div>";
  feed.scrollTop = bottom ? feed.scrollHeight : oldTop;
  status(connected);
}
async function watch() {
  const serial = ++cycle;
  controller?.abort();
  controller = new AbortController();
  while (token && serial === cycle) {
    try {
      const result = await call("state", { dm, version: current?.version }, controller.signal);
      if (serial !== cycle) return;
      if (result.removed) {
        drafts.delete(dm);
        dm = "";
        $("message").value = drafts.get("") || "";
        current = null;
        continue;
      }
      if (!result.same) render(result);
      else status(true);
    } catch (e) {
      if (serial !== cycle) return;
      status(false);
      if ($("chat").hidden) {
        $("pair").hidden = false;
        notify("Disconnected · retrying");
      }
      await new Promise((r) => setTimeout(r, 1800));
    }
  }
}
$("join").onsubmit = (e) => {
  e.preventDefault();
  pair($("pin").value.trim());
};
async function pair(code) {
  const b = $("join").querySelector("button");
  if (b.disabled) return;
  b.disabled = true;
  try {
    const joined = await call("pair", { code });
    // The same address can later belong to a different room.
    forget();
    token = joined.token;
    sessionToken(token);
    $("pin").value = "";
    watch();
  } catch (err) {
    $("pair").hidden = false;
    notify(err.message);
    if (token) watch();
  } finally {
    b.disabled = false;
  }
}
$("leave").onclick = async () => {
  try {
    await call("leave");
  } catch {
    notify("Disconnected · retrying");
  } finally {
    forget();
  }
};
$("talk").onclick = () => mode(false);
$("task").onclick = () => mode(true);
$("mention").onclick = () => {
  $("message").value = "@" + $("message").value;
  $("message").focus();
  $("message").setSelectionRange(1, 1);
};
$("channel").onchange = () => {
  drafts.set(dm, $("message").value);
  dm = $("channel").value;
  $("message").value = drafts.get(dm) || "";
  mode(false);
  $("feed").replaceChildren();
  current = null;
  status(false);
  watch();
};
$("send").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("message").value;
  if (!online || pending?.busy || !text.trim()) return;
  const body = { text, dm, command: task },
    signature = JSON.stringify(body);
  const nonce = pending?.signature === signature ? pending.nonce : postKey();
  const sending = (pending = { nonce, signature, busy: true });
  status(online);
  try {
    await call("post", { ...body, nonce });
    if (pending !== sending) return;
    if (dm === body.dm && $("message").value === text) $("message").value = "";
    if (drafts.get(body.dm) === text) drafts.delete(body.dm);
    pending = null;
  } catch (err) {
    notify(err.message);
  } finally {
    sending.busy = false;
    status(online);
  }
};
document.addEventListener("visibilitychange", () => {
  if (token && !document.hidden) watch();
});
(async () => {
  lex = await (await fetch("/locales.json")).json();
  $("language").querySelector('[value="zh"]').textContent = lex["Chinese (Simplified)"][0];
  applySettings(saved);
  window.addEventListener("hashchange", () => {
    const code = takeJoinCode();
    if (code) {
      cycle++;
      controller?.abort();
      pair(code);
    }
  });
  if (scannedCode) {
    pair(scannedCode);
    scannedCode = null;
  } else if (token) watch();
  else forget();
})();
