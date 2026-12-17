// Helpers for calling the Library Assistant's server (ai-chatbot) from a Sefaria page.

const isIntegerString = (value) => /^-?\d+$/.test(String(value).trim());

// The API base the page's widget and settings tab use: the preview deployment of ?chatbot_version=N when the
// page props carry one (the server only passes integers), else the configured base, else null.
export const chatbotApiBaseUrl = ({ chatbot_version, chatbot_api_base_url } = {}) =>
  chatbot_version && isIntegerString(chatbot_version)
    ? `https://${String(chatbot_version).trim()}.ai-server.coolifydev.sefaria.org/api`
    : chatbot_api_base_url || null;

// One call to the personalization settings endpoint. The signed user token goes in the JSON body
// as `userId`, exactly as the widget sends it; no custom header (the server's CORS list refuses one).
// Resolves to the parsed JSON; rejects with {status, body} on an error status, or {status: 0} when
// the server cannot be reached or does not answer within `timeoutMs` (when given).
export const laSettings = async (base, token, action, body = {}, { timeoutMs, keepalive } = {}) => {
  const controller = timeoutMs && typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    let response;
    try {
      response = await fetch(`${base}/v2/personalization/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ userId: token, action, ...body }),
        ...(controller ? { signal: controller.signal } : {}),
        ...(keepalive ? { keepalive: true } : {}),
      });
    } catch (e) {
      throw { status: 0, body: null };
    }
    let data = null;
    try {
      data = await response.json();
    } catch (e) {
      if (controller && controller.signal.aborted) throw { status: 0, body: null };
      data = null;
    }
    if (!response.ok) {
      throw { status: response.status, body: data };
    }
    return data;
  } finally {
    if (timer) clearTimeout(timer);
  }
};
