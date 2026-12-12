// How every page builds an element: a tag, its class, and its text drawn as plain text, never
// as HTML, because a planner or the athlete wrote it.

export function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}
