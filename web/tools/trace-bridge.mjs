#!/usr/bin/env node
// The trace bridge of the web simulator: one headless Chromium page on a built checkout, its
// worker spoken to through the harness's line protocol, on 127.0.0.1 only.
//
//   node web/tools/trace-bridge.mjs --web <dir with index.html and the built micropython.*>
//        [--gui-port N] [--usb-port N] [--no-sd] [--log <file>]
//
// Once up, one line on standard output: {"gui":P,"usb":Q,"http":R}. The device has a card
// as the unix simulator has one, unless --no-sd.
//
// The GUI port carries the JSON lines of the unix simulator's GUI channel (the trace launcher of
// the Specter DIY harness, tools/legacy_sim/trace_sim.py): screens and acknowledgements come
// out, commands go in; a GUI channel connects to it as it connects to the simulator. The USB port
// is a byte pipe to the firmware's USB VCP: what the host writes goes in as `usb-data`, what the
// firmware writes comes out of `usb-output`. Nothing listens anywhere but 127.0.0.1, and no port
// is fixed (0 = any free one).
//
// The page is the shipped page (index.html, site.js, runtime-worker.js). Two things are wrapped
// from the host side, in an init script: the worker's constructor, so every message it posts is
// copied to the host (trace-output, usb-output, log, abort); and its postMessage, so the start
// message says `trace`, which selects web/browser/runtime/trace-boot.py as the entry of
// MicroPython in place of boot.py. The harness's lines reach the worker through its own
// onmessage, as the page's messages do. Playwright comes from web/node_modules (npm ci in web/);
// the browser from `npx playwright install chromium`. Ends on SIGTERM or SIGINT, with the page.
import { createServer as httpServer } from 'node:http';
import { createServer as netServer } from 'node:net';
import { appendFileSync, readFileSync } from 'node:fs';
import { extname, join, normalize, resolve, sep } from 'node:path';
import { chromium } from 'playwright';

const argv = process.argv.slice(2);
const opt = (name, dflt) => { const i = argv.indexOf(`--${name}`); return i >= 0 ? argv[i + 1] : dflt; };
const web = resolve(opt('web', '.'));
const logPath = opt('log', null);
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript',
  '.css': 'text/css', '.wasm': 'application/wasm', '.data': 'application/octet-stream', '.json': 'application/json',
  '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon' };

const log = (dir, obj) => {
  if (!logPath) return;
  try { appendFileSync(logPath, JSON.stringify({ t: Date.now(), dir, ...obj }) + '\n'); } catch { /* a log is a log */ }
};
const listen = (server, port) => new Promise((ok, fail) => {
  server.once('error', fail);
  server.listen(port, '127.0.0.1', () => ok(server.address().port));
});

// The build as the page expects it: static files under --web, by their names.
const http = httpServer((req, res) => {
  let pathname;
  try { pathname = decodeURIComponent(new URL(req.url, 'http://localhost').pathname); } catch { res.writeHead(400); res.end(); return; }
  if (pathname.endsWith('/')) pathname += 'index.html';
  const file = normalize(join(web, pathname));
  if (!file.startsWith(web + sep)) { res.writeHead(403); res.end(); return; }
  let body;
  try { body = readFileSync(file); } catch { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'content-type': MIME[extname(file)] || 'application/octet-stream', 'cache-control': 'no-store' });
  res.end(body);
});

// The two ports of the harness: the GUI channel (lines of JSON) and the USB VCP (bytes).
// What the device said before the GUI channel attached is kept for it: its first screen
// is shown before the page says it runs.
let guiSocket = null;
let usbSocket = null;
const said = [];
const gui = netServer(socket => {
  guiSocket = socket;
  socket.setNoDelay(true);
  for (const bytes of said.splice(0)) socket.write(bytes);
  socket.on('data', chunk => toWorker({ type: 'trace-input', bytes: Array.from(chunk) }));
  socket.on('close', () => { if (guiSocket === socket) guiSocket = null; });
  socket.on('error', () => {});
});
const usb = netServer(socket => {
  usbSocket = socket;
  socket.setNoDelay(true);
  socket.on('data', chunk => toWorker({ type: 'usb-data', bytes: Array.from(chunk) }));
  socket.on('close', () => { if (usbSocket === socket) usbSocket = null; });
  socket.on('error', () => {});
});

