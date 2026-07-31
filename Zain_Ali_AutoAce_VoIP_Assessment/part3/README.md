# Part 3 — Coding: Async Call Session Module

This module implements a robust, thread-safe (via asyncio context), and multi-tenant isolated call-session state machine designed for car dealership voice agents.

## Module Structure

- **`call_session.py`**: Contains the `CallSession` state engine and simulated asynchronous HTTP/SIP integrations.
- **`test_call_session.py`**: Contains the pytest test suite verifying lifecycle correctness, transition limits, concurrent isolation, custom errors, retries, and automated fallback logic.

## Key Features

1. **State Machine Safeguards**: Validates all state transitions against a strict transition map (`VALID_TRANSITIONS`). Attempting an invalid change (e.g., from `COMPLETED` directly back to `RINGING`) immediately raises an `InvalidStateTransition` exception.
2. **Multi-Tenant State Isolation**: Every instantiation of `CallSession` holds its own metadata, state, timeline history, and tool registers, preventing data leakage across concurrent calls.
3. **Simulated Async Tools**:
   - `lookup_customer`: Implements robust retry logic (up to 3 attempts) with exponential backoff triggers.
   - `book_appointment`: Tracks booking failure counters.
4. **Automated Escalation (Fail-over)**: If a booking fails twice, the state machine automatically triggers a transition to `TRANSFERRING`, calling the simulated SIP transfer channel before closing the call.
5. **Session Reporting**: The `get_summary()` function yields the exact payload structure required for the post-call platform webhooks.

## How to Run Tests

The project uses `pytest` and `pytest-asyncio` for running tests.

### Step 1: Activate Virtual Environment
If not already activated, activate your python virtual environment:
```powershell
.venv\Scripts\activate
```

### Step 2: Install Test Dependencies
If `pytest` or `pytest-asyncio` are missing, install them:
```powershell
pip install pytest pytest-asyncio
```

### Step 3: Run the Tests
Run pytest from the root folder of the submission:
```powershell
pytest Zain_Ali_AutoAce_VoIP_Assessment/part3/test_call_session.py -v
```
Alternatively, navigate to this folder and run:
```powershell
pytest -v
```
