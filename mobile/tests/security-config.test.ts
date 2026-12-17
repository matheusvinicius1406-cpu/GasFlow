import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve('android/app/src');

test('manifest de release proibe cleartext e usa networkSecurityConfig', () => {
  const manifest = fs.readFileSync(path.join(root, 'main/AndroidManifest.xml'), 'utf8');
  assert.match(manifest, /android:usesCleartextTraffic="false"/);
  assert.match(manifest, /android:networkSecurityConfig="@xml\/network_security_config"/);
  assert.doesNotMatch(manifest, /android:usesCleartextTraffic="true"/);
});

test('network security config de producao nega cleartext e confia so no sistema', () => {
  const xml = fs.readFileSync(path.join(root, 'main/res/xml/network_security_config.xml'), 'utf8');
  assert.match(xml, /cleartextTrafficPermitted="false"/);
  assert.match(xml, /<certificates src="system"\s*\/>/);
  assert.doesNotMatch(xml, /<certificates src="user"\s*\/>/);
  assert.doesNotMatch(xml, /cleartextTrafficPermitted="true"/);
});

test('configuracao de cleartext fica isolada no build debug', () => {
  const debugManifest = fs.readFileSync(path.join(root, 'debug/AndroidManifest.xml'), 'utf8');
  assert.match(debugManifest, /android:usesCleartextTraffic="true"/);
  const debugXml = fs.readFileSync(path.join(root, 'debug/res/xml/network_security_config.xml'), 'utf8');
  assert.match(debugXml, /cleartextTrafficPermitted="true"/);
});
