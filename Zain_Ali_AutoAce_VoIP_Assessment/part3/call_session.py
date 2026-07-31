import asyncio
import time
import logging
from enum import Enum
from typing import List, Dict, Tuple, Optional, Callable

logger = logging.getLogger("call-session")

class CallState(Enum):
    INITIALIZED = "INITIALIZED"
    RINGING = "RINGING"
    CONNECTED = "CONNECTED"
    ACTIVE = "ACTIVE"
    TRANSFERRING = "TRANSFERRING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

class InvalidStateTransition(Exception):
    """Raised when an illegal state transition is attempted."""
    def __init__(self, from_state: CallState, to_state: CallState):
        super().__init__(f"Cannot transition call state from {from_state.name} to {to_state.name}")

class ToolExecutionError(Exception):
    """Raised when an external API or tool fails."""
    pass

class MaxRetriesExhausted(Exception):
    """Raised when a tool execution fails repeatedly and exhausts all retries."""
    pass

# Dict representing valid transitions: key is current state, value is set of allowed next states
VALID_TRANSITIONS: Dict[CallState, set] = {
    CallState.INITIALIZED: {CallState.RINGING, CallState.FAILED},
    CallState.RINGING: {CallState.CONNECTED, CallState.FAILED},
    CallState.CONNECTED: {CallState.ACTIVE, CallState.TRANSFERRING, CallState.COMPLETED, CallState.FAILED},
    CallState.ACTIVE: {CallState.TRANSFERRING, CallState.COMPLETED, CallState.FAILED},
    CallState.TRANSFERRING: {CallState.COMPLETED, CallState.FAILED},
    CallState.COMPLETED: set(),  # Terminal state
    CallState.FAILED: set()       # Terminal state
}

