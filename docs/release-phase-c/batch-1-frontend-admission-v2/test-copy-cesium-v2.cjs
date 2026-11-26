"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { copyCesium } = require("./copy-cesium-v2.js");

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "batch1-cesium-v2-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const cesium = path.join(root, "node_modules", "cesium");
  const source = path.join(cesium, "Build", "Cesium");
  const destination = path.join(root, "public", "cesium");
  fs.mkdirSync(source, { recursive: true });
  fs.mkdirSync(path.join(root, "public"));
  fs.writeFileSync(path.join(cesium, "package.json"), JSON.stringify({ version: "1.142.0" }));
  fs.writeFileSync(path.join(source, "Cesium.js"), "pinned-main");
  fs.writeFileSync(path.join(source, "worker.js"), "pinned-worker");
  return { root, source, destination };
}

test("fresh copy validates and publishes exact bytes", (t) => {
  const f = fixture(t);
  assert.deepEqual(copyCesium(f.root), { status: "PASS_COPIED_EXACT", files: 2 });
  assert.equal(fs.readFileSync(path.join(f.destination, "worker.js"), "utf8"), "pinned-worker");
  assert.deepEqual(copyCesium(f.root), { status: "PASS_EXISTING_EXACT", files: 2 });
});

test("missing Cesium source fails before destination creation", (t) => {
  const f = fixture(t);
  fs.rmSync(f.source, { recursive: true });
  assert.throws(() => copyCesium(f.root), /Missing or linked Cesium directory/);
  assert.equal(fs.existsSync(f.destination), false);
});

test("stale destination fails without overwrite", (t) => {
  const f = fixture(t);
  fs.mkdirSync(f.destination);
  fs.writeFileSync(path.join(f.destination, "Cesium.js"), "stale");
  assert.throws(() => copyCesium(f.root), /Incomplete or stale/);
  assert.equal(fs.readFileSync(path.join(f.destination, "Cesium.js"), "utf8"), "stale");
});

test("incomplete copy fails before publication and removes owned stage", (t) => {
  const f = fixture(t);
  assert.throws(() => copyCesium(f.root, { copyImpl: (source, stage) => {
    fs.mkdirSync(stage);
    fs.copyFileSync(path.join(source, "Cesium.js"), path.join(stage, "Cesium.js"));
  } }), /Incomplete or stale/);
  assert.equal(fs.existsSync(f.destination), false);
  assert.equal(fs.readdirSync(path.join(f.root, "public")).length, 0);
});

test("copy hash mismatch fails before publication", (t) => {
  const f = fixture(t);
  assert.throws(() => copyCesium(f.root, { copyImpl: (source, stage) => {
    fs.cpSync(source, stage, { recursive: true });
    fs.writeFileSync(path.join(stage, "worker.js"), "tampered");
  } }), /hash mismatch/);
  assert.equal(fs.existsSync(f.destination), false);
});

test("linked source entry fails closed", (t) => {
  const f = fixture(t);
  const link = path.join(f.source, "linked.js");
  try { fs.symlinkSync(path.join(f.source, "worker.js"), link); }
  catch (error) { t.skip("Local symlinks unavailable"); return; }
  assert.throws(() => copyCesium(f.root), /link rejected/);
});

test("wrong installed Cesium version fails closed", (t) => {
  const f = fixture(t);
  fs.writeFileSync(path.join(f.root, "node_modules", "cesium", "package.json"), JSON.stringify({ version: "1.141.0" }));
  assert.throws(() => copyCesium(f.root), /version mismatch/);
});
