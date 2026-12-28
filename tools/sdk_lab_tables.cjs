// Prints the lab tables of an unpacked thetowersdk package as JSON.
const data = require("node:path").resolve(process.argv[2], "dist/data");
const { LAB_CATALOG } = require(`${data}/labs/catalog.data.js`);
const { LAB_UNLOCKS } = require(`${data}/labs/unlocks.js`);
const { LAB_RESEARCH_BY_INDEX, LAB_RESEARCH_LEGACY_SLUG_ALIASES } = require(`${data}/generated/labs-research.generated.js`);
process.stdout.write(JSON.stringify({
  catalog: LAB_CATALOG, unlocks: LAB_UNLOCKS, research: LAB_RESEARCH_BY_INDEX, aliases: LAB_RESEARCH_LEGACY_SLUG_ALIASES }));
