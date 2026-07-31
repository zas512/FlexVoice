import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
import asyncio
import time
from part3.call_session import (
    CallSession,
    CallState,
    InvalidStateTransition,
    ToolExecutionError,
    MaxRetriesExhausted
)

# Standard mock data for tests
MOCK_DEALER_ID = "dealer_98765"
MOCK_PERSONA_ID = "persona_abc"
MOCK_CALLER = "+12065550100"
MOCK_DID = "+18005559999"
MOCK_TRANSFER_NUM = "+18005552222"

@pytest.mark.asyncio
async def test_successful_call_lifecycle():
    """
    Verify the normal happy path of a call:
    INITIALIZED -> RINGING -> CONNECTED -> ACTIVE -> COMPLETED.
    """
    session = CallSession(
        call_id="call_001",
        dealership_id=MOCK_DEALER_ID,
        persona_id=MOCK_PERSONA_ID,
        caller_id=MOCK_CALLER,
        did=MOCK_DID,
        transfer_destination=MOCK_TRANSFER_NUM
    )
    
    assert session.state == CallState.INITIALIZED
    
    await session.ring()
    assert session.state == CallState.RINGING
    
    await session.connect()
    assert session.state == CallState.CONNECTED
    
    await session.activate()
    assert session.state == CallState.ACTIVE
    
    # Perform customer lookup (success)
    profile = await session.lookup_customer(phone_number=MOCK_CALLER)
    assert profile["customer_id"] == "cust_12345"
    assert profile["name"] == "John Doe"
    
    # Book appointment (success)
    booking = await session.book_appointment(
        customer_id=profile["customer_id"],
        date_time="2026-08-10T10:00:00",
        vehicle=profile["vehicle"]
    )
    assert booking["status"] == "CONFIRMED"
    assert session.booking_failure_count == 0
    
    await session.complete()
    assert session.state == CallState.COMPLETED
    
    # Check duration and summary
    duration = session.get_duration()
    assert duration > 0
    
    summary = session.get_summary()
    assert summary["call_id"] == "call_001"
    assert summary["final_state"] == "COMPLETED"
    assert len(summary["tool_calls"]) == 2
    assert summary["transferred"] is False

@pytest.mark.asyncio
async def test_invalid_state_transitions():
    """
    Ensure illegal state transitions raise InvalidStateTransition.
    """
    session = CallSession(
        call_id="call_002",
        dealership_id=MOCK_DEALER_ID,
        persona_id=MOCK_PERSONA_ID,
        caller_id=MOCK_CALLER,
        did=MOCK_DID,
        transfer_destination=MOCK_TRANSFER_NUM
    )
    
    # Cannot jump from INITIALIZED to CONNECTED directly
    with pytest.raises(InvalidStateTransition):
        await session.connect()
        
    await session.ring()
    await session.connect()
    await session.complete()
    
    # Cannot transition from terminal state (COMPLETED) back to RINGING
    with pytest.raises(InvalidStateTransition):
        await session.ring()

@pytest.mark.asyncio
async def test_lookup_retry_success():
    """
    Test customer lookup fails transiently, retries, and succeeds.
    """
    session = CallSession(
        call_id="call_003",
        dealership_id=MOCK_DEALER_ID,
        persona_id=MOCK_PERSONA_ID,
        caller_id=MOCK_CALLER,
        did=MOCK_DID,
        transfer_destination=MOCK_TRANSFER_NUM
    )
    await session.ring()
    await session.connect()
    
    # "fail_once" will trigger a single error and succeed on second attempt
    profile = await session.lookup_customer(phone_number="fail_once")
    assert profile["customer_id"] == "cust_12345"
    
    summary = session.get_summary()
    tool_log = summary["tool_calls"][0]
    assert tool_log["result"] == "success"
    assert tool_log["attempts"] == 2

