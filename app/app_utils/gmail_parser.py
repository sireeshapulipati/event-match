import os
import json
import logging
from typing import List, Dict, Any
from google.genai import Client
from google.genai import types
from pydantic import BaseModel, Field

from app.app_utils.gmail_auth import (
    get_gmail_status,
    get_gmail_creds,
    EMAILS_DIR,
    DATA_DIR,
)

logger = logging.getLogger(__name__)

PROCESSED_EMAILS_PATH = os.path.join(DATA_DIR, "processed_emails.json")
GMAIL_EVENTS_PATH = os.path.join(DATA_DIR, "gmail_events.json")


class EmailEventExtraction(BaseModel):
    title: str = Field(description="Name of the event")
    category: str = Field(
        description="Category: AI, Tech, Art, Social, or Other"
    )
    format: str = Field(description="In-Person or Online")
    date: str = Field(
        description="Event date in YYYY-MM-DD format. Use current year 2026 if not specified."
    )
    time: str = Field(
        description="Event time range, e.g. '18:00 - 21:00'. Use HH:MM format."
    )
    start_time: str = Field(
        description="Combined date and start time, 'YYYY-MM-DD HH:MM'"
    )
    location: str = Field(
        description="Venue address or virtual link. Use 'Virtual Event' if online."
    )
    price: str = Field(
        description="Pricing details, e.g. Free, Register, or ticket price."
    )
    registration_link: str = Field(
        default="Unknown",
        description="The direct registration or RSVP URL for this event if mentioned in the email body (e.g. Luma, Eventbrite, Zoom registration, or typeform links). If not found, set to 'Unknown'."
    )
    description: str = Field(
        description="Short summary of the event extracted from the email body."
    )


class EmailExtractionOutput(BaseModel):
    events: List[EmailEventExtraction] = Field(
        description="List of all events found in the email."
    )


def parse_email_with_gemini(body_text: str) -> List[Dict[str, Any]]:
    """Invokes Gemini 3.5 Flash with strict schemas to parse an email body."""
    client = Client()
    prompt = f"""You are an expert event information extractor.
Your job is to read the following email content and extract all upcoming events.

Email Content:
---
{body_text}
---

For each event found, extract the required fields.
Important instructions:
- Category must be one of: AI, Tech, Art, Social, Other.
- Format must be one of: In-Person, Online.
- If the date does not specify a year, default to 2026.
- Extract location or virtual links accurately.
- Extract any direct RSVP, registration, or signup URLs (like lu.ma, eventbrite, zoom registration, etc.) as the registration_link.
- Do not make up any links or details. If a link or field is missing, set registration_link to 'Unknown'.
- If no events are found, return an empty events list.
"""
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=EmailExtractionOutput,
                temperature=0.0,
            ),
        )
        data = json.loads(response.text)
        return data.get("events", [])
    except Exception as e:
        logger.exception("Error parsing email with Gemini: %s", e)
        return []


def load_processed_ids() -> set:
    """Loads processed email IDs from processed_emails.json."""
    if os.path.exists(PROCESSED_EMAILS_PATH):
        try:
            with open(PROCESSED_EMAILS_PATH, "r") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return set(data)
        except Exception as e:
            logger.warning("Failed to load processed emails log: %s", e)
    return set()


def save_processed_ids(processed_ids: set):
    """Saves processed email IDs to processed_emails.json."""
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(PROCESSED_EMAILS_PATH, "w") as f:
        json.dump(list(processed_ids), f, indent=4)


def load_gmail_events() -> List[Dict[str, Any]]:
    """Loads parsed Gmail events from gmail_events.json."""
    if os.path.exists(GMAIL_EVENTS_PATH):
        try:
            with open(GMAIL_EVENTS_PATH, "r") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception as e:
            logger.warning("Failed to load gmail events log: %s", e)
    return []


def save_gmail_events(events: List[Dict[str, Any]]):
    """Saves parsed Gmail events to gmail_events.json."""
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(GMAIL_EVENTS_PATH, "w") as f:
        json.dump(events, f, indent=4)


