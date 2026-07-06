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

import asyncio
import contextlib
import os
import json
from collections.abc import AsyncIterator
from typing import Optional, List, Any

import google.auth
from a2a.server.tasks import InMemoryTaskStore
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from google.adk.cli.fast_api import get_fast_api_app
from google.adk.runners import Runner
from google.cloud import logging as google_cloud_logging
from google.genai import types

from app.app_utils import services
from app.app_utils.a2a import attach_a2a_routes
from app.app_utils.telemetry import setup_telemetry
from app.app_utils.typing import Feedback
from app.agent import ChatInput
from app.event_fetcher import fetch_live_events
from pydantic import BaseModel
from app.app_utils.gmail_auth import initialize_mock_emails, get_gmail_status, get_gmail_creds, set_gmail_mode
from app.app_utils.gmail_parser import sync_gmail_emails


load_dotenv()
setup_telemetry()
_, project_id = google.auth.default()
logging_client = google_cloud_logging.Client()
logger = logging_client.logger(__name__)
allow_origins = (
    os.getenv("ALLOW_ORIGINS", "").split(",") if os.getenv("ALLOW_ORIGINS") else None
)

AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from app.agent import app as adk_app
    from app.agent import root_agent

    # Initialize mock emails directory on boot
    initialize_mock_emails()

    runner = Runner(
        app=adk_app,
        session_service=services.get_session_service(),
        artifact_service=services.get_artifact_service(),
        auto_create_session=True,
    )
    app.state.runner = runner
    app.state.agent_app_name = adk_app.name
    await attach_a2a_routes(
        app,
        agent=root_agent,
        runner=runner,
        task_store=InMemoryTaskStore(),
        rpc_path=f"/a2a/{adk_app.name}",
    )

    # Duplicate A2A routes with a trailing slash to handle trailing slash POST requests in tests
    from starlette.routing import Route
    a2a_routes = [r for r in app.routes if hasattr(r, "path") and r.path.startswith("/a2a/")]
    for r in a2a_routes:
        if not r.path.endswith("/"):
            duplicate_route = Route(
                path=r.path + "/",
                endpoint=r.endpoint,
                methods=r.methods,
                name=r.name + "_slash" if r.name else None,
            )
            app.routes.append(duplicate_route)

    # --- STATIC SERVING FOR REACT SPA ---
    frontend_dist = os.path.join(AGENT_DIR, "frontend", "dist")
    if os.path.exists(frontend_dist):
        # Mount build assets
        app.mount("/assets", StaticFiles(directory=os.path.join(frontend_dist, "assets")), name="assets")
        
        # We append the catchall route at the very end of routes list to avoid intercepting A2A/API routes
        @app.get("/{catchall:path}")
        def serve_react_app(catchall: str):
            if catchall.startswith("api/") or catchall.startswith("a2a/") or catchall == "feedback":
                raise HTTPException(status_code=404, detail="Not Found")
            return FileResponse(os.path.join(frontend_dist, "index.html"))
    yield


app: FastAPI = get_fast_api_app(
    agents_dir=AGENT_DIR,
    web=False,
    artifact_service_uri=services.ARTIFACT_SERVICE_URI,
    allow_origins=allow_origins,
    session_service_uri=services.SESSION_SERVICE_URI,
    otel_to_cloud=False,
    lifespan=lifespan,
)
app.title = "event-concierge"
app.description = "API for interacting with the Concierge Event Agent"


# --- MOCK DATA PATHS ---
DATA_DIR = os.path.join(AGENT_DIR, "app", "data")
EVENTS_PATH = os.path.join(DATA_DIR, "events.json")
CALENDAR_PATH = os.path.join(DATA_DIR, "calendar.json")


# --- CUSTOM API ENDPOINTS ---

class GmailAuthRequest(BaseModel):
    mode: str

@app.get("/api/gmail/status")
def get_gmail_status_endpoint():
    """Returns current Gmail connection status ('live', 'sandbox') and user email if live."""
    status = get_gmail_status()
    email = None
    if status == "live":
        try:
            from app.app_utils.gmail_auth import get_gmail_creds
            from googleapiclient.discovery import build
            creds = get_gmail_creds()
            if creds:
                service = build("gmail", "v1", credentials=creds)
                profile = service.users().getProfile(userId="me").execute()
                email = profile.get("emailAddress")
        except Exception as e:
            logger.warning("Failed to fetch Gmail profile: %s", e)
    return {"status": status, "email": email}

