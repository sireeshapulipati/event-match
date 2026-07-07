# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import json
import os
from typing import List, Optional, Any
from pydantic import BaseModel, Field

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.workflow import Workflow, node
from google.adk.events.event import Event
from google.genai import types

import google.auth
from app.event_fetcher import fetch_live_events


# Setup environment variables
_, project_id = google.auth.default()
os.environ["GOOGLE_CLOUD_PROJECT"] = project_id
os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"

# --- SCHEMAS ---

class ChatInput(BaseModel):
    message: str = Field(description="The user's query or instruction updating their preferences.")
    session_id: str = Field(default="default-session", description="The active session ID.")

class PreferenceExtraction(BaseModel):
    is_preference_update: bool = Field(description="True if the user is explicitly requesting to update/change/save their permanent preferences profile. False if the user is doing an ad-hoc search, filter, or query for specific events.")
    adhoc_query: str = Field(description="The specific search/filter query if the user is looking for something specific ad-hoc (e.g. 'free AI workshops on weekends', 'art events after 5 PM'). If the user is just saying hello or updating default preferences, set this to 'None'.")
    target_location: str = Field(description="The city or region of interest (e.g. 'San Francisco', 'New York', 'Seattle', 'London'). If the user doesn't mention any city, carry forward the previous location.")
    updated_preferences: str = Field(description="The updated persistent preferences summary if is_preference_update is True. Otherwise, keep this exactly the same as the previous preferences.")
    chat_response: str = Field(description="A warm, conversational concierge reply acknowledging the search/filter or preference update, explaining what results are being shown.")

class RankedEvent(BaseModel):
    event_id: str = Field(description="The unique ID of the event.")
    match_percentage: int = Field(description="The match percentage (0-100) showing how well the event fits the user's active preferences and adhoc search query.")
    why_you_love_it: str = Field(description="A personalized, enthusiastic one-sentence description explaining why this event matches the user's vibes, preferences, or search query.")

class RankingOutput(BaseModel):
    top_events: List[RankedEvent] = Field(description="List of events matching the active query or preferences, ordered by match percentage descending.")

# --- HELPER FUNCTIONS ---

def parse_time(time_str: str) -> int:
    """Converts HH:MM string to minutes from midnight."""
    try:
        parts = time_str.split(":")
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return 0

def check_overlap(event_date: str, event_time_str: str, calendar_events: List[dict]) -> bool:
    """Checks if an event time overlaps with busy slots in the calendar."""
    try:
        event_start_str, event_end_str = event_time_str.split(" - ")
    except Exception:
        return False
        
    e_start = parse_time(event_start_str.strip())
    e_end = parse_time(event_end_str.strip())
    
    for cal in calendar_events:
        if cal["date"] != event_date:
            continue
        c_start = parse_time(cal["start_time"].strip())
        c_end = parse_time(cal["end_time"].strip())
        
        # Overlap check
        if max(e_start, c_start) < min(e_end, c_end):
            return True
            
    return False

def check_overlap_detail(event_date: str, event_time_str: str, calendar_events: List[dict]) -> dict | None:
    """Checks if an event time overlaps with busy slots, returning the overlapping calendar event dict or None."""
    try:
        event_start_str, event_end_str = event_time_str.split(" - ")
    except Exception:
        return None
        
    e_start = parse_time(event_start_str.strip())
    e_end = parse_time(event_end_str.strip())
    
    for cal in calendar_events:
        if cal["date"] != event_date:
            continue
        c_start = parse_time(cal["start_time"].strip())
        c_end = parse_time(cal["end_time"].strip())
        
        # Overlap check
        if max(e_start, c_start) < min(e_end, c_end):
            return cal
            
    return None

