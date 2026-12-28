// Starts the FastAPI app and reads its MCP server with the same McpToolSource the AI Connect chat uses.

import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { McpToolSource } from '@tensorpass/aiconnect';

const root = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const isWindows = process.platform === 'win32';
const venvPython = join(root, '.venv', isWindows ? 'Scripts' : 'bin', isWindows ? 'python.exe' : 'python');
const python = process.env.PYTHON || (existsSync(venvPython) ? venvPython : 'python');
const port = 8000 + Math.floor(Math.random() * 900) + 7;
const base = `http://127.0.0.1:${port}`;
const url = `${base}/mcp`;

let server;
let dataDir;

async function waitForHealth(timeoutMs = 20000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    if (server.exitCode !== null) throw new Error(`uvicorn exited with code ${server.exitCode}`);
    try {
      const response = await fetch(`${base}/healthz`);
      if (response.ok) return;
    } catch {
      // Not listening yet.
    }
    await new Promise((resolveWait) => setTimeout(resolveWait, 150));
  }
  throw new Error('uvicorn did not become healthy in time');
}

before(async () => {
  dataDir = await mkdtemp(join(tmpdir(), 'amara-pantry-'));
  server = spawn(
    python,
    ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(port)],
    {
      cwd: root,
      env: { ...process.env, DATABASE_PATH: join(dataDir, 'pantry.db') },
      stdio: ['ignore', 'ignore', 'inherit'],
    },
  );
  await waitForHealth();
});

after(async () => {
  if (server && server.exitCode === null) {
    server.kill();
    await new Promise((resolveExit) => server.once('exit', resolveExit));
  }
  if (dataDir) await rm(dataDir, { recursive: true, force: true });
});

test('the SDK lists the four shop tools with read-only hints', async () => {
  const tools = await new McpToolSource(url, 'Amara\'s Pantry').listTools();
  assert.deepEqual(
    tools.map((tool) => tool.name),
    ['search_products', 'check_delivery', 'get_order_status', 'create_lead'],
  );
  const byName = Object.fromEntries(tools.map((tool) => [tool.name, tool]));
  assert.equal(byName.search_products.annotations?.readOnlyHint, true);
  assert.equal(byName.create_lead.annotations?.readOnlyHint, false);
  assert.deepEqual(byName.search_products.inputSchema.properties.category.enum, [
    'cooking',
    'pantry',
    'protein',
    'snacks',
    'spices',
    'wellness',
  ]);
});

test('a catalog search comes back as JSON the model can read', async () => {
  const result = await new McpToolSource(url).callTool('search_products', { max_price_ngn: 3000 });
  const payload = JSON.parse(result);
  assert.equal(payload.currency, 'NGN');
  assert.deepEqual(
    payload.products.map((product) => product.id).sort(),
    ['black-soap', 'garlic-ginger-paste', 'plantain-chips', 'suya-spice-200g'],
  );
});

test('delivery quotes apply free Lagos delivery over the threshold', async () => {
  const source = new McpToolSource(url);
  const free = JSON.parse(await source.callTool('check_delivery', { city_or_zone: 'Lekki', order_total_ngn: 30000 }));
  assert.equal(free.zone, 'Lagos Island');
  assert.equal(free.fee_ngn, 0);
  assert.equal(free.free_delivery_applied, true);

  const abuja = JSON.parse(await source.callTool('check_delivery', { city_or_zone: 'Abuja' }));
  assert.equal(abuja.zone, 'Abuja');
  assert.equal(abuja.fee_display, '₦4,500');
});

test('an order lookup returns the seeded order', async () => {
  const order = JSON.parse(await new McpToolSource(url).callTool('get_order_status', { reference: 'ap-1002' }));
  assert.equal(order.found, true);
  assert.equal(order.zone, 'Abuja');
  assert.match(order.summary, /Wildflower Honey/);
});

test('a bad lead reads as a tool error naming the problem', async () => {
  const result = await new McpToolSource(url).callTool('create_lead', {
    name: 'Ada',
    contact: 'not-a-contact',
    interest: 'Honey',
  });
  assert.match(result, /^Tool error: [^]*phone number or an email address/);
});

test('the MCP endpoint takes POST alone', async () => {
  const response = await fetch(url);
  assert.equal(response.status, 405);
  assert.match(response.headers.get('allow') ?? '', /POST/);
});
