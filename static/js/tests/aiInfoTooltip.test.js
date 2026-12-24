/**
 * The AI info hover (AiInfoTooltip in Misc.jsx): explanatory text plus "Learn More", and nothing else.
 */
// Stylesheets imported by the component tree cannot be parsed by Jest; they carry no logic.
jest.mock('react-image-crop/dist/ReactCrop.css', () => ({}));

import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import Sefaria from '../sefaria/sefaria';
import { AiInfoTooltip } from '../Misc';

const TEXT_KEY = 'ai_info_tooltip.some_of_the_text_on_this_page';

describe.each(['english', 'hebrew'])('AiInfoTooltip in %s', (lang) => {
  let box, interfaceLang;
  beforeEach(() => {
    interfaceLang = Sefaria.interfaceLang;
    Sefaria.interfaceLang = lang;
    const container = document.createElement('div');
    container.innerHTML = renderToStaticMarkup(<AiInfoTooltip displayText={TEXT_KEY} variant="outline" size={24} />);
    box = container.querySelector('.ai-info-messages-box');
  });

  afterEach(() => {
    Sefaria.interfaceLang = interfaceLang;
  });

  it('shows the explanatory text', () => {
    expect(box.textContent).toContain(Sefaria._(TEXT_KEY));
  });

  it('has "Learn More" as its only link, and no divider', () => {
    const links = [...box.querySelectorAll('a')];
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['/ai']);
    expect(links[0].textContent).toBe(Sefaria._('ai_info_tooltip.learn_more'));
    expect(box.querySelector('hr')).toBeNull();
  });
});
