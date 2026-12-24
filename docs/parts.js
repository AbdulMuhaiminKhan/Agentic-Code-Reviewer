export const el = (tag, className, ...children) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
};

/* One line of code: its kind (+, - or nothing), number and text. */
export const codeRow = (tag, [kind, number, text]) => el(tag, `code ${{ '+': 'plus', '-': 'minus' }[kind] ?? ''}`,
  el('span', '', String(number ?? '')), el('span', '', kind.trim()), el('code', '', text || ' '));
