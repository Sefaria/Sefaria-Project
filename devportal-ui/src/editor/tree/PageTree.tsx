// The page tree of a section (PLAN §2.11): nesting that collapses, drag to reorder (mouse and keyboard, @dnd-kit),
// "New page / category / link" above it and add-under, delete and move on each row. Moves are validated by the
// server; the tree here only proposes them.
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  pointerWithin,
  useSensor,
  useSensors,
  type CollisionDetection,
  type DragEndEvent,
  type DragMoveEvent,
  type KeyboardSensorProps,
} from '@dnd-kit/core';
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useMemo, useState } from 'react';
import type { EditorTree, EditorTreeNode } from '../../contracts';
import { Icon } from '../../reference/ui/icons';
import { flatten, projectMove, type FlatNode, type Projection } from './flatten';
import styles from './PageTree.module.css';

const INDENT = 16;

/** Collapsed rows per section, remembered in this browser (localStorage), so a long tree stays as it was left. */
const COLLAPSED_KEY = 'dp:editor-collapsed:v1';

function readCollapsed(section: string): Set<number> {
  try {
    const all: unknown = JSON.parse(window.localStorage.getItem(COLLAPSED_KEY) ?? '{}');
    const ids = typeof all === 'object' && all !== null ? (all as Record<string, unknown>)[section] : null;
    return new Set(Array.isArray(ids) ? ids.filter((n): n is number => typeof n === 'number') : []);
  } catch {
    return new Set();
  }
}

function writeCollapsed(section: string, ids: Set<number>) {
  try {
    const all: unknown = JSON.parse(window.localStorage.getItem(COLLAPSED_KEY) ?? '{}');
    const next = typeof all === 'object' && all !== null ? (all as Record<string, unknown>) : {};
    next[section] = [...ids];
    window.localStorage.setItem(COLLAPSED_KEY, JSON.stringify(next));
  } catch {
    // Storage blocked: the tree opens fully next time.
  }
}

export interface PageTreeProps {
  tree: EditorTree;
  selectedId: number | null;
  onSelect(id: number): void;
  onCreate(parentId: number | null, kind: 'page' | 'category' | 'link'): void;
  onMove(id: number, projection: Projection): void;
  onDelete(id: number): void;
}

/**
 * dnd-kit's keyboard sensor starts listening for arrow keys a task after the row is picked up, so a key pressed
 * at once was lost and the row dropped where it was (DEV-EDIT-045). Keys pressed in that gap are held and
 * replayed in order once it listens, one task apart so each move is rendered before the next key (a drop then
 * lands where the arrows took the row).
 */
class PromptKeyboardSensor extends KeyboardSensor {
  constructor(props: KeyboardSensorProps) {
    const target = props.event.target instanceof Node ? props.event.target : null;
    const doc = target?.ownerDocument ?? document;
    const held: KeyboardEvent[] = [];
    const replayed = new WeakSet<Event>();
    const hold = (event: KeyboardEvent) => {
      if (event === props.event || replayed.has(event)) return;
      held.push(event);
      event.preventDefault();
      event.stopPropagation();
    };
    doc.addEventListener('keydown', hold, true);
    super(props);
    const replay = () => {
      const event = held.shift();
      if (!event) {
        doc.removeEventListener('keydown', hold, true);
        return;
      }
      const copy = new KeyboardEvent('keydown', {
        key: event.key,
        code: event.code,
        shiftKey: event.shiftKey,
        ctrlKey: event.ctrlKey,
        altKey: event.altKey,
        metaKey: event.metaKey,
        bubbles: true,
        cancelable: true,
      });
      replayed.add(copy);
      (event.target ?? doc).dispatchEvent(copy);
      setTimeout(replay);
    };
    // Queued after the sensor's own setTimeout, so its keydown listener is in place.
    setTimeout(replay);
  }
}

/**
 * Rows differ in height (long titles and badges wrap), which `closestCenter` alone gets wrong: a tall row moved
 * up by the keyboard stays nearest to its own slot, so the move never happens (DEV-EDIT-045). A pointer drag
 * drops on the row under the pointer; a keyboard step (`sortableKeyboardCoordinates`) lines the dragged row's top
 * (moving up) or bottom (moving down) up with the target row, so the row whose top or bottom edge is nearest wins.
 */
