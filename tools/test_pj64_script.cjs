// node tools/test_pj64_script.cjs — runs mods/project64/tunic-bridge.js against a fake Project64.
const assert = require('assert');
const fs = require('fs'), path = require('path'), vm = require('vm');
const source = fs.readFileSync(path.join(__dirname, '..', 'mods', 'project64', 'tunic-bridge.js'), 'utf8');

const BASE = 0x800F8128;
const VANILLA = [30, 105, 27, 100, 20, 0, 0, 60, 100];
const OOT12 = { id: 'ZL', countryCode: 'E', version: 2 };
const MARK = [0x06, 0x02, 0x59, 0x18, 0x06, 0x02, 0x5a, 0x60];   // what follows the tunics in a loaded game

function project64() {
  const ram = {};
  const p = { sockets: [], timeouts: [], logs: [], writes: 0 };
  p.loadGame = () => {   // also what a reset ends with
    VANILLA.forEach((b, i) => { ram[BASE + i] = b; });
    MARK.forEach((b, i) => { ram[BASE + 20 + i] = b; });
  };
  p.boot = () => VANILLA.concat(Array(19).fill(0)).forEach((_, i) => { ram[BASE + i] = 0x5a; });   // booting
  p.table = () => VANILLA.map((_, i) => ram[BASE + i]);
  p.loadGame();
  function Socket() {
    this.listeners = {};
    this.on = (name, f) => { this.listeners[name] = f; };
    this.connect = (port, host) => { this.to = host + ':' + port; };
    this.close = () => { this.closed = true; };
    p.sockets.push(this);
  }
  p.pj64 = { romInfo: OOT12 };
  vm.runInNewContext(source, {
    Socket, pj64: p.pj64,
    mem: { u8: new Proxy(ram, { set(t, k, v) { p.writes++; t[k] = v; return true; } }) },
    script: { keepalive() {} },
    console: { log: (m) => p.logs.push(m) },
    setInterval: (f) => { p.tick = f; },
    setTimeout: (f) => { p.timeouts.push(f); },
  });
  p.socket = () => p.sockets[p.sockets.length - 1];
  p.emit = (name, ...args) => p.socket().listeners[name](...args);
  p.send = (text) => p.emit('data', Buffer.from(text));
  return p;
}

// connects to the bridge, writes each tunic at its own address
let p = project64();
assert.strictEqual(p.socket().to, '127.0.0.1:8815');
p.emit('connect');
p.send('set kokiri d01818\nset goron ffd000\nset zora e040e0\n');
assert.deepStrictEqual(p.table(), [0xd0, 0x18, 0x18, 0xff, 0xd0, 0x00, 0xe0, 0x40, 0xe0]);
assert.strictEqual(Object.keys(p.table()).length, 9);

// a line split over two packets
p.send('set go');
assert.strictEqual(p.table()[3], 0xff);
p.send('ron 010203\n');
assert.deepStrictEqual(p.table().slice(3, 6), [1, 2, 3]);

// nothing else is written when the colors are already there
let before = p.writes;
p.tick();
assert.strictEqual(p.writes, before);

// a game reset brings the game's colors back; the next tick puts ours again
p.loadGame();
p.tick();
assert.deepStrictEqual(p.table(), [0xd0, 0x18, 0x18, 1, 2, 3, 0xe0, 0x40, 0xe0]);

// while the game boots after a reset, the console checksums this memory: nothing is written until the game is back
p.boot();
before = p.writes;
p.tick();
p.send('set goron 010203\n');
assert.strictEqual(p.writes, before);
p.loadGame();
p.tick();
assert.deepStrictEqual(p.table(), [0xd0, 0x18, 0x18, 1, 2, 3, 0xe0, 0x40, 0xe0]);

// restore writes once, then leaves the tunic alone
p.send('restore kokiri 1e691b\nrestore goron 641400\nrestore zora 003c64\n');
assert.deepStrictEqual(p.table(), VANILLA);
p.send('set zora 111111\n');
before = p.writes;
p.tick();
assert.strictEqual(p.writes, before);

// junk is ignored
p.send('set boots ffffff\nset kokiri zzzzzz\nhello\n');
assert.strictEqual(p.writes, before);

// another ROM (or none): nothing is written, and it says so once
for (const rom of [{ id: 'ZL', countryCode: 'E', version: 0 }, { id: 'ZL', countryCode: 'P', version: 2 }, { id: 'SM', countryCode: 'E', version: 0 }, null]) {
  p = project64();
  p.pj64.romInfo = rom;
  p.send('set kokiri 000000\n');
  p.tick();
  p.tick();
  assert.strictEqual(p.writes, 0, JSON.stringify(rom));
  assert.strictEqual(p.logs.filter((m) => m.includes('not Ocarina')).length, rom ? 1 : 0);
}
// while a ROM is being opened or closed Project64 4.0 reports an empty ROM, not none: that is not "another game"
p = project64();
p.pj64.romInfo = { id: '', countryCode: '', version: 0, name: '' };
p.send('set kokiri 000000\n');
p.tick();
assert.strictEqual(p.writes, 0);
assert.strictEqual(p.logs.filter((m) => m.includes('not Ocarina')).length, 0);
p.pj64.romInfo = OOT12;
p.tick();
assert.deepStrictEqual(p.table().slice(0, 3), [0, 0, 0]);

// ...and the color waits for the right game
p = project64();
p.pj64.romInfo = null;
p.send('set kokiri 000000\n');
p.pj64.romInfo = OOT12;
p.tick();
assert.deepStrictEqual(p.table().slice(0, 3), [0, 0, 0]);

// the bridge goes away: the error closes the socket, then one retry with a new socket; the colors stay meanwhile
p = project64();
p.emit('connect');
p.send('set kokiri 000000\n');
const first = p.socket();
p.emit('error', 'recv() error');
assert.ok(first.closed, 'an error closes the socket');
p.emit('close');
p.emit('close');
assert.strictEqual(p.timeouts.length, 1, 'one retry per lost connection');
p.loadGame();
p.tick();
assert.deepStrictEqual(p.table().slice(0, 3), [0, 0, 0]);
p.timeouts.pop()();
assert.strictEqual(p.sockets.length, 2);
assert.strictEqual(p.socket().to, '127.0.0.1:8815');
first.listeners.close();                     // a late event from the old socket
assert.strictEqual(p.timeouts.length, 0);
p.send('set kokiri 222222\n');
assert.deepStrictEqual(p.table().slice(0, 3), [0x22, 0x22, 0x22]);

console.log('PJ64 script: all tests passed');
