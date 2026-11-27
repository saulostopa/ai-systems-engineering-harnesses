const path = require('path');
const { readFile } = require('fs/promises');

// Lê o catálogo antigo em JSON.
async function loadCatalog(root) {
  const file = path.join(root, 'catalogo.json');
  const text = await readFile(file, 'utf8');
  return JSON.parse(text);
}

function byMake(catalog, make) {
  return catalog.filter((vehicle) => vehicle.make === make);
}

module.exports = { loadCatalog, byMake };
