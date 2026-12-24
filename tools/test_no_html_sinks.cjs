// node tools/test_no_html_sinks.cjs — the picker's own JS must never turn text into markup.
// Outside text (chat, bridge replies, URLs) is shown with textContent / DOM APIs only (SECURITY.md, issue #145).
const fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..');
const files = ['index.html', 'picker.js', 'export_ui.js', 'live_ui.js', 'apply_ui.js', 'chat.js', 'chat_logic.js', 'cosmetics.js', 'app3d.js'];
const BANNED = /\b(?:innerHTML|insertAdjacentHTML|outerHTML|document\s*\.\s*write(?:ln)?|createContextualFragment|srcdoc)\b|\beval\s*\(|\bnew\s+Function\s*\(/;
let bad = 0;
for (const f of files) {
  let text = fs.readFileSync(path.join(root, f), 'utf8');
  text.split('\n').forEach((line, i) => {
    if (line.length > 5000) return;   // app3d.js embeds the models as huge base64 lines: no code there
    const m = BANNED.exec(line);
    if (m) { bad++; console.error(`${f}:${i + 1}: ${m[0]} is not allowed: ${line.trim().slice(0, 100)}`); }
  });
}
if (bad) { console.error(`${bad} HTML sink(s) found. Use textContent / createElement.`); process.exit(1); }
console.log('no HTML sinks in the picker JS');
