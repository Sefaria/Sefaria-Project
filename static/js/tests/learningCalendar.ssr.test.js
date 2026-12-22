/**
 * @jest-environment node
 *
 * The home page is server rendered, so the section must render without a window or document.
 */
import React from 'react';
import ReactDOMServer from 'react-dom/server';

jest.mock('../sefaria/sefaria', () => ({ __esModule: true, default: { interfaceLang: 'english', calendars: [] } }));
jest.mock('../Misc', () => {
  const React = require('react');
  return { InterfaceText: ({ text }) => React.createElement('span', null, text.en) };
});

import Sefaria from '../sefaria/sefaria';
import LearningCalendar from '../LearningCalendar';

const item = (title, value, url) => ({ title: { en: title }, displayValue: { en: value }, url });
const render = () => ReactDOMServer.renderToString(<LearningCalendar />);

describe('LearningCalendar', () => {
  it('shows the holiday, and the daily and weekly learning from the calendars', () => {
    Sefaria.calendars = [
      item('Parashat Hashavua', 'Vayechi', 'Genesis.47.28-50.26'),
      item('Haftarah', 'I Kings 2:1-12', 'I_Kings.2.1-12'),
      item('Daf Yomi', 'Temurah 2', 'Temurah.2'),
      item('Tanya Yomi', 'Not shown', 'Tanya'),
    ];
    const html = render();
    ['Purim', '/Esther', '/jewish-calendar', '/Genesis.47.28-50.26', '/I_Kings.2.1-12', '/Temurah.2'].forEach((s) =>
      expect(html).toContain(s)
    );
    expect(html).not.toContain('Not shown');
    // Collapsed at first: only two of the holiday's sections
    expect(html).toContain('Essays');
    expect(html).not.toContain('Special Readings');
  });

  it('leaves out the Today and This Week cards when there are no calendars', () => {
    Sefaria.calendars = undefined;
    const html = render();
    expect(html).toContain('Purim');
    expect(html).not.toContain('This Week');
  });
});