@app.post("/api/gmail/disconnect")
async def post_gmail_disconnect_endpoint():
    """Disconnects live Gmail account, deletes token, clears cache, and resets to sandbox mode."""
    from app.app_utils.gmail_auth import TOKEN_PATH, set_gmail_mode, DATA_DIR
    
    # Delete token.json
    if os.path.exists(TOKEN_PATH):
        try:
            os.remove(TOKEN_PATH)
        except Exception:
            pass
            
    # Set mode back to sandbox
    set_gmail_mode("sandbox")
    
    # Delete Gmail cache files
    gmail_events_path = os.path.join(DATA_DIR, "gmail_events.json")
    processed_path = os.path.join(DATA_DIR, "processed_emails.json")
    for path in [gmail_events_path, processed_path]:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass
                
    # Invalidate session recommendations cache
    try:
        runner = app.state.runner
        session_service = runner.session_service
        session = await session_service.get_session(
            app_name=app.state.agent_app_name,
            user_id="default-user",
            session_id="default-session"
        )
        if session:
            session.state.pop("last_response", None)
            await session_service.save_session(session)
    except Exception as e:
        logger.warning("Failed to invalidate session on disconnect: %s", e)
        
    return {"status": "success", "message": "Gmail successfully disconnected. Sandbox mode restored."}

@app.post("/api/gmail/auth")
def post_gmail_auth_endpoint(req: GmailAuthRequest, request: Request):
    """Enables sandbox mode or triggers live Gmail OAuth flow."""
    if req.mode == "sandbox":
        set_gmail_mode("sandbox")
        initialize_mock_emails()
        return {"status": "sandbox", "message": "Sandbox mode enabled. Mock emails initialized."}
    else:
        from app.app_utils.gmail_auth import CREDENTIALS_PATH, SCOPES, set_gmail_mode
        if not os.path.exists(CREDENTIALS_PATH):
            return JSONResponse(status_code=400, content={"status": "error", "message": "Failed to connect Gmail. Check if credentials.json exists."})
            
        try:
            with open(CREDENTIALS_PATH, "r") as f:
                creds_data = json.load(f)
        except Exception as e:
            return JSONResponse(status_code=500, content={"status": "error", "message": f"Failed to read credentials: {str(e)}"})
            
        if "web" in creds_data:
            try:
                # Web client flow: return authorization redirect URL
                host = request.headers.get("host", "localhost:8001")
                scheme = "https" if "run.app" in host or request.headers.get("x-forwarded-proto") == "https" else "http"
                redirect_uri = f"{scheme}://{host}/api/gmail/callback"
                
                import secrets
                import string
                from google_auth_oauthlib.flow import Flow
                
                flow = Flow.from_client_secrets_file(
                    CREDENTIALS_PATH,
                    scopes=SCOPES,
                    redirect_uri=redirect_uri
                )
                
                # Generate a cryptographically secure random string of 64 characters for PKCE (must be 43-128 chars)
                # allowed characters: [A-Z], [a-z], [0-9], -, ., _, ~
                allowed_chars = string.ascii_letters + string.digits + "-._~"
                verifier = "".join(secrets.choice(allowed_chars) for _ in range(64))
                
                flow.code_verifier = verifier
                authorization_url, _ = flow.authorization_url(
                    access_type='offline',
                    include_granted_scopes='true',
                    state=verifier
                )
                return {"status": "redirect", "url": authorization_url}
            except Exception as e:
                return JSONResponse(status_code=500, content={"status": "error", "message": f"Failed to start web OAuth flow: {str(e)}"})
        else:
            try:
                creds = get_gmail_creds()
                if creds:
                    set_gmail_mode("live")
                    return {"status": "live", "message": "Gmail successfully connected."}
                else:
                    return JSONResponse(status_code=400, content={"status": "error", "message": "Failed to connect Gmail. Check if credentials.json exists."})
            except Exception as e:
                return JSONResponse(status_code=500, content={"status": "error", "message": f"OAuth connection error: {str(e)}"})

@app.get("/api/gmail/callback")
async def gmail_oauth_callback(code: str, state: str, request: Request):
    """Callback endpoint for the Google OAuth 2.0 Web flow."""
    from google_auth_oauthlib.flow import Flow
    from app.app_utils.gmail_auth import CREDENTIALS_PATH, SCOPES, TOKEN_PATH, set_gmail_mode
    from fastapi.responses import RedirectResponse, HTMLResponse
    
    try:
        host = request.headers.get("host", "localhost:8001")
        scheme = "https" if "run.app" in host or request.headers.get("x-forwarded-proto") == "https" else "http"
        redirect_uri = f"{scheme}://{host}/api/gmail/callback"
        
        flow = Flow.from_client_secrets_file(
            CREDENTIALS_PATH,
            scopes=SCOPES,
            redirect_uri=redirect_uri
        )
        flow.fetch_token(code=code, code_verifier=state)
        creds = flow.credentials
        
        # Save token
        with open(TOKEN_PATH, "w") as token_file:
            token_file.write(creds.to_json())
            
        set_gmail_mode("live")
        
        # Clear mock Gmail events and processed cache when connecting live
        from app.app_utils.gmail_auth import DATA_DIR
        gmail_events_path = os.path.join(DATA_DIR, "gmail_events.json")
        processed_path = os.path.join(DATA_DIR, "processed_emails.json")
        for path in [gmail_events_path, processed_path]:
            if os.path.exists(path):
                try:
                    os.remove(path)
                except Exception:
                    pass
            
        # Invalidate session recommendations cache so it forces a reload of the real events
        try:
            runner = app.state.runner
            session_service = runner.session_service
            session = await session_service.get_session(
                app_name=app.state.agent_app_name,
                user_id="default-user",
                session_id="default-session"
            )
            if session:
                session.state.pop("last_response", None)
                await session_service.save_session(session)
        except Exception as e:
            logger.warning("Failed to invalidate session on gmail callback: %s", e)
            
        return RedirectResponse(url="/")
    except Exception as e:
        return HTMLResponse(
            status_code=500,
            content=f"<html><body><h2>Authentication Failed</h2><p>{str(e)}</p><a href='/'>Go back to home</a></body></html>"
        )

