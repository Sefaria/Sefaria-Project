/* Testing done using Jest */
// Words of a verse are found by number, whatever markup, vowels or marks the reader shows.
import { getWordRange, getWordRanges } from '../sefaria/wordHighlight';

// This version of jsdom has no ranges. Enough of one to read back its text, which may run over several text nodes:
class FakeRange {
  setStart(node, offset) {
    this.start = { node, offset };
  }
  setEnd(node, offset) {
    this.end = { node, offset };
  }
  toString() {
    const { start, end } = this;
    if (start.node === end.node) {
      return start.node.nodeValue.slice(start.offset, end.offset);
    }
    let root = start.node;
    while (root.parentNode) {
      root = root.parentNode;
    }
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    walker.currentNode = start.node;
    let text = start.node.nodeValue.slice(start.offset);
    while (walker.nextNode() !== end.node) {
      text += walker.currentNode.nodeValue;
    }
    return text + end.node.nodeValue.slice(0, end.offset);
  }
}
beforeAll(() => {
  document.createRange = () => new FakeRange();
});

const segment = (html, classes = 'contentSpan he primary') => {
  const el = document.createElement('div');
  el.innerHTML = `<p class="segmentText"><span class="${classes}">${html}</span></p>`;
  return el;
};
const words = (html) => getWordRanges(segment(html)).map((range) => range.toString());

describe('getWordRanges', () => {
  it('keeps a word whole across an enlarged letter', () => {
    expect(words('<big>בְּ</big>רֵאשִׁ֖ית בָּרָ֣א אֱלֹהִ֑ים ')).toEqual(['בְּרֵאשִׁ֖ית', 'בָּרָ֣א', 'אֱלֹהִ֑ים']);
  });

  it('splits at a maqaf, and skips a paseq and section marks', () => {
    expect(
      words(
        'אֱלֹהִ֤ים&thinsp;<small>׀</small>&thinsp;לָאוֹר֙ וַֽיְהִי־עֶ֥רֶב אֶחָֽד׃&nbsp;<span class="mam-spi-pe">{פ}</span><br>'
      )
    ).toEqual(['אֱלֹהִ֤ים', 'לָאוֹר֙', 'וַֽיְהִי', 'עֶ֥רֶב', 'אֶחָֽד׃']);
    expect(words('י֥וֹם אֶחָֽד׃ (פ)')).toHaveLength(2);
  });

  it('counts the same words without vowels', () => {
    expect(words('ויהי ערב ויהי בקר')).toHaveLength(4);
    expect(words('וַֽיְהִי־עֶ֥רֶב וַֽיְהִי־בֹ֖קֶר')).toHaveLength(4);
  });

  it('skips footnotes, and the written form of a word read otherwise', () => {
    expect(
      words(
        '<span class="mam-kq"><span class="mam-kq-k">(הוצא)</span> <span class="mam-kq-q">[הַיְצֵ֣א]</span></span> אִתָּ֔ךְ<sup class="footnote-marker">*</sup><i class="footnote">הערה כאן</i>'
      )
    ).toEqual(['[הַיְצֵ֣א]', 'אִתָּ֔ךְ']);
  });
});

describe('getWordRange', () => {
  const clip = { words: [[0, 1], [1, 2]] }; // prettier-ignore

  it('marks nothing when the text on the page has other words than were timed', () => {
    expect(getWordRange(segment('בראשית ברא'), clip, 1).toString()).toBe('ברא');
    expect(getWordRange(segment('בראשית ברא אלהים'), clip, 1)).toBeNull();
  });

  it('marks nothing between words, without timings, or in a translation', () => {
    expect(getWordRange(segment('בראשית ברא'), clip, -1)).toBeNull();
    expect(getWordRange(segment('בראשית ברא'), { words: null }, 0)).toBeNull();
    expect(getWordRange(segment('אין אנהייב', 'contentSpan he translation'), clip, 0)).toBeNull();
  });
});
