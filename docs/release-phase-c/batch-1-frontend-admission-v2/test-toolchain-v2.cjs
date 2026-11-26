"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const semver = require(path.resolve(__dirname, "../../../frontend/node_modules/semver"));
const lock = require(path.resolve(__dirname, "../../../frontend/package-lock.json"));
const binary = require("./BINARY-ACQUISITION.json");
const sha = p => crypto.createHash("sha256").update(fs.readFileSync(p)).digest("hex");
const lockPath = path.resolve(__dirname, "../../../frontend/package-lock.json");

test("lock and exact Node/npm distribution are pinned", () => {
  assert.equal(sha(lockPath), binary.lock_sha256);
  assert.equal(binary.node.version, "24.12.0");
  assert.equal(binary.node.npm_bundled, "11.6.2");
  assert.equal(binary.node.sha256, "bdebee276e58d0ef5448f3d5ac12c67daa963dd5e0a9bb621a53d1cefbc852fd");
});

test("all Linux amd64 glibc applicable lock engines accept exact toolchain", () => {
  const records = Object.entries(lock.packages).filter(([name]) => name);
  assert.equal(records.length, 919);
  const applies = ([, row]) =>
    (!row.os || row.os.includes("linux")) &&
    (!row.cpu || row.cpu.includes("x64")) &&
    (!row.libc || row.libc.includes("glibc"));
  const target = records.filter(applies);
  assert.equal(target.length, 803);
  for (const [name, row] of target) {
    if (row.engines?.node) assert.ok(semver.satisfies("24.12.0", row.engines.node), name);
    if (row.engines?.npm) assert.ok(semver.satisfies("11.6.2", row.engines.npm), name);
  }
  const incompatible = records.filter(([name, row]) =>
    row.engines?.node && !semver.satisfies("24.12.0", row.engines.node)).map(([name]) => name);
  assert.deepEqual(incompatible, ["node_modules/@img/sharp-win32-ia32"]);
});

test("all eight Linux binary pins match authoritative lock entries", () => {
  assert.equal(binary.npm_linux_binaries.length, 8);
  for (const row of binary.npm_linux_binaries) {
    const pin = lock.packages[`node_modules/${row.name}`];
    assert.ok(pin);
    assert.equal(row.version, pin.version);
    assert.equal(row.resolved, pin.resolved);
    assert.equal(row.sri_sha512, pin.integrity);
    assert.match(row.sri_sha512, /^sha512-[A-Za-z0-9+/]+={0,2}$/);
    assert.equal(row.status, "MISSING_LOCAL_CACHE_NO_DOWNLOAD");
  }
});

test("browser revision and pending ZIP hashes cannot be mistaken for admitted bytes", () => {
  assert.equal(binary.browser.revision, "1228");
  assert.equal(binary.browser.browser_version, "149.0.7827.55");
  assert.equal(binary.browser.chromium_sha256, null);
  assert.equal(binary.browser.headless_shell_sha256, null);
});

test("inactive CI candidate pins both jobs", () => {
  const ci = fs.readFileSync(path.join(__dirname, "ci-frontend-v2.yml"), "utf8");
  assert.equal(ci.match(/node-version: "24\.12\.0"/g)?.length, 2);
  assert.equal(ci.match(/name: Verify pinned frontend toolchain/g)?.length, 2);
  assert.match(ci, /not active under \.github\/workflows/);
});
