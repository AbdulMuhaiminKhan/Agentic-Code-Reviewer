// A worker with a real Python in it (Pyodide). It runs scan.py and never sends the code anywhere.
const PYODIDE = 'https://cdn.jsdelivr.net/npm/pyodide@314.0.8/';

let loading;
const load = () => (loading ??= (async () => {
  const [{ loadPyodide }, archive] = await Promise.all([import(`${PYODIDE}pyodide.mjs`), fetch('scanner.zip').then((r) => {
    if (!r.ok) throw new Error(`scanner.zip: ${r.status}`);
    return r.arrayBuffer();
  })]);
  const python = await loadPyodide({ indexURL: PYODIDE });
  python.unpackArchive(archive, 'zip', { extractDir: '/scanner' });
  python.runPython("import sys; sys.path.insert(0, '/scanner')");
  return python.pyimport('scan');
})().catch((error) => { loading = undefined; throw error; }));

onmessage = async ({ data }) => {
  try {
    const scanner = await load();
    postMessage(JSON.parse(scanner.scan(data)));
  } catch (error) {
    console.warn(error);
    postMessage({ failed: true });
  }
};