let browser;
let page;
let workerHandle = null;
let dead = null;

const toWorker = msg => {
  if (!workerHandle || dead) return;
  workerHandle.evaluate(d => onmessage({ data: d }), msg).catch(error => log('error', { where: 'toWorker', message: String(error) }));
};

const fromWorker = data => {
  if (!data || typeof data.type !== 'string') return;
  if (data.type === 'trace-output') {
    log('device', { line: Buffer.from(data.bytes).toString('utf8') });
    const bytes = Uint8Array.from(data.bytes);
    if (guiSocket && !guiSocket.destroyed) guiSocket.write(bytes); else said.push(bytes);
  } else if (data.type === 'usb-output') {
    log('usb-out', { bytes: data.bytes.length });
    if (usbSocket && !usbSocket.destroyed) usbSocket.write(Uint8Array.from(data.bytes));
  } else if (data.type === 'log' || data.type === 'debug') {
    log('worker', { message: String(data.message).slice(0, 4000) });
  } else if (data.type === 'abort' || data.type === 'operation-error') {
    dead = data.type;
    log('abort', data);
    for (const socket of [guiSocket, usbSocket]) if (socket && !socket.destroyed) socket.destroy();
  }
};

const shutdown = async code => {
  try { if (browser) await browser.close(); } catch { /* already gone */ }
  for (const server of [gui, usb, http]) server.close();
  process.exit(code);
};
process.on('SIGTERM', () => shutdown(0));
process.on('SIGINT', () => shutdown(0));

const httpPort = await listen(http, 0);
const guiPort = await listen(gui, Number(opt('gui-port', '0')));
const usbPort = await listen(usb, Number(opt('usb-port', '0')));

browser = await chromium.launch({ headless: true });
const context = await browser.newContext();
page = await context.newPage();
await page.exposeFunction('__traceOut', text => fromWorker(JSON.parse(text)));
await page.addInitScript(noSd => {
  const NativeWorker = window.Worker;
  window.Worker = new Proxy(NativeWorker, {
    construct(target, args) {
      const worker = new target(...args);
      worker.addEventListener('message', event => {
        const data = event.data;
        if (!data || typeof data.type !== 'string') return;
        if (window.__traceOut) window.__traceOut(JSON.stringify(data, (k, v) => (v instanceof Uint8Array ? Array.from(v) : v)));
      });
      const post = worker.postMessage.bind(worker);
      worker.postMessage = (data, ...rest) => {
        // the trace console's entry, in place of boot.py: the only message changed; and the
        // card the unix simulator always has, unless the bridge was started without one
        if (data && data.type === 'start' && !('trace' in data)) {
          data.trace = true;
          if (!noSd) data.sdInserted = true;
        }
        return post(data, ...rest);
      };
      return worker;
    },
  });
}, argv.includes('--no-sd'));
const workerReady = page.waitForEvent('worker', { timeout: 120000 }).then(w => { workerHandle = w; });
await page.goto(`http://127.0.0.1:${httpPort}/`, { waitUntil: 'domcontentloaded' });
await workerReady;
// the page says so when the worker runs; the trace console's first line is already on its way
await page.locator('#st').getByText('Running locally').waitFor({ timeout: 120000 });
log('bridge', { up: true, gui: guiPort, usb: usbPort, http: httpPort });
process.stdout.write(JSON.stringify({ gui: guiPort, usb: usbPort, http: httpPort }) + '\n');

// Keep the process on its event loop while the page lives; a dead page ends the bridge.
const watch = setInterval(() => {
  if (dead || page.isClosed()) { clearInterval(watch); shutdown(dead ? 1 : 0); }
}, 500);
watch.unref();
