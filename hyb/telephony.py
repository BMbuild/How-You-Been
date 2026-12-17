"""Masked phone calls and SMS.

How the masked bridge works with Twilio: Twilio first rings the volunteer from the
project's Twilio number, then dials the senior while showing that same Twilio number
as the caller ID. Each person only ever sees the Twilio number. Calls are not recorded.

MockTelephony has the same interface and makes no network calls, so the demo
works without credentials (or without Wi-Fi).
"""
import os
import uuid
from xml.sax.saxutils import escape, quoteattr


def bridge_twiml(senior_phone, twilio_number, senior_first_name, checkin_url=None):
    say = f"Hi, this is How You Been. Connecting you with {escape(senior_first_name)} now."
    parts = [
        "<Response>",
        f"<Say>{say}</Say>",
        f"<Dial callerId={quoteattr(twilio_number)} record=\"do-not-record\" timeLimit=\"3600\">",
        f"<Number>{escape(senior_phone)}</Number>",
        "</Dial>",
    ]
    if checkin_url:
        # After the call ends, the volunteer gets a one-key check-in.
        parts += [
            f"<Gather numDigits=\"1\" action={quoteattr(checkin_url)} method=\"POST\">",
            "<Say>How did it go? Press 1 if it went well, 2 if it was okay, "
            "or 3 if you'd like the coordinator to follow up.</Say>",
            "</Gather>",
        ]
    parts.append("</Response>")
    return "".join(parts)


def checkin_gather_twiml(action_url):
    return (
        "<Response>"
        f"<Gather numDigits=\"1\" action={quoteattr(action_url)} method=\"POST\">"
        "<Say>Hello, this is How You Been. How was your call today? "
        "Press 1 if it went well, 2 if it was okay, "
        "or 3 if you would like your coordinator to call you.</Say>"
        "</Gather>"
        "<Say>Thank you. Goodbye.</Say>"
        "</Response>"
    )


class MockTelephony:
    provider = "mock"

    def __init__(self):
        self.log = []

    def start_bridge(self, volunteer_phone, senior_phone, senior_first_name, checkin_url=None):
        ref = "MOCK-" + uuid.uuid4().hex[:10]
        self.log.append(("call", volunteer_phone, senior_phone, ref))
        return ref

    def send_sms(self, to, body):
        self.log.append(("sms", to, body))
        return "MOCK-SMS-" + uuid.uuid4().hex[:8]

    def call_for_checkin(self, to, action_url):
        self.log.append(("checkin_call", to, action_url))
        return "MOCK-" + uuid.uuid4().hex[:10]


class TwilioTelephony:
    provider = "twilio"

    def __init__(self, sid, token, number):
        from twilio.rest import Client  # imported lazily so mock mode needs no Twilio setup
        self.client = Client(sid, token)
        self.number = number

    def start_bridge(self, volunteer_phone, senior_phone, senior_first_name, checkin_url=None):
        call = self.client.calls.create(
            to=volunteer_phone,
            from_=self.number,
            twiml=bridge_twiml(senior_phone, self.number, senior_first_name, checkin_url),
        )
        return call.sid

    def send_sms(self, to, body):
        return self.client.messages.create(to=to, from_=self.number, body=body).sid

    def call_for_checkin(self, to, action_url):
        call = self.client.calls.create(to=to, from_=self.number, twiml=checkin_gather_twiml(action_url))
        return call.sid


def from_env():
    sid, token, number = (os.environ.get(k) for k in
                          ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_NUMBER"))
    if os.environ.get("TELEPHONY", "mock").lower() == "twilio" and sid and token and number:
        return TwilioTelephony(sid, token, number)
    return MockTelephony()
