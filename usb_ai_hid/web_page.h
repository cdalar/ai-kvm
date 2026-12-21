// Generated from web/index.html by scripts/gen-web-page.py. Do not edit.
#pragma once
#include <pgmspace.h>

static const char WEB_PAGE[] PROGMEM = R"PAGE(<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Keyboard</title>
<link rel="icon" href="data:,">
<style>
  :root {
    --bg: #f6f6f4; --panel: #fff; --ink: #1d1d1b; --muted: #6b6b66; --line: #dcdcd6;
    --accent: #2457c5; --ok: #2f7d32; --bad: #b3261e; --key: #f1f1ee;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #161615; --panel: #1f1f1d; --ink: #ecece8; --muted: #9a9a93; --line: #34342f;
      --accent: #7aa2f7; --ok: #81c784; --bad: #ef7f76; --key: #2a2a27;
    }
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--ink);
         font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  main { max-width: 860px; margin: 0 auto; padding: 20px 16px 48px; display: grid; gap: 16px; }
  header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }
  h1 { font-size: 20px; margin: 0; }
  h2 { font-size: 15px; margin: 0 0 10px; }
  section { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .grow { flex: 1 1 200px; }
  .muted { color: var(--muted); font-size: 13px; }
  .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; background: var(--muted); margin-right: 6px; }
  .dot.ok { background: var(--ok); } .dot.bad { background: var(--bad); }
  input, textarea, button { font: inherit; color: inherit; }
  input[type=password], input[type=text], input[type=number], textarea {
    background: var(--bg); border: 1px solid var(--line); border-radius: 7px; padding: 7px 9px; }
  input[type=number] { width: 74px; }
  textarea { width: 100%; min-height: 180px; resize: vertical;
             font: 13px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace; }
  button { background: var(--key); border: 1px solid var(--line); border-radius: 7px; padding: 7px 12px; cursor: pointer; }
  button:hover { border-color: var(--muted); }
  button:disabled { opacity: .5; cursor: default; }
  button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
  button.danger { color: var(--bad); border-color: var(--bad); background: transparent; }
  .keys button { min-width: 44px; font-size: 13px; padding: 6px 10px; }
  .group { margin-top: 10px; }
  .group > .muted { display: block; margin-bottom: 4px; }
  progress { width: 160px; height: 8px; }
  #capture { border: 2px dashed var(--line); border-radius: 10px; padding: 26px 14px; text-align: center;
             color: var(--muted); outline: none; cursor: text; user-select: none; }
  #capture:focus { border-color: var(--accent); border-style: solid; color: var(--ink); }
  #capture .last { font: 600 15px ui-monospace, Menlo, monospace; margin-top: 6px; min-height: 1.4em; }
  #log { font: 12px/1.5 ui-monospace, Menlo, monospace; max-height: 140px; overflow: auto; margin: 0; white-space: pre-wrap; }
  .err { color: var(--bad); } .warn { color: var(--bad); font-size: 13px; }
