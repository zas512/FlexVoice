"""Simulate a Twilio webhook call against a running FlexVoice server.

Generates a genuine X-Twilio-Signature using the auth token from .env, so the
request passes verify_twilio_request exactly like a real Twilio request would.

Usage:
    python scripts/simulate_call.py [--url http://127.0.0.1:8000]
"""

import argparse
import os
import sys

import httpx
from dotenv import load_dotenv
from twilio.request_validator import RequestValidator

load_dotenv(override=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    token = os.getenv("TWILIO_AUTH_TOKEN")
    validator = RequestValidator(token or "")
    if not token:
        print(
            "TWILIO_AUTH_TOKEN is not set — signature validation is off locally.",
            file=sys.stderr,
        )

    base = args.url.rstrip("/")
    params = {
        "CallSid": "CA-test-simulation-0001",
        "From": "+12025550123",
        "To": "+12025550100",
        "CallStatus": "ringing",
        "AccountSid": os.getenv("TWILIO_ACCOUNT_SID") or "ACplaceholder",
    }

    # --- Step 1: incoming call -----------------------------------------------
    url = f"{base}/voice/incoming"
    sig = validator.compute_signature(url, params)
    headers = {
        "X-Twilio-Signature": sig,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    resp = httpx.post(url, data=params, headers=headers, timeout=60)
    print(f"POST {url}")
    print(f"  status: {resp.status_code}")
    print(f"  body:   {resp.text[:400]}")
    print()
    if resp.status_code != 200:
        return 1

    # --- Step 2: gather webhook (caller says something) -----------------------
    params["SpeechResult"] = "I'd like to book a service appointment."
    params["CallStatus"] = "in-progress"
    url2 = f"{base}/webhook/gather"
    sig2 = validator.compute_signature(url2, params)
    headers2 = {
        "X-Twilio-Signature": sig2,
        "Content-Type": "application/x-www-form-urlencoded",
    }
    resp2 = httpx.post(url2, data=params, headers=headers2, timeout=120)
    print(f"POST {url2}")
    print(f"  status: {resp2.status_code}")
    print(f"  body:   {resp2.text[:400]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
