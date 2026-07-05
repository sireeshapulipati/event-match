import os
import json
import logging
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
EMAILS_DIR = os.path.join(DATA_DIR, "emails")
CREDENTIALS_PATH = os.path.join(BASE_DIR, "..", "credentials.json")
TOKEN_PATH = os.path.join(BASE_DIR, "..", "token.json")
CONFIG_PATH = os.path.join(DATA_DIR, "gmail_config.json")


def get_gmail_status() -> str:
    """Returns the current connection status: 'live', 'sandbox', or 'disconnected'."""
    # Check if a custom config configures sandbox mode
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                config = json.load(f)
                if config.get("mode") == "sandbox":
                    return "sandbox"
        except Exception:
            pass

    # Check if we have credentials for live
    if os.path.exists(TOKEN_PATH):
        return "live"

    # Default to sandbox if credentials.json is missing, otherwise disconnected
    if not os.path.exists(CREDENTIALS_PATH):
        return "sandbox"

    return "disconnected"


def set_gmail_mode(mode: str):
    """Sets the gmail sync mode ('live' or 'sandbox')."""
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump({"mode": mode}, f, indent=4)


def initialize_mock_emails():
    """Populates the app/data/emails directory with sample emails if empty."""
    os.makedirs(EMAILS_DIR, exist_ok=True)

    # Check if there are already files in the directory
    if os.listdir(EMAILS_DIR):
        return

    # Create sample email 1 (Bond AI newsletter)
    email1 = {
        "id": "mock-msg-bondai-001",
        "subject": "[Jul 2nd] Bond AI SF - Upcoming AI events in SF",
        "from": "newsletter@bondai.co",
        "date": "2026-07-02T10:30:00Z",
        "body": """
Hello AI Builders!

Here are the upcoming AI events in SF for the next few days:

1. Generative AI Hackathon
When: Sunday, July 5th, 10:00 - 18:00
Where: General Catalyst SF Office, 229 Brannan St, San Francisco, CA
Details: A full-day hackathon focused on building agentic AI applications. Mentors from major labs will be present.
Price: Free
Register here: https://lu.ma/genai-hack-gc

2. AI Founders & Builders Mixer
When: Wednesday, July 8th, 18:00 - 21:00
Where: SOMA Cafe & Lounge, 500 Howard St, San Francisco, CA
Details: A relaxed evening social and demo night for AI startup founders.
Price: Register (Free with RSVP)
Register here: https://lu.ma/ai-founders-soma

See you there!
The Bond AI Team
""",
    }

    # Create sample email 2 (Founders Bay newsletter)
    email2 = {
        "id": "mock-msg-foundersbay-002",
        "subject": "Bay Area Events For The Week Of July 04",
        "from": "events@foundersbay.xyz",
        "date": "2026-07-04T08:15:00Z",
        "body": """
Hey Founders,

Don't miss these community gatherings in the Bay Area this week:

1. Founders Bay AI Workshop: Multi-Agent Architectures
When: Tuesday, July 7th, 17:00 - 20:00
Where: South Park Commons, 350 Townsend St, San Francisco, CA
Details: A deep dive technical workshop on building production-grade multi-agent flows.
Price: Register (Invite only, apply on site)
Link: https://foundersbay.xyz/events/multi-agent-workshop

Cheers,
Founders Bay Community
""",
    }

    # Create sample email 3 (Upcoming Global AI Conferences + Virtual Events)
    email3 = {
        "id": "mock-msg-globalai-003",
        "subject": "Upcoming Global AI Conferences + Virtual Events",
        "from": "alerts@aiconferences.global",
        "date": "2026-07-03T12:00:00Z",
        "body": """
Hello Subscriber,

Here is your weekly digest of global and online AI conferences:

1. Global Agentic AI Summit 2026
When: Sunday, July 12th, 09:00 - 17:00
Where: Virtual Event (Online)
Details: Keynote speeches and panels on the future of autonomous agent development.
Price: Free
Webinar Link: https://zoom.us/webinar/register/global-agentic-ai-2026

Thanks,
AI Conferences Global
""",
    }

    # Write files
    with open(os.path.join(EMAILS_DIR, "bond_ai_jul2.json"), "w") as f:
        json.dump(email1, f, indent=4)
    with open(os.path.join(EMAILS_DIR, "founders_bay_jul4.json"), "w") as f:
        json.dump(email2, f, indent=4)
    with open(os.path.join(EMAILS_DIR, "global_ai_conferences.json"), "w") as f:
        json.dump(email3, f, indent=4)

    logger.info("Initialized mock emails in %s", EMAILS_DIR)


def get_gmail_creds() -> Credentials | None:
    """Gets authorized Google OAuth Credentials. Performs local InstalledAppFlow if needed."""
    creds = None
    
    # Try reading token from environment variable first (for stateless cloud envs)
    env_token = os.environ.get("GMAIL_TOKEN_JSON")
    if env_token:
        try:
            token_info = json.loads(env_token)
            creds = Credentials.from_authorized_user_info(token_info, SCOPES)
            logger.info("Successfully loaded Gmail credentials from GMAIL_TOKEN_JSON environment variable.")
        except Exception as e:
            logger.warning("Failed to parse GMAIL_TOKEN_JSON environment: %s", e)

    if not creds and os.path.exists(TOKEN_PATH):
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
        except Exception as e:
            logger.warning("Failed to load token.json: %s", e)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            from google.auth.transport.requests import Request

            try:
                creds.refresh(Request())
            except Exception as e:
                logger.warning("Failed to refresh token: %s", e)
                creds = None

        if not creds:
            if not os.path.exists(CREDENTIALS_PATH):
                logger.warning(
                    "credentials.json is missing. Cannot perform live OAuth flow."
                )
                return None

            # Read credentials file to determine client type
            try:
                with open(CREDENTIALS_PATH, "r") as f:
                    creds_data = json.load(f)
            except Exception as e:
                logger.warning("Failed to read credentials.json: %s", e)
                return None

            if "web" in creds_data:
                logger.info("Web client detected. Local interactive login bypassed. Awaiting web OAuth flow.")
                return None

            flow = InstalledAppFlow.from_client_secrets_file(
                CREDENTIALS_PATH, SCOPES
            )
            creds = flow.run_local_server(port=0)

            # Save the credentials for the next run
            with open(TOKEN_PATH, "w") as token:
                token.write(creds.to_json())

    return creds