</style>
</head>
<body>
<main>
  <header>
    <h1>Keyboard</h1>
    <div class="row">
      <span id="state" class="muted"><span class="dot"></span>not connected</span>
      <button id="release" class="danger" title="Let go of every key and mouse button">Release all</button>
    </div>
  </header>

  <section id="tokenBox">
    <h2>Token</h2>
    <div class="row">
      <input id="token" type="password" class="grow" placeholder="API token" autocomplete="current-password">
      <button id="saveToken" class="primary">Connect</button>
      <button id="forget">Forget</button>
    </div>
    <p class="muted">Saved in this browser only.</p>
  </section>

  <section>
    <h2>Mouse jiggle</h2>
    <div class="row">
      <label><input id="jiggleOn" type="checkbox"> Keep the target awake</label>
      <label class="muted">every <input id="jiggleEvery" type="number" min="10" max="3600" value="60"> s without other input</label>
      <span id="jiggleState" class="muted"></span>
    </div>
    <p class="muted">Moves the pointer one step and straight back, only when nothing else was sent for that long.</p>
  </section>

  <section>
    <h2>Target keyboard layout</h2>
    <label><input id="deadKeys" type="checkbox"> The target uses US International (dead keys)</label>
    <p class="muted">On that layout <code>" ' ` ~ ^</code> wait for the next key to make an accent, and a quote before Enter
      disappears. With this on, each of them is followed by a space, which makes the layout print it as is.</p>
  </section>

  <section>
    <h2>Type text</h2>
    <textarea id="text" spellcheck="false" placeholder="Paste text here. It is typed on the target with a US keyboard layout."></textarea>
    <div id="textWarn" class="warn" hidden></div>
    <div class="row" style="margin-top:8px">
      <button id="type" class="primary">Type</button>
      <button id="typeEnter">Type + Enter</button>
      <button id="stop" hidden>Stop</button>
      <button id="clean" hidden>Make it ASCII</button>
      <label class="muted">Delay <input id="delay" type="number" min="0" max="200" value="10"> ms per key</label>
      <progress id="progress" max="1" value="0" hidden></progress>
      <span id="count" class="muted"></span>
    </div>
    <label style="display:block;margin-top:8px"><input id="noIndent" type="checkbox"> The target's editor indents new lines itself</label>
    <p class="muted">Editors like VS Code keep the previous line's indentation after Enter, so the text's own indentation
      gets added on top of it, line after line. With this on, each line's leading spaces and tabs are left out and the
      editor indents. Lines that should move back left (closing a Python block) then stay indented.</p>
  </section>

  <section>
    <h2>Live keys</h2>
    <div id="capture" tabindex="0">
      Click here, then type. Each key goes to the target as you press it.
      <div class="last" id="last"></div>
    </div>
    <p class="muted">The browser keeps some shortcuts for itself (Cmd+Tab, Cmd+Q, Cmd+W, Ctrl+Alt+Del). Use the buttons below for those.</p>
  </section>

  <section class="keys">
    <h2>Keys and shortcuts</h2>
    <div class="row">
      <button data-k="esc">Esc</button><button data-k="tab">Tab</button>
      <button data-k="enter">Enter</button><button data-k="backspace">⌫</button>
      <button data-k="delete">Del</button><button data-k="space">Space</button>
      <button data-k="left">←</button><button data-k="up">↑</button>
      <button data-k="down">↓</button><button data-k="right">→</button>
      <button data-k="home">Home</button><button data-k="end">End</button>
      <button data-k="pageup">PgUp</button><button data-k="pagedown">PgDn</button>
    </div>
    <div class="group">
      <span class="muted">macOS</span>
      <div class="row">
        <button data-k="cmd+space">Spotlight</button>
        <button data-k="cmd+tab">Cmd+Tab</button>
        <button data-k="cmd+q">Quit app</button>
        <button data-k="cmd+w">Close window</button>
        <button data-k="cmd+a">Select all</button>
        <button data-k="cmd+c">Copy</button>
        <button data-k="cmd+v">Paste</button>
        <button data-k="cmd+z">Undo</button>
        <button data-k="ctrl+cmd+q">Lock screen</button>
        <button data-k="cmd+shift+4">Screenshot area</button>
      </div>
    </div>
    <div class="group">
      <span class="muted">Windows / Linux</span>
      <div class="row">
        <button data-k="win">Win</button>
        <button data-k="alt+tab">Alt+Tab</button>
        <button data-k="ctrl+alt+delete">Ctrl+Alt+Del</button>
        <button data-k="win+l">Lock</button>
        <button data-k="alt+f4">Alt+F4</button>
        <button data-k="ctrl+a">Select all</button>
        <button data-k="ctrl+c">Copy</button>
        <button data-k="ctrl+v">Paste</button>
      </div>
    </div>
    <div class="group">
      <span class="muted">Any combination</span>
      <div class="row">
        <input id="combo" type="text" class="grow" placeholder="e.g. cmd+shift+t, ctrl+alt+f2, f11">
        <button id="sendCombo">Send</button>
      </div>
    </div>
  </section>

  <section>
    <h2>Log</h2>
    <pre id="log"></pre>
  </section>
