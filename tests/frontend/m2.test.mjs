// M2 frontend tests (Node built-in test runner, no external dependencies).
// Runs against the repository frontend directory by default:
//   node --test tests/frontend/m2.test.mjs
//   DROPMIND_FRONTEND_ROOT=/path/to/frontend node --test tests/frontend/m2.test.mjs

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const FRONTEND_ROOT = process.env.DROPMIND_FRONTEND_ROOT
  ? path.resolve(process.env.DROPMIND_FRONTEND_ROOT)
  : path.resolve(path.dirname(new URL(import.meta.url).pathname), "../../frontend");

// Node treats .js as CommonJS without package.json; copy the JS modules to a
// temporary directory with {"type":"module"} so the browser ESM sources can be
// imported directly without changing the frontend package layout.
const TEMP_FRONTEND_ROOT = fs.mkdtempSync(path.join(os.tmpdir(), "dropmind-m2-test-"));
fs.cpSync(path.join(FRONTEND_ROOT, "js"), path.join(TEMP_FRONTEND_ROOT, "js"), { recursive: true });
fs.writeFileSync(path.join(TEMP_FRONTEND_ROOT, "package.json"), '{"type":"module"}\n');
process.on("exit", () => {
  try { fs.rmSync(TEMP_FRONTEND_ROOT, { recursive: true, force: true }); } catch {}
});

function makeClassList(el) {
  const classes = new Set();
  return {
    _set: classes,
    add(...names) { names.forEach((n) => n && classes.add(n)); },
    remove(...names) { names.forEach((n) => classes.delete(n)); },
    toggle(name, force) {
      if (force === undefined) {
        if (classes.has(name)) { classes.delete(name); return false; }
        classes.add(name); return true;
      }
      if (force) classes.add(name); else classes.delete(name);
      return Boolean(force);
    },
    contains(name) { return classes.has(name); },
    toString() { return Array.from(classes).join(" "); }
  };
}

class FakeNode {
  constructor(tag, text) {
    this.nodeType = tag ? 1 : 3;
    this.tagName = tag ? tag.toUpperCase() : "#TEXT";
    this.tag = tag || null;
    this.children = [];
    this.parentNode = null;
    this.classList = makeClassList(this);
    this.style = {};
    this.dataset = {};
    this.attributes = {};
    this.listeners = new Map();
    this._textContent = text !== undefined ? String(text) : "";
    this._innerHTML = "";
    this._id = "";
    this.value = "";
    this.checked = false;
    this.files = [];
    this.disabled = false;
    this.scrollHeight = 100;
    this.clientHeight = 100;
    this.offsetHeight = 10;
    this.offsetWidth = 10;
    this.scrollTop = 0;
    this.title = "";
    this.src = "";
    this.href = "";
    this.download = "";
    this.rel = "";
    this.loading = "";
    this.type = "";
  }

  get id() { return this._id; }
  set id(v) { this._id = String(v); }

  get className() { return this.classList.toString(); }
  set className(v) {
    this.classList._set.clear();
    String(v || "").split(/\s+/).filter(Boolean).forEach((c) => this.classList._set.add(c));
  }

  get textContent() {
    if (this.nodeType === 3) return this._textContent;
    if (this.children.length) return this.children.map((c) => c.textContent).join("");
    return this._textContent;
  }

  set textContent(v) {
    if (this.nodeType === 3) { this._textContent = String(v ?? ""); return; }
    this.children.forEach((c) => { c.parentNode = null; });
    this.children = [];
    this._textContent = String(v ?? "");
  }

  get innerHTML() { return this._innerHTML; }
  set innerHTML(v) {
    const value = String(v ?? "");
    this._innerHTML = value;
    if (this.ownerDocument && this.ownerDocument._innerHTMLLog) {
      this.ownerDocument._innerHTMLLog.push(value);
    }
    this.children.forEach((c) => { c.parentNode = null; });
    this.children = [];
    this._textContent = "";
  }

