import os
import json
import pytest
from app.app_utils.gmail_auth import (
    set_gmail_mode,
    initialize_mock_emails,
)
from app.app_utils.gmail_parser import (
    sync_gmail_emails,
    load_gmail_events,
    GMAIL_EVENTS_PATH,
    PROCESSED_EMAILS_PATH,
)


def test_gmail_parser_sandbox_flow():
    """Test that sync_gmail_emails correctly reads mock emails, parses them with Gemini, and saves unified event results."""
    # 1. Force sandbox mode
    set_gmail_mode("sandbox")

    # 2. Initialize mock emails
    initialize_mock_emails()

    # 3. Clean up existing files to verify a clean sync run
    if os.path.exists(GMAIL_EVENTS_PATH):
        os.remove(GMAIL_EVENTS_PATH)
    if os.path.exists(PROCESSED_EMAILS_PATH):
        os.remove(PROCESSED_EMAILS_PATH)

    # 4. Run sync
    res = sync_gmail_emails()

    assert res["status"] == "success"
    assert res["synced_count"] > 0
    assert len(res["new_events"]) > 0

    # 5. Check cache load
    events = load_gmail_events()
    assert len(events) > 0

    required_keys = {
        "id",
        "title",
        "description",
        "category",
        "format",
        "date",
        "time",
        "start_time",
        "location",
        "price",
        "image_url",
        "source",
    }

    # Verify first parsed event fields
    ev = events[0]
    assert required_keys.issubset(ev.keys())
    assert ev["source"] == "gmail"
    assert ev["id"].startswith("gmail-")
