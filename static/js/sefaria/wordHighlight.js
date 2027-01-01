// Marks one word of a verse in the reader while it is read aloud.
//
// The word is marked with the CSS Custom Highlight API, which colors a stretch of text without changing the page's
// HTML. The verse is HTML that React sets and that carries links, footnotes and enlarged letters, often in the middle
// of a word, so wrapping words in tags would risk breaking it. Browsers without the API show only the verse highlight.
//
// Words are matched by their number in the verse, not by spelling, so that it makes no difference whether the reader
// shows vowels and cantillation marks. What counts as a word here must agree with scripts/torah_audio.

export const HIGHLIGHT_NAME = 'laining-word';

const MAQAF = '\u05BE';
const PASEQ = '\u05C0';
const HEBREW_LETTER = /[\u05D0-\u05EA]/;
const NOT_READ = 'sup, .footnote';

export function getWordRanges(segment) {
  // A DOM Range for each word read aloud in a `.segment` element's Hebrew text
  const primary = segment.querySelector('.contentSpan.primary.he');
  if (!primary) {
    return [];
  }
  const ranges = [];
  let start = null;
  let end = null;
  let word = '';
  let closing = null; // inside a (written form that is not read) or a {section mark}, the bracket that ends it

  const finishWord = () => {
    if (start && HEBREW_LETTER.test(word)) {
      const range = document.createRange();
      range.setStart(start.node, start.offset);
      range.setEnd(end.node, end.offset);
      ranges.push(range);
    }
    start = end = null;
    word = '';
  };

  const visit = (node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.nodeValue;
      for (let i = 0; i < text.length; i++) {
        const char = text[i];
        if (closing) {
          closing = char === closing ? null : closing;
        } else if (char === '(' || char === '{') {
          finishWord();
          closing = char === '(' ? ')' : '}';
        } else if (/\s/.test(char) || char === MAQAF || char === PASEQ || char === '|') {
          finishWord();
        } else {
          start = start || { node, offset: i };
          end = { node, offset: i + 1 };
          word += char;
        }
      }
    } else if (node.nodeType === Node.ELEMENT_NODE) {
      if (node.tagName === 'BR') {
        finishWord();
      } else if (!node.matches(NOT_READ)) {
        node.childNodes.forEach(visit);
      }
    }
  };
  visit(primary);
  finishWord();
  return ranges;
}

export function findSegments(ref, container = document) {
  return Array.from(container.querySelectorAll('.basetext .segment')).filter(
    (segment) => segment.getAttribute('data-ref') === ref
  );
}

export function getWordRange(segment, clip, wordIndex) {
  // null unless the verse on the page has exactly the words that were timed: a version with a different text, or a
  // translation, would have the wrong words marked
  if (!clip?.words || wordIndex < 0) {
    return null;
  }
  const ranges = getWordRanges(segment);
  return ranges.length === clip.words.length ? ranges[wordIndex] : null;
}

const isSupported = () => typeof CSS !== 'undefined' && !!CSS.highlights && typeof Highlight !== 'undefined';

export function highlightWord(clip, wordIndex) {
  if (!isSupported()) {
    return;
  }
  const ranges = clip
    ? findSegments(clip.ref)
        .map((segment) => getWordRange(segment, clip, wordIndex))
        .filter(Boolean)
    : [];
  if (ranges.length) {
    CSS.highlights.set(HIGHLIGHT_NAME, new Highlight(...ranges));
  } else {
    CSS.highlights.delete(HIGHLIGHT_NAME);
  }
}
