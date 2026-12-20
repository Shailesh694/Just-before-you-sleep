# Just Before You Sleep- सोने से पहले · Sone Se Pehle

**Winter Hacks 2026 (WeMakeDevs x AWS Builder Center).**
A student in a city links their family back home. On very cold nights a Telegram bot asks the parent 3–4 button questions in Hindi *before they sleep*. Fixed safety rules give **GREEN / AMBER / RED**. The student sees it live on a web dashboard and gets an alert if it is RED, or if the parent does not confirm in the morning.

**The problem.** Families sleep in closed rooms with a coal angithi or heater and die of carbon monoxide. An AIIMS New Delhi study (Kumar et al., *J Family Med Prim Care*, 2024) found 56 fatal CO cases, 95% in winter, mostly coal vessels used for heating in poorly ventilated rooms.

> ⚠️ This is **not a gas detector**. It helps stop the risky decision before sleep. In an emergency call **112** (or **108** for an ambulance).

## How it works
1. Student opens the dashboard, adds "माँ" with a city, and sends her the Telegram invite link (QR / WhatsApp).
2. Every evening (20:30 IST) the scheduler checks the night's minimum temperature (Open-Meteo). If it is ≤ 10°C, the bot asks: heating source → window → burning while sleeping? → child/elderly?
3. `app/rules.py` (a pure function, 100% unit-tested) decides the level. **No AI decides safety.** The parent's advice text is fixed in `app/copy.py`. A **Strands Agents** agent (`app/explainer.py`) only writes the student-side summary and a call script; if the AI is off, slow or returns bad output it falls back to a template and the dashboard labels it honestly.
4. RED/AMBER → the student gets a Telegram alert with a call script. The parent can tap "done", "can't do it", or "I feel unwell".
5. Next morning the bot asks "all fine?". No reply by 08:30 → alert; by 09:30 → urgent alert.

## Run it (Windows / Mac / Linux)
```
cd backend
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # Mac/Linux:  cp .env.example .env     (then paste your bot token into .env)
python -m pytest                  # 22 tests should pass
python -m uvicorn app.main:app --port 8000
```
Open http://localhost:8000 . Without a bot token the app still runs in dev mode (messages are printed in the terminal).

### With DynamoDB (AWS) on your laptop
```
docker compose up -d              # Amazon DynamoDB Local on port 8000 -> change uvicorn to --port 8001 below
```
In `backend/.env` set `STORE=dynamo` and uncomment the four `AWS_...` lines, then run `python -m uvicorn app.main:app --port 8001`. Tables are created automatically.

### Demo controls (▶ Demo button, bottom-left)
Set the temperature → **शाम का चेक-इन भेजें** (answer on Telegram) → **सुबह 7:30** → **8:30** → **9:30** → **रीसेट**. This replays a whole night in a minute.

## Where AWS is used
- **Strands Agents** (AWS open-source agent SDK) for the explainer; with `MODEL_PROVIDER=bedrock` it runs on **Amazon Bedrock**.
- **Amazon DynamoDB** (tables `sone_users`, `sone_members`, `sone_checkins`) via boto3: DynamoDB Local on the laptop, real DynamoDB in the cloud.
- **AWS SAM** (`template.yaml`): API on **AWS Lambda + API Gateway HTTP API** (Mangum), a **tick Lambda on Amazon EventBridge Scheduler** (every 5 minutes), DynamoDB tables, and an **Amazon SNS** topic for RED alert emails. Validate with `sam validate --lint`.
- Same code runs locally and in the cloud: polling ↔ webhook, in-process scheduler ↔ EventBridge, DynamoDB Local ↔ DynamoDB.

Deploy (needs an AWS account): `sam build && sam deploy --guided`, then set the Telegram webhook to `<AppUrl>api/telegram/webhook` with the same secret.

## Tests
`python -m pytest` — rules (all 12 cases), full night flow incl. morning escalation and idempotency, linking, DynamoDB + SNS (with moto).

## Honest limitations
- Buttons only: no voice or photo. Telegram only: SMS/WhatsApp are future work (India SMS needs DLT registration).
- The AI explainer is optional (`MODEL_PROVIDER=none|bedrock|openai`). It was tested with a mocked model; the live Bedrock path needs an AWS account with model access.
- Login is just a name (hackathon scope). Production would use Amazon Cognito.
- Cannot detect gas; it relies on honest answers.

## AI tools used
Built with AI assistance (Claude by Anthropic). All code was run and tested by the team before submission.
