/**
 * Credenciais do agente: lease curto via X-GasFlow-Key, cache em memória,
 * expiração e scraping autenticado contra origem local controlada.
 */

import assert from "node:assert/strict";
import http from "node:http";
import test from "node:test";
import { GasFlowClient } from "../src/gasflow-client";
import { runDueIntegrations } from "../src/runner";
import { ORDERS_TABLE_HTML } from "./fixtures";

interface Captured {
  credentialsCalls: number;
  syncCalls: Array<{ path: string; auth?: string; key?: string; body?: unknown }>;
  rejectKey?: string;
}

function listen(server: http.Server): Promise<number> {
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => resolve((server.address() as { port: number }).port));
  });
}

async function startWorld(leaseSeconds = 60) {
  const captured: Captured = { credentialsCalls: 0, syncCalls: [] };
  const expectedBasic = Buffer.from("operador:senha-secreta").toString("base64");

  const site = http.createServer((req, res) => {
    if (req.headers.authorization !== `Basic ${expectedBasic}`) {
      res.writeHead(401);
      res.end("unauthorized");
      return;
    }
    if (req.url?.startsWith("/pedidos")) {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(ORDERS_TABLE_HTML);
      return;
    }
    res.writeHead(404);
    res.end();
  });
  const sitePort = await listen(site);

  const api = http.createServer((req, res) => {
    const chunks: Buffer[] = [];
    req.on("data", (c) => chunks.push(Buffer.from(c)));
    req.on("end", () => {
      const send = (status: number, body: unknown) => {
        res.writeHead(status, { "Content-Type": "application/json" });
        res.end(JSON.stringify(body));
      };
      if (req.headers["x-gasflow-key"] === captured.rejectKey) {
        send(401, { detail: "Service credential required" });
        return;
      }
      if (req.url === "/api/v1/integrations/agent/credentials" && req.method === "GET") {
        if (req.headers["x-gasflow-key"] !== "agent-key") {
          send(401, { detail: "Service credential required" });
          return;
        }
        captured.credentialsCalls += 1;
        const now = Date.now();
        send(200, {
          issued_at: new Date(now).toISOString(),
          expires_at: new Date(now + leaseSeconds * 1000).toISOString(),
          lease_seconds: leaseSeconds,
          integrations: [
            {
              id: "int-1",
              name: "Site Autenticado",
              base_url: `http://127.0.0.1:${sitePort}`,
              orders_path: "/pedidos",
              auth_type: "basic",
              auth_config: { username: "operador", password: "senha-secreta" },
              sync_interval_minutes: 5,
              last_sync_at: null,
            },
          ],
        });
        return;
      }
      if (req.url?.includes("/sync-run") && req.method === "POST") {
        if (req.headers["x-gasflow-key"] !== "agent-key") {
          send(401, { detail: "Service credential required" });
          return;
        }
        captured.syncCalls.push({
          path: req.url,
          auth: req.headers.authorization,
          key: req.headers["x-gasflow-key"] as string | undefined,
          body: JSON.parse(Buffer.concat(chunks).toString("utf8")),
        });
        send(201, { sync_log_id: "log-1", status: "success" });
        return;
      }
      send(404, { detail: "not found" });
    });
  });
  const apiPort = await listen(api);

  return {
    captured,
    apiUrl: `http://127.0.0.1:${apiPort}`,
    close: () => {
      site.close();
      api.close();
    },
  };
}

test("agente com serviceKey busca lease e faz scraping autenticado", async () => {
  const world = await startWorld();
  try {
    const client = new GasFlowClient({ baseUrl: world.apiUrl, serviceKey: "agent-key" });
    const outcomes = await runDueIntegrations(client);
    assert.equal(outcomes.length, 1);
    assert.equal(outcomes[0].ok, true, outcomes[0].message);
    assert.equal(outcomes[0].imported, 3);
    assert.equal(world.captured.credentialsCalls, 1);
    assert.equal(world.captured.syncCalls.length, 1);
    assert.equal(world.captured.syncCalls[0].key, "agent-key");
    assert.equal(world.captured.syncCalls[0].auth, undefined, "não envia Bearer vazio");
    const body = world.captured.syncCalls[0].body as { orders: unknown[]; trigger: string };
    assert.equal(body.orders.length, 3);
    assert.equal(body.trigger, "agent");
  } finally {
    world.close();
  }
});

test("lease em memória evita nova busca dentro da validade e expira curto", async () => {
  const world = await startWorld(1); // safety margin de 5s => revalida sempre
  try {
    const client = new GasFlowClient({ baseUrl: world.apiUrl, serviceKey: "agent-key" });
    await client.agentCredentials();
    await client.agentCredentials();
    assert.equal(world.captured.credentialsCalls, 2, "lease de 1s não pode ser reaproveitado");
  } finally {
    world.close();
  }

  const world2 = await startWorld(120);
  try {
    const client = new GasFlowClient({ baseUrl: world2.apiUrl, serviceKey: "agent-key" });
    await client.agentCredentials();
    await client.agentCredentials();
    assert.equal(world2.captured.credentialsCalls, 1, "lease dentro da validade deve ser cacheado");
  } finally {
    world2.close();
  }
});

test("credencial de serviço inválida falha sem degradar para anônimo", async () => {
  const world = await startWorld();
  try {
    const client = new GasFlowClient({ baseUrl: world.apiUrl, serviceKey: "chave-errada" });
    await assert.rejects(() => client.agentCredentials(), /Service credential required/);
    assert.equal(world.captured.syncCalls.length, 0);
  } finally {
    world.close();
  }
});

test("agentCredentials exige serviceKey (JWT de usuário não recebe segredo)", async () => {
  const client = new GasFlowClient({ baseUrl: "http://127.0.0.1:9", token: "jwt-qualquer" });
  await assert.rejects(() => client.agentCredentials(), /serviceKey/i);
});
