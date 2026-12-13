// Test only, for tools/pj64_live_check.py: lets the harness press controller buttons and read/write game memory
// without touching the keyboard or the window focus. Runs inside Project64 4.x next to tunic-bridge.js.
// Lines from the harness: "<id> pad <buttons hex> <reads>" | "<id> peek <addr hex> <len>" |
// "<id> poke <addr hex> <hex bytes>" | "<id> info". Each gets one "<id> <answer>" line back. ES5 (Duktape).

var PORT = 8816;
var pads = 0;          // controller reads left with `buttons` held
var buttons = 0;
var socket = null;

function hex2(n) { return (n < 16 ? '0' : '') + n.toString(16); }

events.onpifread(function () {
    if (pads <= 0) {
        return;
    }
    // controller 1's "read buttons" block: FF 01 04 01 bb bb xx yy
    if (mem.u32[PIF_RAM_START] === 0xFF010401) {
        mem.u32[PIF_RAM_START + 4] = (buttons * 0x10000) >>> 0;
        pads--;
    }
});

function handle(line) {
    var p = line.replace(/\r$/, '').split(' ');
    var id = p[0], cmd = p[1], out = 'ok';
    try {
        if (cmd === 'pad') {
            buttons = parseInt(p[2], 16);
            pads = parseInt(p[3], 10);
        } else if (cmd === 'peek') {
            var a = parseInt(p[2], 16), n = parseInt(p[3], 10);
            out = '';
            for (var i = 0; i < n; i++) {
                out += hex2(mem.u8[a + i]);
            }
        } else if (cmd === 'poke') {
            var b = parseInt(p[2], 16);
            for (var j = 0; j * 2 < p[3].length; j++) {
                mem.u8[b + j] = parseInt(p[3].substr(j * 2, 2), 16);
            }
        } else if (cmd === 'info') {
            var rom = pj64.romInfo;
            out = rom ? rom.id + ' ' + rom.countryCode + ' ' + rom.version : 'none';
        }
    } catch (e) {
        out = 'error ' + e;
    }
    socket.write(id + ' ' + out + '\n');
}

function connect() {
    var s = new Socket();
    var buffer = '';
    socket = s;
    s.on('data', function (data) {
        var lines = (buffer + data.toString()).split('\n');
        buffer = lines.pop();
        lines.forEach(handle);
    });
    s.on('error', function () { s.close(); });
    s.on('close', function () {
        if (s === socket) {
            socket = null;
            setTimeout(connect, 500);
        }
    });
    s.connect(PORT, '127.0.0.1');
}

script.keepalive(true);
console.log('PJ64 test driver: started');
connect();
