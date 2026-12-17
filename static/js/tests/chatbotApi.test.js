/* Testing done using Jest */
import { chatbotApiBaseUrl } from '../chatbotApi';

const BASE = 'https://la.example/api';
const preview = (v) => `https://${v}.ai-server.coolifydev.sefaria.org/api`;

describe('chatbotApiBaseUrl', () => {
  it('uses the preview deployment named by chatbot_version', () => {
    expect(chatbotApiBaseUrl({ chatbot_version: '9298', chatbot_api_base_url: BASE })).toBe(preview(9298));
    expect(chatbotApiBaseUrl({ chatbot_version: 9298, chatbot_api_base_url: BASE })).toBe(preview(9298));
  });

  it('ignores a version that is not an integer', () => {
    expect(chatbotApiBaseUrl({ chatbot_version: 'a.b/c', chatbot_api_base_url: BASE })).toBe(BASE);
    expect(chatbotApiBaseUrl({ chatbot_version: 'clear', chatbot_api_base_url: BASE })).toBe(BASE);
  });

  it('gives the configured base when there is no version', () => {
    expect(chatbotApiBaseUrl({ chatbot_version: null, chatbot_api_base_url: BASE })).toBe(BASE);
    expect(chatbotApiBaseUrl({ chatbot_api_base_url: BASE })).toBe(BASE);
  });

  it('gives null when there is neither', () => {
    expect(chatbotApiBaseUrl({})).toBeNull();
    expect(chatbotApiBaseUrl()).toBeNull();
  });
});
