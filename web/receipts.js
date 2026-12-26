"use strict";

// Keep message, receipt and day boundaries on the same clock on every device.
const roomZone = "Europe/London";
const londonClock = new Intl.DateTimeFormat("en-GB", {
  timeZone: roomZone,
  hourCycle: "h23",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
function roomTime(ms) {
  // Browsers can render the short zone as GMT+0 or GMT+1. Use consistent UK labels.
  const time = londonClock.format(ms);
  const ukHour = Number(time.slice(0, 2));
  const offset = (ukHour - new Date(ms).getUTCHours() + 24) % 24;
  return time + (offset === 1 ? " BST" : " GMT");
}
// The room keeps London dates. The companion clock is local to each interface.
const deviceZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
function validZone(zone) {
  if (zone === "auto") return true;
  if (typeof zone !== "string" || !/^[A-Za-z0-9_+./-]{1,80}$/.test(zone)) return false;
  try {
    new Intl.DateTimeFormat("en-GB", { timeZone: zone });
    return !/^[+-]/.test(zone);
  } catch {
    return false;
  }
}
const zoneChoices = [
  "UTC",
  "Asia/Shanghai",
  "Asia/Hong_Kong",
  "Asia/Tokyo",
  "Asia/Singapore",
  "Asia/Kolkata",
  "Europe/Paris",
  "Europe/London",
  "America/New_York",
  "America/Los_Angeles",
  "Australia/Sydney",
];
function initZones(container, zone, translate) {
  const select = document.createElement("select");
  select.id = "zoneChoice";
  const label = document.createElement("label");
  const heading = document.createElement("span");
  heading.dataset.label = "Second time zone";
  heading.textContent = translate(heading.dataset.label);
  label.append(heading, select);
  select.add(new Option(translate("Device time zone") + " · " + deviceZone(), "auto"));
  for (const value of zoneChoices) select.add(new Option(value.replaceAll("_", " "), value));
  const custom = new Option(translate("Custom time zone"), "custom");
  custom.dataset.label = "Custom time zone";
  select.add(custom);
  const input = document.createElement("input");
  input.id = "customZone";
  input.setAttribute("list", "zoneList");
  input.placeholder = "Asia/Dubai";
  input.setAttribute("aria-label", translate("Custom time zone"));
  input.autocomplete = "off";
  input.spellcheck = false;
  input.maxLength = 80;
  const list = document.createElement("datalist");
  list.id = "zoneList";
  for (const name of Intl.supportedValuesOf?.("timeZone") || zoneChoices)
    list.append(new Option(name, name));
  label.append(input, list);
  const output = document.createElement("div");
  output.className = "clock-preview";
  container.replaceChildren(label, output);
  select.value = zone === "auto" || zoneChoices.includes(zone) ? zone : "custom";
  if (select.value === "custom") input.value = zone;
  const value = () => (select.value === "custom" ? input.value.trim() : select.value);
  const update = () => {
    input.disabled = input.hidden = select.value !== "custom";
    const ok = validZone(value()) && !(select.value === "custom" && value() === "auto");
    input.setCustomValidity(ok ? "" : translate("Enter a valid time zone."));
    output.textContent = ok
      ? translate("London") + " · " + dualTime(Date.now(), value())
      : translate("Enter a valid time zone.");
    select.options[0].textContent = translate("Device time zone") + " · " + deviceZone();
  };
  select.onchange = input.oninput = update;
  update();
  return { value, update };
}
const localClocks = new Map();
function clockParts(ms, zone) {
  if (!localClocks.has(zone))
    localClocks.set(
      zone,
      new Intl.DateTimeFormat("en-GB", {
        timeZone: zone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hourCycle: "h23",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      }),
    );
  const parts = Object.fromEntries(
    localClocks
      .get(zone)
      .formatToParts(ms)
      .map(({ type, value }) => [type, value]),
  );
  return {
    day: Date.UTC(+parts.year, +parts.month - 1, +parts.day),
    time: parts.hour + ":" + parts.minute + ":" + parts.second,
  };
}
let secondZone = "auto";
let localZone = deviceZone();
function dualTime(ms, zone = secondZone) {
  const name = zone === "auto" ? localZone : zone;
  const local = clockParts(ms, name);
  const delta = Math.round((local.day - clockParts(ms, roomZone).day) / 86400000);
  const suffix = delta ? (delta > 0 ? " +1" : " −1") : "";
  const city = name.split("/").pop().replaceAll("_", " ");
  return roomTime(ms) + " · " + local.time + " " + city + suffix;
}

function londonStamp(ms, language) {
  return new Date(ms).toLocaleDateString(language, { timeZone: roomZone }) + " · " + dualTime(ms);
}
function postKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (x) =>
    x.toString(16).padStart(2, "0"),
  ).join("");
}

function receiptLine(message, translate, escapeText, language) {
  const entries = Object.values(message.receipts || {});
  if (!entries.length) return "";
  const names = entries.map(({ name, at }) => {
    const label = at
      ? translate("Received") + " · " + londonStamp(at, language)
      : translate("No confirmation");
    return `<span class="${at ? "received" : ""}" title="${escapeText(label)}" aria-label="${escapeText(name + " · " + label)}"><strong aria-hidden="true">${at ? "✓" : "○"}</strong> ${escapeText(name)}</span>`;
  });
  return `<div class="receipts">${names.join("")}</div>`;
}
