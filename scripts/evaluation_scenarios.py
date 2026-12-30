"""Run the dashboard's offline fixtures without importing the live application."""

import json
import sys
import unittest
from contextlib import redirect_stdout

SCENARIOS = {
    "test_question_correction_and_confirmation_across_callbacks": "Correct a booking and confirm once",
    "test_guardrails_disable_before_confirmation": "Disable booking before yes",
    "test_guardrails_redact_before_model_and_memory": "Block sensitive input before interpretation",
    "test_guardrails_unknown_callback": "Route an unknown question to staff",
    "test_guardrails_silence_reset_and_hangup": "Reset silence count and enforce hangup",
    "test_guardrails_require_new_review_after_interruption": "Reject a stale confirmation",
    "test_evaluation_missing_confirmation": "Detect an unconfirmed write",
    "test_evaluation_booking": "Check a confirmed appointment against the schedule",
}

if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        suite = unittest.defaultTestLoader.discover(
            "tests", pattern="test_booking_flow.py"
        )

        class Results(unittest.TestResult):
            def addSuccess(self, test):
                passed.add(test.id())

        passed: set[str] = set()

        def flatten(group):
            for item in group:
                if isinstance(item, unittest.TestSuite):
                    yield from flatten(item)
                else:
                    yield item

        cases = {case.id().split(".")[-1]: case for case in flatten(suite)}
        selected = unittest.TestSuite(cases[key] for key in SCENARIOS)
        selected.run(Results())
    print(
        json.dumps(
            [
                {"name": label, "passed": cases[key].id() in passed}
                for key, label in SCENARIOS.items()
            ]
        )
    )
