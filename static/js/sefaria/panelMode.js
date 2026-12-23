// What a reader panel is showing, from its state.

// The panel holds a text, alone or with its connections (mobile)
export const isTextMode = (mode) => mode === 'Text' || mode === 'TextAndConnections';

// A text is on screen in this panel, not a menu or a table of contents over it
export const isViewingText = (panel) => !!panel && !panel.menuOpen && isTextMode(panel.mode);
