// The one audio player behind the "Torah Readings" sidebar.
//
// It lives outside React because reading continues from verse to verse: the sidebar re-renders (or closes)
// each time the verse changes, and the sound must not stop when it does. Components subscribe to it.
//
// A "clip" is one item of `/api/related`'s `media` list: one verse of one recording, with its start and end
// time in a longer audio file, and, where we have them, `words`: a [start, end] pair for each word of the verse.
import Sefaria from './sefaria';

// Verses closer together than this in the same file are played through, with no seek between them
const SEAMLESS_GAP = 0.3;
// "Previous" returns to the start of the verse, unless it has only just begun
const RESTART_THRESHOLD = 2;
const NEXT_SECTION_TIMEOUT = 15000;
export const PLAYBACK_RATES = [0.75, 1, 1.25, 1.5];

export const sectionOf = (ref) => ref.replace(/:\d+$/, '');
const verseOf = (ref) => parseInt(ref.match(/:(\d+)$/)?.[1], 10);

export const toClip = (media) => ({
  ref: media.anchorRef,
  url: media.media_url,
  source: media.source,
  source_he: media.source_he,
  start: parseFloat(media.start_time), // some records hold these as strings
  end: parseFloat(media.end_time),
  words: media.words || null,
});

export const isSameClip = (a, b) =>
  !!a && !!b && a.ref === b.ref && a.url === b.url && a.source === b.source && a.start === b.start;

export const wordIndexAt = (words, time) =>
  words ? words.findIndex(([start, end]) => time >= start && time < end) : -1;

export function clipsForSection(mediaByRef, sectionRef, source, preferredUrl = null) {
  // The clips of one source for each verse of a section, in verse order. Where a source has a verse twice
  // (weekly readings overlap), the one in `preferredUrl` is chosen, so that the same file goes on playing.
  const clips = [];
  Object.keys(mediaByRef).forEach((ref) => {
    if (sectionOf(ref) !== sectionRef || isNaN(verseOf(ref))) {
      return;
    }
    const ofSource = mediaByRef[ref].filter((m) => m.source === source && m.anchorRef === ref);
    const media = ofSource.find((m) => m.media_url === preferredUrl) || ofSource[0];
    media && clips.push(toClip(media));
  });
  return clips.sort((a, b) => verseOf(a.ref) - verseOf(b.ref));
}

export class LainingPlayer {
  constructor() {
    this.clip = null;
    this.status = 'idle'; // idle | playing | paused | loading (waiting for the next section) | error
    this.time = 0;
    this.wordIndex = -1;
    this.following = true; // whether the reader scrolls along
    this.rate = 1;
    this._subscribers = new Set();
    this._audio = null;
    this._frame = null;
    this._request = 0; // increases with each command, so that an answer to an older one is dropped
    this._pendingSeek = null;
    this._nextSections = {};
  }

  // `callback(player, isTick)`: isTick is true when only the time has moved on.
  subscribe(callback) {
    this._subscribers.add(callback);
    return () => this._subscribers.delete(callback);
  }
  _notify(isTick = false) {
    this._subscribers.forEach((callback) => callback(this, isTick));
  }

  get isActive() {
    return !!this.clip;
  }

  isCurrent(clip) {
    return isSameClip(this.clip, clip);
  }

  _getAudio() {
    if (!this._audio) {
      const audio = new window.Audio();
      audio.preload = 'auto';
      audio.addEventListener('loadedmetadata', () => {
        if (this._pendingSeek !== null) {
          audio.currentTime = this._pendingSeek;
          this._pendingSeek = null;
        }
      });
      // Animation frames stop in a background tab; timeupdate keeps the reading going there
      audio.addEventListener('timeupdate', () => this._tick());
      audio.addEventListener('ended', () => this.status === 'playing' && this._advance());
      // The browser itself can pause: headphones unplugged, media keys, a phone call
      audio.addEventListener('pause', () => {
        if (this.status === 'playing' && !audio.ended && audio.paused) {
          this._setStatus('paused');
        }
      });
      audio.addEventListener('play', () => this.status === 'paused' && this._setStatus('playing'));
      audio.addEventListener('error', () => this.isActive && this._setStatus('error'));
      this._audio = audio;
    }
    return this._audio;
  }

  _setStatus(status) {
    this.status = status;
    if (status === 'playing') {
      this._startFrames();
    }
    this._notify();
  }

  _startFrames() {
    window.cancelAnimationFrame(this._frame);
    const onFrame = () => {
      if (this.status !== 'playing') {
        return;
      }
      this._tick();
      this._frame = window.requestAnimationFrame(onFrame);
    };
    this._frame = window.requestAnimationFrame(onFrame);
  }

  _tick() {
    const audio = this._audio;
    if (this.status !== 'playing' || !this.clip || this._pendingSeek !== null || audio.seeking) {
      return;
    }
    if (audio.currentTime >= this.clip.end) {
      this._advance();
      return;
    }
    this._setTime(audio.currentTime);
  }

  _setTime(time) {
    this.time = time;
    const wordIndex = wordIndexAt(this.clip.words, time);
    const wordChanged = wordIndex !== this.wordIndex;
    this.wordIndex = wordIndex;
    this._notify(!wordChanged);
  }

  _seekAudio(time) {
    const audio = this._getAudio();
    if (audio.readyState >= 1) {
      audio.currentTime = time;
    } else {
      this._pendingSeek = time;
    }
  }

  _setClip(clip, time = clip.start, seek = true) {
    const audio = this._getAudio();
    if (this._url !== clip.url || this.status === 'error') {
      this._url = clip.url;
      this._pendingSeek = time;
      audio.src = clip.url;
      audio.load();
    } else if (seek) {
      this._seekAudio(time);
    }
    audio.playbackRate = audio.defaultPlaybackRate = this.rate;
    this.clip = clip;
    this.time = time;
    this.wordIndex = wordIndexAt(clip.words, time);
    this._prepareNextSection();
  }

