import React from 'react';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';

// POC: the holiday is fixed to Purim 5787. Later this should be chosen by date and come from the topic data.
const NEXT_HOLIDAY = {
  title: { en: 'Purim', he: 'פורים' },
  url: '/topics/purim',
  image: {
    src: 'https://storage.googleapis.com/img.sefaria.org/topics/purim-0f0d85bc-66cb-11f0-b59a-82d428f2b86d.png',
    caption: {
      en: 'Purim painting, Safed, 19th century. Collection of Isaac Einhorn, Tel Aviv. (Erich Lessing/Art Resource NY)',
      he: 'פורים, צפת, המאה ה־19. מתוך האוסף של יצחק איינהורן, תל אביב. (Erich Lessing/Art Resource NY)',
    },
  },
  dates: [
    {
      en: 'Mon. night – Tue., March 22–23, 2027',
      he: 'שני בערב – שלישי, 22–23 במרץ 2027',
    },
    { en: '14 Adar II 5787', he: 'י״ד באדר ב׳ תשפ״ז' },
    { en: 'Shushan Purim (Jerusalem): March 24', he: 'שושן פורים (ירושלים): 24 במרץ' },
  ],
  blurb: {
    en: 'Purim celebrates the rescue of the Jews of ancient Persia from Haman’s decree, as told in the Book of Esther. It is a day of joy and generosity: hearing the Megillah, sending gifts of food, giving to those in need, and sharing a festive meal.',
    he: 'פורים הוא חג לזכר הצלתם של יהודי פרס מגזרת המן, כמסופר במגילת אסתר. זהו יום של שמחה ונתינה: קריאת המגילה, משלוח מנות, מתנות לאביונים וסעודת פורים.',
  },
  sections: [
    {
      title: { en: 'The Megillah', he: 'המגילה' },
      links: [
        { url: '/Esther', title: { en: 'The Book of Esther', he: 'מגילת אסתר' } },
        { url: '/Megillah.2a', title: { en: 'Talmud, Tractate Megillah', he: 'תלמוד, מסכת מגילה' } },
        {
          url: '/Mishneh_Torah%2C_Scroll_of_Esther_and_Hanukkah.2',
          title: { en: 'Laws of the Megillah and Purim', he: 'הלכות מגילה ופורים' },
          note: { en: 'Mishneh Torah', he: 'משנה תורה' },
        },
      ],
    },
    {
      title: { en: 'Essays', he: 'מאמרים' },
      links: [
        {
          url: '/Ceremony_and_Celebration_Family_Edition%2C_The_Hagim%2C_Purim%2C_Purim_in_a_Nutshell',
          title: { en: 'Purim in a Nutshell', he: 'פורים על קצה המזלג' },
          note: { en: 'Rabbi Jonathan Sacks', he: 'הרב יונתן זקס' },
        },
        {
          url: '/Torah_of_the_Mothers%2C_II%3B_Readings_of_Biblical_Texts.4',
          title: { en: 'Between Lines and Behind Masks', he: 'בין השורות ומאחורי המסכות' },
          note: { en: 'Ilana Goldstein Saks', he: 'אילנה גולדשטיין סאקס' },
        },
        {
          url: '/Pur_Hu_HaGoral%3B_Homilies_for_Purim%2C_Part_II%3B_Purim%2C_Flashes_of_Fire.16',
          title: { en: 'Topsy-Turvy Day', he: 'פורים, רשפי אש' },
          note: { en: 'Rav Shagar', he: 'הרב שג״ר' },
        },
      ],
    },
    {
      title: { en: 'Special Readings', he: 'קריאות מיוחדות' },
      links: [
        {
          url: '/Deuteronomy.25.17-19',
          title: { en: 'Shabbat Zakhor', he: 'שבת זכור' },
          note: { en: 'Deuteronomy 25:17-19', he: 'דברים כ״ה:י״ז-י״ט' },
        },
        {
          url: '/I_Samuel.15.2-34',
          title: { en: 'Haftarah for Shabbat Zakhor', he: 'הפטרת שבת זכור' },
          note: { en: 'I Samuel 15:2-34', he: 'שמואל א ט״ו:ב׳-ל״ד' },
        },
        {
          url: '/Exodus.17.8-16',
          title: { en: 'Purim Morning Torah Reading', he: 'קריאת התורה לפורים' },
          note: { en: 'Exodus 17:8-16', he: 'שמות י״ז:ח׳-ט״ז' },
        },
      ],
    },
    {
      title: { en: 'Blessings & Prayers', he: 'ברכות ותפילות' },
      links: [
        {
          url: '/Weekday_Siddur_Sefard_Linear%2C_Purim_Service',
          title: { en: 'Blessings over the Megillah', he: 'ברכות המגילה' },
        },
        {
          url: '/Siddur_Ashkenaz%2C_Shabbat%2C_Minchah%2C_Amidah%2C_Thanksgiving%2C_Al_Hanisim_for_Purim',
          title: { en: 'Al HaNissim', he: 'על הניסים' },
        },
        {
          url: '/Siddur_Edot_HaMizrach%2C_Purim%2C_Megillah_Reading',
          title: { en: 'Megillah Service, Edot HaMizrach', he: 'סדר קריאת המגילה, עדות המזרח' },
        },
      ],
    },
  ],
};

