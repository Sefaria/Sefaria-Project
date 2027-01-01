/* Testing done using Jest */
// Torah readings play on from verse to verse and chapter to chapter, in one recording, until it runs out.
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: { _media: {}, ref: jest.fn(), getRef: jest.fn(), related: jest.fn() },
}));
import Sefaria from '../sefaria/sefaria';
import { LainingPlayer, clipsForSection, toClip, wordIndexAt } from '../sefaria/lainingPlayer';

const media = (ref, start, end, extra = {}) => ({
  anchorRef: ref,
  media_url: 'one.mp3',
  source: 'A',
  source_he: 'א',
  start_time: start,
  end_time: end,
  ...extra,
});

class FakeAudio {
  constructor() {
    this.listeners = {};
    this.paused = true;
    this.ended = false;
    this.seeking = false;
    this.readyState = 0;
    this.seeks = [];
    this._time = 0;
    FakeAudio.last = this;
  }
  addEventListener(type, callback) {
    this.listeners[type] = callback;
  }
  get currentTime() {
    return this._time;
  }
  set currentTime(time) {
    this._time = time;
    this.seeks.push(time);
  }
  load() {
    this.paused = true;
    this.readyState = 1;
    this.listeners.loadedmetadata();
  }
  play() {
    this.paused = false;
    return Promise.resolve();
  }
  pause() {
    this.paused = true;
  }
  reach(time) {
    this._time = time;
    this.listeners.timeupdate();
  }
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

describe('lainingPlayer', () => {
  let player, audio;
  const start = (ref) => {
    player.play(toClip(Sefaria._media[ref].find((m) => m.source === 'A')));
    audio = FakeAudio.last;
  };

  beforeEach(() => {
    window.Audio = FakeAudio;
    window.requestAnimationFrame = () => 0; // the tests move the time on through timeupdate
    Sefaria._media = {
      'Genesis 1:1': [
        media('Genesis 1:1', '2.0', '9.0', { words: [[2, 4], [4, 6]] }), // prettier-ignore
        media('Genesis 1:1', 0, 5, { source: 'B', media_url: 'b.mp3' }),
      ],
      'Genesis 1:2': [
        media('Genesis 1:2', 0, 5, { source: 'B', media_url: 'b2.mp3' }),
        media('Genesis 1:2', '9.0', '20.0'),
      ],
      'Genesis 1:10': [media('Genesis 1:10', 30, 40)],
    };
    Sefaria.ref = jest.fn(() => ({ next: 'Genesis 2' }));
    Sefaria.related = jest.fn((ref, callback) => {
      Sefaria._media['Genesis 2:1'] = [media('Genesis 2:1', 3, 8, { media_url: 'two.mp3' })];
      callback();
    });
    player = new LainingPlayer();
  });
  afterEach(() => player.stop());

  it('orders a section by verse number and keeps to one source', () => {
    const clips = clipsForSection(Sefaria._media, 'Genesis 1', 'A');
    expect(clips.map((c) => [c.ref, c.start])).toEqual([
      ['Genesis 1:1', 2],
      ['Genesis 1:2', 9],
      ['Genesis 1:10', 30],
    ]);
  });

  it('prefers the file being played where a source has a verse twice', () => {
    Sefaria._media['Genesis 1:2'].unshift(media('Genesis 1:2', 1, 2, { media_url: 'other.mp3' }));
    expect(clipsForSection(Sefaria._media, 'Genesis 1', 'A', 'one.mp3')[1].url).toBe('one.mp3');
  });

  it('finds the word being read, and none in a pause', () => {
    const words = [[1, 2], [3, 4]]; // prettier-ignore
    expect([0.5, 1, 1.99, 2.5, 3, 4].map((t) => wordIndexAt(words, t))).toEqual([-1, 0, 0, -1, 1, -1]);
    expect(wordIndexAt(null, 1)).toBe(-1);
  });

  it('starts at the verse and tells subscribers of each word', () => {
    const words = [];
    player.subscribe((p, isTick) => !isTick && words.push(p.wordIndex));
    start('Genesis 1:1');
    expect(audio.currentTime).toBe(2);
    audio.reach(3);
    audio.reach(4.5);
    audio.reach(7);
    expect(words.slice(-3)).toEqual([0, 1, -1]);
  });

  it('reads on into the next verse without a seek when it follows directly', () => {
    start('Genesis 1:1');
    audio.seeks = [];
    audio.reach(9.02);
    expect(player.clip.ref).toBe('Genesis 1:2');
    expect(player.status).toBe('playing');
    expect(audio.seeks).toEqual([]);
    audio.reach(20.01); // verse 10 starts later in the file
    expect(player.clip.ref).toBe('Genesis 1:10');
    expect(audio.seeks).toEqual([30]);
  });

  it('reads on into the next chapter, in another file', async () => {
    start('Genesis 1:10');
    audio.reach(40);
    await flush();
    expect(player.clip.ref).toBe('Genesis 2:1');
    expect(audio.src).toBe('two.mp3');
    expect(audio.currentTime).toBe(3);
    expect(audio.paused).toBe(false);
  });

  it('stops at the end of a recording, and can read the verse again', async () => {
    Sefaria.related = jest.fn((ref, callback) => callback());
    start('Genesis 1:10');
    audio.reach(40);
    await flush();
    expect(player.status).toBe('paused');
    expect(player.clip.ref).toBe('Genesis 1:10');
    player.play();
    expect(audio.currentTime).toBe(30);
    expect(player.status).toBe('playing');
  });

  it('does not start again if it was closed while the next chapter was loading', async () => {
    let answer;
    Sefaria.related = jest.fn((ref, callback) => (answer = callback));
    start('Genesis 1:10');
    audio.reach(40);
    await flush();
    expect(player.status).toBe('loading');
    player.stop();
    Sefaria._media['Genesis 2:1'] = [media('Genesis 2:1', 3, 8)];
    answer();
    await flush();
    expect(player.isActive).toBe(false);
    expect(audio.paused).toBe(true);
  });

  it('pauses and resumes in place', () => {
    start('Genesis 1:1');
    audio.reach(5);
    player.toggle();
    expect([player.status, audio.paused]).toEqual(['paused', true]);
    player.toggle();
    expect([player.status, audio.paused, audio.currentTime]).toEqual(['playing', false, 5]);
  });

  it('goes back to the start of the verse, or to the verse before', () => {
    start('Genesis 1:2');
    audio.reach(15);
    player.previous();
    expect([player.clip.ref, audio.currentTime]).toEqual(['Genesis 1:2', 9]);
    player.previous();
    expect([player.clip.ref, audio.currentTime]).toEqual(['Genesis 1:1', 2]);
  });

  it('keeps its speed from file to file', () => {
    player.setRate(0.75);
    start('Genesis 1:1');
    expect(audio.playbackRate).toBe(0.75);
  });

  it('reports a recording that cannot be played', () => {
    start('Genesis 1:1');
    audio.listeners.error();
    expect(player.status).toBe('error');
  });
});
