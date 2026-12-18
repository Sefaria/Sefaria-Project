CURRENT_LINKER_VERSION = "feature.linker.current_version"
REF_CACHE_LIMIT_KEY = "feature.text.ref_cache_limit"
ENABLE_WEBPAGES = "feature.webpages.enable"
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

# Who may opt in to the new reader while the chart offers the choice (nodejs.mode "optin", READER_OPTIN):
# "staff" (default: only is_staff users see the switch and get the cookie) or "all" (every signed-in user).
# Read by sefaria/helper/reader_choice.py.
READER_OPTIN_AUDIENCE = "feature.reader.optin.audience"

# Kill switch for the new reader: when true, nobody is sent to it. The client (reader-next) clears reader_version and reloads
# into the legacy reader; Django never sets the cookie, clears it on Library responses and refuses the switch to it
# (sefaria/helper/reader_choice.py). Bool; missing or anything but true = false.
READER_NEXT_DISABLED = "feature.reader.next.disabled"

# Kill switch for every Reader Experiment: when true, experiments/access.py may_enter refuses all of them and the new reader's client
# ejects whoever is inside one. Read straight from the database through experiments/live.py (a 30-second cache), not remoteConfigCache,
# so it reaches every pod without a restart. Bool; missing or anything but true = false. Created by migration 0006.
READER_EXPERIMENTS_DISABLED = "feature.reader.experiments.disabled"
