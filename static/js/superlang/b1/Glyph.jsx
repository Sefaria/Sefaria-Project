import React from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';

/**
 * The living glyph: an A|א tile whose filled cells are the languages on screen and whose split is the layout.
 * register "site" is a pill in the UI fonts (Roboto/Heebo); "text" is a square tile in the book fonts.
 * split: "stacked" (א over A), "heRight" (A|א) or "heLeft" (א|A). Always drawn left to right, so it reads
 * the same in either interface direction. Decorative: the control that holds it carries the accessible name.
 */
const Glyph = ({ register = 'text', en, he, split = 'heRight', size = 'md', className }) => {
  const cell = (lang) => (
    <span
      key={lang}
      className={classNames('sl-b1-cell', `sl-b1-cell--${lang}`, lang === 'en' ? { 'is-on': en } : { 'is-on': he })}
    >
      {lang === 'en' ? 'A' : 'א'}
    </span>
  );
  const order = split === 'heRight' ? ['en', 'he'] : ['he', 'en'];
  return (
    <span
      aria-hidden="true"
      dir="ltr"
      className={classNames(
        'sl-b1-glyph',
        `sl-b1-glyph--${register}`,
        `sl-b1-glyph--${size}`,
        split === 'stacked' ? 'sl-b1-glyph--col' : 'sl-b1-glyph--row',
        { 'is-both': en && he, 'is-none': !en && !he },
        className
      )}
    >
      {cell(order[0])}
      <span className="sl-b1-rule" />
      {cell(order[1])}
    </span>
  );
};
Glyph.propTypes = {
  register: PropTypes.oneOf(['site', 'text']),
  en: PropTypes.bool,
  he: PropTypes.bool,
  split: PropTypes.oneOf(['stacked', 'heRight', 'heLeft']),
  size: PropTypes.oneOf(['sm', 'md', 'lg']),
  className: PropTypes.string,
};

export default Glyph;
