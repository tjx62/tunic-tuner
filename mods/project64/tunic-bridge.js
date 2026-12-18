// Tunic Tuner live bridge, Project64 side. For Project64 4.x and Ocarina of Time NTSC-U 1.2.
//
// Copy this file into Project64's Scripts folder, then run it from Debugger > Scripts (README, "Live update in
// Project64"). It connects to the bridge (start the Tunic Bridge app; the script uses its "Project64 port" setting, 8815 by default; or
// python tools/live_bridge.py) and writes the tunic colors it is sent into
// the game's memory. Nothing is written unless the loaded ROM is Ocarina of Time NTSC-U 1.2.
//
// Lines from the bridge (bridge/outputs.py, class Pj64):
//   set <kokiri|goron|zora> <rrggbb>      write the color and keep it there (a game reset brings the old one back)
//   restore <kokiri|goron|zora> <rrggbb>  write the game's own color once, then leave that tunic alone
//
// Project64 runs scripts with Duktape: keep this ES5.

var HOST = '127.0.0.1';
var PORT = 8815;          // the bridge's --pj64-port
var RETRY_MS = 1000;      // between connection attempts
var APPLY_MS = 100;       // how often kept colors are checked

var BASE = 0x800F8128;    // 3 bytes R,G,B per tunic. PJ64 addresses are the N64's own: no word swapping
var TUNICS = ['kokiri', 'goron', 'zora'];

// The first bytes of the game's table of boot models, 20 bytes after the tunics. They are only there once the game
// is loaded. While it boots (also after a reset) other data sits here, which the console's boot code checksums:
// writing then leaves a black screen.
var MARK = BASE + 20;
var MARK_BYTES = [0x06, 0x02, 0x59, 0x18, 0x06, 0x02, 0x5A, 0x60];

function tableLoaded() {
    for (var i = 0; i < MARK_BYTES.length; i++) {
        if (mem.u8[MARK + i] !== MARK_BYTES[i]) {
            return false;
        }
    }
    return true;
}

var wanted = {};          // tunic -> { rgb: [r, g, b], keep: true|false }
var socket = null;
var connected = false;
var wrongGame = false;    // already said so

function rightGame() {
    var rom = pj64.romInfo;   // null when no ROM is loaded
    if (!rom || (!rom.id && !rom.name)) {   // blank while a ROM is being opened or closed
        wrongGame = false;
        return false;
    }
    var ok = rom.id === 'ZL' && rom.countryCode === 'E' && rom.version === 2;
    if (!ok && !wrongGame) {
        console.log('Tunic bridge: this ROM is not Ocarina of Time NTSC-U 1.2, so nothing is written.');
    }
    wrongGame = !ok;
    return ok;
}

function apply() {
    try {
        if (!rightGame() || !tableLoaded()) {
            return;
        }
        TUNICS.forEach(function (tunic, n) {
            var color = wanted[tunic];
            if (!color) {
                return;
            }
            for (var i = 0; i < 3; i++) {
                var address = BASE + n * 3 + i;
                if (mem.u8[address] !== color.rgb[i]) {
                    mem.u8[address] = color.rgb[i];
                }
            }
            if (!color.keep) {
                delete wanted[tunic];
            }
        });
    } catch (e) {
        // memory is not there yet (the game is starting or closing): the next tick tries again
    }
}

function handleLine(line) {
    var m = /^(set|restore) (kokiri|goron|zora) ([0-9a-f]{6})\r?$/.exec(line);
    if (!m) {
        return;
    }
    var value = parseInt(m[3], 16);
    wanted[m[2]] = { rgb: [(value >> 16) & 255, (value >> 8) & 255, value & 255], keep: m[1] === 'set' };
}

function connect() {
    var s = new Socket();
    var buffer = '';
    socket = s;

    s.on('connect', function () {
        connected = true;
        console.log('Tunic bridge: connected to ' + HOST + ':' + PORT);
    });
    s.on('data', function (data) {
        var lines = (buffer + data.toString()).split('\n');
        buffer = lines.pop();     // the rest of an unfinished line
        lines.forEach(handleLine);
        apply();
    });
    // Without an 'error' listener Project64 throws. It does not always close the socket after an error
    // (a reset connection keeps failing), so close it here.
    s.on('error', function () {
        s.close();
    });
    s.on('close', function () {
        if (s !== socket) {
            return;
        }
        socket = null;
        if (connected) {
            console.log('Tunic bridge: connection lost, waiting for the bridge');
        }
        connected = false;
        setTimeout(connect, RETRY_MS);
    });

    s.connect(PORT, HOST);
}

script.keepalive(true);
setInterval(apply, APPLY_MS);
console.log('Tunic bridge: looking for the bridge on ' + HOST + ':' + PORT);
connect();
