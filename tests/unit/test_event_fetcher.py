import pytest
from app.event_fetcher import fetch_live_events, fetch_luma_events, fetch_eventbrite_events

def test_fetch_live_events_structure():
    """
    Test that fetch_live_events returns a list of events,
    and each event conforms to the expected unified JSON format.
    """
    events = fetch_live_events()
    
    # We should have events (either live or fallback static)
    assert isinstance(events, list)
    assert len(events) > 0, "Should return at least one event"
    
    required_keys = {
        "id", "title", "description", "category", "format", 
        "date", "time", "start_time", "location", "price", "image_url"
    }
    
    for ev in events:
        # Check all required keys exist
        assert required_keys.issubset(ev.keys()), f"Event missing required keys: {required_keys - ev.keys()}"
        
        # Verify formats
        assert isinstance(ev["id"], str)
        assert len(ev["id"]) > 0
        assert isinstance(ev["title"], str)
        assert len(ev["title"]) > 0
        assert ev["category"] in {"AI", "Tech", "Social", "Art"}
        assert ev["format"] in {"In-Person", "Online"}
        assert isinstance(ev["date"], str)
        # Check date format YYYY-MM-DD
        assert len(ev["date"]) == 10
        assert ev["date"][4] == "-" and ev["date"][7] == "-"
        assert isinstance(ev["time"], str)
        assert isinstance(ev["location"], str)
        assert len(ev["location"]) > 0

def test_fetch_luma_events_only():
    """Test Luma fetcher individually."""
    events = fetch_luma_events()
    assert isinstance(events, list)
    # If live request succeeds, check fields
    if events:
        for ev in events:
            assert ev["id"].startswith("luma-")

def test_fetch_eventbrite_events_only():
    """Test Eventbrite fetcher individually."""
    events = fetch_eventbrite_events()
    assert isinstance(events, list)
    # If live request succeeds, check fields
    if events:
        for ev in events:
            assert ev["id"].startswith("eventbrite-")
