// Helpers for calling the Library Assistant's server (ai-chatbot) from a Sefaria page.

const isIntegerString = (value) => /^-?\d+$/.test(String(value).trim());

// The API base the page's widget and settings tab use: the preview deployment of ?chatbot_version=N when the
// page props carry one (the server only passes integers), else the configured base, else null.
export const chatbotApiBaseUrl = ({ chatbot_version, chatbot_api_base_url } = {}) =>
  chatbot_version && isIntegerString(chatbot_version)
    ? `https://${String(chatbot_version).trim()}.ai-server.coolifydev.sefaria.org/api`
    : chatbot_api_base_url || null;
