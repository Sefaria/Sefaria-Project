CURRENT_LINKER_VERSION = "feature.linker.current_version"
REF_CACHE_LIMIT_KEY = "feature.text.ref_cache_limit"
ENABLE_WEBPAGES = "feature.webpages.enable"
# JSON sent to every page as Sefaria.remoteConfig. Keys read inside it include
# `siddur_personalization` (bool; absent means off), read by the server through
# sefaria.helper.siddur.is_enabled() and by the client through isSiddurPersonalizationOn().
CLIENT_REMOTE_CONFIG_JSON = "feature.client.remote_config_json"
EXPIRE_LEGACY_COOKIES = "feature.cookies.expire_legacy"
SENTRY_CONFIG_JSON = "feature.sentry.config"

SEARCH_ENTITY_FIELD_BOOSTS_TOPIC = "feature.search.entity_field_boosts.topic"
SEARCH_ENTITY_FIELD_BOOSTS_AUTHOR = "feature.search.entity_field_boosts.author"
SEARCH_ENTITY_FIELD_BOOSTS_BOOK = "feature.search.entity_field_boosts.book"

# Chatbot configuration
CHATBOT_MAX_INPUT_CHARS = "feature.chatbot.max_input_chars"
CHATBOT_MAX_PROMPTS = "feature.chatbot.max_prompts"
CHATBOT_PROMO_LEARN_MORE_URLS = "feature.chatbot.promoLearnMoreUrls"
SHOW_JOIN_CHATBOT_BANNER = "feature.client.show_join_chatbot_banner"
CHATBOT_PROMO_MAYBE_LATER_JSON = "feature.chatbot.promoMaybeLaterJSON"
CHATBOT_PROMO_SESSION_LENGTH_SECONDS = "feature.chatbot.promoSessionLengthSeconds"
# Whether logged-out visitors get the Library Assistant (on unless set to false)
CHATBOT_ANONYMOUS_ENABLED = "feature.chatbot.anonymous_enabled"
# Free Library Assistant answers for a logged-out visitor. Read by the chatbot server
# (ai-chatbot, chat/anon_access.py) from /api/remote-config; created by migration 0002.
CHATBOT_ANONYMOUS_FREE_ANSWERS = "feature.chatbot.anonymous_free_answers"
