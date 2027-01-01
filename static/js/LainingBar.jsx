import React, { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import lainingPlayer, { PLAYBACK_RATES } from './sefaria/lainingPlayer';
import { findSegments, highlightWord } from './sefaria/wordHighlight';
import { reserveBottomBar } from './sefaria/launcherOffset';

const useLainingPlayer = (onEveryTick = false) => {
  // Re-renders with the player: on each change of verse, word or state, or also as the time advances
  const [, setVersion] = useState(0);
  useEffect(
    () =>
      lainingPlayer.subscribe((player, isTick) => {
        if (!isTick || onEveryTick) {
          setVersion((version) => version + 1);
        }
      }),
    [onEveryTick]
  );
  return lainingPlayer;
};

const PlayPauseButton = ({ isPlaying, onClick }) => (
  <button
    type="button"
    className={classNames({ lainingPlayButton: 1, isPlaying })}
    aria-label={Sefaria._(isPlaying ? 'media.pause_audio' : 'media.play_audio')}
    onClick={onClick}
  >
    <img src={isPlaying ? '/static/img/pause.svg' : '/static/img/play.svg'} alt="" />
  </button>
);
PlayPauseButton.propTypes = {
  isPlaying: PropTypes.bool.isRequired,
  onClick: PropTypes.func.isRequired,
};

const LainingBar = ({ openURL }) => {
  // Controls for the recording being played. They stay on screen wherever the reader goes, with the sidebar closed too.
  const player = useLainingPlayer();
  const bar = useRef();
  const { clip, status, wordIndex, rate, following, isActive } = player;

  useEffect(() => {
    highlightWord(clip, wordIndex);
  }, [clip, wordIndex]);
  useEffect(() => () => highlightWord(null), []);
  useEffect(() => (isActive ? reserveBottomBar(bar.current) : undefined), [isActive]);

  if (!isActive) {
    return null;
  }

  const isHebrew = Sefaria.interfaceLang === 'hebrew';
  const nextRate = PLAYBACK_RATES[(PLAYBACK_RATES.indexOf(rate) + 1) % PLAYBACK_RATES.length];
  const returnToVerse = () => {
    player.setFollowing(true);
    if (!findSegments(clip.ref).length) {
      openURL(`/${Sefaria.normRef(clip.ref)}`);
    }
  };

  return (
    <div className="lainingBar sans-serif" role="region" aria-label={Sefaria._('media.audio_player')} ref={bar}>
      <div className="lainingBarControls">
        <button
          type="button"
          className="lainingStep"
          aria-label={Sefaria._('media.previous_verse')}
          onClick={() => player.previous()}
        >
          <span className="lainingPrevious" />
        </button>
        <PlayPauseButton isPlaying={status === 'playing' || status === 'loading'} onClick={() => player.toggle()} />
        <button
          type="button"
          className="lainingStep"
          aria-label={Sefaria._('media.next_verse')}
          onClick={() => player.next()}
        >
          <span className="lainingNext" />
        </button>
      </div>
      <div className="lainingBarLabel" dir={isHebrew ? 'rtl' : 'ltr'}>
        <span className="lainingBarRef">{Sefaria._r(clip.ref)}</span>
        <span className="lainingBarSource" role={status === 'error' ? 'alert' : undefined}>
          {status === 'error' ? Sefaria._('media.audio_failed') : isHebrew ? clip.source_he : clip.source}
        </span>
      </div>
      {!following && (
        <button type="button" className="lainingReturn" onClick={returnToVerse}>
          {Sefaria._('media.return_to_verse')}
        </button>
      )}
      <button
        type="button"
        className="lainingRate"
        aria-label={`${Sefaria._('media.playback_speed')}: ${rate}×`}
        onClick={() => player.setRate(nextRate)}
      >
        {rate}×
      </button>
      <button
        type="button"
        className="lainingClose"
        aria-label={Sefaria._('media.close_audio_player')}
        onClick={() => player.stop()}
      >
        ×
      </button>
    </div>
  );
};
LainingBar.propTypes = {
  openURL: PropTypes.func.isRequired,
};

export { LainingBar, PlayPauseButton, useLainingPlayer };