  appendChild(node) {
    if (typeof node === "string") node = createTextNode(node);
    if (!node) return node;
    if (node.parentNode) node.parentNode.removeChild(node);
    node.parentNode = this;
    node.ownerDocument = this.ownerDocument;
    this.children.push(node);
    return node;
  }

  append(...nodes) {
    nodes.forEach((n) => { if (n !== null && n !== undefined) this.appendChild(n); });
  }

  prepend(...nodes) {
    const list = nodes.filter((n) => n !== null && n !== undefined).map((n) =>
      typeof n === "string" ? createTextNode(n) : n
    );
    list.forEach((n) => { if (n.parentNode) n.parentNode.removeChild(n); n.parentNode = this; });
    this.children = list.concat(this.children);
  }

  replaceChildren(...nodes) {
    this.children.forEach((c) => { c.parentNode = null; });
    this.children = [];
    this._textContent = "";
    this._innerHTML = "";
    this.append(...nodes);
    return this;
  }

  insertBefore(node, ref) {
    if (typeof node === "string") node = createTextNode(node);
    if (node.parentNode) node.parentNode.removeChild(node);
    node.parentNode = this;
    node.ownerDocument = this.ownerDocument;
    const idx = ref ? this.children.indexOf(ref) : -1;
    if (idx === -1) this.children.push(node); else this.children.splice(idx, 0, node);
    return node;
  }

  insertAdjacentElement(position, el) {
    if (!this.parentNode) return null;
    if (position === "afterend") {
      const idx = this.parentNode.children.indexOf(this);
      this.parentNode.children.splice(idx + 1, 0, el);
      el.parentNode = this.parentNode;
    } else if (position === "beforeend") {
      this.appendChild(el);
    }
    return el;
  }

  removeChild(node) {
    const idx = this.children.indexOf(node);
    if (idx >= 0) { this.children.splice(idx, 1); node.parentNode = null; }
    return node;
  }

  remove() { if (this.parentNode) this.parentNode.removeChild(this); }

  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }

  removeEventListener(type, fn) {
    const arr = this.listeners.get(type);
    if (!arr) return;
    const idx = arr.indexOf(fn);
    if (idx >= 0) arr.splice(idx, 1);
  }

  dispatchEvent(event) {
    if (!event.target) event.target = this;
    if (!event.currentTarget) event.currentTarget = this;
    if (typeof event.preventDefault !== "function") event.preventDefault = () => {};
    if (typeof event.stopPropagation !== "function") event.stopPropagation = () => {};
    if (event.type === "click" && typeof this.onclick === "function") this.onclick.call(this, event);
    const arr = this.listeners.get(event.type) || [];
    arr.slice().forEach((fn) => fn.call(this, event));
    return true;
  }

  click() { return this.dispatchEvent({ type: "click", target: this }); }
  focus() { this.ownerDocument && (this.ownerDocument.activeElement = this); }
  blur() {}
  scrollTo() {}
  getBoundingClientRect() { return { top: 0, left: 0, width: 10, height: 10, bottom: 10, right: 10 }; }

  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "id") this.id = value;
    if (name === "class") this.className = value;
    if (name === "src") this.src = value;
    if (name === "href") this.href = value;
  }

  getAttribute(name) {
    if (Object.prototype.hasOwnProperty.call(this.attributes, name)) return this.attributes[name];
    if (name === "src") return this.src || null;
    if (name === "href") return this.href || null;
    if (name === "id") return this.id || null;
    if (name === "class") return this.className || null;
    return null;
  }

  matchesSelector(selector) {
    if (!selector) return false;
    if (selector.startsWith("#")) return this.id === selector.slice(1);
    if (selector.startsWith(".")) {
      return selector.slice(1).split(".").every((cls) => this.classList.contains(cls));
    }
    if (selector.startsWith("[data-id=")) {
      const val = selector.slice(9, -2).replace(/^"|"$/g, "");
      return String(this.dataset.id || "") === val;
    }
    return this.tagName === selector.toUpperCase();
  }

  querySelectorAll(selector) {
    const out = [];
    const walk = (node) => {
      for (const child of node.children || []) {
        if (child.nodeType === 1) {
          if (child.matchesSelector(selector)) out.push(child);
          walk(child);
        }
      }
    };
    walk(this);
    return out;
  }

  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }

  closest(selector) {
    let node = this;
    while (node) {
      if (node.nodeType === 1 && node.matchesSelector(selector)) return node;
      node = node.parentNode;
    }
    return null;
  }
}