</main>

<script>
"use strict";
const $ = (id) => document.getElementById(id);
const CHUNK = 500;          // chars per /type request, so Stop reacts within a few seconds
const TOKEN_KEY = "kbd-token";
const DEAD_KEY = "kbd-deadkeys";
const NO_INDENT_KEY = "kbd-noindent";
let token = localStorage.getItem(TOKEN_KEY) || "";
let busy = false;           // a long typing job is running
let stopRequested = false;

// ---- log and status ---------------------------------------------------------

function log(msg, isErr) {
  const line = document.createElement("div");
  if (isErr) line.className = "err";
  line.textContent = new Date().toLocaleTimeString() + "  " + msg;
  const box = $("log");
  box.prepend(line);
  while (box.childNodes.length > 200) box.lastChild.remove();
}

function setState(kind, text) {
  $("state").innerHTML = "";
  const dot = document.createElement("span");
  dot.className = "dot" + (kind ? " " + kind : "");
  $("state").append(dot, text);
}

// ---- API -----------------------------------------------------------------------

async function api(path, body) {
  const opts = { method: body === undefined ? "GET" : "POST",
                 headers: { "Authorization": "Bearer " + token } };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res, data;
  try {
    res = await fetch(path, opts);
    data = await res.json();
  } catch (e) {
    throw new Error("no answer from the device");
  }
  if (!res.ok || !data.ok) {
    if (res.status === 401) showToken(true);
    throw new Error(data.error || ("HTTP " + res.status));
  }
  return data;
}

// One request at a time, in order: the device handles one action at a time and
// key order matters.
let chain = Promise.resolve();
function enqueue(fn) {
  const p = chain.then(fn);
  chain = p.catch(() => {});
  return p;
}

async function refresh() {
  if (!token) { setState("", "no token"); return; }
  if (busy) return;
  try {
    const s = await api("/status");
    const parts = ["connected", "v" + s.version, s.usb_mounted ? "USB connected" : "USB not connected"];
    if (typeof s.rssi === "number" && s.rssi !== 0) parts.push("Wi-Fi " + s.rssi + " dBm");
    setState(s.usb_mounted ? "ok" : "bad", parts.join(" · "));
    if (s.jiggle) showJiggle(s.jiggle);
    showToken(false);
  } catch (e) {
    setState("bad", e.message);
  }
}

function showToken(show) { $("tokenBox").hidden = !show; }

$("saveToken").onclick = () => {
  token = $("token").value.trim();
  localStorage.setItem(TOKEN_KEY, token);
  $("token").value = "";
  refresh();
};
$("token").addEventListener("keydown", (e) => { if (e.key === "Enter") $("saveToken").click(); });
$("forget").onclick = () => {
  token = "";
  localStorage.removeItem(TOKEN_KEY);
  setState("", "no token");
};
$("release").onclick = () => {
  stopRequested = true;
  api("/release", {}).then(() => log("released all keys and buttons"), (e) => log("release: " + e.message, true));
};

// ---- jiggle ---------------------------------------------------------------------

let jiggleEditing = false;  // don't overwrite the interval while it's being typed
function showJiggle(j) {
  $("jiggleOn").checked = j.enabled;
  if (!jiggleEditing) $("jiggleEvery").value = j.interval_s;
  $("jiggleState").textContent = j.enabled ? "on" : "off";
}
function saveJiggle(body) {
  enqueue(() => api("/jiggle", body)).then((j) => {
    showJiggle(j);
    log("jiggle " + (j.enabled ? "on, every " + j.interval_s + " s" : "off"));
  }, (e) => { log("jiggle: " + e.message, true); refresh(); });
}
$("jiggleOn").onchange = () => saveJiggle({ enabled: $("jiggleOn").checked });
$("jiggleEvery").onfocus = () => { jiggleEditing = true; };
$("jiggleEvery").onchange = () => {
  jiggleEditing = false;
  const v = parseInt($("jiggleEvery").value, 10);
  if (v >= 10 && v <= 3600) saveJiggle({ interval_s: v });
  else { log("jiggle interval must be 10..3600 s", true); refresh(); }
};