def map_city_to_slugs(city_name: str) -> tuple[str, str]:
    """Maps a city name to Luma and Eventbrite search query slugs."""
    city_lower = city_name.lower()
    mappings = {
        "san francisco": ("sf", "ca--san-francisco"),
        "sf": ("sf", "ca--san-francisco"),
        "bay area": ("sf", "ca--san-francisco"),
        "new york": ("nyc", "ny--new-york"),
        "nyc": ("nyc", "ny--new-york"),
        "manhattan": ("nyc", "ny--new-york"),
        "brooklyn": ("nyc", "ny--new-york"),
        "seattle": ("seattle", "wa--seattle"),
        "austin": ("austin", "tx--austin"),
        "boston": ("boston", "ma--boston"),
        "chicago": ("chicago", "il--chicago"),
        "los angeles": ("la", "ca--los-angeles"),
        "la": ("la", "ca--los-angeles"),
        "london": ("london", "united-kingdom--london"),
    }
    for key, val in mappings.items():
        if key in city_lower or city_lower in key:
            return val
    return ("sf", "ca--san-francisco")

# --- WORKFLOW NODES ---

@node
def prepare_extractor(ctx, node_input: Any) -> str:
    """Prepares preferences in state and returns user message for extraction."""
    if "user_preferences" not in ctx.state or not ctx.state["user_preferences"]:
        ctx.state["user_preferences"] = (
            "I'm looking for a mix of Tech networking, AI workshops, creative Art showcases, and relaxed Social gatherings around the Bay Area. I prefer evening or weekend events and like interactive experiences."
        )
    if "target_location" not in ctx.state:
        ctx.state["target_location"] = "San Francisco"
    if "adhoc_query" not in ctx.state:
        ctx.state["adhoc_query"] = "None"
        
    # Extract text from input (can be types.Content, str, or dict)
    message_text = ""
    if isinstance(node_input, str):
        message_text = node_input
    elif hasattr(node_input, "parts") and node_input.parts:
        from google.adk.workflow._base_node import extract_text_from_content
        message_text = extract_text_from_content(node_input)
    elif isinstance(node_input, dict) and "message" in node_input:
        message_text = node_input["message"]
    else:
        message_text = str(node_input)

    # Check if the extracted text is a JSON representation of ChatInput
    try:
        data = json.loads(message_text)
        if isinstance(data, dict) and "message" in data:
            message_text = data["message"]
    except Exception:
        pass
        
    ctx.state["new_message_text"] = message_text
    return message_text