@pytest.mark.asyncio
async def test_lookup_max_retries_exhausted():
    """
    Test customer lookup fails consistently and exhausts max retries.
    """
    session = CallSession(
        call_id="call_004",
        dealership_id=MOCK_DEALER_ID,
        persona_id=MOCK_PERSONA_ID,
        caller_id=MOCK_CALLER,
        did=MOCK_DID,
        transfer_destination=MOCK_TRANSFER_NUM
    )
    await session.ring()
    await session.connect()
    
    # "fail_always" will exceed retry limit
    with pytest.raises(MaxRetriesExhausted):
        await session.lookup_customer(phone_number="fail_always")
        
    summary = session.get_summary()
    tool_log = summary["tool_calls"][0]
    assert tool_log["result"] == "failed"
    assert tool_log["attempts"] == 3

@pytest.mark.asyncio
async def test_double_booking_failure_triggers_transfer():
    """
    Verify that if a booking fails twice, the session automatically
    initiates a transfer to the service desk.
    """
    session = CallSession(
        call_id="call_005",
        dealership_id=MOCK_DEALER_ID,
        persona_id=MOCK_PERSONA_ID,
        caller_id=MOCK_CALLER,
        did=MOCK_DID,
        transfer_destination=MOCK_TRANSFER_NUM
    )
    await session.ring()
    await session.connect()
    await session.activate()
    
    # First booking failure
    with pytest.raises(ToolExecutionError):
        await session.book_appointment(
            customer_id="cust_123",
            date_time="2026-08-10T12:00:00",
            vehicle="Ford F-150",
            mock_api_fails=True
        )
    assert session.booking_failure_count == 1
    assert session.state == CallState.ACTIVE
    
    # Second booking failure - this must automatically trigger transfer
    with pytest.raises(ToolExecutionError):
        await session.book_appointment(
            customer_id="cust_123",
            date_time="2026-08-10T12:00:00",
            vehicle="Ford F-150",
            mock_api_fails=True
        )
    
    assert session.booking_failure_count == 2
    # The session should have transitioned into COMPLETED (via TRANSFERRING)
    assert session.state == CallState.COMPLETED
    
    summary = session.get_summary()
    assert summary["transferred"] is True
    
    # Verify the transfer_call tool was logged
    transfer_tool = [t for t in summary["tool_calls"] if t["tool"] == "transfer_call"]
    assert len(transfer_tool) == 1
    assert transfer_tool[0]["args"]["reason"] == "two_booking_failures"

@pytest.mark.asyncio
async def test_concurrent_call_isolation():
    """
    Verify that multiple concurrent call sessions run without leaking state.
    """
    sessions = [
        CallSession(
            call_id=f"call_conc_{i}",
            dealership_id=f"dealer_{i}",
            persona_id=f"persona_{i}",
            caller_id=f"+1206555010{i}",
            did=f"+1800555999{i}",
            transfer_destination=f"+1800555222{i}"
        )
        for i in range(5)
    ]
    
    async def run_call_lifecycle(session: CallSession, should_fail_booking: bool):
        await session.ring()
        await session.connect()
        await session.activate()
        
        await session.lookup_customer(phone_number=session.caller_id)
        
        try:
            await session.book_appointment(
                customer_id="cust_123",
                date_time="2026-08-10T14:00:00",
                vehicle="Honda Civic",
                mock_api_fails=should_fail_booking
            )
        except ToolExecutionError:
            pass
            
        if session.booking_failure_count < 2:
            await session.complete()
            
    # Run 5 calls concurrently: 3 successful, 2 that fail booking once
    # (they won't trigger transfer because they only fail once)
    tasks = []
    for i, s in enumerate(sessions):
        fail_booking = (i % 2 == 0) # calls 0, 2, 4 fail booking once
        tasks.append(run_call_lifecycle(s, should_fail_booking=fail_booking))
        
    await asyncio.gather(*tasks)
    
    # Assert all ended in COMPLETED (since 1 fail doesn't trigger transfer)
    # and verify strict context separation
    for i, s in enumerate(sessions):
        assert s.state == CallState.COMPLETED
        assert s.call_id == f"call_conc_{i}"
        assert s.dealership_id == f"dealer_{i}"
        
        summary = s.get_summary()
        assert summary["call_id"] == f"call_conc_{i}"
        assert len(summary["tool_calls"]) == 2 # 1 lookup, 1 booking
        
        booking_fail_expected = 1 if (i % 2 == 0) else 0
        assert s.booking_failure_count == booking_fail_expected
        assert summary["transferred"] is False