class CallSession:
    def __init__(
        self,
        call_id: str,
        dealership_id: str,
        persona_id: str,
        caller_id: str,
        did: str,
        transfer_destination: str,
        state_change_callback: Optional[Callable[[CallState, CallState], None]] = None
    ):
        self.call_id = call_id
        self.dealership_id = dealership_id
        self.persona_id = persona_id
        self.caller_id = caller_id
        self.did = did
        self.transfer_destination = transfer_destination
        
        self._state = CallState.INITIALIZED
        self.created_at = time.time()
        self.state_history: List[Tuple[CallState, float]] = [(self._state, self.created_at)]
        
        self.tool_call_history: List[Dict] = []
        self.booking_failure_count = 0
        self.state_change_callback = state_change_callback

    @property
    def state(self) -> CallState:
        return self._state

    def _transition_to(self, new_state: CallState):
        """Internal helper to validate and apply state transitions."""
        if new_state not in VALID_TRANSITIONS[self._state]:
            raise InvalidStateTransition(self._state, new_state)
        
        old_state = self._state
        self._state = new_state
        transition_time = time.time()
        self.state_history.append((new_state, transition_time))
        
        logger.info(f"Call {self.call_id}: {old_state.name} -> {new_state.name}")
        
        if self.state_change_callback:
            try:
                self.state_change_callback(old_state, new_state)
            except Exception as e:
                logger.error(f"Callback execution failed during state transition: {e}")

    async def ring(self):
        """Transition call to Ringing state."""
        self._transition_to(CallState.RINGING)
        # Simulate network setup delay
        await asyncio.sleep(0.1)

    async def connect(self):
        """Transition call to Connected state (SIP answer/WebRTC setup completed)."""
        self._transition_to(CallState.CONNECTED)
        await asyncio.sleep(0.1)

    async def activate(self):
        """Transition call to Active state (Agent starts conversation)."""
        self._transition_to(CallState.ACTIVE)

    async def lookup_customer(self, phone_number: str, mock_database: Optional[Dict[str, Dict]] = None) -> Dict:
        """
        Look up customer profile. Simulates database HTTP request with retry logic.
        """
        if self._state not in {CallState.CONNECTED, CallState.ACTIVE}:
            raise RuntimeError(f"Cannot lookup customer in state {self._state.name}")

        start_time = time.time()
        attempts = 0
        max_attempts = 3
        
        while attempts < max_attempts:
            attempts += 1
            try:
                # Simulate API latency
                await asyncio.sleep(0.05)
                
                # Check for mock error triggers to test retry handling
                if phone_number == "fail_always":
                    raise ToolExecutionError("Database connection timed out.")
                if phone_number == "fail_once" and attempts == 1:
                    raise ToolExecutionError("Transient read timeout, retrying...")
                
                # Retrieve from mock db if provided, else return simulated profile
                profile = {"phone": phone_number, "customer_id": "cust_12345", "name": "John Doe", "vehicle": "Toyota Camry 2022"}
                if mock_database and phone_number in mock_database:
                    profile = mock_database[phone_number]
                
                self.tool_call_history.append({
                    "tool": "lookup_customer",
                    "args": {"phone_number": phone_number},
                    "result": "success",
                    "attempts": attempts,
                    "timestamp": time.time()
                })
                return profile

            except ToolExecutionError as e:
                logger.warning(f"Lookup attempt {attempts} failed: {e}")
                if attempts >= max_attempts:
                    self.tool_call_history.append({
                        "tool": "lookup_customer",
                        "args": {"phone_number": phone_number},
                        "result": "failed",
                        "error": str(e),
                        "attempts": attempts,
                        "timestamp": time.time()
                    })
                    raise MaxRetriesExhausted(f"Customer lookup failed after {max_attempts} attempts.")
                # Wait briefly before retrying
                await asyncio.sleep(0.02)

    async def book_appointment(
        self,
        customer_id: str,
        date_time: str,
        vehicle: str,
        mock_api_fails: bool = False
    ) -> Dict:
        """
        Book a service appointment. If booking fails twice, the session auto-triggers a transfer.
        """
        if self._state not in {CallState.CONNECTED, CallState.ACTIVE}:
            raise RuntimeError(f"Cannot book appointment in state {self._state.name}")

        try:
            await asyncio.sleep(0.05) # Simulate API call latency
            
            if mock_api_fails:
                raise ToolExecutionError("Booking endpoint rejected the request.")

            booking = {
                "booking_id": f"bk_{int(time.time())}",
                "customer_id": customer_id,
                "date_time": date_time,
                "vehicle": vehicle,
                "status": "CONFIRMED"
            }
            self.tool_call_history.append({
                "tool": "book_appointment",
                "args": {"customer_id": customer_id, "date_time": date_time, "vehicle": vehicle},
                "result": "success",
                "timestamp": time.time()
            })
            return booking

        except ToolExecutionError as e:
            self.booking_failure_count += 1
            self.tool_call_history.append({
                "tool": "book_appointment",
                "args": {"customer_id": customer_id, "date_time": date_time, "vehicle": vehicle},
                "result": "failed",
                "error": str(e),
                "timestamp": time.time()
            })
            
            logger.error(f"Booking attempt failed ({self.booking_failure_count}/2): {e}")
            
            if self.booking_failure_count >= 2:
                logger.warning("Booking failed twice. Auto-triggering transfer to service desk.")
                await self.transfer_to_service_desk(reason="two_booking_failures")
                
            raise e

    async def transfer_to_service_desk(self, reason: str):
        """Initiate SIP REFER call transfer sequence to a human service desk."""
        if self._state not in {CallState.CONNECTED, CallState.ACTIVE}:
            raise RuntimeError(f"Cannot transfer call in state {self._state.name}")

        self._transition_to(CallState.TRANSFERRING)
        
        # Simulate SIP REFER / Invite transfer sequence
        await asyncio.sleep(0.1)
        self.tool_call_history.append({
            "tool": "transfer_call",
            "args": {"destination": self.transfer_destination, "reason": reason},
            "result": "initiated",
            "timestamp": time.time()
        })
        
        # Once transfer completes at SIP trunk level, call state becomes COMPLETED
        self._transition_to(CallState.COMPLETED)

    async def complete(self):
        """Gracefully end the call (hangup by either party)."""
        self._transition_to(CallState.COMPLETED)

    async def fail(self, reason: str):
        """Mark call session as failed."""
        self._transition_to(CallState.FAILED)
        logger.error(f"Call {self.call_id} marked as FAILED. Reason: {reason}")

    def get_duration(self) -> float:
        """Calculate the total duration of the call in seconds."""
        if len(self.state_history) < 2:
            return 0.0
        start = self.created_at
        # If terminal state exists, compute till end of call, otherwise till current time
        terminal_states = {CallState.COMPLETED, CallState.FAILED}
        last_state, last_time = self.state_history[-1]
        
        if last_state in terminal_states:
            return last_time - start
        return time.time() - start

    def get_summary(self) -> Dict:
        """Generate final session summary report for post-call webhook payload."""
        return {
            "call_id": self.call_id,
            "dealership_id": self.dealership_id,
            "persona_id": self.persona_id,
            "caller_id": self.caller_id,
            "did": self.did,
            "final_state": self._state.value,
            "duration_seconds": round(self.get_duration(), 3),
            "state_history": [
                {"state": state.value, "timestamp": ts}
                for state, ts in self.state_history
            ],
            "tool_calls": self.tool_call_history,
            "booking_failures": self.booking_failure_count,
            "transferred": any(state == CallState.TRANSFERRING for state, _ in self.state_history)
        }
