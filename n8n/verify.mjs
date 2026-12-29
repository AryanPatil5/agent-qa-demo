#!/usr/bin/env node
// Static sanity checks for lead-intake-qualify.json (no n8n required).
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const file = process.argv[2] || join(here, 'lead-intake-qualify.json');
const wf = JSON.parse(readFileSync(file, 'utf8'));

const errors = [];
const warnings = [];
const check = (cond, msg) => { if (!cond) errors.push(msg); };

check(typeof wf.name === 'string' && wf.name.length > 0, 'workflow.name missing');
check(Array.isArray(wf.nodes) && wf.nodes.length > 0, 'workflow.nodes missing/empty');
check(wf.connections && typeof wf.connections === 'object', 'workflow.connections missing');

const names = new Set();
const ids = new Set();
for (const n of wf.nodes) {
  check(n && typeof n.name === 'string', 'node without name');
  check(!names.has(n.name), `duplicate node name: ${n.name}`);
  names.add(n.name);
  check(typeof n.id === 'string' && n.id.length > 0, `node missing id: ${n.name}`);
  check(!ids.has(n.id), `duplicate node id: ${n.id}`);
  ids.add(n.id);
  check(typeof n.type === 'string', `node missing type: ${n.name}`);
  check(typeof n.typeVersion === 'number', `node missing typeVersion: ${n.name}`);
  if (n.type === 'n8n-nodes-base.code') {
    check(typeof n.parameters?.jsCode === 'string' && n.parameters.jsCode.length > 0, `code node empty: ${n.name}`);
  }
  if (n.type === 'n8n-nodes-base.respondToWebhook') {
    check(n.parameters?.respondWith === 'firstIncomingItem', `respond node expects firstIncomingItem: ${n.name}`);
  }
}

const wired = new Set();
for (const [src, conn] of Object.entries(wf.connections)) {
  check(names.has(src), `connection source not found: ${src}`);
  for (const [kind, branches] of Object.entries(conn)) {
    check(Array.isArray(branches), `connection branches malformed: ${src}.${kind}`);
    for (const branch of branches || []) {
      for (const c of branch || []) {
        check(names.has(c.node), `connection target not found: ${src} -> ${c.node}`);
        wired.add(c.node);
      }
    }
  }
}

const webhooks = wf.nodes.filter((n) => n.type === 'n8n-nodes-base.webhook');
check(webhooks.length === 1, `expected exactly 1 webhook node, got ${webhooks.length}`);
const responders = wf.nodes.filter((n) => n.type === 'n8n-nodes-base.respondToWebhook');
check(responders.length >= 1, 'no respondToWebhook node');

const unreachable = wf.nodes.filter((n) => n.type !== 'n8n-nodes-base.webhook' && !wired.has(n.name));
check(unreachable.length === 0, `unreachable nodes: ${unreachable.map((n) => n.name).join(', ')}`);

for (const n of wf.nodes) {
  if (n.type === 'n8n-nodes-base.httpRequest') {
    if (n.onError !== 'continueRegularOutput') {
      warnings.push(`HTTP node "${n.name}" is not set to continue on error`);
    }
  }
}

if (warnings.length) {
  for (const w of warnings) console.log(`WARN  ${w}`);
}
if (errors.length) {
  for (const e of errors) console.log(`FAIL  ${e}`);
  console.log(`\n${errors.length} error(s) in ${wf.nodes?.length || 0} nodes`);
  process.exit(1);
}
console.log(`OK  ${wf.nodes.length} nodes, ${names.size} unique names, all connections resolve, ${responders.length} response nodes`);
