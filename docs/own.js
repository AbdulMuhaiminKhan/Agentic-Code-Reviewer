// The "Your own code" tab: the rule-based scanner from acr/scanner.py, run in the browser by scan-worker.js.
import { el, codeRow } from './parts.js';

const EXAMPLE = `@app.route("/login", methods=["POST"])
def login():
    name = request.form["name"]
    password = hashlib.md5(request.form["password"].encode()).hexdigest()
    query = f"SELECT id FROM users WHERE name = '{name}' AND password = '{password}'"
    if db.execute(query).fetchone() is None:
        return "Wrong name or password", 401
    return redirect(request.args["next"])


@app.route("/invoice/<name>")
def invoice(name):
    with open("invoices/" + name) as file:
        return file.read()


@app.route("/thumbnail")
def thumbnail():
    subprocess.run("convert upload.png -resize " + request.args["size"] + " small.png", shell=True)
    return "Done"
`;
/* Plain names for the common weaknesses. Everything else keeps the scanner's own words. */
const NAMES = {
  'CWE-22': 'A file path from outside', 'CWE-78': 'Something that runs commands', 'CWE-89': 'SQL built from text', 'CWE-94': 'Code run from text', 'CWE-259': 'A password in the code',
  'CWE-295': 'Certificate not checked', 'CWE-327': 'Weak encryption or hash', 'CWE-330': 'Predictable random number', 'CWE-377': 'Predictable temporary file', 'CWE-400': 'No time limit',
  'CWE-502': 'Unsafe loading of data', 'CWE-601': 'A redirect the visitor controls', 'CWE-605': 'Open to every network', 'CWE-703': 'A hidden error', 'CWE-918': 'An address from outside',
};
const state = { code: EXAMPLE, result: null, busy: false, problem: '' };
let worker;
let redraw = () => {};

function scan() {
  if (state.busy || !state.code.trim()) return;
  Object.assign(state, { busy: true, problem: '' });
  redraw();
  const done = (change) => { Object.assign(state, { busy: false }, change); redraw(true); };
  const broken = 'The scanner didn’t load. Check your connection and try again.';
  worker ??= new Worker('scan-worker.js', { type: 'module' });
  worker.onerror = () => { worker = undefined; done({ problem: broken }); };
  worker.onmessage = ({ data }) => done(data.failed ? { problem: broken } : data.error ? { problem: data.error } : { result: data.files });
  worker.postMessage(state.code);
}

function editor() {
  const box = el('textarea');
  Object.assign(box, { id: 'code', value: state.code, spellcheck: false, autocapitalize: 'off', wrap: 'off', placeholder: 'Paste Python code, or a diff', readOnly: state.busy });
  box.addEventListener('input', () => { state.code = box.value; });
  const label = el('label', 'path', 'Python code or a diff');
  label.htmlFor = 'code';
  return [label, box];
}

const report = (files) => files.map((file) => el('section', 'file', el('p', 'path', file.path), el('ol', 'lines', ...file.lines.map((line) => {
  const item = el('li', '', codeRow('div', line));
  if (line[1]) for (const f of file.found.filter((x) => x.line === line[1])) item.append(el('p', 'flag', el('b', '', NAMES[f.cwe] ?? 'Worth a look'), f.message));
  return item;
}))));

function button(text, act) {
  const node = el('button', 'act', text);
  node.type = 'button';
  node.addEventListener('click', act);
  return node;
}

export function drawOwn(diff, side, draw) {
  redraw = (focus) => { draw(); if (focus) side.querySelector('h3')?.focus({ preventScroll: true }); };
  const { result, busy, problem } = state;
  const title = (text) => Object.assign(el('h3', '', text), { tabIndex: -1 });
  if (!result) {
    diff.replaceChildren(...editor());
    const go = button(busy ? 'Scanning…' : 'Scan it', scan);
    go.disabled = busy;
    side.replaceChildren(title(problem ? 'That didn’t work' : 'Try it on your code'),
      el('p', '', problem || 'This is an example with a few mistakes in it. Scan it, or replace it with your own.'), go,
      el('p', '', busy ? 'The first scan loads Python into this page, which can take a few seconds.' : 'Your code stays in this browser tab.'));
    return;
  }
  diff.replaceChildren(...report(result));
  const count = result.reduce((n, f) => n + new Set(f.found.map((x) => x.line)).size, 0);
  const stopped = result.find((f) => f.broken);
  const parts = stopped
    ? [title('This isn’t valid Python'), el('p', '', `Python stops reading at line ${stopped.broken}, so nothing was checked.`)]
    : [title(count ? `${count} ${count === 1 ? 'line' : 'lines'} to look at` : 'No rule matched'),
      el('p', '', count ? 'These are leads from fixed rules, so some can be harmless.' : 'That isn’t proof the code is safe. Fixed rules only know the common patterns.'),
      el('p', '', 'In the full reviewer, an AI model on your own computer reads these next. Its job is to drop the harmless ones and to look for what the rules can’t see. That part doesn’t run on this page.')];
  side.replaceChildren(...parts, button('Change the code', () => { state.result = null; draw(); diff.querySelector('textarea').focus(); }));
}
