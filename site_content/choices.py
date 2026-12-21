from django.db import models


class Locale(models.TextChoices):
    EN = "en", "English"
    HE = "he", "Hebrew"


LOCALES = tuple(Locale.values)


class MessageKind(models.TextChoices):
    BANNER = "banner", "Banner"
    MODAL = "modal", "Modal"


class MessageShowTo(models.TextChoices):
    BOTH = "both_logged_in_and_logged_out", "Logged in and logged out"
    LOGGED_IN_ONLY = "logged_in_only", "Logged in only"
    LOGGED_OUT_ONLY = "logged_out_only", "Logged out only"


class CountryMode(models.TextChoices):
    ALL = "all", "All countries"
    INCLUDE = "include", "Only these countries"
    EXCLUDE = "exclude", "All but these countries"


class ButtonPosition(models.TextChoices):
    ABOVE = "above", "Above"
    BELOW = "below", "Below"


class SidebarAdShowTo(models.TextChoices):
    ALL = "all", "Everyone"
    LOGGED_IN = "loggedIn", "Logged in"
    LOGGED_OUT = "loggedOut", "Logged out"


class PageType(models.TextChoices):
    ALL_PAGES = "all_pages", "All pages"
    HOMEPAGE = "homepage", "Homepage"
    CATEGORY_TOC = "category_toc", "Category table of contents"
    BOOK_TOC = "book_toc", "Book table of contents"
    TOPIC_PAGE = "topic_page", "Topic page"
    AUTHOR_PAGE = "author_page", "Author page"
    PORTAL_PAGE = "portal_page", "Portal page"
    TOPIC_CATEGORY_TOC = "topic_category_toc", "Topic category"
    TOPICS_LANDING = "topics_landing", "Topics landing"
    ALL_TOPICS = "all_topics", "All topics"
    CALENDARS = "calendars", "Calendars"
    TRANSLATIONS = "translations", "Translations"
    COLLECTION_PAGE = "collection_page", "Collection page"
    PUBLIC_COLLECTIONS = "public_collections", "Public collections"
    USER_LIBRARY = "user_library", "User library"
    NOTIFICATIONS = "notifications", "Notifications"
    VOICES_HOME = "voices_home", "Voices home"


class Department(models.TextChoices):
    ENGINEERING = "Engineering", "Engineering"
    HR_AND_OPERATIONS = "HR and Operations", "HR and Operations"
    LEARNING = "Learning", "Learning"
    MARKETING_AND_COMMUNICATIONS = "Marketing and Communications", "Marketing and Communications"
    PRODUCT = "Product", "Product"
    ISRAEL_TEAM = "Israel Team", "Israel Team"
    MANAGEMENT = "Management", "Management"
    DEVELOPMENT = "Development", "Development"


class ChangeAction(models.TextChoices):
    CREATE = "create", "Create"
    UPDATE = "update", "Update"
    DELETE = "delete", "Delete"
    TOGGLE = "toggle", "Toggle"
