"use strict";

// Candidate-only replacement for frontend/scripts/copy-cesium.js.
// Invoke only from an authenticated, isolated frontend extraction.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

function inventory(root) {
  const found = new Map();
  if (!fs.existsSync(root) || !fs.lstatSync(root).isDirectory() || fs.lstatSync(root).isSymbolicLink()) {
    throw new Error(`Missing or linked Cesium directory: ${root}`);
  }
  function visit(dir, prefix) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const absolute = path.join(dir, entry.name);
      const relative = prefix ? `${prefix}/${entry.name}` : entry.name;
      const stat = fs.lstatSync(absolute);
      if (stat.isSymbolicLink()) throw new Error(`Cesium link rejected: ${relative}`);
      if (stat.isDirectory()) visit(absolute, relative);
      else if (stat.isFile()) {
        found.set(relative, {
          bytes: stat.size,
          sha256: crypto.createHash("sha256").update(fs.readFileSync(absolute)).digest("hex"),
        });
      } else throw new Error(`Unsupported Cesium entry: ${relative}`);
    }
  }
  visit(root, "");
  return found;
}

function assertSame(expected, actual) {
  if (expected.size !== actual.size) throw new Error("Incomplete or stale Cesium asset set");
  for (const [name, pin] of expected) {
    const got = actual.get(name);
    if (!got || got.bytes !== pin.bytes || got.sha256 !== pin.sha256) {
      throw new Error(`Cesium asset hash mismatch or missing: ${name}`);
    }
  }
}

function copyCesium(frontendRoot, options = {}) {
  const source = path.join(frontendRoot, "node_modules", "cesium", "Build", "Cesium");
  const publicRoot = path.join(frontendRoot, "public");
  const destination = path.join(publicRoot, "cesium");
  const packagePath = path.join(frontendRoot, "node_modules", "cesium", "package.json");
  if (!fs.existsSync(packagePath) || fs.lstatSync(packagePath).isSymbolicLink()) {
    throw new Error("Pinned Cesium package is missing or linked");
  }
  if (JSON.parse(fs.readFileSync(packagePath, "utf8")).version !== "1.142.0") {
    throw new Error("Cesium package version mismatch");
  }
  if (!fs.existsSync(publicRoot) || !fs.lstatSync(publicRoot).isDirectory() || fs.lstatSync(publicRoot).isSymbolicLink()) {
    throw new Error("Public asset parent is missing or linked");
  }
  const expected = inventory(source);
  if (!expected.has("Cesium.js") || expected.size < 2) throw new Error("Cesium source assets incomplete");
  if (fs.existsSync(destination)) {
    assertSame(expected, inventory(destination));
    return { status: "PASS_EXISTING_EXACT", files: expected.size };
  }
  const stage = path.join(publicRoot, `.cesium-stage-${process.pid}-${crypto.randomBytes(8).toString("hex")}`);
  if (fs.existsSync(stage)) throw new Error("Cesium stage collision");
  const copyImpl = options.copyImpl || fs.cpSync;
  try {
    copyImpl(source, stage, { recursive: true, force: false, errorOnExist: true });
    assertSame(expected, inventory(stage));
    if (fs.existsSync(destination)) throw new Error("Cesium destination appeared during copy");
    fs.renameSync(stage, destination);
    assertSame(expected, inventory(destination));
    return { status: "PASS_COPIED_EXACT", files: expected.size };
  } finally {
    if (fs.existsSync(stage)) fs.rmSync(stage, { recursive: true, force: true });
  }
}

module.exports = { inventory, copyCesium };
if (require.main === module) {
  try {
    const result = copyCesium(path.resolve(__dirname, ".."));
    process.stdout.write(JSON.stringify(result) + "\n");
  } catch (error) {
    process.stderr.write(`Cesium admission failed: ${error.message}\n`);
    process.exitCode = 1;
  }
}
