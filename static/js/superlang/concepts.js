import a1 from './a1';
import a2 from './a2';
import b1 from './b1';
import b2 from './b2';

// The concepts the toolkit switches between. `slots` maps a slot name (see README.md) to a component.
export const CONCEPTS = {
  today: {
    id: 'today',
    label: 'Today',
    name: 'Production',
    blurb: 'Globe, book-page A/א, reader "A" menu and Resources › Translations, as on sefaria.org.',
    slots: {},
  },
  a1: {
    id: 'a1',
    label: 'A1',
    name: 'One Glyph, Many Faces',
    blurb: 'One Aא mark in the header opens a docked panel: this text, book or all texts on top, site language below.',
    slots: a1,
  },
  a2: {
    id: 'a2',
    label: 'A2',
    name: 'Site Globe, Text Bar',
    blurb: 'The globe only switches the site. A chip bar under every text title holds every text setting.',
    slots: a2,
  },
  b1: {
    id: 'b1',
    label: 'B1',
    name: 'The Living Glyph',
    blurb: 'One A|א tile everywhere; its filled halves show what is on screen and its split shows the layout.',
    slots: b1,
  },
  b2: {
    id: 'b2',
    label: 'B2',
    name: 'Running Heads',
    blurb: 'No icon. Each text column carries its own head for language, version and marks.',
    slots: b2,
  },
};
