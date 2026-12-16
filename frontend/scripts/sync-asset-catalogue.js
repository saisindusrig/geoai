// Backend catalogue, coverage registry & hardware catalog are canonical.
// Keep browser bundles inside Next's project root.
const fs = require("node:fs");
const path = require("node:path");

function syncJson(srcRel, dstRel, validator) {
  const source = path.resolve(__dirname, srcRel);
  const destination = path.resolve(__dirname, dstRel);
  if (!fs.existsSync(source)) {
    throw new Error(`Missing canonical JSON file: ${source}`);
  }
  const raw = fs.readFileSync(source, "utf8");
  const parsed = JSON.parse(raw);
  if (validator) validator(parsed);
  if (!fs.existsSync(destination) || fs.readFileSync(destination, "utf8") !== raw) {
    fs.writeFileSync(destination, raw, "utf8");
  }
  return parsed;
}

const parsed = syncJson("../../backend/app/core/asset-types.json", "../lib/asset-types.generated.json", (data) => {
  if (new Set(data.assets.map((asset) => asset.id)).size !== data.assets.length) {
    throw new Error("Duplicate asset catalogue IDs");
  }
});
const coverageParsed = syncJson("../../backend/app/core/coverage_registry.json", "../lib/coverage-registry.generated.json", (data) => {
  if (new Set(data.entries.map((entry) => entry.registry_id)).size !== data.entries.length) {
    throw new Error("Duplicate coverage registry IDs");
  }
});
const hardwareParsed = syncJson("../../backend/app/core/hardware_catalog.json", "../lib/hardware-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate hardware catalog IDs");
  }
});
const detailingParsed = syncJson("../../backend/app/core/detailing_catalog.json", "../lib/detailing-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate detailing catalog IDs");
  }
});
const geotechParsed = syncJson("../../backend/app/core/geotech_catalog.json", "../lib/geotech-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate geotech catalog IDs");
  }
});
const structuralParsed = syncJson("../../backend/app/core/structural_catalog.json", "../lib/structural-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate structural catalog IDs");
  }
});
const archParsed = syncJson("../../backend/app/core/arch_catalog.json", "../lib/arch-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate arch catalog IDs");
  }
});
const mepParsed = syncJson("../../backend/app/core/mep_catalog.json", "../lib/mep-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate mep catalog IDs");
  }
});
const transportParsed = syncJson("../../backend/app/core/transport_catalog.json", "../lib/transport-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate transport catalog IDs");
  }
});
const specialInfraParsed = syncJson("../../backend/app/core/special_infra_catalog.json", "../lib/special-infra-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate special infra catalog IDs");
  }
});
const tempWorksParsed = syncJson("../../backend/app/core/temp_works_catalog.json", "../lib/temp-works-catalog.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.catalog_id)).size !== data.items.length) {
    throw new Error("Duplicate temp works catalog IDs");
  }
});
const masterStructuresParsed = syncJson("../../backend/app/core/master_structure_catalog.json", "../lib/master-structures.generated.json", (data) => {
  if (new Set(data.items.map((item) => item.registry_id)).size !== data.items.length) {
    throw new Error("Duplicate master structure registry IDs");
  }
});

console.log(
  `Asset catalogue: ${parsed.assets.length} types | Coverage registry: ${coverageParsed.entries.length} entries | Hardware: ${hardwareParsed.items.length} | Detailing: ${detailingParsed.items.length} | Geotech: ${geotechParsed.items.length} | Structural: ${structuralParsed.items.length} | Arch: ${archParsed.items.length} | MEP: ${mepParsed.items.length} | Transport: ${transportParsed.items.length} | SpecialInfra: ${specialInfraParsed.items.length} | TempWorks: ${tempWorksParsed.items.length} | MasterStructures: ${masterStructuresParsed.items.length}`
);
