import React from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import { InterfaceText } from './Misc';
import JEWISH_CALENDAR from './jewishCalendarData';

// Each kind has its own dot shape on the axis; the legend is drawn from this list.
const KINDS = {
  major: { en: 'Major holiday', he: 'חג' },
  minor: { en: 'Minor holiday or season', he: 'מועד או תקופה' },
  fast: { en: 'Fast', he: 'צום' },
  shabbat: { en: 'Special Shabbat', he: 'שבת מיוחדת' },
  modern: { en: 'Israeli national day', he: 'יום לאומי בישראל' },
};

const Dot = ({ kind }) => <span className={classNames('jewishCalendarDot', kind)} aria-hidden="true" />;
Dot.propTypes = { kind: PropTypes.oneOf(Object.keys(KINDS)).isRequired };

const Holiday = ({ holiday, side }) => (
  <li className={classNames('jewishCalendarHoliday', side)} id={holiday.id}>
    <div className="jewishCalendarDate">
      <strong>
        <InterfaceText text={holiday.date} />
      </strong>
      <InterfaceText text={holiday.hebrewDate} />
    </div>
    <Dot kind={holiday.kind} />
    <article className="jewishCalendarCard">
      <div className="jewishCalendarKind">
        <InterfaceText text={KINDS[holiday.kind]} />
      </div>
      <h3>
        <InterfaceText text={holiday.title} />
      </h3>
      <p>
        <InterfaceText text={holiday.blurb} />
      </p>
      <ul>
        {holiday.links.map((link) => (
          <li key={link.url}>
            <a href={link.url}>
              <InterfaceText text={link.title} />
            </a>
          </li>
        ))}
      </ul>
    </article>
  </li>
);
Holiday.propTypes = {
  holiday: PropTypes.object.isRequired,
  side: PropTypes.oneOf(['start', 'end']).isRequired,
};

const Month = ({ month, firstIndex }) => (
  <section className="jewishCalendarMonth">
    <h2>
      <span className="jewishCalendarMonthNames">
        <span lang="en">{month.title.en}</span>
        <span lang="he" dir="rtl">
          {month.title.he}
        </span>
      </span>
      <span className="jewishCalendarMonthDates">
        <InterfaceText text={month.dates} />
      </span>
    </h2>
    <ol>
      {month.holidays.map((holiday, i) => (
        <Holiday key={holiday.id} holiday={holiday} side={(firstIndex + i) % 2 ? 'end' : 'start'} />
      ))}
    </ol>
  </section>
);
Month.propTypes = {
  month: PropTypes.object.isRequired,
  firstIndex: PropTypes.number.isRequired,
};

const JewishCalendarPage = () => {
  let holidaysSoFar = 0;
  const months = JEWISH_CALENDAR.map((month) => {
    const firstIndex = holidaysSoFar;
    holidaysSoFar += month.holidays.length;
    return <Month key={month.title.en} month={month} firstIndex={firstIndex} />;
  });

  return (
    <div className="readerNavMenu jewishCalendarPage sans-serif">
      <div className="content">
        <div className="jewishCalendar">
          <header>
            <h1>
              <InterfaceText text={{ en: 'The Jewish Calendar', he: 'לוח השנה העברי' }} />
            </h1>
            <p>
              <InterfaceText
                text={{
                  en: 'The holidays, fasts and special days of 2027, with texts to learn for each one. Holidays begin at sundown on the evening before the date shown. Dates follow the Diaspora calendar.',
                  he: 'החגים, הצומות והימים המיוחדים של שנת 2027, עם מקורות ללימוד לכל אחד מהם. החגים מתחילים בשקיעה בערב שלפני התאריך המצוין. התאריכים לפי מנהג התפוצות.',
                }}
              />
            </p>
            <ul className="jewishCalendarLegend">
              {Object.entries(KINDS).map(([kind, name]) => (
                <li key={kind}>
                  <Dot kind={kind} />
                  <InterfaceText text={name} />
                </li>
              ))}
            </ul>
          </header>
          {months}
        </div>
      </div>
    </div>
  );
};

export default JewishCalendarPage;
