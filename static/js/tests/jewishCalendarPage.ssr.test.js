/**
 * @jest-environment node
 */
import React from 'react';
import ReactDOMServer from 'react-dom/server';

jest.mock('../Misc', () => {
  const React = require('react');
  return { InterfaceText: ({ text }) => React.createElement('span', null, text.en) };
});

import JewishCalendarPage from '../JewishCalendarPage';
import JEWISH_CALENDAR from '../jewishCalendarData';

const holidays = JEWISH_CALENDAR.flatMap((month) => month.holidays);

describe('JewishCalendarPage', () => {
  it('renders on the server, with every month in both languages and holidays on alternating sides', () => {
    const html = ReactDOMServer.renderToString(<JewishCalendarPage />);
    JEWISH_CALENDAR.forEach(({ title }) => {
      expect(html).toContain(title.en);
      expect(html).toContain(title.he);
    });
    const sides = [...html.matchAll(/jewishCalendarHoliday (start|end)/g)].map((match) => match[1]);
    expect(sides).toEqual(holidays.map((_, i) => (i % 2 ? 'end' : 'start')));
  });

  it('has complete content for every holiday', () => {
    expect(new Set(holidays.map((h) => h.id)).size).toBe(holidays.length);
    holidays.forEach((holiday) => {
      [holiday.title, holiday.date, holiday.hebrewDate, holiday.blurb, ...holiday.links.map((l) => l.title)].forEach(
        (text) => {
          expect(text.en).toBeTruthy();
          expect(text.he).toBeTruthy();
        }
      );
      expect(holiday.links.length).toBeGreaterThan(0);
    });
  });
});
