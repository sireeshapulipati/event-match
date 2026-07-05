# EventMatch

**EventMatch** is an AI-powered event discovery concierge that consolidates public event listings (Luma, Eventbrite, Meetup) and private newsletter announcements extracted directly from your Gmail inbox. It uses **Gemini 3.5 Flash** and the **Google Agent Development Kit (ADK) 2.0** to structure unstructured email invites, programmatically flags calendar conflicts, and ranks recommendations matching your interests.

---

## Key Features

1. **Multi-Source Aggregation**: Integrates public event feeds and private emails into a unified recommendation pool.
2. **Gmail Newsletter Parsing**: Leverage Gemini 3.5 Flash to automatically extract event titles, dates, locations, prices, descriptions, and direct RSVP links from email bodies.
3. **Sandbox Mock Mode**: Test the app immediately in a secure sandbox using pre-populated sample newsletters (Bond AI, Founders Bay, Global AI Digest) without configuring external API credentials.
4. **Programmatic Calendar Filtering**: Automatic detection of scheduling overlaps against personal busy blocks (`calendar.json`), rendering busy flags directly in the UI.
5. **Personalized Vibe Ranking**: An ADK multi-agent workflow ranks events and explains *why* you will love each recommendation.
6. **Modern React Dashboard**: A dual-panel user interface containing a 5x2 card grid, real-time Gmail connection indicators, quick action suggestion chips, and an interactive calendar manager.

---

## Tech Stack

* **Backend**: FastAPI (Python) & Google ADK 2.0
* **Frontend**: React (Vite, TailwindCSS, Lucide Icons)
* **LLM Engine**: Gemini 3.5 Flash

---

## Quick Start (Local Run)

Follow these steps to run the application locally on your machine.

### 1. Prerequisites
Ensure you have the following installed:
* **uv**: A fast Python package installer. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)
* **Node.js & npm**: For running the React frontend. [Install Node](https://nodejs.org/)
* **Google Cloud SDK**: For accessing Vertex AI and Gemini APIs. [Install Google Cloud SDK](https://cloud.google.com/sdk/docs/install)
  * Run `gcloud auth application-default login` after installation to authenticate your local environment with Google Cloud.

### 2. Install Dependencies
Initialize the Antigravity CLI and install packages:
```bash
# Install the CLI tool
uv tool install google-agents-cli

# Install python backend dependencies
agents-cli install

# Install frontend dependencies
cd frontend
npm install
cd ..
```

### 3. Run the App
Launch the backend and frontend dev servers simultaneously:
```bash
agents-cli playground
```
This command runs:
* The FastAPI backend server on `http://localhost:8000`
* The React frontend development server on `http://localhost:5173` (or similar)

Open your browser to the local frontend link to view the dashboard!

---

## Gmail Integration Setup

EventMatch supports two modes of Gmail ingestion:

### Option A: Sandbox Mock Mode (Zero Setup)
1. Open the local dashboard in your browser.
2. In the header navbar, click **Mock Gmail**.
3. The system will pre-populate mock newsletters in `app/data/emails/`, run them through the Gemini email parsing node, and display parsed email events (e.g. *Agentic AI Hackathon*) in your recommendation grid.

### Option B: Live Gmail Sync (Requires Google Cloud credentials)
1. Set up a free project in the [Google Cloud Console](https://console.cloud.google.com/).
2. Enable the **Gmail API**.
3. Configure your **OAuth Consent Screen** (add your email as a test user) and create a **Web Application OAuth client ID**.
4. Download the client secrets file, rename it to `credentials.json`, and place it in the root folder of this project.
5. Launch the app and click **Connect Live Gmail** in the navbar to authorize access. Future syncs will run in the background.

---

## Running Tests

Validate changes, schemas, and parsers using the Python test suite:
```bash
uv run pytest tests/unit tests/integration
```

---

## Deployment to Google Cloud Run

To deploy your own instance of EventMatch to Google Cloud Run:

1. Select your target project ID:
   ```bash
   gcloud config set project <YOUR_PROJECT_ID>
   ```
2. Trigger the deployment:
   * **Option A: Deploy publicly in one step**:
     ```bash
     gcloud run deploy event-concierge \
       --project=<YOUR_PROJECT_ID> \
       --region=us-east1 \
       --source=. \
       --memory=4Gi \
       --cpu=1 \
       --min-instances=1 \
       --max-instances=10 \
       --concurrency=8 \
       --allow-unauthenticated \
       --no-cpu-throttling \
       --update-env-vars AGENT_VERSION=0.1.0,APP_URL=https://<YOUR_APP_URL> \
       --labels created-by=adk
     ```
   * **Option B: Deploy via CLI**:
     ```bash
     agents-cli deploy --project <YOUR_PROJECT_ID>
     ```
     *Note: By default, CLI deployment is restricted. If you use the CLI, you must make the service publicly accessible afterward by running:*
     ```bash
     gcloud run services add-iam-policy-binding event-concierge \
       --region=us-east1 \
       --member="allUsers" \
       --role="roles/run.invoker" \
       --project=<YOUR_PROJECT_ID>
     ```

### Infrastructure Options: `agents-cli deploy` vs. Terraform
* **Application Deployment (`agents-cli deploy`)**: Only requires the `Dockerfile` and `agents-cli-manifest.yaml` to build and deploy the containerized application directly to Cloud Run.
* **Declarative Infrastructure (`deployment/` folder)**: Contains **Terraform** templates (`storage.tf`, `service.tf`, etc.) to configure API access, IAM policy bindings, and telemetry logging in your Google Cloud Project. If you wish to provision cloud resources declaratively, use these configurations before deploying the code.
