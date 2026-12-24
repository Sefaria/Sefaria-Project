"""Synthetic item builders shared by the site_content tests."""

import copy

START = "2030-01-01T00:00:00.000Z"
END = "2030-01-15T00:00:00.000Z"


def banner_item(**overrides):
    item = {
        "kind": "banner",
        "enabled": True,
        "internal_name": "test-banner",
        "start_at": START,
        "end_at": END,
        "show_delay": 2,
        "background_color": "#18345d",
        "locales": {
            "en": {
                "text": "**Give** today\n\nThanks",
                "button_text": "Donate",
                "button_url": "https://example.org/give",
            },
            "he": {"text": "תרמו היום", "button_text": "לתרומה", "button_url": "/donate"},
        },
    }
    item.update(copy.deepcopy(overrides))
    return item


def modal_item(**overrides):
    item = {
        "kind": "modal",
        "enabled": True,
        "internal_name": "test-modal",
        "start_at": START,
        "end_at": END,
        "locales": {
            "en": {
                "header": "Hello",
                "text": "Body",
                "country_mode": "include",
                "countries": [{"code": "gb", "name": "whatever"}, "us"],
            }
        },
    }
    item.update(copy.deepcopy(overrides))
    return item


def sidebar_ad_item(**overrides):
    item = {
        "enabled": True,
        "internal_campaign_id": "campaign-1",
        "start_at": START,
        "end_at": END,
        "button_icon_url": "https://storage.googleapis.com/bucket/site-content/icon.svg",
        "button_position": "below",
        "keywords": "genesis,!talmud",
        "page_type": "book_toc",
        "is_newsletter_form": True,
        "newsletter_lists": ["Weekly", "Academic"],
        "locales": {"en": {"title": "Learn", "body_text": "Body", "show_to": "loggedIn", "background_color": "#fff"}},
    }
    item.update(copy.deepcopy(overrides))
    return item


def team_member_item(**overrides):
    item = {
        "enabled": True,
        "image_url": "https://example.org/a.jpg",
        "is_board_member": True,
        "sort_order": 3,
        "locales": {"en": {"name": "Ada Lovelace", "title": "Chair"}, "he": {"name": "עדה", "title": ""}},
    }
    item.update(copy.deepcopy(overrides))
    return item


def job_posting_item(**overrides):
    item = {
        "enabled": True,
        "title": "Engineer",
        "link": "https://example.breezy.hr/p/1",
        "department": "HR and Operations",
        "start_at": START,
        "end_at": None,
    }
    item.update(copy.deepcopy(overrides))
    return item


def product_item(**overrides):
    item = {
        "enabled": True,
        "rank": 2.5,
        "locales": {
            "en": {
                "title": "Linker",
                "url": "https://example.org/linker",
                "type": "Experiment",
                "description": "**Links**",
                "image_url": "https://example.org/r.svg",
            },
        },
        "call_to_actions": [
            {"sort_order": 0, "icon_url": "", "locales": {"en": {"url": "https://example.org/a", "text": "Try"}}},
            {
                "sort_order": 1,
                "icon_url": "https://example.org/i.svg",
                "locales": {"en": {"url": "/b", "text": "Learn"}, "he": {"url": "/b", "text": "למדו"}},
            },
        ],
    }
    item.update(copy.deepcopy(overrides))
    return item