const treeCollision: CollisionDetection = (args) => {
  if (args.pointerCoordinates) {
    const within = pointerWithin(args);
    return within.length ? within : closestCenter(args);
  }
  const { collisionRect, droppableRects, droppableContainers } = args;
  return droppableContainers
    .flatMap((container) => {
      const rect = droppableRects.get(container.id);
      if (!rect) return [];
      const value = Math.min(
        Math.abs(rect.top - collisionRect.top),
        Math.abs(rect.top + rect.height - (collisionRect.top + collisionRect.height))
      );
      return [{ id: container.id, data: { droppableContainer: container, value } }];
    })
    .sort((a, b) => a.data.value - b.data.value);
};

const CAN_HAVE_CHILDREN = new Set(['category', 'page']);
const DELETABLE = new Set(['category', 'page', 'link']);

function kindIcon(node: EditorTreeNode) {
  if (node.kind === 'link') return 'link';
  if (node.kind === 'category' || node.kind === 'tag_group') return 'folder';
  return 'file-text';
}

function Row({
  item,
  selected,
  collapsed,
  onToggle,
  onSelect,
  onCreate,
  onDelete,
}: {
  item: FlatNode;
  selected: boolean;
  collapsed: boolean;
  onToggle(): void;
  onSelect(): void;
  onCreate(): void;
  onDelete(): void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: item.id });
  const node = item.node;
  const hasChildren = node.children.length > 0;
  const isSection = node.kind === 'category' && item.depth === 0;
  return (
    <li
      ref={(el) => {
        setNodeRef(el);
        // dnd-kit positions the dragged row with a transform (the editor's CSP allows style attributes).
        if (el) {
          el.style.transform = CSS.Translate.toString(transform) ?? '';
          el.style.transition = transition ?? '';
          el.style.paddingLeft = `${item.depth * INDENT}px`;
        }
      }}
      className={[
        styles.row,
        isSection ? styles.category : '',
        selected ? styles.selected : '',
        isDragging ? styles.dragging : '',
      ]
        .filter(Boolean)
        .join(' ')}
      data-kind={node.kind}
    >
      {hasChildren ? (
        <button
          type="button"
          className={styles.toggle}
          aria-label={`${collapsed ? 'Expand' : 'Collapse'} ${node.title}`}
          aria-expanded={!collapsed}
          onClick={onToggle}
        >
          <Icon name={collapsed ? 'chevron-right' : 'chevron-down'} className={styles.toggleIcon} />
        </button>
      ) : (
        <span className={styles.toggleSpacer} aria-hidden="true" />
      )}
      <button
        type="button"
        className={styles.title}
        aria-current={selected ? 'page' : undefined}
        title={node.title}
        onClick={onSelect}
      >
        {node.method ? (
          <span
            className={`${styles.method} ${styles[`method${node.method.charAt(0).toUpperCase()}${node.method.slice(1)}`] ?? ''}`}
          >
            {node.method.toUpperCase()}
          </span>
        ) : (
          !isSection && <Icon name={kindIcon(node)} className={styles.kindIcon} />
        )}
        <span className={styles.label}>{node.title}</span>
        {node.hasDraft && (
          <span className={`${styles.badge} ${styles.badgeDraft}`} title="Has changes that are not published yet">
            Draft
          </span>
        )}
        {!node.isPublished && node.kind !== 'category' && (
          <span className={styles.badge} title="Visitors cannot see this page yet">
            Unpublished
          </span>
        )}
        {node.hidden && (
          <span className={styles.badge} title="Not shown in the sidebar or search">
            Hidden
          </span>
        )}
        {node.deprecated && <span className={styles.badge}>Deprecated</span>}
      </button>
      <span className={styles.actions}>
        {CAN_HAVE_CHILDREN.has(node.kind) && (
          <button
            type="button"
            className={styles.action}
            aria-label={`Add a page under ${node.title}`}
            title="Add a page inside"
            onClick={onCreate}
          >
            <Icon name="plus" className={styles.actionIcon} />
          </button>
        )}
        {DELETABLE.has(node.kind) && node.children.length === 0 && (
          <button
            type="button"
            className={styles.action}
            aria-label={`Delete ${node.title}`}
            title="Delete"
            onClick={onDelete}
          >
            <Icon name="trash" className={styles.actionIcon} />
          </button>
        )}
        <button
          type="button"
          className={`${styles.action} ${styles.handle}`}
          aria-label={`Move ${node.title}`}
          title="Drag to move"
          {...attributes}
          {...listeners}
        >
          <Icon name="grip" className={styles.actionIcon} />
        </button>
      </span>
    </li>
  );
}

