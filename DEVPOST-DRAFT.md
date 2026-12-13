# Devpost Submission Draft — ClassDesk Voice Agent

**Track:** Track 1 — The Voice AI Agent
**Tagline:** A voice agent for class registration that never invents a price,
never overbooks a seat, and knows when to hand off to a human.

## Inspiration

Kids' class registration desks lose parents every evening: the phone rings
after hours, goes to voicemail, and the parent books somewhere else. Voice
AI can answer those calls — but a generic agent that improvises is worse
than voicemail. Tell a parent the wrong tuition, or promise a seat that
doesn't exist, and you've created a refund, a complaint, and a lost family.

ClassDesk is built around that failure mode. It answers the call, finds
classes with real open seats, states tuition only from catalog data, holds
the seat for 15 minutes, texts a payment link, and hands off to a human the
moment a question leaves its scope.

## What it does

- Answers a real phone call via **Twilio Conversation Relay** (Twilio
  handles speech-to-text and text-to-speech; ClassDesk drives the logic).
- Asks the child's age and interest (art, robotics, coding, music, sport),
  then offers up to three matching classes with open seats — name, ages,
  schedule, location, exact tuition, and seats left, all read from the
  catalog.
- On confirmation, creates a **temporary reservation with a 15-minute
  expiry**, sends an SMS payment link, and speaks the reservation code.
  Unpaid holds release the seat automatically.
- **Prevents overbooking** even under concurrency: capacity check and insert
  are atomic under one lock.
- **Guardrails:** discounts, refunds, medical questions, complaints, a
  request for a human, or repeated misunderstanding all route to a human
  handoff. The agent has no code path that states a price it didn't read.

## How we built it

- Python 3, standard library only — zero dependencies, so it runs anywhere.
- A transport-independent conversation state machine
  (greet → ask → offer → confirm → name → phone → reserve) shared by the
  local text simulation and the Conversation Relay adapter. What we demo
  locally is exactly what callers hear.
- Catalog as single source of truth; guardrail module formats every fact the
  agent speaks.
- Thread-safe reservation store with lazy expiry and an injectable clock for
  deterministic tests.
- 13 automated tests, including a 10-thread race for the last two seats,
  expiry release, price-accuracy checks against the catalog, and the
  Conversation Relay frame round-trip.

## Challenges we ran into

- Making "never invent a price" a structural property, not a prompt
  instruction: every spoken fact is formatted from data, and out-of-scope
  topics are detected before the state machine ever sees them.
- Handling the last-seat race between two simultaneous callers without a
  database — solved with an atomic check-and-insert under a lock, verified
  by a concurrency test.
- Keeping the demo honest without live credentials: SMS is mocked locally
  behind the same interface Twilio Programmable Messaging will use.

## Accomplishments that we're proud of

- A complete call flow — discovery, offer, hold, SMS link, handoff — that
  runs end-to-end today in text simulation and maps 1:1 onto Conversation
  Relay frames.
- Guardrails you can unit-test, not just hope for.
- Zero-dependency, MIT-licensed, and readable in one sitting.

## What we learned

Voice agents earn trust by what they refuse to do. The most important lines
in this codebase are the ones that say "I can't answer that — let me get a
human," and the lock that makes overbooking impossible rather than unlikely.

## What's next

- Live Twilio number + Programmable Messaging SMS and a payment webhook that
  confirms holds on payment.
- Real catalog API integration for registration platforms.
- Multilingual voices (English, Persian, French) for newcomer families.
- Waitlist offers when a class is full, and reminder calls before expiry.

## Built with

Python, Twilio Conversation Relay, Twilio Programmable Messaging (SMS),
unittest.

---

# Demo Video Script (< 3 minutes)

**[0:00–0:20] Hook (face or title card)**
"Parents call class registration desks after hours and get voicemail — or
worse, an AI that invents prices. This is ClassDesk: a voice agent that
never invents a price, never overbooks, and knows when to get a human."

**[0:20–1:10] Live call — happy path**
Call the ClassDesk number (or screen-record `python3 simulate.py --demo`
with voiceover).
- Parent: "I'm looking for a robotics class for my 9-year-old."
- Agent offers Robotics Builders with exact schedule, tuition, seats left.
- Parent confirms, gives name and mobile.
- Agent: seat held, reservation code spoken. Show the SMS payment link
  arriving on the phone.

**[1:10–1:50] Guardrail moment**
- Parent: "Can you give me a discount?"
- Agent declines to improvise and offers a human handoff.
- Voiceover: "No discount exists in the catalog, so the agent will never
  invent one. Same for refunds, medical questions, complaints."

**[1:50–2:25] Proof**
Show tests running: `python3 -m unittest discover -s tests -v` — highlight
the 10-thread last-seat race, expiry release, and price-accuracy tests.
"Thirteen tests. The last seat can only be sold once, and unpaid holds
release themselves in fifteen minutes."

**[2:25–2:55] Architecture + close**
Diagram: Twilio Conversation Relay → state machine → catalog / reservations
/ SMS. "Same state machine in simulation and on the phone. Next: live
number, payment confirmation webhook, and multilingual voices for newcomer
families. ClassDesk — the registration desk that answers, accurately."
