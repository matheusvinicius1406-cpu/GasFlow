/**
 * Contrato do manifesto legado `mobile_version.json` (raiz do repositório).
 *
 * Esse arquivo é servido por `GET /api/v1/mobile/version`
 * (`backend/app/presentation/api/mobile_version.py`) e é a segunda fonte de
 * atualização do app, usada quando o cliente está apontado para um Home Server.
 *
 * A divergência encontrada (arquivo dizendo 1.2.1 enquanto o app era
 * 1.2.3/code 6) fazia clientes nunca serem avisados de atualização. Este teste
 * existe para que ela não volte: o arquivo precisa descrever a versão real do
 * app e passar pela mesma validação que o app aplica no payload da rede.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import {
  compareVersions,
  isUpdateRequired,
  parseMobileVersionInfo,
} from "../src/logic/mobileUpdate.ts";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const REPO_ROOT = join(MOBILE_ROOT, "..");

const rawFile = readFileSync(join(REPO_ROOT, "mobile_version.json"), "utf8");
const version = JSON.parse(readFileSync(join(MOBILE_ROOT, "version.json"), "utf8")) as {
  versionName: string;
  versionCode: number;
  minimumSupportedVersionCode: number;
};

test("mobile_version.json passa no mesmo parser que o app aplica na resposta", () => {
  const parsed = parseMobileVersionInfo(JSON.parse(rawFile));
  assert.deepEqual(parsed.errors, [], "manifesto legado inválido para o app");
  assert.ok(parsed.info);
});

test("latest_version descreve o app realmente publicado (não fica para trás)", () => {
  const { info } = parseMobileVersionInfo(JSON.parse(rawFile));
  assert.ok(info);
  assert.equal(
    info.latest_version,
    version.versionName,
    "mobile_version.json precisa acompanhar mobile/version.json",
  );
  // Se o arquivo ficasse atrás da versão instalada, o app calcularia
  // "já estou atualizado" para sempre e nunca ofereceria a release.
  assert.equal(compareVersions(info.latest_version, version.versionName), 0);
});

test("min_required reflete o piso técnico e nunca força downgrade do próprio app", () => {
  const { info } = parseMobileVersionInfo(JSON.parse(rawFile));
  assert.ok(info);
  // `minimumSupportedVersionCode` 4 == 1.2.1 (ver CHANGELOG e
  // docs/MIGRATION-1.2.2.md). O piso não pode ultrapassar a versão publicada.
  // Se o piso técnico subir, este teste obriga a revisar o manifesto legado.
  assert.equal(
    version.minimumSupportedVersionCode,
    4,
    "minimumSupportedVersionCode mudou: atualize min_required em mobile_version.json",
  );
  assert.equal(
    info.min_required,
    "1.2.1",
    "min_required precisa casar com o versionCode mínimo suportado",
  );
  assert.ok(compareVersions(info.min_required, info.latest_version) <= 0);
  assert.equal(isUpdateRequired(version.versionName, info), false);
});

test("download_url aponta para a Release e release_date é ISO", () => {
  const { info } = parseMobileVersionInfo(JSON.parse(rawFile));
  assert.ok(info);
  assert.match(info.download_url, /^https:\/\/github\.com\/[^/]+\/[^/]+\/releases\//);
  assert.match(info.download_url, /\.apk$/);
  assert.match(info.release_date, /^\d{4}-\d{2}-\d{2}$/);
});