/** The ids of the categories above a page, outermost first; null when the page is not in the tree. */
function pathTo(nodes: readonly EditorTreeNode[], id: number): number[] | null {
  for (const node of nodes) {
    if (node.id === id) return [];
    const below = pathTo(node.children, id);
    if (below) return [node.id, ...below];
  }
  return null;
}

export function PageTree({ tree, selectedId, onSelect, onCreate, onMove, onDelete }: PageTreeProps) {
  const [collapsed, setCollapsed] = useState<Set<number>>(() => readCollapsed(tree.section));
  const [collapsedSection, setCollapsedSection] = useState(tree.section);
  if (collapsedSection !== tree.section) {
    setCollapsedSection(tree.section);
    setCollapsed(readCollapsed(tree.section));
  }
  // Opening a page expands the categories above it, once: they can be collapsed again while it stays open.
  const [revealedId, setRevealedId] = useState<number | null>(null);
  if (selectedId !== revealedId) {
    const path = selectedId === null ? [] : pathTo(tree.nodes, selectedId);
    if (path) {
      setRevealedId(selectedId);
      if (path.some((id) => collapsed.has(id)))
        setCollapsed(new Set([...collapsed].filter((id) => !path.includes(id))));
    }
  }
  const flat = useMemo(() => flatten(tree.nodes, collapsed), [tree, collapsed]);
  const toggle = (id: number) => {
    setCollapsed((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      writeCollapsed(tree.section, next);
      return next;
    });
  };
  const [offset, setOffset] = useState(0);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(PromptKeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );
  const isCustom = tree.section === 'page';
  const titleOf = (id: string | number) => flat.find((f) => f.id === Number(id))?.node.title ?? 'the page';

  function onDragEnd(event: DragEndEvent) {
    setOffset(0);
    if (!event.over) return;
    const projection = projectMove(flat, Number(event.active.id), Number(event.over.id), event.delta.x, INDENT);
    if (projection) onMove(Number(event.active.id), projection);
  }

  return (
    <nav className={styles.tree} aria-label="Pages">
      <div className={styles.header}>
        {!isCustom && (
          <button type="button" className={`${styles.new} ${styles.newPrimary}`} onClick={() => onCreate(null, 'page')}>
            <Icon name="plus" className={styles.newIcon} /> New page
          </button>
        )}
        <button type="button" className={styles.new} onClick={() => onCreate(null, isCustom ? 'page' : 'category')}>
          <Icon name={isCustom ? 'plus' : 'folder'} className={styles.newIcon} /> New {isCustom ? 'page' : 'category'}
        </button>
        {!isCustom && (
          <button type="button" className={styles.new} onClick={() => onCreate(null, 'link')}>
            <Icon name="link" className={styles.newIcon} /> New link
          </button>
        )}
      </div>
      <DndContext
        sensors={sensors}
        collisionDetection={treeCollision}
        onDragMove={(event: DragMoveEvent) => setOffset(event.delta.x)}
        onDragEnd={onDragEnd}
        onDragCancel={() => setOffset(0)}
        accessibility={{
          announcements: {
            onDragStart: ({ active }) => `Picked up ${titleOf(active.id)}.`,
            onDragOver: ({ active, over }) =>
              over ? `${titleOf(active.id)} is over ${titleOf(over.id)}.` : `${titleOf(active.id)} is not over a page.`,
            onDragEnd: ({ active, over }) =>
              over ? `${titleOf(active.id)} was dropped at ${titleOf(over.id)}.` : `${titleOf(active.id)} was dropped.`,
            onDragCancel: ({ active }) => `Moving ${titleOf(active.id)} was cancelled.`,
          },
          screenReaderInstructions: {
            draggable:
              'To move a page, press space or enter. Use the arrow keys to move it, then space or enter to drop it, or escape to cancel.',
          },
        }}
      >
        <SortableContext items={flat.map((f) => f.id)} strategy={verticalListSortingStrategy}>
          <ul className={styles.list} data-offset={offset}>
            {flat.map((item) => (
              <Row
                key={item.id}
                item={item}
                selected={item.id === selectedId}
                collapsed={collapsed.has(item.id)}
                onToggle={() => toggle(item.id)}
                onSelect={() => onSelect(item.id)}
                onCreate={() => onCreate(item.id, 'page')}
                onDelete={() => onDelete(item.id)}
              />
            ))}
          </ul>
        </SortableContext>
      </DndContext>
      {flat.length === 0 && <p className={styles.empty}>No pages yet.</p>}
    </nav>
  );
}

export type { EditorTreeNode };
