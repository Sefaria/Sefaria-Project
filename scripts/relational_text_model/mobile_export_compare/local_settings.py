import os

# The Sefaria-Project checkout the exporter runs against (default: this repository).
SEFARIA_PROJECT_PATH = os.environ.get(
    "SEFARIA_PROJECT_PATH", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
)
SEFARIA_EXPORT_PATH = os.environ["MOBILE_EXPORT_OUT"]
SEFARIA_IOS_SOURCES_PATH = os.environ["MOBILE_EXPORT_OUT"] + "/ios-sources"
SEFARIA_ANDROID_SOURCES_PATH = os.environ["MOBILE_EXPORT_OUT"] + "/android-sources"
ZIP_BUNDLE_PATH = os.environ["MOBILE_EXPORT_OUT"] + "/bundles"
MINIFY_JSON = False
USE_CLOUDFLARE = False
CLOUDFLARE_ZONE = ""
CLOUDFLARE_EMAIL = ""
CLOUDFLARE_TOKEN = ""
CLOUDFLARE_PATH = ""
DEBUG_MODE = False