def sync_gmail_emails() -> Dict[str, Any]:
    """Syncs unread emails (or mock emails if sandbox is enabled), parses them, and updates the local cache."""
    status = get_gmail_status()
    processed_ids = load_processed_ids()
    current_events = load_gmail_events()
    new_events_count = 0
    newly_added = []

    if status == "sandbox":
        # Mock sandbox flow: read files from app/data/emails
        logger.info("Syncing Gmail in Sandbox Mock Mode")
        if not os.path.exists(EMAILS_DIR):
            os.makedirs(EMAILS_DIR, exist_ok=True)

        for filename in os.listdir(EMAILS_DIR):
            if not filename.endswith(".json"):
                continue
            path = os.path.join(EMAILS_DIR, filename)
            try:
                with open(path, "r") as f:
                    email_data = json.load(f)
                email_id = email_data.get("id")
                if not email_id or email_id in processed_ids:
                    continue

                logger.info("Parsing mock email: %s", email_data.get("subject"))
                extracted = parse_email_with_gemini(email_data.get("body", ""))

                # Format extracted events to match unified schema
                for idx, ev in enumerate(extracted):
                    event_id = f"gmail-{email_id}-{idx}"
                    unified_ev = {
                        "id": event_id,
                        "title": ev.get("title", "Event"),
                        "category": ev.get("category", "Tech"),
                        "format": ev.get("format", "In-Person"),
                        "description": ev.get("description", ""),
                        "date": ev.get("date", "2026-07-04"),
                        "time": ev.get("time", "18:00 - 21:00"),
                        "start_time": ev.get("start_time", "2026-07-04 18:00"),
                        "location": ev.get("location", "San Francisco, CA"),
                        "price": ev.get("price", "Register"),
                        "registration_link": ev.get("registration_link", "Unknown"),
                        "image_url": "https://images.unsplash.com/photo-1540575467063-178a50c2df87?w=600&auto=format&fit=crop&q=60",
                        "source": "gmail",
                    }
                    current_events.append(unified_ev)
                    newly_added.append(unified_ev)
                    new_events_count += 1

                processed_ids.add(email_id)
            except Exception as e:
                logger.warning(
                    "Failed to process mock email file %s: %s", filename, e
                )

    elif status == "live":
        # Live Gmail API flow
        logger.info("Syncing Gmail in Live OAuth Mode")
        creds = get_gmail_creds()
        if not creds:
            return {"status": "unauthenticated", "synced_count": 0}

        from googleapiclient.discovery import build

        try:
            service = build("gmail", "v1", credentials=creds)
            query = 'subject:("AI Collective" OR "Bond AI SF" OR "Bay Area Events For The Week Of" OR "Upcoming Global AI Conferences + Virtual Events" OR "RSVP" OR "invitation") newer_than:14d'
            results = (
                service.users()
                .messages()
                .list(userId="me", q=query, maxResults=20)
                .execute()
            )
            messages = results.get("messages", [])

            for msg in messages:
                email_id = msg.get("id")
                if email_id in processed_ids:
                    continue

                # Fetch full email details
                txt = (
                    service.users()
                    .messages()
                    .get(userId="me", id=email_id, format="full")
                    .execute()
                )

                # Extract subject from headers
                payload = txt.get("payload", {})
                headers = payload.get("headers", [])
                subject = next(
                    (
                        h.get("value")
                        for h in headers
                        if h.get("name").lower() == "subject"
                    ),
                    "No Subject",
                )

                # Extract body text
                body = ""
                if "parts" in payload:
                    parts = payload.get("parts", [])
                    for part in parts:
                        if part.get("mimeType") == "text/plain":
                            import base64

                            data_b64 = part.get("body", {}).get("data", "")
                            if data_b64:
                                body = (
                                    base64.urlsafe_b64decode(data_b64)
                                    .decode("utf-8", errors="ignore")
                                )
                                break
                else:
                    import base64

                    data_b64 = payload.get("body", {}).get("data", "")
                    if data_b64:
                        body = (
                            base64.urlsafe_b64decode(data_b64)
                            .decode("utf-8", errors="ignore")
                        )

                if not body:
                    body = txt.get("snippet", "")

                logger.info("Parsing live Gmail email: %s", subject)
                extracted = parse_email_with_gemini(body)

                for idx, ev in enumerate(extracted):
                    event_id = f"gmail-{email_id}-{idx}"
                    unified_ev = {
                        "id": event_id,
                        "title": ev.get("title", "Event"),
                        "category": ev.get("category", "Tech"),
                        "format": ev.get("format", "In-Person"),
                        "description": ev.get("description", ""),
                        "date": ev.get("date", "2026-07-04"),
                        "time": ev.get("time", "18:00 - 21:00"),
                        "start_time": ev.get("start_time", "2026-07-04 18:00"),
                        "location": ev.get("location", "San Francisco, CA"),
                        "price": ev.get("price", "Register"),
                        "registration_link": ev.get("registration_link", "Unknown"),
                        "image_url": "https://images.unsplash.com/photo-1540575467063-178a50c2df87?w=600&auto=format&fit=crop&q=60",
                        "source": "gmail",
                    }
                    current_events.append(unified_ev)
                    newly_added.append(unified_ev)
                    new_events_count += 1

                processed_ids.add(email_id)
        except Exception as e:
            logger.exception("Live Gmail Sync API Error: %s", e)
            return {"status": "error", "synced_count": 0, "error": str(e)}

    # Save the updated databases
    if new_events_count > 0:
        save_gmail_events(current_events)
        save_processed_ids(processed_ids)

    return {
        "status": "success",
        "synced_count": new_events_count,
        "new_events": newly_added,
    }