@app.post("/api/gmail/sync")
def post_gmail_sync_endpoint():
    """Runs Gmail/Mock ingestion sync and extracts events from recent emails."""
    try:
        res = sync_gmail_emails()
        if res.get("status") == "unauthenticated":
            return JSONResponse(status_code=401, content=res)
        elif res.get("status") == "error":
            return JSONResponse(status_code=500, content=res)
        return res
    except Exception as e:
        return JSONResponse(status_code=500, content={"status": "error", "message": f"Gmail sync failure: {str(e)}"})

@app.get("/api/all-events")
def get_all_events():
    """Returns all live Bay Area events, falling back to static database if none found."""
    try:
        events = fetch_live_events()
    except Exception as e:
        logger.warning("Failed to fetch live events for api: %s", e)
        events = []
        
    if not events:
        if not os.path.exists(EVENTS_PATH):
            raise HTTPException(status_code=404, detail="Events database not found")
        with open(EVENTS_PATH, "r") as f:
            events = json.load(f)
            
    return events



@app.get("/api/calendar")
def get_calendar():
    """Returns the user's live Google Calendar events if connected, or mock calendar events if in sandbox."""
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
                calendar = []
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
                return calendar
        except Exception as e:
            logger.warning("Failed to fetch live Google Calendar events: %s", e)
            
    # Fallback to local calendar.json
    if not os.path.exists(CALENDAR_PATH):
        raise HTTPException(status_code=404, detail="Calendar data not found")
    with open(CALENDAR_PATH, "r") as f:
        return json.load(f)


@app.post("/api/calendar")
async def update_calendar(events: List[dict]):
    """Overwrites calendar.json with new events list, then invalidates current session recommendations."""
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CALENDAR_PATH, "w") as f:
        json.dump(events, f, indent=4)
        
    # Invalidate session recommendations cache so it forces a reload of the real events
    try:
        runner = app.state.runner
        session_service = runner.session_service
        session = await session_service.get_session(
            app_name=app.state.agent_app_name,
            user_id="default-user",
            session_id="default-session"
        )
        if session:
            session.state.pop("last_response", None)
            await session_service.save_session(session)
    except Exception as e:
        logger.warning("Failed to invalidate session on calendar update: %s", e)
        
    return {"status": "success", "message": f"Updated calendar with {len(events)} items."}


@app.get("/api/events")
async def get_ranked_events(session_id: str = "default-session", bypass_cache: bool = False):
    """Fetches currently cached ranked events from session state, or triggers an initial run if none exists."""
    runner: Runner = app.state.runner
    session_service = runner.session_service
    
    session = await session_service.get_session(
        app_name=app.state.agent_app_name,
        user_id="default-user",
        session_id=session_id
    )
    
    if bypass_cache and session:
        session.state.pop("last_response", None)
        session.state["adhoc_query"] = "None"
        await session_service.save_session(session)
        
    if session and "last_response" in session.state:
        return session.state["last_response"]
        
    # Trigger initial run to generate recommendations using default vibe
    initial_input = ChatInput(message="Show me the best upcoming events matching my default preferences.", session_id=session_id)
    return await run_workflow_internal(initial_input)


@app.post("/api/chat")
async def chat_update(req: ChatInput):
    """Submits user preference update message and returns updated chat reply + event list."""
    return await run_workflow_internal(req)


async def run_workflow_internal(req: ChatInput) -> dict:
    """Helper method to run the ADK 2.0 graph workflow agent and extract final structured output."""
    runner: Runner = app.state.runner
    
    # Serialize the structured ChatInput as JSON so it matches the START node input_schema
    json_str_input = req.model_dump_json()
    
    events_collected = []
    try:
        async for event in runner.run_async(
            user_id="default-user",
            session_id=req.session_id,
            new_message=types.Content(role="user", parts=[types.Part.from_text(text=json_str_input)]),
        ):
            if event.output is not None:
                events_collected.append(event)
    except Exception as e:
        logger.exception("Error running ADK workflow: %s", e)
        raise HTTPException(status_code=500, detail=f"Agent workflow error: {str(e)}")

    if not events_collected:
        raise HTTPException(status_code=500, detail="Agent workflow did not return a final response.")
        
    # The last output event contains the formatted dict returned by formatter_node
    final_output = events_collected[-1].output
    return final_output


@app.post("/feedback")
def collect_feedback(feedback: Feedback) -> dict[str, str]:
    logger.log_struct(feedback.model_dump(), severity="INFO")
    return {"status": "success"}





# Main execution
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
