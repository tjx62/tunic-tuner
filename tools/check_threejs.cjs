#!/usr/bin/env node
// Weekly check of the vendored three.js revision (standard library only).
// Prints vendored vs latest release and any OSV advisories for the vendored version.
// Exit 1 only if OSV lists an advisory for the vendored version; being behind is a warning.
// Exit 2 on a network/parse failure (so a broken check is not mistaken for a pass).
'use strict';
const fs = require('fs');
const https = require('https');
const path = require('path');

const FILE = path.join(__dirname, '..', 'vendor', 'three.module.js');

function request(method, host, urlPath, headers, body) {
  return new Promise((resolve, reject) => {
    const req = https.request({ method, host, path: urlPath, timeout: 20000,
      headers: Object.assign({ 'User-Agent': 'tunic-tuner-threejs-check' }, headers) }, (res) => {
      let data = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { data += c; });
      res.on('end', () => {
        if (res.statusCode < 200 || res.statusCode >= 300) {
          return reject(new Error(`${host}${urlPath} answered HTTP ${res.statusCode}: ${data.slice(0, 200)}`));
        }
        try { resolve(JSON.parse(data)); } catch (e) { reject(new Error(`${host}${urlPath} sent invalid JSON`)); }
      });
    });
    req.on('timeout', () => req.destroy(new Error('timed out')));
    req.on('error', (e) => reject(new Error(`Could not reach ${host}: ${e.message}`)));
    if (body) req.write(body);
    req.end();
  });
}

async function main() {
  const m = /const REVISION = '(\d+)'/.exec(fs.readFileSync(FILE, 'utf8'));
  if (!m) throw new Error(`REVISION not found in ${FILE}`);
  const current = parseInt(m[1], 10);

  const gh = { Accept: 'application/vnd.github+json' };
  if (process.env.GITHUB_TOKEN) gh.Authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
  const release = await request('GET', 'api.github.com', '/repos/mrdoob/three.js/releases/latest', gh);
  const lm = /(\d+)/.exec(release.tag_name || '');
  if (!lm) throw new Error(`Unexpected latest tag: ${release.tag_name}`);
  const latest = parseInt(lm[1], 10);

  const query = JSON.stringify({ package: { name: 'three', ecosystem: 'npm' }, version: `0.${current}.0` });
  const osv = await request('POST', 'api.osv.dev', '/v1/query',
    { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(query) }, query);
  const vulns = osv.vulns || [];

  console.log(`Vendored three.js: r${current}`);
  console.log(`Latest release:    r${latest} (${release.tag_name})`);
  if (vulns.length) {
    console.log(`OSV advisories affecting 0.${current}.0:`);
    for (const v of vulns) console.log(`  ${v.id}: ${v.summary || '(no summary)'}`);
  } else {
    console.log(`OSV advisories affecting 0.${current}.0: none`);
  }

  if (latest > current) {
    console.log(`::warning title=three.js is behind::vendor/three.module.js is r${current}; latest is r${latest}.`);
  }
  if (vulns.length) {
    console.log(`::error title=three.js advisory::${vulns.map((v) => v.id).join(', ')} affect r${current}.`);
    process.exit(1);
  }
}

main().catch((e) => {
  console.error(`::error title=three.js check failed::${e.message}`);
  process.exit(2);
});
