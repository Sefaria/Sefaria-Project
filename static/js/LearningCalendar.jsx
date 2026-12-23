import React, { useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';

// POC: the holiday is fixed to Purim 5787. Later this should be chosen by date and come from the topic data.
const NEXT_HOLIDAY = {
  title: { en: 'Purim', he: 'פורים' },
  url: '/topics/purim',
  image: {
    src: 'https://storage.googleapis.com/img.sefaria.org/topics/purim-0f0d85bc-66cb-11f0-b59a-82d428f2b86d.png',
    alt: { en: 'Painting of a Purim feast, Safed, 19th century', he: 'ציור של סעודת פורים, צפת, המאה ה־19' },
    credit: 'Erich Lessing/Art Resource NY',
  },
  dates: {
    en: 'Mon. night – Tue., March 22–23, 2027 · 14 Adar II 5787 · Shushan Purim (Jerusalem): March 24',
    he: 'שני בערב – שלישי, 22–23 במרץ 2027 · י״ד באדר ב׳ תשפ״ז · שושן פורים (ירושלים): 24 במרץ',
  },
  blurb: {
    en: 'Purim celebrates the rescue of the Jews of ancient Persia from Haman’s decree, as told in the Book of Esther. It is a day of joy and generosity: hearing the Megillah, sending gifts of food, giving to those in need, and sharing a festive meal.',
    he: 'פורים הוא חג לזכר הצלתם של יהודי פרס מגזרת המן, כמסופר במגילת אסתר. זהו יום של שמחה ונתינה: קריאת המגילה, משלוח מנות, מתנות לאביונים וסעודת פורים.',
  },
  sections: [
    {
      title: { en: 'The Megillah', he: 'המגילה' },
      links: [
        {
          url: '/Esther',
          title: { en: 'The Book of Esther', he: 'מגילת אסתר' },
          blurb: {
            en: 'The whole story in ten chapters, read on Purim night and morning.',
            he: 'הסיפור כולו בעשרה פרקים, הנקרא בציבור בליל פורים ושוב ביום.',
          },
        },
        {
          url: '/Megillah.2a',
          title: { en: 'Tractate Megillah', he: 'מסכת מגילה' },
          blurb: {
            en: 'The Talmud opens with the question of when each town reads the Megillah.',
            he: 'התלמוד פותח בשאלה מתי קוראים את המגילה בכל מקום.',
          },
        },
        {
          url: '/Mishneh_Torah%2C_Scroll_of_Esther_and_Hanukkah.2',
          title: { en: 'Laws of Purim', he: 'הלכות פורים' },
          blurb: {
            en: 'Maimonides on the Megillah, and why gifts to the poor come before the feast.',
            he: 'הרמב״ם על קריאת המגילה, ועל העדיפות של מתנות לאביונים על פני הסעודה.',
          },
        },
      ],
    },
    {
      title: { en: 'Essays', he: 'מאמרים' },
      links: [
        {
          url: '/Ceremony_and_Celebration_Family_Edition%2C_The_Hagim%2C_Purim%2C_Purim_in_a_Nutshell',
          title: { en: 'Purim in a Nutshell', he: 'פורים על קצה המזלג' },
          blurb: {
            en: 'Rabbi Jonathan Sacks retells the story and explains the four mitzvot of the day.',
            he: 'הרב יונתן זקס מספר את סיפור החג ומסביר את ארבע מצוות היום.',
          },
        },
        {
          url: '/Torah_of_the_Mothers%2C_II%3B_Readings_of_Biblical_Texts.4',
          title: { en: 'Between Lines and Behind Masks', he: 'בין השורות ומאחורי המסכות' },
          blurb: {
            en: 'Ilana Goldstein Saks on what sets Purim apart from other rescues.',
            he: 'אילנה גולדשטיין סאקס: מה מייחד את פורים מסיפורי הצלה אחרים?',
          },
        },
        {
          url: '/Pur_Hu_HaGoral%3B_Homilies_for_Purim%2C_Part_II%3B_Purim%2C_Flashes_of_Fire.16',
          title: { en: 'Topsy-Turvy Day', he: 'פורים, רשפי אש' },
          blurb: {
            en: 'Rav Shagar on Purim’s ecstasy, a joy that grows out of a broken heart.',
            he: 'הרב שג״ר על האקסטזה של פורים, שמחה הצומחת מתוך לב נשבר.',
          },
        },
      ],
    },
    {
      title: { en: 'Special Readings', he: 'קריאות מיוחדות' },
      links: [
        {
          url: '/Deuteronomy.25.17-19',
          title: { en: 'Shabbat Zakhor', he: 'פרשת זכור' },
          blurb: {
            en: 'Deuteronomy 25:17-19. “Remember Amalek,” read the Shabbat before Purim.',
            he: 'דברים כ״ה:י״ז-י״ט. הציווי לזכור את מעשה עמלק, הנקרא בשבת שלפני פורים.',
          },
        },
        {
          url: '/I_Samuel.15.2-34',
          title: { en: 'Haftarah for Shabbat Zakhor', he: 'הפטרת שבת זכור' },
          blurb: {
            en: 'I Samuel 15:2-34. Saul spares Amalek’s king and loses his throne.',
            he: 'שמואל א ט״ו:ב׳-ל״ד. שאול חס על אגג מלך עמלק ומאבד את מלכותו.',
          },
        },
        {
          url: '/Exodus.17.8-16',
          title: { en: 'Purim Torah Reading', he: 'קריאת התורה לפורים' },
          blurb: {
            en: 'Exodus 17:8-16. Israel’s first battle with Amalek, read on Purim morning.',
            he: 'שמות י״ז:ח׳-ט״ז. המלחמה הראשונה בעמלק, הנקראת בבוקר פורים.',
          },
        },
      ],
    },
    {
      title: { en: 'Blessings & Prayers', he: 'ברכות ותפילות' },
      links: [
        {
          url: '/Weekday_Siddur_Sefard_Linear%2C_Purim_Service',
          title: { en: 'Blessings over the Megillah', he: 'ברכות המגילה' },
          blurb: {
            en: 'The three blessings before the reading, translated line by line.',
            he: 'שלוש הברכות שלפני הקריאה, עם תרגום לאנגלית שורה אחר שורה.',
          },
        },
        {
          url: '/Siddur_Ashkenaz%2C_Shabbat%2C_Minchah%2C_Amidah%2C_Thanksgiving%2C_Al_Hanisim_for_Purim',
          title: { en: 'Al HaNissim', he: 'על הניסים' },
          blurb: {
            en: 'Thanks for the miracles of Purim, added to the Amidah and to grace after meals.',
            he: 'הודיה על ניסי פורים, הנוספת לתפילת העמידה ולברכת המזון.',
          },
        },
        {
          url: '/Siddur_Edot_HaMizrach%2C_Purim%2C_Megillah_Reading',
          title: { en: 'Megillah Service, Edot HaMizrach', he: 'סדר קריאת המגילה, עדות המזרח' },
          blurb: {
            en: 'The order of the reading in the Sephardi and Mizrahi tradition.',
            he: 'סדר הקריאה לפי מנהג הספרדים ועדות המזרח.',
          },
        },
      ],
    },
  ],
};

const COLLAPSED_SECTIONS = 2;
const TODAY = ['Daf Yomi', '929', 'Daily Mishnah'];
const THIS_WEEK = ['Parashat Hashavua', 'Haftarah', 'Haftarah (A)', 'Haftarah (S)', 'Daf a Week'];

const calendarItems = (titles) => (Sefaria.calendars || []).filter((c) => titles.includes(c.title.en));

// The same heading as "Browse the Library" below it
const Title = ({ text }) => (
  <h2 className="styledH1 sans-serif">
    <InterfaceText text={text} />
  </h2>
);
Title.propTypes = {
  text: PropTypes.object.isRequired,
};

const NextHoliday = ({ holiday }) => {
  const [expanded, setExpanded] = useState(false);
  const sections = expanded ? holiday.sections : holiday.sections.slice(0, COLLAPSED_SECTIONS);

  return (
    <section className="learningCalendarHoliday">
      <figure>
        <img
          src={holiday.image.src}
          alt={Sefaria.interfaceLang === 'hebrew' ? holiday.image.alt.he : holiday.image.alt.en}
        />
        <figcaption>{holiday.image.credit}</figcaption>
      </figure>
      <div className="learningCalendarNote">
        <InterfaceText text={{ en: 'Next Holiday', he: 'החג הבא' }} />
      </div>
      <h3>
        <a href={holiday.url}>
          <InterfaceText text={holiday.title} />
        </a>
      </h3>
      <p className="learningCalendarDates">
        <InterfaceText text={holiday.dates} />
      </p>
      <p>
        <InterfaceText text={holiday.blurb} />
      </p>
      {sections.map((section) => (
        <React.Fragment key={section.title.en}>
          <h4>
            <InterfaceText text={section.title} />
          </h4>
          <ul>
            {section.links.map((link) => (
              <li key={link.url}>
                <a href={link.url}>
                  <InterfaceText text={link.title} />
                </a>{' '}
                <span className="learningCalendarNote">
                  <InterfaceText text={link.blurb} />
                </span>
              </li>
            ))}
          </ul>
        </React.Fragment>
      ))}
      <div className="learningCalendarActions">
        <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          <InterfaceText
            text={
              expanded
                ? { en: 'Show less', he: 'הצגת פחות' }
                : { en: 'Show readings and blessings', he: 'קריאות וברכות נוספות' }
            }
          />
        </button>
        <a href="/jewish-calendar">
          <InterfaceText text={{ en: 'Browse the Calendar ›', he: 'לעיון בלוח השנה ›' }} />
        </a>
      </div>
    </section>
  );
};
NextHoliday.propTypes = {
  holiday: PropTypes.object.isRequired,
};

const ScheduleCard = ({ title, items }) => (
  <section className="learningCalendarCard">
    <Title text={title} />
    <ul>
      {items.map((item) => (
        <li key={`${item.title.en}|${item.url}`}>
          <span className="learningCalendarNote">
            <InterfaceText text={item.title} />
          </span>{' '}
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
  const today = calendarItems(TODAY);
  const thisWeek = calendarItems(THIS_WEEK);

  return (
    <div className="learningCalendar sans-serif">
      <Title text={{ en: 'Learning Calendar', he: 'לוח לימוד' }} />
      <NextHoliday holiday={NEXT_HOLIDAY} />
      <div className="learningCalendarCards">
        {today.length ? <ScheduleCard title={{ en: 'Today', he: 'היום' }} items={today} /> : null}
        {thisWeek.length ? <ScheduleCard title={{ en: 'This Week', he: 'השבוע' }} items={thisWeek} /> : null}
      </div>
    </div>
  );
};

export default LearningCalendar;