function createTextNode(text) {
  return new FakeNode(null, text);
}

class FakeDocument extends FakeNode {
  constructor(env) {
    super("#document");
    this.nodeType = 9;
    this.ownerDocument = this;
    this._idMap = new Map();
    this._innerHTMLLog = env.innerHTMLLog;
    this._selectorCache = new Map();
    this.body = this._makeElement("body");
    this.documentElement = this._makeElement("html");
    this.documentElement.dataset = {};
    this.title = "DropMind";
    this.visibilityState = "visible";
    this.hidden = false;
    this.activeElement = { tagName: "BODY", blur() {} };
    this.body.parentNode = this;
    this.children = [this.body];
  }

  _makeElement(tag) {
    const el = new FakeNode(tag);
    el.ownerDocument = this;
    return el;
  }

  createElement(tag) { return this._makeElement(tag); }
  createTextNode(text) { const n = new FakeNode(null, text); n.ownerDocument = this; return n; }

  getElementById(id) {
    if (!this._idMap.has(id)) {
      const el = this._makeElement("div");
      el.id = id;
      if (id === "order") el.value = "recent";
      if (id === "clipboardSelect") el.value = "1";
      if (id === "search") el.value = "";
      if (id === "text") el.value = "";
      if (id === "imgOverlay") el.style.display = "none";
      this._idMap.set(id, el);
    }
    return this._idMap.get(id);
  }

  querySelector(selector) {
    if (selector === ".header-right") return null;
    if (selector === 'meta[name="theme-color"]') return null;
    if (!this._selectorCache.has(selector)) {
      this._selectorCache.set(selector, this._makeElement("div"));
    }
    return this._selectorCache.get(selector);
  }

  querySelectorAll(selector) {
    if (selector === ".message") return this.getElementById("messages").children;
    if (selector === ".message.selected") return [];
    if (selector === ".message.show-actions") return [];
    if (selector === "#clipboardMenu div") return this.getElementById("clipboardMenu").children;
    return [];
  }

}

class FakeImage {
  constructor() { this.src = ""; this.onload = null; }
}

let caseCounter = 0;