const TODAY_SCHEDULES = ['Daf Yomi', '929', 'Daily Mishnah'];

const calendarItems = (matches) => (Sefaria.calendars || []).filter((c) => matches(c.title.en));

const NextHoliday = ({ holiday }) => (
  <section className="learningCalendarHoliday">
    <div className="learningCalendarHolidayIntro">
      <figure>
        <a href={holiday.url} tabIndex={-1} aria-hidden="true">
          <img src={holiday.image.src} alt="" />
        </a>
        <figcaption>
          <InterfaceText text={holiday.image.caption} />
        </figcaption>
      </figure>
      <div className="learningCalendarHolidayText">
        <div className="learningCalendarLabel">
          <InterfaceText text={{ en: 'Next Holiday', he: 'החג הבא' }} />
        </div>
        <h3>
          <a href={holiday.url}>
            <InterfaceText text={holiday.title} />
          </a>
        </h3>
        <ul className="learningCalendarDates">
          {holiday.dates.map((date) => (
            <li key={date.en}>
              <InterfaceText text={date} />
            </li>
          ))}
        </ul>
        <p>
          <InterfaceText text={holiday.blurb} />
        </p>
      </div>
    </div>
    <div className="learningCalendarHolidaySections">
      {holiday.sections.map((section) => (
        <div className="learningCalendarHolidaySection" key={section.title.en}>
          <h4>
            <InterfaceText text={section.title} />
          </h4>
          <ul>
            {section.links.map((link) => (
              <li key={link.url}>
                <a href={link.url}>
                  <InterfaceText text={link.title} />
                </a>
                {link.note ? (
                  <span className="learningCalendarNote">
                    <InterfaceText text={link.note} />
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
    {/* POC: deliberately a dead link until there is a calendar page to browse */}
    <a href="#" className="learningCalendarBrowse" onClick={(e) => e.preventDefault()}>
      <InterfaceText text={{ en: 'Browse the Calendar ›', he: 'לעיון בלוח השנה ›' }} />
    </a>
  </section>
);
NextHoliday.propTypes = {
  holiday: PropTypes.object.isRequired,
};

const ScheduleCard = ({ title, items }) => (
  <section className="learningCalendarCard">
    <h3>
      <InterfaceText text={title} />
    </h3>
    <ul>
      {items.map((item) => (
        <li key={`${item.title.en}|${item.url}`}>
          <span className="learningCalendarNote">
            <InterfaceText text={item.title} />
          </span>
          <a href={`/${item.url}`}>
            <InterfaceText text={item.displayValue} />
          </a>
        </li>
      ))}
    </ul>
  </section>
);
ScheduleCard.propTypes = {
  title: PropTypes.object.isRequired,
  items: PropTypes.array.isRequired,
};

const LearningCalendar = () => {
  const today = calendarItems((title) => TODAY_SCHEDULES.includes(title));
  const thisWeek = calendarItems((title) => title === 'Parashat Hashavua' || title.startsWith('Haftarah'));

  return (
    <div className="learningCalendar sans-serif">
      <h2>
        <InterfaceText text={{ en: 'Learning Calendar', he: 'לוח לימוד' }} />
      </h2>
      <NextHoliday holiday={NEXT_HOLIDAY} />
      <div className="learningCalendarCards">
        {today.length ? <ScheduleCard title={{ en: 'Today', he: 'היום' }} items={today} /> : null}
        {thisWeek.length ? <ScheduleCard title={{ en: 'This Week', he: 'השבוע' }} items={thisWeek} /> : null}
      </div>
    </div>
  );
};

export default LearningCalendar;
