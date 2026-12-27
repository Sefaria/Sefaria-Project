/* Testing done using Jest */
import { ChatbotApiError, chatbotApiBaseUrl, laSettings } from '../chatbotApi';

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

  it('ignores a negative version, which would start the host name with "-"', () => {
    expect(chatbotApiBaseUrl({ chatbot_version: '-1', chatbot_api_base_url: BASE })).toBe(BASE);
    expect(chatbotApiBaseUrl({ chatbot_version: -1, chatbot_api_base_url: BASE })).toBe(BASE);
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

describe('laSettings', () => {
  const reply = (body, status = 200) =>
    Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
  const sent = () => JSON.parse(global.fetch.mock.calls[0][1].body);

  beforeEach(() => {
    global.fetch = jest.fn(() => reply({ ok: true }));
  });
  afterEach(() => jest.useRealTimers());

  it('posts the action and the token as userId to the settings endpoint, with no custom header', async () => {
    await expect(laSettings(BASE, 'tok', 'toggle', { target: 'profile', enabled: false })).resolves.toEqual({
      ok: true,
    });
    const [url, init] = global.fetch.mock.calls[0];
    expect(url).toBe(`${BASE}/v2/personalization/settings`);
    expect(init.method).toBe('POST');
    expect(init.headers).toEqual({ 'Content-Type': 'application/json' });
    expect(sent()).toEqual({ userId: 'tok', action: 'toggle', target: 'profile', enabled: false });
  });

  it('rejects with the status and body on an error status', async () => {
    global.fetch.mockImplementation(() => reply({ error: 'too_long', max: 300 }, 400));
    const error = await laSettings(BASE, 'tok', 'get').catch((e) => e);
    expect(error).toBeInstanceOf(ChatbotApiError);
    expect(error).toBeInstanceOf(Error);
    expect(error).toMatchObject({ status: 400, body: { error: 'too_long', max: 300 } });
  });

  it('never lets a body field replace the token or the action', async () => {
    await laSettings(BASE, 'tok', 'toggle', { userId: 'someone-else', action: 'clear_profile', target: 'profile' });
    expect(sent()).toEqual({ userId: 'tok', action: 'toggle', target: 'profile' });
  });

  it('rejects with status 0 and calls nothing when there is no base', async () => {
    await expect(laSettings(null, 'tok', 'get')).rejects.toMatchObject({ status: 0 });
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it('drops a trailing slash from the base', async () => {
    await laSettings(`${BASE}/`, 'tok', 'get');
    expect(global.fetch.mock.calls[0][0]).toBe(`${BASE}/v2/personalization/settings`);
  });

  it('rejects with status 404 when the server has no personalization endpoint', async () => {
    global.fetch.mockImplementation(() => reply({}, 404));
    await expect(laSettings(BASE, 'tok', 'get')).rejects.toMatchObject({ status: 404 });
  });

  it('rejects with status 0 when the server cannot be reached', async () => {
    global.fetch.mockImplementation(() => Promise.reject(new Error('network')));
    await expect(laSettings(BASE, 'tok', 'get')).rejects.toMatchObject({ status: 0, body: null });
  });

  it('rejects with status 0 when the server does not answer within the timeout', async () => {
    jest.useFakeTimers();
    global.fetch.mockImplementation(
      (url, init) =>
        new Promise((resolve, reject) => init.signal.addEventListener('abort', () => reject(new Error('aborted'))))
    );
    const result = laSettings(BASE, 'tok', 'get', {}, { timeoutMs: 1000 });
    const settled = expect(result).rejects.toMatchObject({ status: 0, body: null });
    expect(global.fetch.mock.calls[0][1].signal).toBeInstanceOf(AbortSignal);
    jest.advanceTimersByTime(1000);
    await settled;
  });

  it('asks for keepalive only when told to', async () => {
    await laSettings(BASE, 'tok', 'get');
    expect(global.fetch.mock.calls[0][1].keepalive).toBeUndefined();
    await laSettings(BASE, 'tok', 'get', {}, { keepalive: true });
    expect(global.fetch.mock.calls[1][1].keepalive).toBe(true);
  });
});