async function createEnv({
  search = "",
  clipboards = [{ id: 1, name: "main", count: 0 }],
  messages = [],
  pathname = "/",
  delayClipboards = false
} = {}) {
  const env = {
    search,
    pathname,
    clipboards,
    messages,
    requests: [],
    replaceStateCalls: [],
    openCalls: [],
    alerts: [],
    innerHTMLLog: [],
  };
  let resolveClipboards = null;
  let clipboardsDeferred = null;
  if (delayClipboards) {
    clipboardsDeferred = new Promise((resolve) => { resolveClipboards = resolve; });
    env.resolveClipboards = () => {
      if (resolveClipboards) {
        const fn = resolveClipboards;
        resolveClipboards = null;
        fn();
      }
    };
  }
  env.element = (id) => env.document.getElementById(id);

  const doc = new FakeDocument(env);
  env.document = doc;

  const localStorageData = new Map();
  const localStorage = {
    getItem: (k) => (localStorageData.has(k) ? localStorageData.get(k) : null),
    setItem: (k, v) => localStorageData.set(k, String(v)),
    removeItem: (k) => localStorageData.delete(k),
  };

  const windowObj = {
    DM_CONFIG: { API_TOKEN: "test-token" },
    location: { search, pathname, origin: "http://localhost" },
    matchMedia: () => ({ matches: true, addEventListener() {} }),
    addEventListener() {},
    removeEventListener() {},
    open: (url, target, features) => { env.openCalls.push({ url, target, features }); return null; },
  };

  const historyObj = {
    replaceState: (...args) => { env.replaceStateCalls.push(args); },
  };

  const fakeFetch = async (url, options = {}) => {
    const method = (options.method || "GET").toUpperCase();
    env.requests.push({ url, method, options });
    if (url.startsWith("/api/clipboards") && method === "GET") {
      if (clipboardsDeferred) await clipboardsDeferred;
      return { ok: true, status: 200, json: async () => env.clipboards };
    }
    if (url.startsWith("/api/messages") && method === "GET") {
      return { ok: true, status: 200, json: async () => env.messages };
    }
    if (url.startsWith("/api/messages") && method === "POST") {
      return { ok: true, status: 200, json: async () => ({ id: 999, text: "", filename: null, clipboard_id: 1, created_at: "", updated_at: "", pinned: 0 }) };
    }
    return { ok: true, status: 200, json: async () => ({ status: "ok" }) };
  };

  const FakeEvent = class {
    constructor(type, init = {}) {
      this.type = type;
      this.bubbles = Boolean(init.bubbles);
      this.isTrusted = init.isTrusted === undefined ? false : Boolean(init.isTrusted);
    }
    preventDefault() {}
    stopPropagation() {}
  };

  let timerSeq = 0;
  const fakeSetTimeout = (fn, delay = 0) => {
    timerSeq += 1;
    if (delay <= 300) {
      queueMicrotask(() => fn());
    }
    return timerSeq;
  };
  const fakeClearTimeout = () => {};

  globalThis.document = doc;
  globalThis.window = windowObj;
  globalThis.localStorage = localStorage;
  globalThis.history = historyObj;
  globalThis.navigator = { onLine: true };
  globalThis.fetch = fakeFetch;
  globalThis.Image = FakeImage;
  globalThis.Event = FakeEvent;
  globalThis.alert = (msg) => { env.alerts.push(String(msg)); };
  globalThis.confirm = () => true;
  globalThis.prompt = () => null;
  globalThis.setTimeout = fakeSetTimeout;
  globalThis.clearTimeout = fakeClearTimeout;
  globalThis.requestAnimationFrame = (fn) => fn();

  env.window = windowObj;
  env.history = historyObj;
  env.localStorage = localStorage;
  env.WindowEvent = FakeEvent;

  const appUrl = pathToFileURL(path.join(TEMP_FRONTEND_ROOT, "js/app/dropmind-app.js")).href +
    "?case=" + (++caseCounter) + "-" + Date.now();
  await import(appUrl);
  await settle(env);
  return env;
}

async function settle(env, predicate) {
  for (let i = 0; i < 80; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
    if (predicate && predicate()) {
      await new Promise((resolve) => setImmediate(resolve));
      return;
    }
    if (!predicate && i >= 8) return;
  }
}

function cardFor(env, index = 0) {
  return env.element("messages").children[index];
}

function allText(node) {
  return node.textContent;
}

function findElements(node, predicate, out = []) {
  for (const child of node.children || []) {
    if (child.nodeType === 1) {
      if (predicate(child)) out.push(child);
      findElements(child, predicate, out);
    }
  }
  return out;
}

function baseMessage(overrides = {}) {
  return {
    id: 1,
    title: null,
    text: "",
    filename: null,
    original_filename: null,
    clipboard_id: 1,
    created_at: "2026-01-01T00:00:00",
    updated_at: "2026-01-01T00:00:00",
    pinned: 0,
    file_size: null,
    ...overrides,
  };
}