  _startAudio() {
    const request = this._request;
    const started = this._getAudio().play();
    this._setStatus('playing');
    started?.catch((error) => {
      // AbortError: another command came before the sound began, which is not a failure
      if (request === this._request && error.name !== 'AbortError') {
        this._setStatus(error.name === 'NotAllowedError' ? 'paused' : 'error');
      }
    });
  }

  play(clip = this.clip) {
    if (!clip) {
      return;
    }
    this._request += 1;
    if (!this.isCurrent(clip) || this.status === 'error') {
      this.following = true;
      this._setClip(clip);
    } else if (this.time >= clip.end - 0.05) {
      this._setClip(clip); // finished: read it again
    }
    this._startAudio();
  }

  pause() {
    this._request += 1;
    this.status = 'paused';
    this._getAudio().pause();
    this._notify();
  }

  toggle(clip = this.clip) {
    if (this.isCurrent(clip) && (this.status === 'playing' || this.status === 'loading')) {
      this.pause();
    } else {
      this.play(clip);
    }
  }

  stop() {
    this._request += 1;
    this.status = 'idle';
    this._audio?.pause();
    this.clip = null;
    this.wordIndex = -1;
    this._notify();
  }

  seek(time) {
    if (!this.clip) {
      return;
    }
    const target = Math.min(Math.max(time, this.clip.start), this.clip.end);
    this._seekAudio(target);
    this._setTime(target);
  }

  setRate(rate) {
    this.rate = rate;
    if (this._audio) {
      this._audio.playbackRate = this._audio.defaultPlaybackRate = rate;
    }
    this._notify();
  }

  setFollowing(following) {
    if (this.following !== following) {
      this.following = following;
      this._notify();
    }
  }

  _sectionClips() {
    return clipsForSection(Sefaria._media, sectionOf(this.clip.ref), this.clip.source, this.clip.url);
  }

  _neighborInSection(step) {
    const clips = this._sectionClips();
    const index = clips.findIndex((clip) => clip.ref === this.clip.ref);
    return index === -1 ? null : clips[index + step] || null;
  }

  async previous() {
    if (!this.clip) {
      return;
    }
    const previous = this._neighborInSection(-1);
    const restart = !previous || this.time - this.clip.start > RESTART_THRESHOLD;
    this._jump(restart ? this.clip : previous);
  }

  async next() {
    if (this.clip) {
      await this._advance(true);
    }
  }

  _jump(clip) {
    this._request += 1;
    const wasPlaying = this.status === 'playing' || this.status === 'loading';
    this.following = true;
    this._setClip(clip);
    wasPlaying ? this._startAudio() : this._notify();
  }

  async _advance(byUser = false) {
    // Go on to the next verse, into the next chapter if need be. At the end of the recording, stop there.
    const inSection = this._neighborInSection(1);
    if (inSection) {
      this._continueTo(inSection, byUser);
      return;
    }
    const wasPlaying = this.status === 'playing';
    const request = ++this._request;
    this.status = 'loading'; // before pausing, so the pause isn't taken for the user's
    this._audio.pause();
    this._notify();
    const next = await this._firstClipOfNextSection();
    if (request !== this._request) {
      return; // the user has done something else in the meantime
    }
    if (next) {
      this.status = wasPlaying ? 'playing' : 'paused';
      this._continueTo(next, byUser);
    } else {
      this.time = byUser ? this.time : this.clip.end;
      this.wordIndex = -1;
      this._setStatus('paused');
    }
  }

  _continueTo(clip, byUser) {
    if (byUser) {
      this._jump(clip);
      return;
    }
    const audio = this._audio;
    const isSeamless =
      clip.url === this.clip.url && !audio.ended && Math.abs(clip.start - audio.currentTime) < SEAMLESS_GAP;
    this._setClip(clip, isSeamless ? Math.max(clip.start, audio.currentTime) : clip.start, !isSeamless);
    audio.paused ? this._startAudio() : this._notify();
  }

  _prepareNextSection() {
    // Ask for the next chapter's recordings while the last verse but one is read, so that there is no wait
    const clips = this._sectionClips();
    const index = clips.findIndex((clip) => clip.ref === this.clip.ref);
    if (index >= clips.length - 2) {
      this._loadNextSection(sectionOf(this.clip.ref));
    }
  }

  _loadNextSection(sectionRef) {
    // Resolves to the ref of the section after `sectionRef` once its media is in Sefaria._media, or to null
    if (!this._nextSections[sectionRef]) {
      const load = async () => {
        const section = Sefaria.ref(sectionRef) || (await Sefaria.getRef(sectionRef));
        if (!section?.next) {
          return null;
        }
        await new Promise((resolve, reject) => {
          const timer = setTimeout(() => reject(new Error('Timed out')), NEXT_SECTION_TIMEOUT);
          Sefaria.related(section.next, () => {
            clearTimeout(timer);
            resolve();
          });
        });
        return section.next;
      };
      this._nextSections[sectionRef] = load().catch(() => {
        delete this._nextSections[sectionRef]; // so that it can be tried again
        return null;
      });
    }
    return this._nextSections[sectionRef];
  }

  async _firstClipOfNextSection() {
    const { source, url, ref } = this.clip;
    const nextSection = await this._loadNextSection(sectionOf(ref));
    return nextSection ? clipsForSection(Sefaria._media, nextSection, source, url)[0] || null : null;
  }
}

const lainingPlayer = new LainingPlayer();
export default lainingPlayer;
