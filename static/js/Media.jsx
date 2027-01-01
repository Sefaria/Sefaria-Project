import React from 'react';
import Sefaria from './sefaria/sefaria';
import PropTypes from 'prop-types';
import Component from 'react-class';

import { LoadingMessage } from './Misc';
import { PlayPauseButton, useLainingPlayer } from './LainingBar';
import { toClip } from './sefaria/lainingPlayer';

class MediaList extends Component {
  render() {
    const recordings = Sefaria.mediaByRef(this.props.srefs);
    if (!recordings.length) {
      return (
        <div className="mediaList empty">
          <LoadingMessage />
        </div>
      );
    }

    return (
      <div className="mediaList">
        <div className="mediaTitle">
          <div className="en">Torah Reading </div>
          <div className="he">קריאה בתורה</div>
        </div>
        {recordings.map((media) => (
          <Recording media={media} key={`${media.source}|${media.media_url}|${media.anchorRef}|${media.start_time}`} />
        ))}
      </div>
    );
  }
}
MediaList.propTypes = {
  srefs: PropTypes.array.isRequired,
};

const formatTime = (totalSeconds) => {
  const seconds = Math.max(0, Math.floor(totalSeconds || 0));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
};

const Recording = ({ media }) => {
  // One recording of the selected verse. Playing it reads on into the verses that follow (see lainingPlayer.js).
  const player = useLainingPlayer(true);
  const clip = toClip(media);
  const isCurrent = player.isCurrent(clip);
  const isPlaying = isCurrent && (player.status === 'playing' || player.status === 'loading');
  const time = isCurrent ? player.time : clip.start;

  return (
    <div className="media">
      <div className="title en">{media.source}</div>
      <div className="title he">{media.source_he}</div>
      <div className="description int-en">{media.description}</div>
      <div className="description int-he">{media.description_he}</div>
      <div className="panel">
        <div className="playTimeContainer">
          <PlayPauseButton isPlaying={isPlaying} onClick={() => player.toggle(clip)} />
          <span>{`${formatTime(time - clip.start)} / ${formatTime(clip.end - clip.start)}`}</span>
        </div>
        <div className="sliderContainer">
          <input
            type="range"
            min={clip.start}
            max={clip.end}
            value={time}
            step="any"
            className="slider"
            disabled={!isCurrent}
            aria-label={Sefaria._('media.audio_playback_position')}
            onChange={(event) => player.seek(parseFloat(event.currentTarget.value))}
          />
        </div>
      </div>
      <div className="meta">
        <span className="int-en">License: {media.license}</span>
        <span className="int-he">רישיון: {media.license}</span>
        <br />
        <span className="int-en">
          Source:{' '}
          <a href={media.source_site} target="_blank" rel="noreferrer">
            {media.source}
          </a>
        </span>
        <span className="int-he">
          מקור:{' '}
          <a href={media.source_site} target="_blank" rel="noreferrer">
            {media.source_he}
          </a>
        </span>
      </div>
    </div>
  );
};
Recording.propTypes = {
  media: PropTypes.object.isRequired,
};

export { MediaList };