test("M2 static checks: no dynamic innerHTML, no double decode/auto-send, index onchange removed", () => {
  const app = fs.readFileSync(path.join(FRONTEND_ROOT, "js/app/dropmind-app.js"), "utf8");
  const html = fs.readFileSync(path.join(FRONTEND_ROOT, "index.html"), "utf8");

  assert.equal(/decodeURIComponent/.test(app), false, "decodeURIComponent should be removed");
  assert.equal(/innerHTML\s*=\s*[^;"'`]*\$\{/.test(app), false, "dynamic template innerHTML found");
  assert.equal(/innerHTML\s*=\s*`[^`]*\$\{/.test(app), false, "dynamic template literal innerHTML found");
  assert.equal(/preview\.innerHTML\s*=\s*ICONS\.copy\s*\+/.test(app), false, "file preview innerHTML concatenation found");
  assert.equal(/window\.open\([^)]*"_blank"\s*\)/.test(app), false, "window.open without noopener/noreferrer");
  assert.equal(html.includes('onchange="load()"'), false, "inline onchange not removed");
  assert.ok(app.includes('openExternalUrl'), "safe URL opener missing");
  assert.ok(app.includes('parseHttpUrl'), "URL protocol validator missing");
  assert.ok(app.includes('m.original_filename'), "original_filename search missing");
  assert.ok(app.includes('"noopener,noreferrer"'), "noopener,noreferrer missing");
  assert.ok(app.includes("event.isTrusted"), "quick-paste must ignore synthetic input events");
});

test("M2.1 clipboard name XSS is rendered as text", async () => {
  const payload = '<img src=x onerror=alert(1)>';
  const env = await createEnv({
    clipboards: [{ id: 1, name: payload, count: 2 }],
    messages: [],
  });
  const menu = env.element("clipboardMenu");
  assert.equal(menu.children.length, 1);
  const item = menu.children[0];
  assert.ok(allText(item).includes(payload), "clipboard name should be literal text");
  assert.equal(findElements(item, (el) => el.tagName === "IMG" || el.tagName === "svg").length, 0,
    "no injected elements in clipboard item");
  assert.ok(env.element("clipboardBtn").textContent.includes(payload));
  assert.equal(env.innerHTMLLog.some((v) => v.includes(payload)), false,
    "payload must never be assigned through innerHTML");
});

test("M2.1 message text XSS is rendered as text", async () => {
  const payload = '<img src=x onerror=alert(2)><script>alert(3)</script>';
  const env = await createEnv({
    messages: [baseMessage({ id: 10, text: payload })],
  });
  const card = cardFor(env, 0);
  assert.ok(allText(card).includes(payload), "message text should be literal");
  assert.equal(findElements(card, (el) => el.tagName === "IMG" || el.tagName === "SCRIPT").length, 0);
  assert.equal(env.innerHTMLLog.some((v) => v.includes(payload)), false);
});

test("M2.1 filename XSS in file and image cards is rendered/encoded safely", async () => {
  const filePayload = '"><img src=x onerror=alert(4)>.pdf';
  const imagePayload = 'evil" onerror="alert(5).png';
  const env = await createEnv({
    messages: [
      baseMessage({ id: 11, filename: "uuid123.pdf", original_filename: filePayload, file_size: 2048, text: "<svg onload=alert(6)>" }),
      baseMessage({ id: 12, filename: imagePayload, original_filename: "image.png", text: "<b onmouseover=alert(7)>x</b>" }),
    ],
  });
  const fileCard = cardFor(env, 0);
  assert.ok(allText(fileCard).includes(filePayload), "original_filename literal text");
  assert.ok(allText(fileCard).includes("<svg onload=alert(6)>"), "file text literal");
  assert.equal(findElements(fileCard, (el) => el.tagName === "IMG" || el.tagName === "SVG").length, 0,
    "no injected HTML in file card");

  const imageCard = cardFor(env, 1);
  const imgs = findElements(imageCard, (el) => el.tagName === "IMG");
  assert.equal(imgs.length, 1);
  assert.ok(imgs[0].src.includes(encodeURIComponent(imagePayload)), "image filename encoded in src");
  assert.equal(imgs[0].getAttribute("onerror"), null, "no injected onerror attribute");
  assert.ok(allText(imageCard).includes("<b onmouseover=alert(7)>x</b>"), "image text literal");
  assert.equal(env.innerHTMLLog.some((v) => v.includes("onerror=alert") || v.includes("<svg onload")), false);
});

test("M2.1 location/map card values are text and not decoded/executed twice", async () => {
  const mapText = 'https://maps.apple.com/?name=%3Cimg%20src%3Dx%20onerror%3Dalert(8)%3E&ll=%3Csvg%20onload%3Dalert(9)%3E%3C%2Fsvg%3E\n---\n<img src=x onerror=alert(10)>';
  const env = await createEnv({
    messages: [baseMessage({ id: 13, text: mapText })],
  });
  const card = cardFor(env, 0);
  assert.ok(card.classList.contains("location"), "map card class preserved");
  const text = allText(card);
  assert.ok(text.includes('<img src=x onerror=alert(8)>'), "map name decoded once and literal");
  assert.ok(text.includes('<svg onload=alert(9)></svg>'), "coords literal");
  assert.ok(text.includes('<img src=x onerror=alert(10)>'), "description literal");
  assert.equal(findElements(card, (el) => el.tagName === "IMG").length, 0);
  assert.equal(env.innerHTMLLog.some((v) => v.includes("onerror=alert")), false);
});

test("M2.1 link card preserves http/https and rejects javascript:/data:", async () => {
  const payload = 'https://example.com/<img/src=x/onerror=alert(11)>';
  const env = await createEnv({
    messages: [
      baseMessage({ id: 14, text: payload }),
      baseMessage({ id: 15, text: "javascript:alert(12)" }),
      baseMessage({ id: 16, text: "data:text/html,<script>alert(13)</script>" }),
      baseMessage({ id: 17, text: "https://" }),
    ],
  });
  const linkCard = cardFor(env, 0);
  assert.ok(linkCard.classList.contains("link"), "valid https link card preserved");
  assert.ok(allText(linkCard).includes("example.com"));
  assert.ok(allText(linkCard).includes(payload), "link payload literal");
  assert.equal(findElements(linkCard, (el) => el.tagName === "IMG").length, 0);

  assert.equal(cardFor(env, 1).classList.contains("link"), false, "javascript: must not be a link card");
  assert.equal(cardFor(env, 2).classList.contains("link"), false, "data: must not be a link card");
  assert.equal(cardFor(env, 3).classList.contains("link"), false, "invalid URL must fallback to text");

  const openButton = findElements(linkCard, (el) => el.title === "Open link")[0];
  assert.ok(openButton, "open link button present");
  openButton.click();
  assert.equal(env.openCalls.length, 1);
  assert.equal(env.openCalls[0].target, "_blank");
  assert.equal(env.openCalls[0].features, "noopener,noreferrer");
  assert.ok(env.openCalls[0].url.startsWith("https://example.com/"));
});

test("M2.1 file preview local filename is rendered as text", async () => {
  const env = await createEnv({ messages: [] });
  const payload = '<img src=x onerror=alert(14)>.png';
  const fileInput = env.element("file");
  fileInput.dispatchEvent({
    type: "change",
    target: { files: [{ name: payload }] },
  });
  const preview = env.element("filePreview");
  assert.ok(allText(preview).includes(payload), "local file name literal");
  assert.equal(findElements(preview, (el) => el.tagName === "IMG").length, 0);
  assert.equal(env.innerHTMLLog.some((v) => v.includes(payload)), false);
});

test("M2.2 search matches original_filename, filename fallback and text", async () => {
  const env = await createEnv({
    messages: [
      baseMessage({ id: 21, filename: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf", original_filename: "Relazione finale 2026.pdf", file_size: 1000 }),
      baseMessage({ id: 22, filename: "legacy_vecchio nome.jpg", original_filename: null, file_size: 500 }),
      baseMessage({ id: 23, text: "nota di testo particolare" }),
    ],
  });
  assert.equal(env.element("messages").children.length, 3);

  const searchInput = env.element("search");
  const runSearch = async (value) => {
    searchInput.value = value;
    searchInput.dispatchEvent({ type: "input", target: searchInput });
    await settle(env, () => true);
    await new Promise((resolve) => setImmediate(resolve));
  };

  await runSearch("relazione");
  assert.equal(env.element("messages").children.length, 1, "search by original_filename");
  assert.ok(allText(cardFor(env, 0)).includes("Relazione finale 2026.pdf"));

  await runSearch("aaaaaaaa");
  assert.equal(env.element("messages").children.length, 1, "search by physical filename");

  await runSearch("vecchio");
  assert.equal(env.element("messages").children.length, 1, "legacy filename fallback search");

  await runSearch("particolare");
  assert.equal(env.element("messages").children.length, 1, "text search preserved");

  await runSearch("nessuno-xyz");
  assert.equal(env.element("messages").children.length, 0, "no match");
});

test("M2.3 shared text prefill decodes once, handles % & + Unicode URL and never auto-sends", async () => {
  const raw = "100% a&b=c+d e?f#g\n---\nhttps://example.com/path?a=1&b=2 città ✓";
  const encoded = encodeURIComponent(raw);
  const env = await createEnv({
    search: `?share=${encoded}`,
    messages: [],
  });
  const textInput = env.element("text");
  assert.equal(textInput.value, raw, "textarea exact value (single decode)");
  const postMessages = env.requests.filter((r) => r.method === "POST" && r.url.startsWith("/api/messages"));
  assert.equal(postMessages.length, 0, "no automatic send");
  assert.equal(env.replaceStateCalls.length, 1, "URL cleaned");
  assert.equal(env.replaceStateCalls[0][2], "/");

  // Manual Send still works and sends the prefilled content.
  env.element("sendBtn").click();
  await settle(env, () => env.requests.some((r) => r.method === "POST" && r.url === "/api/messages"));
  const manualPosts = env.requests.filter((r) => r.method === "POST" && r.url === "/api/messages");
  assert.equal(manualPosts.length, 1, "manual send sends exactly once");
  assert.equal(JSON.parse(manualPosts[0].options.body).text, raw);
});

test("M2.3 malformed percent and empty shared text do not throw or auto-send", async () => {
  const env = await createEnv({ search: "?share=100%25%20%ZZ", messages: [] });
  assert.equal(env.element("text").value, "100% %ZZ");
  assert.equal(env.requests.filter((r) => r.method === "POST").length, 0);

  const envEmpty = await createEnv({ search: "?share=", messages: [] });
  assert.equal(envEmpty.element("text").value, "");
  assert.equal(envEmpty.requests.filter((r) => r.method === "POST").length, 0);
  assert.equal(envEmpty.replaceStateCalls.length, 1);
});

test("M2.3 shared_file Android flow still triggers load without text prefill/send", async () => {
  const env = await createEnv({ search: "?shared_file=abc123.png", messages: [] });
  assert.equal(env.element("text").value, "");
  assert.equal(env.requests.filter((r) => r.method === "POST").length, 0);
  const msgGets = env.requests.filter((r) => r.method === "GET" && r.url.startsWith("/api/messages"));
  assert.ok(msgGets.length >= 2, "shared_file triggers extra load()");
  assert.equal(env.replaceStateCalls.length, 1);
  assert.equal(env.replaceStateCalls[0][2], "/");
});

test("M2.4 existing message rendering/actions preserved", async () => {
  const env = await createEnv({
    clipboards: [
      { id: 1, name: "main", count: 3 },
      { id: 2, name: "work", count: 1 },
    ],
    messages: [
      baseMessage({ id: 31, title: "Titolo", text: "Corpo del messaggio" }),
      baseMessage({ id: 32, text: "https://example.com/path" }),
      baseMessage({ id: 33, filename: "abc123.pdf", original_filename: "documento.pdf", file_size: 1048576 }),
      baseMessage({ id: 34, filename: "def456.png", original_filename: "foto.png", file_size: 2048, text: "didascalia" }),
    ],
  });
  assert.equal(env.element("clipboardSelect").value, "1");
  assert.equal(env.element("messages").children.length, 4);
  assert.ok(cardFor(env, 0).classList.contains("message"));
  assert.ok(allText(cardFor(env, 0)).includes("Titolo"));
  assert.ok(allText(cardFor(env, 0)).includes("Corpo del messaggio"));
  assert.ok(cardFor(env, 1).classList.contains("link"));
  assert.ok(cardFor(env, 2).classList.contains("message"));
  assert.ok(allText(cardFor(env, 2)).includes("documento.pdf"));
  assert.ok(cardFor(env, 3).classList.contains("image"));
  assert.ok(allText(cardFor(env, 3)).includes("didascalia"));
  assert.equal(findElements(cardFor(env, 2), (el) => el.title === "Download file").length, 1);
  assert.equal(findElements(cardFor(env, 0), (el) => el.title === "Pin").length, 1);
  assert.equal(findElements(cardFor(env, 0), (el) => el.title === "Delete message").length, 1);
});

test("B-01-1 prefill Share with synthetic input event never sends automatically", async () => {
  const env = await createEnv({
    search: "?share=contenuto%20condiviso",
    messages: [],
  });
  assert.equal(env.element("text").value, "contenuto condiviso");
  assert.equal(
    env.requests.filter((r) => r.method === "POST" && r.url.startsWith("/api/messages")).length,
    0,
    "synthetic prefill input must not trigger send()"
  );
});

test("B-01-2 Ctrl/Cmd+V immediately before Share prefill does not auto-send", async () => {
  const env = await createEnv({
    search: "?share=testo%20condiviso",
    messages: [],
    delayClipboards: true,
  });
  // During the initial await loadClipboards(), simulate a real Ctrl+V keydown
  // with focus outside the textarea, then resolve the pending load.
  env.document.activeElement = { tagName: "BODY", blur() {} };
  env.document.dispatchEvent({ type: "keydown", ctrlKey: true, key: "v" });
  env.resolveClipboards();
  await settle(env, () => env.element("text").value === "testo condiviso");
  assert.equal(env.element("text").value, "testo condiviso");
  assert.equal(
    env.requests.filter((r) => r.method === "POST" && r.url.startsWith("/api/messages")).length,
    0,
    "synthetic Share input must not be interpreted as quick-paste send"
  );
});

test("B-01-3 real trusted input event still triggers quick-paste send", async () => {
  const env = await createEnv({ messages: [] });
  env.document.activeElement = { tagName: "BODY", blur() {} };
  env.document.dispatchEvent({ type: "keydown", ctrlKey: true, key: "v" });
  const input = env.element("text");
  input.value = "incolla reale";
  input.dispatchEvent(new env.WindowEvent("input", { bubbles: true, isTrusted: true }));
  await settle(env, () => env.requests.some((r) => r.method === "POST" && r.url === "/api/messages"));
  const posts = env.requests.filter((r) => r.method === "POST" && r.url === "/api/messages");
  assert.equal(posts.length, 1, "trusted quick-paste input must still send once");
  assert.equal(JSON.parse(posts[0].options.body).text, "incolla reale");
  assert.equal(input.value, "");
});

test("B-01-4 autoGrow still works for synthetic Share input event", async () => {
  const env = await createEnv({
    search: "?share=testo%20lungo%20per%20autogrow",
    messages: [],
  });
  const input = env.element("text");
  assert.equal(input.value, "testo lungo per autogrow");
  assert.equal(input.style.height, "100px", "autoGrow listener must still receive synthetic input");
  assert.equal(env.requests.filter((r) => r.method === "POST").length, 0);
});

test("B-01-5 Send button continues to work normally", async () => {
  const env = await createEnv({ messages: [] });
  const input = env.element("text");
  input.value = "messaggio manuale";
  env.element("sendBtn").click();
  await settle(env, () => env.requests.some((r) => r.method === "POST" && r.url === "/api/messages"));
  const posts = env.requests.filter((r) => r.method === "POST" && r.url === "/api/messages");
  assert.equal(posts.length, 1);
  assert.equal(JSON.parse(posts[0].options.body).text, "messaggio manuale");
  assert.equal(input.value, "");
});

test("B-01-6 shared_file Android flow preserved", async () => {
  const env = await createEnv({ search: "?shared_file=abc123.png", messages: [] });
  assert.equal(env.element("text").value, "");
  assert.equal(env.requests.filter((r) => r.method === "POST").length, 0);
  const msgGets = env.requests.filter((r) => r.method === "GET" && r.url.startsWith("/api/messages"));
  assert.ok(msgGets.length >= 2, "shared_file still triggers load()");
  assert.equal(env.replaceStateCalls.length, 1);
  assert.equal(env.replaceStateCalls[0][2], "/");
});