preference_extractor = LlmAgent(
    name="preference_extractor",
    model=Gemini(
        model="gemini-3.5-flash",
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction="""You are the preference coordinator and intent analyzer for the Event Concierge AI.
Your job is to read the user's new message, analyze the previous active preferences, and determine if the user is asking to search/filter events ad-hoc, or if they are specifically asking to update their persistent profile preferences.

Previous Active Preferences:
{user_preferences}

Previous Location:
{target_location}

New User Message:
{new_message_text}

Instructions:
1. Determine if the user is asking to update/change/save their permanent, persistent profile preferences (is_preference_update = True) OR if they are asking an ad-hoc search, discovery, or filtering question (is_preference_update = False).
2. If the user asks for something like "Find free AI workshops on weekends", "Show creative Art workshops after 5 PM", or "show me tech events", this is an ad-hoc search/filtering query. Set is_preference_update = False, and set adhoc_query to the search criteria (e.g. "free AI workshops on weekends" or "creative Art workshops after 5 PM"). Keep updated_preferences identical to the Previous Active Preferences.
3. If the user explicitly asks to update/save/change their persistent preferences (e.g., "update my preferences...", "always prefer...", "my default preferences are..."), set is_preference_update = True, set adhoc_query to "None", and construct the new updated_preferences summary incorporating their change.
4. Extract the target location/city of interest (e.g. "Seattle", "New York", "London"). If a specific city is mentioned in the new user message, update target_location to that city. If no city is mentioned, keep it identical to the Previous Location.
5. If the message is a general greeting or empty/unrelated, set is_preference_update = False, set adhoc_query to "None", and keep updated_preferences identical to Previous Active Preferences.
6. Construct a helpful concierge chat_response acknowledging the request and describing what is being searched for or updated.""",
    output_schema=PreferenceExtraction,
    output_key="preference_delta"
)

@node
def filter_events_node(ctx, node_input: dict) -> dict:
    """Programmatically filters calendar conflicts and sets up ranker input."""
    # Node input is output of preference_extractor (PreferenceExtraction schema)
    updated_prefs = node_input.get("updated_preferences", "")
    adhoc_query = node_input.get("adhoc_query", "None")
    target_loc = node_input.get("target_location", "San Francisco")
    chat_resp = node_input.get("chat_response", "")
    
    # Enforce strict programmatic categorization
    message_text = ctx.state.get("new_message_text", "")
    message_text_lower = message_text.lower()
    has_update_pref_phrase = "update preferences" in message_text_lower
    
    # If the reload query or reset is triggered, clear the ad-hoc search query
    is_reset = (
        "default preferences" in message_text_lower or 
        "show me the best upcoming events" in message_text_lower or
        "reset" in message_text_lower or
        message_text.strip() == ""
    )
    
    if is_reset:
        ctx.state["adhoc_query"] = "None"
    elif has_update_pref_phrase:
        # Save updated preferences persistently
        ctx.state["user_preferences"] = updated_prefs
        ctx.state["adhoc_query"] = "None"
    else:
        # Keep old persistent preferences as is, do NOT update them!
        # Fallback to using the message text as the ad-hoc query if it is not a generic greeting
        if adhoc_query == "None" or adhoc_query.strip() == "":
            if not any(g in message_text_lower for g in ["hello", "hi ", "hey", "hola"]):
                adhoc_query = message_text
        ctx.state["adhoc_query"] = adhoc_query
        
    ctx.state["target_location"] = target_loc
    ctx.state["chat_response"] = chat_resp
    
    # Automatically trigger Gmail sync to get the latest inbox contents
    try:
        from app.app_utils.gmail_parser import sync_gmail_emails
        sync_gmail_emails()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Auto Gmail sync failed: %s", e)
        
    # Map target location to Luma and Eventbrite query slugs
    luma_slug, eb_region = map_city_to_slugs(target_loc)
        
    # Load database files
    base_dir = os.path.dirname(os.path.abspath(__file__))
    events_path = os.path.join(base_dir, "data", "events.json")
    calendar_path = os.path.join(base_dir, "data", "calendar.json")
    gmail_events_path = os.path.join(base_dir, "data", "gmail_events.json")
    
    calendar = []
    events = []
    
    try:
        events = fetch_live_events(luma_slug, eb_region)
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("Failed to fetch live events for %s: %s", target_loc, e)
        events = []
        
    # Load and merge static database events. We prefer live events, but if we are in sandbox mode
    # OR if the live fetch returned 0 events (e.g. rate-limited, offline, or blocked), we load static fallback events.
    static_events = []
    from app.app_utils.gmail_auth import get_gmail_status
    is_sandbox = get_gmail_status() == "sandbox"
    if (is_sandbox or not events) and os.path.exists(events_path):
        try:
            with open(events_path, "r") as f:
                static_events = json.load(f)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Failed to load static events: %s", e)
            
    events.extend(static_events)

    # Load and merge Gmail events
    gmail_events = []
    if os.path.exists(gmail_events_path):
        try:
            with open(gmail_events_path, "r") as f:
                gmail_events = json.load(f)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Failed to load gmail events: %s", e)
            
    events.extend(gmail_events)
    
    # Deduplicate events by ID
    seen_ids = set()
    unique_events = []
    for e in events:
        if e.get("id") not in seen_ids:
            seen_ids.add(e.get("id"))
            unique_events.append(e)
    events = unique_events

    calendar = []
    from app.app_utils.gmail_auth import get_gmail_status
    if get_gmail_status() == "live":
        try:
            from app.app_utils.gmail_auth import get_gmail_creds
            from googleapiclient.discovery import build
            creds = get_gmail_creds()
            if creds:
                calendar_service = build("calendar", "v3", credentials=creds)
                
                # Fetch events for the next 30 days
                from datetime import datetime, timedelta, timezone
                now = datetime.now(timezone.utc).isoformat()
                end_time = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
                
                events_result = calendar_service.events().list(
                    calendarId='primary', 
                    timeMin=now,
                    timeMax=end_time,
                    singleEvents=True,
                    orderBy='startTime'
                ).execute()
                
                raw_cal_events = events_result.get('items', [])
                
                # Convert Google Calendar schema to unified format: {"title": str, "date": "YYYY-MM-DD", "start_time": "HH:MM", "end_time": "HH:MM"}
                for item in raw_cal_events:
                    start = item.get('start', {})
                    end = item.get('end', {})
                    start_val = start.get('dateTime') or start.get('date')
                    end_val = end.get('dateTime') or end.get('date')
                    if not start_val:
                        continue
                    date_part = start_val[:10]
                    start_time_part = "00:00"
                    end_time_part = "23:59"
                    if 'T' in start_val:
                        start_time_part = start_val[11:16]
                    if end_val and 'T' in end_val:
                        end_time_part = end_val[11:16]
                    calendar.append({
                        "title": item.get('summary', 'Busy'),
                        "date": date_part,
                        "start_time": start_time_part,
                        "end_time": end_time_part
                    })
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning("Failed to fetch live Google Calendar events: %s", e)
            
    # We do NOT fallback to sandbox calendar.json.
    # Conflicts are only shown if a Google account is connected and live events are synced.
    pass
            
    # Filter the events pool by the active target location (e.g. New York, San Francisco, London)
    filtered_by_location = []
    target_loc_lower = target_loc.lower()
    for e in events:
        loc = e.get("location", "").lower()
        # Always allow Online/Virtual events
        if e.get("format") == "Online" or "virtual" in loc or "online" in loc:
            filtered_by_location.append(e)
            continue
            
        # Match target location
        if "new york" in target_loc_lower or "nyc" in target_loc_lower:
            if "new york" in loc or "nyc" in loc or "brooklyn" in loc or "manhattan" in loc:
                filtered_by_location.append(e)
        elif "san francisco" in target_loc_lower or "sf" in target_loc_lower or "bay area" in target_loc_lower:
            if "san francisco" in loc or "sf" in loc or "oakland" in loc or "berkeley" in loc or "palo alto" in loc or "mountain view" in loc or "soma" in loc or "hacker dojo" in loc or "circuit launch" in loc or "google developer space" in loc:
                filtered_by_location.append(e)
        elif "seattle" in target_loc_lower:
            if "seattle" in loc or "wa" in loc:
                filtered_by_location.append(e)
        elif "london" in target_loc_lower:
            if "london" in loc or "uk" in loc:
                filtered_by_location.append(e)
        else:
            if target_loc_lower in loc or loc in target_loc_lower:
                filtered_by_location.append(e)
    events = filtered_by_location
            
    # Programmatic conflict tagging (we flag overlaps but keep all events in the pool)
    flagged_events = []
    for e in events:
        e_copy = dict(e)
        conflict_cal = check_overlap_detail(e["date"], e["time"], calendar)
        if conflict_cal:
            e_copy["conflicting_event"] = {
                "title": conflict_cal["title"],
                "start_time": conflict_cal["start_time"],
                "end_time": conflict_cal["end_time"]
            }
        flagged_events.append(e_copy)
            
    # Build readable text summary of all events for Gemini
    events_text = ""
    for e in flagged_events:
        conflict_status = "Free"
        if "conflicting_event" in e:
            conflict_status = f"Conflict: Busy with '{e['conflicting_event']['title']}'"
        events_text += f"ID: {e['id']}\nTitle: {e['title']}\nCategory: {e['category']}\nFormat: {e.get('format', 'In-Person')}\nDescription: {e.get('description', '')}\nDate: {e['date']}\nTime: {e['time']}\nLocation: {e['location']}\nPrice: {e['price']}\nStatus: {conflict_status}\n\n"
        
    ctx.state["conflict_free_events_text"] = events_text
    ctx.state["conflict_free_events"] = flagged_events
    ctx.state["filtered_out_events"] = [] # Kept for backward compatibility but empty
    
    return {"conflict_free_count": len(flagged_events)}

vibe_ranker = LlmAgent(
    name="vibe_ranker",
    model=Gemini(
        model="gemini-3.5-flash",
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction="""You are the expert Vibe Ranker for the Event Concierge AI.
Your job is to score and rank the events based on the user's persistent preferences, the target location, and any active ad-hoc search query.

Target Location:
{target_location}

Active Ad-hoc Search/Filter Query:
{adhoc_query}

Persistent User Preferences:
{user_preferences}

Events List:
{conflict_free_events_text}

CRITICAL INSTRUCTIONS:
1. If the Active Ad-hoc Search/Filter Query is NOT 'None', the ad-hoc query takes absolute precedence. Rank and match events based ONLY on the Active Ad-hoc Search/Filter Query, and completely ignore the Persistent User Preferences if they are in conflict (e.g. if preferences say 'exclusively food events' but the ad-hoc search is 'AI events', you must return AI events). You MUST strictly exclude any event from your top_events list that does not match the active ad-hoc search query.
   - For example, if the query is 'AI events on weekends', your output top_events MUST ONLY contain events that are about AI and occur on a weekend (Saturday or Sunday, e.g. 2026-07-04 or 2026-07-05, 2026-07-11 or 2026-07-12, 2026-07-18 or 2026-07-19, 2026-07-25 or 2026-07-26). Do NOT include weekday events or non-AI events.
   - If the query is 'art workshops after 5 PM', your top_events MUST only contain Art category events that start at 17:00 or later.
   - If no events match the ad-hoc query, return an empty top_events list.
2. If the Active Ad-hoc Search/Filter Query is 'None', rank all events based strictly on the Persistent User Preferences and return the Top 10.
3. Compute a match percentage (0 to 100) indicating how well the event fits the query/preferences.
4. Write an enthusiastic and highly personalized one-sentence explanation ("Why you'll love this") for why this event matches the query.
5. Select exactly the Top 10 best matching events and return them ordered by match percentage descending. If fewer than 10 events match the ad-hoc query, return ONLY those matching events (do not fill up the remaining slots with non-matching events).""",
    output_schema=RankingOutput,
    output_key="ranking_result"
)

@node
def formatter_node(ctx, node_input: dict) -> dict:
    """Formats the final multi-agent output, joining full database details."""
    conflict_free = ctx.state.get("conflict_free_events", [])
    filtered_out = ctx.state.get("filtered_out_events", [])
    chat_response = ctx.state.get("chat_response", "Here are your recommended events!")
    user_preferences = ctx.state.get("user_preferences", "")
    
    ranked_list = node_input.get("top_events", [])
    top_10 = []
    
    event_map = {e["id"]: e for e in conflict_free}
    for r in ranked_list:
        e_id = r.get("event_id")
        if e_id in event_map:
            full_event = dict(event_map[e_id])
            full_event["match_percentage"] = r.get("match_percentage", 0)
            full_event["why_you_love_it"] = r.get("why_you_love_it", "")
            top_10.append(full_event)
            
    res = {
        "chat_response": chat_response,
        "user_preferences": user_preferences,
        "top_10": top_10,
        "filtered_out_count": len(filtered_out),
        "filtered_out": [
            {"id": e["id"], "title": e["title"], "date": e["date"], "time": e["time"]}
            for e in filtered_out
        ]
    }
    return Event(output=res, state={"last_response": res})

# --- WORKFLOW & APP ASSEMBLY ---

root_agent = Workflow(
    name="concierge_workflow",
    edges=[
        ('START', prepare_extractor),
        (prepare_extractor, preference_extractor),
        (preference_extractor, filter_events_node),
        (filter_events_node, vibe_ranker),
        (vibe_ranker, formatter_node)
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)
