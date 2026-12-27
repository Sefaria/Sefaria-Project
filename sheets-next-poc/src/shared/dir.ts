// Works out the direction of every text block, once, for both the server page and the editor.
// CSS dir="auto" is not enough: it uses the first letter only, and a list with dir="auto" ignores items that have their
// own dir, which is what puts bullets on the wrong side of Hebrew lists.
import type { Node } from '@tiptap/pm/model';
import { textDir, type Dir } from './text.ts';

const CONTAINERS = new Set(['bulletList', 'orderedList', 'table', 'blockquote']);

/** Calls `set` for each node whose direction differs from what it would inherit. `pos` is the node's document position. */
export function eachDir(parent: Node, set: (node: Node, dir: Dir, pos: number) => void, inherited: Dir = 'ltr', start = 0) {
  parent.forEach((node, offset) => {
    const pos = start + offset;
    if (node.isText || node.isAtom) return;
    const forced = node.attrs.dir as Dir | null | undefined;
    let dir: Dir = inherited;
    if (node.type.name === 'heText') dir = 'rtl';
    else if (node.type.name === 'enText') dir = 'ltr';
    else if (node.isTextblock || CONTAINERS.has(node.type.name)) {
      dir = forced ?? textDir(node.textContent) ?? inherited;
      if (dir !== inherited) set(node, dir, pos);
    } else if (node.type.name === 'textBlock') {
      dir = textDir(node.textContent) ?? inherited;
      if (dir !== inherited) set(node, dir, pos);
    }
    if (!node.isTextblock) eachDir(node, set, dir, pos + 1);
  });
}
