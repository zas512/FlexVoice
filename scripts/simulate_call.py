"""Simulate a Twilio webhook call against a running FlexVoice server.

Generates a genuine X-Twilio-Signature using the auth token from .env, so the
request passes verify_twilio_request exactly like a real Twilio request would.

Usage:
    python scripts/simulate_call.py [--url http://127.0.0.1:8000]
"""

import argparse
import os
import sys
import time
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from twilio.request_validator import RequestValidator

load_dotenv(override=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--caller", default="+12025550123", help="Test calling number")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--say", action="append", help="Repeat for successive caller turns"
    )
    mode.add_argument(
        "--interactive",
        action="store_true",
        help="Enter caller turns, blank for silence, /end to finish",
    )
    args = parser.parse_args()

    token = os.getenv("TWILIO_AUTH_TOKEN")
    validator = RequestValidator(token or "")
    if not token:
        print(
            "No token. The server must allow unsigned development calls.",
            file=sys.stderr,
        )

    base = args.url.rstrip("/")
    params = {
        "CallSid": f"CA{uuid4().hex}",
        "From": args.caller,
        "To": "+12025550100",
        "CallStatus": "ringing",
        "AccountSid": os.getenv("TWILIO_ACCOUNT_SID") or "ACplaceholder",
    }

    print("CallSid", params["CallSid"])
    started = time.monotonic()

    def post(path: str, **fields: str) -> str:
        url = base + path
        data = {**params, **fields}
        signature = validator.compute_signature(url, data)
        response = httpx.post(
            url, data=data, headers={"X-Twilio-Signature": signature}, timeout=120
        )
        print(f"POST {path} {response.status_code}\n{response.text}")
        response.raise_for_status()
        return response.text

    def turns():
        if args.interactive:
            while True:
                text = input("Caller> ")
                if text == "/end":
                    return
                yield text
        else:
            yield from args.say or ["I'd like to book a service appointment."]

    reply = post("/voice/incoming")
    try:
        if "<Hangup" in reply:
            return 1
        for speech in turns():
            reply = post(
                "/webhook/gather", CallStatus="in-progress", SpeechResult=speech
            )
            if "<Hangup" in reply:
                break
    finally:
        post(
            "/webhook/status",
            CallStatus="completed",
            CallDuration=str(int(time.monotonic() - started)),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
