// The history icon's state, shared by the icons (in the header or the reader bar) and the prompts (mounted by
// ReaderApp): its list is open, or a prompt points at it.
import { useCallback, useEffect, useState } from 'react';

const listeners = new Set();
const iconState = { listOpen: false, prompt: false };

const updateIconState = (changes) => {
  Object.assign(iconState, changes);
  listeners.forEach((listener) => listener({ ...iconState }));
};

const useIconState = () => {
  const [state, setState] = useState({ ...iconState });
  useEffect(() => {
    listeners.add(setState);
    return () => listeners.delete(setState);
  }, []);
  return state;
};

// An icon's own list: [open, setOpen], keeping the shared state in step
const useListOpen = () => {
  const [open, setOpen] = useState(false);
  const setListOpen = useCallback((isOpen) => {
    setOpen(isOpen);
    updateIconState({ listOpen: isOpen });
  }, []);
  return [open, setListOpen];
};

export { updateIconState, useIconState, useListOpen };
