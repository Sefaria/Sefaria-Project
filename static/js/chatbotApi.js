// Helpers for calling the Library Assistant's server (ai-chatbot) from a Sefaria page.

// A preview deployment number: digits only (a sign would start the host name with '-').
const isIntegerString = (value) => /^\d+$/.test(String(value).trim());

// The API base the page's widget and settings tab use: the preview deployment of ?chatbot_version=N when the
// page props carry one (the server only passes integers), else the configured base, else null.
export const chatbotApiBaseUrl = ({ chatbot_version, chatbot_api_base_url } = {}) =>
  chatbot_version && isIntegerString(chatbot_version)
    ? `https://${String(chatbot_version).trim()}.ai-server.coolifydev.sefaria.org/api`
    : chatbot_api_base_url || null;

// A failed call: `status` is the HTTP status (0 when the server cannot be reached or does not answer in time) and
// `body` the parsed error reply, if any.
export class ChatbotApiError extends Error {
  constructor(status, body = null) {
    super(`Library Assistant settings call failed (${status})`);
    this.name = 'ChatbotApiError';
    this.status = status;
    this.body = body;
  }
}

// One call to the personalization settings endpoint. The signed user token goes in the JSON body
// as `userId`, exactly as the widget sends it; no custom header (the server's CORS list refuses one).
// Resolves to the parsed JSON; rejects with a ChatbotApiError {status, body} on an error status, or status 0 when
// the server cannot be reached or does not answer within `timeoutMs` (when given).
export const laSettings = async (base, token, action, body = {}, { timeoutMs, keepalive } = {}) => {
  // No API base: nothing to call (a relative "null/v2/..." request would go to Sefaria itself).
  if (!base) throw new ChatbotApiError(0);
  const controller = timeoutMs && typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    let response;
    try {
      response = await fetch(`${String(base).replace(/\/+$/, '')}/v2/personalization/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        // The token and the action come last, so no field in `body` can replace them.
        body: JSON.stringify({ ...body, userId: token, action }),
        ...(controller ? { signal: controller.signal } : {}),
        ...(keepalive ? { keepalive: true } : {}),
      });
    } catch (e) {
      throw new ChatbotApiError(0);
    }
    let data = null;
    try {
      data = await response.json();
    } catch (e) {
      if (controller && controller.signal.aborted) throw new ChatbotApiError(0);
      data = null;
    }
    if (!response.ok) {
      throw new ChatbotApiError(response.status, data);
    }
    return data;
  } finally {
    if (timer) clearTimeout(timer);
  }
};
