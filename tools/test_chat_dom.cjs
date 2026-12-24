// node tools/test_chat_dom.cjs — chat text from the bridge/Twitch is shown as plain text, never as markup.
// Runs the real chat.js against a small fake DOM, feeds it a hostile chat entry through the same /chat/recent
// poll the page uses, and checks that the text shows literally and no <img>/<script> element is ever created.
const assert = require('assert'), fs = require('fs'), path = require('path'), vm = require('vm');
const read = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');

let created = [];
class El {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase(); this.children = []; this._text = ''; this.style = {}; this.dataset = {};
    this.attrs = {}; this.listeners = {}; this.hidden = false; this.disabled = false; this.checked = false; this.value = '';
    this.className = ''; this.name = ''; this.id = '';
    this.classList = { add() {}, remove() {}, toggle() {}, contains() { return false; } };
    this.elements = new Proxy({}, { get: (t, k) => (k in t ? t[k] : (t[k] = new El('input'))) });
    created.push(this);
  }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.children = []; this._text = String(v); }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  querySelectorAll() { return []; }
  querySelector() { return new El('span'); }
  closest() { return null; }
  focus() {}
  set innerHTML(v) { throw new Error('innerHTML is never allowed'); }
  set outerHTML(v) { throw new Error('outerHTML is never allowed'); }
  insertAdjacentHTML() { throw new Error('insertAdjacentHTML is never allowed'); }
}
let byId = {};
const document = {
  getElementById: (id) => byId[id] || (byId[id] = Object.assign(new El('div'), { id })),
  createElement: (t) => new El(t),
  createTextNode: (t) => Object.assign(new El('#text'), { _text: String(t) }),
  write() { throw new Error('document.write is never allowed'); },
};

const XSS_USER = '<img src=x onerror=alert(1)>';
const XSS_TEXT = '<script>alert(document.cookie)</script><img src=x onerror=alert(2)>!tunic red';
const reply = (body) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
let requested = [];
const fetch = (url) => {
  requested.push(String(url));
  if (/\/twitch\/status/.test(url)) return reply({ signed_in: true, login: XSS_USER, channel: XSS_USER, connected: true, running: true, last_error: XSS_TEXT, pending: null });
  if (/\/chat\/recent/.test(url)) return reply({ recent: [
    { time: 1, user: XSS_USER, display_name: XSS_USER, text: XSS_TEXT, result: 'set', colors: { kokiri: 'ff0000' }, reply: 'sent' },
    { time: 2, user: 'x', display_name: XSS_USER, text: XSS_TEXT, result: 'refused', reason: XSS_TEXT, colors: {} }] });
  return reply({ enabled: true, prefix: XSS_TEXT, mode: 'per-tunic', default_tunic: 'zora', mods_only: false, reset_mods_only: true,
    user_cooldown: 30, global_cooldown: 5, max_per_minute: 20, reward_names: [], redemption_rewards: [] });
};

function load(hostname) {
  created = []; byId = {}; requested = [];
  const sandbox = { document, fetch, window: { location: { protocol: 'https:', hostname }, addEventListener() {} }, location: { protocol: 'https:', hostname },
    setTimeout, clearTimeout, requestAnimationFrame: () => 0, cancelAnimationFrame() {}, Date, JSON, Promise, Array, String, Object, Math, console, Error, Number, RegExp, Proxy };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(read('chat_logic.js'), sandbox);
  sandbox.window.TunicChat = sandbox.TunicChat;
  vm.runInContext(read('chat.js'), sandbox);

  byId.liveUrl.value = 'http://127.0.0.1:8814';
  byId.liveOn.checked = true;
  byId.liveOn.listeners.change.forEach((f) => f());

}

// case 1: the local picker (loopback host): full panel, text stays text
load('localhost');
setTimeout(() => {
  const ul = byId.chatLog;
  assert.strictEqual(ul.children.length, 2, 'the two chat entries are listed');
  const all = ul.textContent;
  assert.ok(all.includes(XSS_USER), 'the username shows as literal text');
  assert.ok(all.includes('<script>alert(document.cookie)</script>'), 'the message shows as literal text');
  const bad = created.filter((e) => /^(IMG|SCRIPT|IFRAME|OBJECT|EMBED|LINK|STYLE)$/.test(e.tagName));
  assert.deepStrictEqual(bad.map((e) => e.tagName), [], 'no element was made from chat text');
  // every created element is plain (li/b/span/div/label/input/a), and none holds markup as a child tag
  const tags = new Set(created.map((e) => e.tagName));
  for (const t of tags) assert.ok(['DIV', 'LI', 'B', 'SPAN', 'LABEL', 'INPUT', '#TEXT', 'A'].includes(t), 'unexpected element ' + t);
  // the status panel and the hype/config text also stay text
  assert.ok(byId.chatWho.textContent.includes(XSS_USER));
  assert.ok(byId.chatErr.textContent === '' || !byId.chatErr.textContent.includes('<') || byId.chatErr.children.length === 0);
  assert.ok(requested.some((u) => /\/chat\/recent/.test(u)), 'local picker polls the chat routes');
  hosted();
}, 300);

// case 2: the hosted page (not loopback): no /twitch/ or /chat/ request, a hint line, hostile text still inert
function hosted() {
  load('tunic-tuner.github.io');
  byId.liveUrl.value = 'http://127.0.0.1:8814';
  byId.liveOn.checked = true;
  byId.liveOn.listeners.change.forEach((f) => f());
  setTimeout(() => {
    assert.deepStrictEqual(requested.filter((u) => /\/(twitch|chat)\//.test(u)), [], 'hosted page makes no Twitch/chat request');
    assert.ok(/works from the local picker/.test(byId.chatState.textContent), 'hosted page shows the local-picker line');
    assert.strictEqual(byId.chatLog.children.length, 0, 'no chat entries are listed on the hosted page');
    const bad = created.filter((e) => /^(IMG|SCRIPT|IFRAME|OBJECT|EMBED|LINK|STYLE)$/.test(e.tagName));
    assert.deepStrictEqual(bad.map((e) => e.tagName), [], 'no markup element on the hosted page');
    console.log('chat dom tests passed');
    process.exit(0);
  }, 300);
}
