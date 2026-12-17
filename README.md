# How You Been

**Friendly weekly phone calls between isolated older New Yorkers and vetted volunteers who speak their language.**

> We reduce isolation, a known risk factor, and route anyone in crisis to professionals.

How You Been is companionship and peer connection. It is **not** a health or mental health service, and it makes no clinical claims.

## How it works

1. **Partner intake.** A coordinator at an older adult center or nonprofit enrolls older adults. Seniors don't need an app, a smartphone or the internet.
2. **Volunteer signup.** Volunteers give their languages, interests, borough and availability. They must be 18+, and the partner org vets them before any match.
3. **Matching.** The app suggests pairs. A shared language and an overlapping time slot are required. Shared interests and the same borough raise the score. **A coordinator approves every match.**
4. **Masked calls.** Twilio rings the volunteer, then connects them to the senior. Each person only sees the Twilio number. Calls are never recorded.
5. **Meet in person.** After 3 completed calls, the pair sees nearby older adult centers from NYC Open Data.

## Safety

- Volunteers are 18+ and vetted by the partner org. Unvetted volunteers are never suggested and can't be matched.
- After each call, either person can check in: good, okay, "please follow up", or "someone may be in danger". People on landlines check in with their phone keypad.
- If a check-in mentions a crisis, the person sees **988** right away and the coordinator gets a dashboard alert, plus a text if a phone number is set. Volunteers are never expected to handle a crisis.
- Real phone numbers are never shown in the UI, only the last two digits. Coordinators can end any match, after which no more calls can be placed.

## Connectors

| Connector | Used for | Config |
|---|---|---|
| **NYC Open Data (Socrata)** | Older adult centers for "meet in person" | `NYC_CENTERS_DATASET` (dataset id), optional `NYC_OPENDATA_APP_TOKEN` |
| **Twilio** | Masked call bridge, SMS match links, keypad check-ins, coordinator alerts | `TELEPHONY=twilio`, `TWILIO_*`, `PUBLIC_BASE_URL` |
| **Every.org** | Donate button that funds the partner org | Settings page or `EVERYORG_SLUG` |
| **Claude API** (optional) | Conversation starters from shared interests, in the pair's language. Only first names and interests are sent. | `ANTHROPIC_API_KEY` |

Each connector has a fallback, so the demo never breaks. Calls and texts are simulated by default (`TELEPHONY=mock`), centers come from clearly labelled sample data, and conversation starters come from templates.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then edit; load it with: set -a; source .env; set +a
flask --app wsgi seed  # fictional demo people with 555 numbers
flask --app wsgi run
```

Open http://localhost:5000. The coordinator PIN is `1234` unless you set `COORDINATOR_PIN`.
`flask --app wsgi reset` wipes the database and re-seeds it before a demo.

Tests: `pytest -q`

## Put it online (Render, free)

1. Open https://render.com/deploy?repo=https://github.com/BMbuild/How-You-Been and sign in with GitHub.
2. Render reads `render.yaml`. Choose a **COORDINATOR_PIN** for the judges. You can leave the other fields empty.
3. Click **Deploy**. After a few minutes the app is live at `https://how-you-been-xxxx.onrender.com`.

The online version runs in demo mode. Calls and texts are simulated, the data is fictional and created automatically, and the coordinator dashboard has a **Reset demo** button to start over between judges.

The free plan puts the app to sleep after 15 minutes without visits, and waking it takes about a minute. Open the link a few minutes before you present. Demo data is also wiped when the app restarts or redeploys, which is fine for a demo.

## Demo script (3 minutes)

1. **Home:** "No app for seniors, just a phone."
2. **Coordinator dashboard:** Rosa (Spanish, Bronx) gets Daniela as a suggested volunteer. Point out the reasons, then approve. Jean is still "Pending" vetting and can't be matched.
3. **Volunteer page** (link texted to the volunteer): conversation starters, then **Call Rosa now**. Neither number is shown.
4. **Check-in:** choose "I'm worried someone may be in danger". The 988 screen appears and the dashboard shows a red alert.
5. Place two more calls. "Meet in person" now suggests older adult centers in the Bronx.
6. **End match** button: the coordinator stays in control.

## Before real use

- Replace the PIN login with real accounts.
- Set a strong `SECRET_KEY`.
- Serve over HTTPS.
- Have the partner org review the crisis protocol and keyword list.
