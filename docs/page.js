import pulls from './data.js';
import { drawOwn } from './own.js';
import { el, codeRow } from './parts.js';

const $ = (id) => document.getElementById(id);
const state = pulls.map(() => ({ picked: new Set(), open: false }));
let current = -1; // -1 is the visitor's own code

const spotted = (plant, lines) => plant.lines.some((line) => lines.has(line));
const inReview = (plant, review) => {
  const file = (where) => where.split(':')[0];
  return review.findings.some((f) => plant.lines.includes(f.where)
    || plant.lines.some((l) => file(l) === file(f.where) && Math.abs(l.split(':')[1] - f.where.split(':')[1]) <= 1));
};

function drawDiff(pull, { picked, open }) {
  const marks = new Set(picked);
  $('diff').replaceChildren(...pull.files.map((file) => {
    const list = el('ol', 'lines');
    for (const [kind, number, text] of file.lines) {
      const where = `${file.path}:${number}`;
      const canPick = kind === '+' && text.trim() && !open;
      const row = codeRow(canPick ? 'button' : 'div', [kind, number, text]);
      if (canPick) {
        row.type = 'button';
        row.setAttribute('aria-pressed', String(marks.has(where)));
        row.addEventListener('click', () => {
          marks.has(where) ? marks.delete(where) : marks.add(where);
          state[current].picked = marks;
          row.setAttribute('aria-pressed', String(marks.has(where)));
          drawSide(pull, state[current]);
        });
      } else if (marks.has(where)) row.style.background = 'var(--pick)';
      const item = el('li', '', row);
      if (open) pull.review.findings.filter((f) => f.where === where).forEach((f) => item.append(el('p', 'flag', el('b', '', f.title), f.text)));
      list.append(item);
    }
    return el('section', 'file', el('p', 'path', file.path), list);
  }));
}

function drawSide(pull, { picked, open }) {
  const side = $('side');
  if (!open) {
    const button = el('button', 'act', 'Show the AI’s review');
    button.type = 'button';
    button.addEventListener('click', () => { state[current].open = true; draw(); });
    const count = picked.size ? `You marked ${picked.size} ${picked.size === 1 ? 'line' : 'lines'}.` : 'You haven’t marked anything yet.';
    side.replaceChildren(
      el('h3', '', 'Your turn'),
      el('p', '', 'This is a change to a small online shop. Green lines are new. Would you let it through?'),
      el('p', '', count), button);
    return;
  }
  const { review } = pull;
  const parts = [
    el('p', `stamp${review.approved ? ' pass' : ''}`, review.approved ? 'Looks good' : 'Changes requested'),
    el('p', '', `The model took ${review.seconds} seconds and left ${review.findings.length || 'no'} ${review.findings.length === 1 ? 'comment' : 'comments'}.`),
  ];
  if (pull.planted.length) {
    const say = (yes, who) => el('span', yes ? 'yes' : 'no', yes ? `${who} found it. ` : `${who} missed it. `);
    parts.push(el('h3', '', 'What I had hidden'), el('ul', 'found', ...pull.planted.map((p) =>
      el('li', '', el('b', '', p.name), el('span', '', p.why), el('br'), say(spotted(p, picked), 'You'), say(inReview(p, review), 'The AI')))));
    parts.push(el('p', '', 'The other comments mostly ask for tests. Fair, but a person would write fewer.'));
  } else {
    parts.push(el('h3', '', 'Nothing was hidden here'), el('p', '', picked.size
      ? 'You marked something, but this change is clean and comes with tests. The AI let it through too.'
      : 'This change is clean and comes with tests. You and the AI both let it through.'));
  }
  const link = el('a', '', 'Read the review on GitHub');
  link.href = pull.url;
  const next = el('button', 'act', current < pulls.length - 1 ? 'Next pull request' : 'Start again');
  next.type = 'button';
  next.addEventListener('click', () => {
    if (current === pulls.length - 1) state.forEach((s) => { s.picked = new Set(); s.open = false; });
    current = (current + 1) % pulls.length;
    draw();
    $('tabs').scrollIntoView({ block: 'start' });
    $('tabs').children[current + 1].focus({ preventScroll: true });
  });
  side.replaceChildren(...parts, el('p', '', link), next);
}

function draw() {
  [...$('tabs').children].forEach((b, i) => b.setAttribute('aria-pressed', String(i - 1 === current)));
  $('diff').parentElement.classList.toggle('own', current < 0);
  if (current < 0) {
    drawOwn($('diff'), $('side'), draw);
    return;
  }
  drawDiff(pulls[current], state[current]);
  drawSide(pulls[current], state[current]);
}

function tab(name, title, index) {
  const button = el('button', '', name);
  button.type = 'button';
  button.title = title;
  button.addEventListener('click', () => { current = index; draw(); });
  $('tabs').append(button);
}
tab('Your own code', 'Scan Python code you paste here', -1);
pulls.forEach((pull, i) => tab({ 1: 'Order search', 2: 'Invoice download', 3: 'Thumbnails', 4: 'Discounts' }[pull.number], pull.title, i));
draw();
