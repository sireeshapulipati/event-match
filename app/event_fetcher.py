import httpx
from bs4 import BeautifulSoup
import json
from datetime import datetime
import zoneinfo
import logging

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

def parse_iso_datetime(iso_str: str, tz_name: str = "America/Los_Angeles") -> datetime:
    """Parses date/time string, adjusting to local timezone."""
    # Handle simple YYYY-MM-DD
    if len(iso_str) == 10 and "-" in iso_str:
        return datetime.strptime(iso_str, "%Y-%m-%d").replace(tzinfo=zoneinfo.ZoneInfo(tz_name))
    
    # Handle ISO formats
    if iso_str.endswith("Z"):
        iso_str = iso_str[:-1] + "+00:00"
    
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.astimezone(zoneinfo.ZoneInfo(tz_name))
    except Exception:
        # Fallback to current datetime
        return datetime.now(zoneinfo.ZoneInfo(tz_name))

def fetch_luma_events(city_slug: str = "sf") -> list[dict]:
    """Scrapes Luma events and maps them to unified format."""
    url = f"https://lu.ma/{city_slug}"
    events_list = []
    
    try:
        logger.info("Fetching Luma events from %s", url)
        r = httpx.get(url, headers=HEADERS, timeout=10, follow_redirects=True)
        if r.status_code != 200:
            logger.warning("Failed to fetch Luma: Status code %d", r.status_code)
            return []
            
        soup = BeautifulSoup(r.text, "html.parser")
        next_data_script = soup.find("script", id="__NEXT_DATA__")
        if not next_data_script:
            logger.warning("Failed to find __NEXT_DATA__ in Luma page")
            return []
            
        data = json.loads(next_data_script.string or "{}")
        initial_data = data.get("props", {}).get("pageProps", {}).get("initialData", {})
        
        # We expect initialData.kind to be discover-place and events to be inside data
        raw_events = initial_data.get("data", {}).get("events", [])
        logger.info("Successfully fetched %d raw Luma events", len(raw_events))
        
        for item in raw_events:
            try:
                ev = item.get("event")
                if not ev:
                    continue
                    
                api_id = ev.get("api_id")
                title = ev.get("name", "Luma Event")
                
                # Assemble description
                calendar_desc = item.get("calendar", {}).get("description_short") or ""
                hosts_list = [h.get("name") for h in item.get("hosts", []) if h.get("name")]
                host_names = ", ".join(hosts_list)
                
                if calendar_desc and host_names:
                    description = f"Hosted by {host_names}: {calendar_desc}"
                elif calendar_desc:
                    description = calendar_desc
                elif host_names:
                    description = f"Join {host_names} for {title} in the Bay Area."
                else:
                    description = f"Discover {title} happening in the Bay Area. Visit the registration link to learn more."
                
                # Check for AI keywords to set category
                category = "Tech"
                title_lower = title.lower()
                desc_lower = description.lower()
                ai_keywords = ["ai", "llm", "gemini", "gpt", "intelligence", "neural", "deep learning", "machine learning", "copilot", "agent"]
                if any(kw in title_lower or kw in desc_lower for kw in ai_keywords):
                    category = "AI"
                
                # Parse date and time
                start_str = ev.get("start_at")
                end_str = ev.get("end_at")
                
                start_dt = parse_iso_datetime(start_str)
                date_str = start_dt.strftime("%Y-%m-%d")
                
                if end_str:
                    end_dt = parse_iso_datetime(end_str)
                    time_str = f"{start_dt.strftime('%H:%M')} - {end_dt.strftime('%H:%M')}"
                else:
                    time_str = start_dt.strftime("%H:%M")
                    
                start_time_unified = start_dt.strftime("%Y-%m-%d %H:%M")
                
                # Location mapping
                geo = ev.get("geo_address_info") or {}
                city_state = geo.get("city_state") or geo.get("city") or "San Francisco, CA"
                sublocality = geo.get("sublocality") or ""
                
                if ev.get("location_type") == "virtual":
                    location = "Virtual Event"
                else:
                    location = f"{sublocality}, {city_state}".strip(", ")
                    if not location or location.startswith(","):
                        location = city_state
                
                # Price mapping
                ticket = item.get("ticket_info") or {}
                price = "Free" if ticket.get("is_free") else "Register"
                
                # Image mapping
                image_url = ev.get("cover_url") or "https://images.unsplash.com/photo-1591453089816-0fbb971b454c?w=600&auto=format&fit=crop&q=60"
                
                luma_url = ev.get("url") or api_id
                events_list.append({
                    "id": f"luma-{luma_url}",
                    "title": title,
                    "category": category,
                    "format": "In-Person" if ev.get("location_type") != "virtual" else "Online",
                    "description": description,
                    "date": date_str,
                    "time": time_str,
                    "start_time": start_time_unified,
                    "location": location,
                    "price": price,
                    "image_url": image_url
                })
            except Exception as e:
                logger.warning("Error parsing Luma event item: %s", e)
                
    except Exception as e:
        logger.exception("Error fetching Luma events: %s", e)
        
    return events_list