// ---- target layout ----------------------------------------------------------------

// US International turns these into dead keys; dead key + space prints the character.
const forLayout = (text) => $("deadKeys").checked
  ? text.replace(/["'`~^]/g, (c) => c + " ") : text;
$("deadKeys").checked = localStorage.getItem(DEAD_KEY) === "1";
$("deadKeys").onchange = () => {
  localStorage.setItem(DEAD_KEY, $("deadKeys").checked ? "1" : "0");
  log("dead-key layout " + ($("deadKeys").checked ? "on" : "off"));
};

// ---- text -----------------------------------------------------------------------

// For editors that auto-indent after Enter: drop each new line's own indentation.
const forEditor = (text) => $("noIndent").checked ? text.replace(/\n[ \t]+/g, "\n") : text;
$("noIndent").checked = localStorage.getItem(NO_INDENT_KEY) === "1";
$("noIndent").onchange = () => {
  localStorage.setItem(NO_INDENT_KEY, $("noIndent").checked ? "1" : "0");
  log("strip indentation " + ($("noIndent").checked ? "on" : "off"));
};

// Characters that look like ASCII but are not, as pasted from documents and chat.
const ASCII_FIX = {
  "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
  "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
  "–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-",
  "…": "...", " ": " ", " ": " ", " ": " ", "​": "",
  "«": '"', "»": '"', "•": "*", "×": "x",
};
const isTypeable = (c) => c === "\n" || c === "\t" || c === "\r" || (c >= " " && c <= "~");

function badChars(text) {
  const bad = new Set();
  for (const c of text) if (!isTypeable(c)) bad.add(c);
  return [...bad];
}

function checkText() {
  const text = $("text").value;
  const bad = badChars(text);
  $("count").textContent = text.length ? text.length + " chars" : "";
  if (bad.length) {
    $("textWarn").hidden = false;
    $("textWarn").textContent = "Can't type these on a US layout: " + bad.slice(0, 12).join(" ") +
      (bad.length > 12 ? " …" : "") + ". Make it ASCII replaces look-alikes (smart quotes, dashes) and drops the rest.";
    $("clean").hidden = false;
  } else {
    $("textWarn").hidden = true;
    $("clean").hidden = true;
  }
  return bad.length === 0;
}
$("text").addEventListener("input", checkText);
$("clean").onclick = () => {
  let out = "";
  for (const c of $("text").value) out += isTypeable(c) ? c : (ASCII_FIX[c] ?? "");
  $("text").value = out;
  checkText();
};

async function typeText(text) {
  if (!checkText()) { log("the text has characters a US keyboard can't type", true); return; }
  text = forLayout(forEditor(text));
  const delay = Math.max(0, Math.min(200, parseInt($("delay").value, 10) || 0));
  const chunks = [];
  for (let i = 0; i < text.length; i += CHUNK) chunks.push(text.slice(i, i + CHUNK));
  busy = true; stopRequested = false;
  $("type").disabled = $("typeEnter").disabled = true;
  $("stop").hidden = false; $("progress").hidden = false;
  $("progress").max = text.length; $("progress").value = 0;
  log("typing " + text.length + " chars");
  let done = 0;
  try {
    for (const c of chunks) {
      if (stopRequested) { log("stopped after " + done + " chars"); break; }
      await enqueue(() => api("/type", { text: c, delay_ms: delay }));
      done += c.length;
      $("progress").value = done;
    }
    if (done === text.length) log("typed " + done + " chars");
  } catch (e) {
    log("typing failed after " + done + " chars: " + e.message, true);
  } finally {
    busy = false;
    $("type").disabled = $("typeEnter").disabled = false;
    $("stop").hidden = true; $("progress").hidden = true;
    refresh();
  }
}

$("type").onclick = () => { const t = $("text").value; if (t) typeText(t); };
$("typeEnter").onclick = () => typeText($("text").value + "\n");
$("stop").onclick = () => { stopRequested = true; };

// ---- shortcuts ------------------------------------------------------------------

function sendCombo(spec) {
  const keys = spec.split("+").map((k) => k.trim().toLowerCase()).filter(Boolean);
  if (!keys.length) return Promise.resolve();
  return enqueue(() => api("/keys", { keys })).then(
    () => log("keys " + keys.join("+")),
    (e) => log("keys " + keys.join("+") + ": " + e.message, true));
}

document.querySelectorAll("button[data-k]").forEach((b) => {
  b.onclick = () => sendCombo(b.dataset.k);
});
$("sendCombo").onclick = () => sendCombo($("combo").value);
$("combo").addEventListener("keydown", (e) => { if (e.key === "Enter") sendCombo($("combo").value); });

// ---- live keys ------------------------------------------------------------------

const SPECIAL = {
  Enter: "enter", Escape: "esc", Tab: "tab", Backspace: "backspace", Delete: "delete",
  Insert: "insert", ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
  Home: "home", End: "end", PageUp: "pageup", PageDown: "pagedown", CapsLock: "capslock",
  ContextMenu: "menu", PrintScreen: "printscreen", Space: "space",
};
const PUNCT = {
  Minus: "-", Equal: "=", BracketLeft: "[", BracketRight: "]", Backslash: "\\", Semicolon: ";",
  Quote: "'", Comma: ",", Period: ".", Slash: "/", Backquote: "`",
};

// The key named by its physical position (e.code), so Option+A sends alt+a, not "å".
function baseKey(e) {
  if (/^Key[A-Z]$/.test(e.code)) return e.code.slice(3).toLowerCase();
  if (/^Digit[0-9]$/.test(e.code)) return e.code.slice(5);
  if (/^F([1-9]|1[0-9]|2[0-4])$/.test(e.code)) return e.code.toLowerCase();
  if (PUNCT[e.code]) return PUNCT[e.code];
  return SPECIAL[e.code] || SPECIAL[e.key] || null;
}

// Plain characters are batched into one /type request while the previous request runs.
let pendingText = "";
function flushText() {
  if (!pendingText) return;
  const text = forLayout(pendingText);
  pendingText = "";
  enqueue(() => api("/type", { text, delay_ms: 0 })).catch((e) => log("type: " + e.message, true));
}

$("capture").addEventListener("keydown", (e) => {
  if (["Shift", "Control", "Alt", "Meta", "OS"].includes(e.key)) return;
  e.preventDefault();
  const plain = !e.ctrlKey && !e.altKey && !e.metaKey;
  if (plain && e.key.length === 1) {
    if (!isTypeable(e.key)) { log("can't type " + e.key, true); return; }
    pendingText += e.key;
    $("last").textContent = e.key === " " ? "space" : e.key;
    chain.then(flushText);
    return;
  }
  const key = baseKey(e);
  if (!key) { log("no mapping for " + e.code, true); return; }
  flushText();
  const keys = [];
  if (e.ctrlKey) keys.push("ctrl");
  if (e.altKey) keys.push("alt");
  if (e.shiftKey) keys.push("shift");
  if (e.metaKey) keys.push("cmd");
  keys.push(key);
  $("last").textContent = keys.join("+");
  enqueue(() => api("/keys", { keys })).catch((err) => log("keys " + keys.join("+") + ": " + err.message, true));
});

// ---- start --------------------------------------------------------------------

showToken(!token);
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
)PAGE";
