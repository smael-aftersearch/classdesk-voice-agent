# ClassDesk Voice Agent

A guarded voice AI agent that answers the phone for a kids' class
registration desk. A parent calls, the agent finds classes with open seats,
states tuition **only from catalog data**, holds a seat for 15 minutes,
texts a payment link, and hands off to a human whenever it is unsure or the
question is out of scope.

Built for the **Twilio Voice AI Hackathon** (Devpost). The conversation core
is transport-independent: the exact same state machine drives the local text
simulation and the Twilio Conversation Relay handler, so what you demo
locally is what callers get on the phone.

## Why guardrails first?

Voice agents that improvise prices create real-world harm: a parent is told
the wrong tuition, or a seat that doesn't exist. ClassDesk is built around
three hard rules:

1. **Never invent facts.** Price, schedule, location, and seat counts are
   formatted only from the catalog (`classdesk/guardrails.py`). There is no
   code path that lets the agent state a number it didn't read.
2. **Never overbook.** Capacity check + reservation insert happen under one
   lock; two callers racing for the last seat can't both win. Holds expire
   after 15 minutes and release the seat automatically.
3. **Know when to stop.** Discounts, refunds, medical questions, complaints,
   or two misunderstandings in a row route to a human handoff instead of an
   improvised answer.

## Architecture

```
Parent phone call
      │
      ▼
Twilio number ──POST /twilio/voice──► TwiML <ConversationRelay>
      │                                     │
      │        WebSocket (JSON frames)      ▼
      └────────────────────────────► RelaySession (classdesk/twilio_relay.py)
                                            │
                                            ▼
                                   Conversation state machine
                                   (classdesk/conversation.py)
                                    │              │
                          guardrails.py      reservations.py
                          (facts + scope)    (holds, expiry, locks)
                                    │              │
                                  catalog.py     sms.py (mock locally)
```

- `classdesk/catalog.py` — class catalog, single source of truth (fictional
  demo data).
- `classdesk/reservations.py` — thread-safe holds with expiry and
  overbooking prevention.
- `classdesk/guardrails.py` — fact formatting, scope detection, age/category
  extraction.
- `classdesk/conversation.py` — the voice flow state machine:
  greet → ask age/activity → offer options → confirm → name → phone →
  reserve + SMS link, with human handoff from any state.
- `classdesk/twilio_relay.py` — Conversation Relay protocol adapter
  (setup/prompt/dtmf/interrupt/error) + TwiML generator.
- `classdesk/websocket.py` — stdlib-only RFC 6455 framing (handshake,
  masked client frames, fragmentation, ping/pong/close).
- `classdesk/config.py` — environment-based config (`PORT`, `HOST`,
  `CLASSDESK_PUBLIC_WSS_URL`, `CLASSDESK_PAYMENT_BASE_URL`, `TWILIO_*`).
- `classdesk/server.py` — stdlib HTTP + WebSocket server: `/health`,
  `/classes`, `/simulate`, `/twilio/voice`, and the Conversation Relay
  WebSocket endpoint `GET /relay`.
- `simulate.py` — local text-mode call simulation and scripted demo.
- `Dockerfile` — container image for any Docker host (no pip installs).

**Dependencies: none.** Python 3.10+ standard library only — including the
WebSocket transport, which is implemented in `classdesk/websocket.py`
instead of pulling in the `websockets` package.

## Run the simulation (no Twilio needed)

```bash
python3 simulate.py --demo   # scripted happy-path call
python3 simulate.py          # interactive: you play the parent
```

## Run the server

```bash
python3 -m classdesk.server          # uses $PORT (default 8080), $HOST
python3 -m classdesk.server 8080     # explicit port overrides $PORT
curl localhost:8080/health
curl localhost:8080/classes
curl -X POST localhost:8080/simulate -d '{"session_id":"t1","text":"Hi"}'
curl -X POST localhost:8080/twilio/voice   # TwiML Twilio receives on a call
```

Configuration is environment-only (see `.env.example`): `PORT`, `HOST`,
`CLASSDESK_PUBLIC_WSS_URL`, `CLASSDESK_PAYMENT_BASE_URL`,
`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`.
Secrets are read from the environment, never hardcoded or logged.

## Run the tests

```bash
python3 -m unittest discover -s tests -v
```

25 tests cover overbooking prevention (including a 10-thread race for the
last seats), reservation expiry, confirmed-hold survival, catalog price
accuracy, discount refusal/handoff, the full happy-path reservation with
mock SMS, the Conversation Relay frame round-trip, RFC 6455 WebSocket
framing (masked frames, fragmentation, ping/close, extended lengths),
setup/prompt/handoff frames through the server layer, and env config.

## Deploy (free tier) + connect Twilio Conversation Relay

Twilio must reach the service over **public HTTPS** (voice webhook) and
**WSS** (Conversation Relay WebSocket). Any host that gives the container
a public HTTPS URL and passes WebSocket upgrades works. Free/cheap
options (check current terms before choosing; free tiers change):

- **Render** — free web service from a Git repo or Docker image; injects
  `PORT`, HTTPS + WebSockets included. Free services sleep when idle, so
  the first call after a pause can be slow to connect.
- **Fly.io** — `fly launch` with the included `Dockerfile`; small always-on
  machines, HTTPS/WSS included; usage-based pricing after allowances.
- **Railway** — deploy from GitHub/Docker, injects `PORT`, public HTTPS
  domain included; trial/usage credits rather than a permanent free tier.

Deploy steps:

1. Push this repo to GitHub (public repo is also a hackathon requirement)
   and create the service from it / from the `Dockerfile`.
2. Set environment variables on the host (never commit real values):
   `CLASSDESK_PUBLIC_WSS_URL=wss://<your-host>/relay`,
   `CLASSDESK_PAYMENT_BASE_URL=https://<your-checkout>`,
   `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`.
   (`PORT`/`HOST` are handled by the host/Dockerfile defaults.)
3. Verify `https://<your-host>/health` returns `{"status": "ok"}`.

Twilio console steps (after account phone verification):

4. Claim/buy a voice-capable phone number (trial accounts get trial
   credit; trial calls only work to/from verified numbers and play a
   trial message — upgrading removes those limits).
5. Phone Numbers → your number → Voice Configuration: set "A call comes
   in" to **Webhook**, `https://<your-host>/twilio/voice`, **HTTP POST**.
6. Call the number. The webhook returns TwiML
   `<Connect><ConversationRelay url="wss://<your-host>/relay" …/></Connect>`,
   Twilio opens the WebSocket to `GET /relay`, sends `setup` then `prompt`
   frames, and speaks the `text` frames the server returns.
7. Optional: swap `MockSmsSender` for Twilio Programmable Messaging
   (using the `TWILIO_*` env vars) to send the real payment-link SMS.

## Demo script (under 3 minutes)

1. (0:00) "Parents call class desks after hours and get voicemail — or an AI
   that invents prices. ClassDesk does neither."
2. (0:20) Call the number / run `simulate.py --demo`: ask for robotics for a
   9-year-old. Agent offers the class with exact catalog tuition and seats.
3. (1:00) Confirm, give name and mobile. Seat is held, SMS payment link
   arrives, reservation code is spoken.
4. (1:40) Guardrail moment: ask for a discount — agent refuses to improvise
   and offers a human. Show the last-seat race test passing.
5. (2:30) Architecture slide + what's next: real catalog API, payment
   webhook confirmation, multilingual (English/Persian/French) voices.

## License

MIT — see [LICENSE](LICENSE).
