import json
import threading
import unittest

from classdesk import guardrails
from classdesk.catalog import seed_catalog
from classdesk.conversation import Conversation, State
from classdesk.reservations import ClassFull, ReservationStore, UnknownClass
from classdesk.twilio_relay import RelaySession, voice_twiml


class FakeClock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


class ReservationTests(unittest.TestCase):
    def setUp(self):
        self.catalog = seed_catalog()
        self.clock = FakeClock()
        self.store = ReservationStore(self.catalog, hold_seconds=900, clock=self.clock)

    def test_overbooking_prevention(self):
        # rob-101 capacity is 2
        self.store.reserve("rob-101", "Parent A", "4165550001")
        self.store.reserve("rob-101", "Parent B", "4165550002")
        self.assertEqual(self.store.seats_available("rob-101"), 0)
        with self.assertRaises(ClassFull):
            self.store.reserve("rob-101", "Parent C", "4165550003")

    def test_concurrent_race_for_last_seat(self):
        results = []

        def attempt(i):
            try:
                self.store.reserve("rob-101", f"P{i}", "4165550000")
                results.append("ok")
            except ClassFull:
                results.append("full")

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count("ok"), 2)  # capacity, never more

    def test_reservation_expiry_releases_seat(self):
        r = self.store.reserve("rob-101", "Parent A", "4165550001")
        self.store.reserve("rob-101", "Parent B", "4165550002")
        self.assertEqual(self.store.seats_available("rob-101"), 0)
        self.clock.now += 901  # past the 15-minute hold
        self.assertEqual(self.store.seats_available("rob-101"), 2)
        self.assertEqual(self.store.get(r.code).status, "expired")
        # Seat can be reserved again after expiry
        self.store.reserve("rob-101", "Parent C", "4165550003")

    def test_confirmed_reservation_survives_expiry(self):
        r = self.store.reserve("rob-101", "Parent A", "4165550001")
        self.assertIsNotNone(self.store.confirm(r.code))
        self.clock.now += 100_000
        self.assertEqual(self.store.seats_available("rob-101"), 1)

    def test_unknown_class(self):
        with self.assertRaises(UnknownClass):
            self.store.reserve("nope-999", "Parent A", "4165550001")


class GuardrailTests(unittest.TestCase):
    def setUp(self):
        self.catalog = seed_catalog()

    def test_price_accuracy_comes_from_catalog(self):
        for cls in self.catalog.all():
            sentence = guardrails.class_sentence(cls, 3)
            self.assertIn(cls.tuition_display, sentence)
            self.assertIn(cls.name, sentence)
            self.assertIn(cls.schedule, sentence)

    def test_agent_never_invents_discount(self):
        catalog = seed_catalog()
        conv = Conversation(catalog, ReservationStore(catalog))
        conv.handle("Hi")
        reply = conv.handle("Can you give me a discount on robotics for my 9 year old?")
        self.assertTrue(reply.handoff)
        self.assertNotIn("%", reply.text)

    def test_age_detection(self):
        self.assertEqual(guardrails.detect_age("my son is 9"), 9)
        self.assertEqual(guardrails.detect_age("she is seven"), 7)
        self.assertIsNone(guardrails.detect_age("hello there"))


class ConversationTests(unittest.TestCase):
    def setUp(self):
        self.catalog = seed_catalog()
        self.store = ReservationStore(self.catalog)
        self.conv = Conversation(self.catalog, self.store)

    def test_happy_path_reservation(self):
        r = self.conv.handle("Hi")
        self.assertEqual(r.state, State.ASK_DETAILS)
        r = self.conv.handle("I'm looking for a robotics class for my 9 year old")
        self.assertIn("Robotics Builders", r.text)
        self.assertIn("$260.00 CAD", r.text)  # exact catalog price
        r = self.conv.handle("option 1")
        self.assertEqual(r.state, State.CONFIRM)
        r = self.conv.handle("yes")
        self.assertEqual(r.state, State.ASK_NAME)
        r = self.conv.handle("My name is Sarah Lee")
        self.assertEqual(r.state, State.ASK_PHONE)
        r = self.conv.handle("416 555 0134")
        self.assertTrue(r.done)
        self.assertIsNotNone(r.reservation_code)
        self.assertEqual(self.store.seats_available("rob-101"), 1)
        # Mock SMS with payment link was sent
        self.assertEqual(len(self.conv.sms.sent), 1)
        self.assertIn(r.reservation_code, self.conv.sms.sent[0].body)
        self.assertIn("pay.example.com", self.conv.sms.sent[0].body)

    def test_human_handoff_keyword(self):
        self.conv.handle("Hi")
        r = self.conv.handle("I want to talk to a human")
        self.assertTrue(r.handoff)

    def test_full_class_not_offered(self):
        self.store.reserve("rob-101", "A", "4165550001")
        self.store.reserve("rob-101", "B", "4165550002")
        self.conv.handle("Hi")
        r = self.conv.handle("robotics for my 9 year old")
        self.assertNotIn("Robotics Builders", r.text)


class TwilioRelayTests(unittest.TestCase):
    def test_relay_prompt_roundtrip(self):
        catalog = seed_catalog()
        session = RelaySession(Conversation(catalog, ReservationStore(catalog)))
        self.assertEqual(session.handle_message(json.dumps(
            {"type": "setup", "callSid": "CA123", "from": "+14165550134"})), [])
        frames = session.handle_message(json.dumps(
            {"type": "prompt", "voicePrompt": "Hi", "lang": "en-CA", "last": True}))
        self.assertEqual(len(frames), 1)
        frame = json.loads(frames[0])
        self.assertEqual(frame["type"], "text")
        self.assertIn("ClassDesk", frame["token"])

    def test_voice_twiml(self):
        twiml = voice_twiml()
        self.assertIn("ConversationRelay", twiml)
        self.assertIn("welcomeGreeting", twiml)


if __name__ == "__main__":
    unittest.main()