def fetch_eventbrite_events(city_slug: str = "ca--san-francisco") -> list[dict]:
    """Scrapes Eventbrite science and tech events and maps to unified format."""
    url = f"https://www.eventbrite.com/d/{city_slug}/science-and-tech/"
    events_list = []
    
    try:
        logger.info("Fetching Eventbrite events from %s", url)
        r = httpx.get(url, headers=HEADERS, timeout=10, follow_redirects=True)
        if r.status_code != 200:
            logger.warning("Failed to fetch Eventbrite: Status code %d", r.status_code)
            return []
            
        soup = BeautifulSoup(r.text, "html.parser")
        scripts = soup.find_all("script", type="application/ld+json")
        
        raw_items = []
        for script in scripts:
            try:
                js = json.loads(script.string or "")
                if js.get("@type") == "ItemList":
                    raw_items = js.get("itemListElement", [])
                    break
            except Exception:
                continue
                
        logger.info("Successfully fetched %d raw Eventbrite events", len(raw_items))
        
        for index, item in enumerate(raw_items):
            try:
                ev = item.get("item")
                if not ev:
                    continue
                    
                title = ev.get("name", "Eventbrite Event")
                url_str = ev.get("url", "")
                
                # Generate a unique ID based on URL or position
                if url_str and "-" in url_str:
                    api_id = url_str.split("-")[-1].replace("/", "")
                else:
                    api_id = f"eb-{index}"
                    
                description = ev.get("description", "")
                if not description:
                    description = f"Join us for {title} in the San Francisco Bay Area."
                    
                # Check for AI keywords to set category
                category = "Tech"
                title_lower = title.lower()
                desc_lower = description.lower()
                ai_keywords = ["ai", "llm", "gemini", "gpt", "intelligence", "neural", "deep learning", "machine learning", "copilot", "agent"]
                if any(kw in title_lower or kw in desc_lower for kw in ai_keywords):
                    category = "AI"
                    
                # Parse date and time
                start_str = ev.get("startDate", "")
                end_str = ev.get("endDate", "")
                
                start_dt = parse_iso_datetime(start_str)
                date_str = start_dt.strftime("%Y-%m-%d")
                
                # Check if time details are present in start date string
                has_time = "T" in start_str
                if has_time:
                    if end_str and "T" in end_str:
                        end_dt = parse_iso_datetime(end_str)
                        time_str = f"{start_dt.strftime('%H:%M')} - {end_dt.strftime('%H:%M')}"
                    else:
                        time_str = start_dt.strftime("%H:%M")
                else:
                    time_str = "18:00 - 21:00"  # Default evening slots
                    
                start_time_unified = start_dt.strftime("%Y-%m-%d %H:%M")
                
                # Location mapping
                loc = ev.get("location") or {}
                loc_name = loc.get("name") or ""
                addr = loc.get("address") or {}
                street = addr.get("streetAddress") or ""
                locality = addr.get("addressLocality") or ""
                region = addr.get("addressRegion") or ""
                
                location = ", ".join([x for x in [loc_name, street, locality, region] if x])
                if not location:
                    location = "San Francisco, CA"
                    
                # Price mapping
                price = "Register"
                if "free" in description.lower() or "free" in title_lower:
                    price = "Free"
                    
                # Image mapping
                image_url = ev.get("image") or "https://images.unsplash.com/photo-1526374965328-7f61d4dc18c5?w=600&auto=format&fit=crop&q=60"
                
                events_list.append({
                    "id": f"eventbrite-{api_id}",
                    "title": title,
                    "category": category,
                    "format": "In-Person" if "OfflineEventAttendanceMode" in ev.get("eventAttendanceMode", "") else "Online",
                    "description": description,
                    "date": date_str,
                    "time": time_str,
                    "start_time": start_time_unified,
                    "location": location,
                    "price": price,
                    "image_url": image_url
                })
            except Exception as e:
                logger.warning("Error parsing Eventbrite event item: %s", e)
                
    except Exception as e:
        logger.exception("Error fetching Eventbrite events: %s", e)
        
    return events_list

def fetch_live_events(luma_slug: str = "sf", eventbrite_region: str = "ca--san-francisco") -> list[dict]:
    """Fetches events from Luma and Eventbrite, combines them, or falls back to static JSON if none found."""
    combined = []
    
    luma_evs = fetch_luma_events(luma_slug)
    combined.extend(luma_evs)
    
    eb_evs = fetch_eventbrite_events(eventbrite_region)
    combined.extend(eb_evs)
    
    # De-duplicate by id
    seen = set()
    unique_events = []
    for ev in combined:
        if ev["id"] not in seen:
            seen.add(ev["id"])
            unique_events.append(ev)
            
    logger.info("Total live events fetched: %d", len(unique_events))
    return unique_events
