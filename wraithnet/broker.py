"""Message Broker: in-process asyncio pub/sub for agent-to-agent CNP messages.

Phase 2: pure routing (broadcast fan-out + direct delivery).
Phase 3 extends this class with negotiation-aware behavior (open-contract
tracking / manager-election arbitration) — keep routing centralized in
`_route()` so that extension has a single place to add a guard clause.
Phase 9: jamming-aware routing — jammed senders/recipients drop silently.
Phase 62 Part C: link model — radio range (with optional one-hop relay),
latency in ticks and keyed per-delivery loss. The defaults deliver instantly
to everyone in the net, exactly as before. With ``RADIO_CLAIMS`` on, the
contract registry below stays empty: claims live in each jet's memory.
"""

import asyncio
import math
from typing import Callable

from wraithnet import config
from wraithnet.combat_rng import keyed_unit_float
from wraithnet.config import BROADCAST_ID
from wraithnet.schemas import Message

Position = tuple[float, float]


class MessageBroker:
    def __init__(
        self,
        claim_ttl_ticks: int | None = None,
        *,
        position_of: Callable[[str], Position | None] | None = None,
        radio_range: float | None = None,
        relay: bool = False,
        latency_ticks: int = 0,
        loss_probability: float = 0.0,
        combat_seed: int = 0,
    ) -> None:
        self._mailboxes: dict[str, asyncio.Queue[Message]] = {}
        self._position_of = position_of
        self.radio_range = radio_range
        self.relay = relay
        self.latency_ticks = int(latency_ticks)
        self.loss_probability = float(loss_probability)
        self.combat_seed = int(combat_seed)
        if radio_range is not None and position_of is None:
            raise ValueError("radio_range needs position_of")
        self.tick = 0
        # delivery tick -> [(receiver_id, message)] in send order.
        self._in_flight: dict[int, list[tuple[str, Message]]] = {}
        self._tick_waiters: list[asyncio.Future] = []
        self.open_contracts: dict[str, dict] = {}
        # target_id -> {"contract_id": str, "manager_id": str, "opened_tick": int}
        self._jammed: set[str] = set()
        # Every send() call, jammed or not: what the protocol asked the radio to carry.
        self.messages_sent = 0
        self.claim_ttl_ticks = (
            int(claim_ttl_ticks)
            if claim_ttl_ticks is not None
            else config.CONTRACT_CLAIM_TTL_TICKS
        )

    def set_jammed(self, agent_id: str, jammed: bool) -> None:
        if jammed:
            self._jammed.add(agent_id)
        else:
            self._jammed.discard(agent_id)

    def is_jammed(self, agent_id: str) -> bool:
        return agent_id in self._jammed

    def register(self, agent_id: str) -> None:
        """Create a mailbox for agent_id. Safe to call once per agent at startup."""
        if agent_id not in self._mailboxes:
            self._mailboxes[agent_id] = asyncio.Queue()

    def is_registered(self, agent_id: str) -> bool:
        return agent_id in self._mailboxes

    def agent_count(self) -> int:
        """Jets ever registered on the net; grows only when a jet joins."""
        return len(self._mailboxes)

    async def send(self, message: Message) -> None:
        """Route a message. Broadcasts go to every registered agent except the
        sender. Direct messages go only to the named receiver. A direct message
        to an unregistered receiver_id is silently dropped (logged, not raised)
        —         this mirrors real radio behavior (no ack of delivery)."""
        self.post(message)

    def post(self, message: Message) -> None:
        """``send`` without the await, for synchronous callers (decide_intent)."""
        self.messages_sent += 1
        self._route(message)

    def _route(self, message: Message) -> None:
        # Jammed sender's traffic never leaves (Phase 9).
        if message.sender_id in self._jammed:
            return
        if message.receiver_id == BROADCAST_ID:
            receivers = [
                agent_id
                for agent_id in self._mailboxes
                if agent_id != message.sender_id and agent_id not in self._jammed
            ]
        elif message.receiver_id in self._jammed or message.receiver_id not in self._mailboxes:
            return  # jammed, or no receiver registered under that id
        else:
            receivers = [message.receiver_id]
        for receiver_id in receivers:
            if not self._linked(message.sender_id, receiver_id):
                continue
            if self.loss_probability > 0.0 and (
                keyed_unit_float(self.combat_seed, "RADIO", message.message_id, receiver_id)
                < self.loss_probability
            ):
                continue
            if self.latency_ticks > 0:
                # ponytail: link and jamming are judged at send time, not on arrival.
                due = self.tick + self.latency_ticks
                self._in_flight.setdefault(due, []).append((receiver_id, message))
            else:
                self._mailboxes[receiver_id].put_nowait(message)

    def _linked(self, sender_id: str, receiver_id: str) -> bool:
        """In radio range directly, or (relay on) through one unjammed jet."""
        if self.radio_range is None:
            return True
        assert self._position_of is not None
        here, there = self._position_of(sender_id), self._position_of(receiver_id)
        if here is None or there is None:
            return False
        reach = self.radio_range
        if math.dist(here, there) <= reach:
            return True
        if not self.relay:
            return False
        for hop_id in self._mailboxes:
            if hop_id in (sender_id, receiver_id) or hop_id in self._jammed:
                continue
            hop = self._position_of(hop_id)
            if hop is not None and math.dist(here, hop) <= reach and math.dist(hop, there) <= reach:
                return True
        return False

    def advance(self, tick: int) -> None:
        """Start of a world tick: deliver what is due, then wake tick waiters."""
        self.tick = tick
        for due in sorted(t for t in self._in_flight if t <= tick):
            for receiver_id, message in self._in_flight.pop(due):
                self._mailboxes[receiver_id].put_nowait(message)
        waiters, self._tick_waiters = self._tick_waiters, []
        for waiter in waiters:
            if not waiter.done():
                waiter.set_result(tick)

    async def next_tick(self) -> int:
        """Wait for the next ``advance`` (multi-tick bid windows, latency > 0)."""
        waiter = asyncio.get_running_loop().create_future()
        self._tick_waiters.append(waiter)
        return await waiter

    async def receive(self, agent_id: str) -> Message:
        """Block until a message arrives for agent_id."""
        return await self._mailboxes[agent_id].get()

    def inbox_size(self, agent_id: str) -> int:
        return self._mailboxes[agent_id].qsize()

    def try_open_contract(
        self, target_id: str, contract_id: str, manager_id: str, tick: int
    ) -> bool:
        """Attempt to become the sole Manager for target_id. Returns True if granted."""
        if target_id in self.open_contracts:
            return False
        self.open_contracts[target_id] = {
            "contract_id": contract_id,
            "manager_id": manager_id,
            "opened_tick": tick,
        }
        return True

    def close_contract(self, target_id: str) -> None:
        """Release a target so a new CFP can be opened for it. Called when a
        target is confirmed destroyed, or when a Manager gives up."""
        self.open_contracts.pop(target_id, None)

    def is_claimed(self, target_id: str) -> bool:
        return target_id in self.open_contracts

    def expire_stale_contracts(self, current_tick: int) -> list[str]:
        """Force-clear contracts open longer than claim_ttl_ticks
        (protects against a Manager that stalls/crashes forever). Returns the
        list of target_ids that were expired, for logging/testing."""
        expired = [
            tid
            for tid, info in self.open_contracts.items()
            if current_tick - info["opened_tick"] > self.claim_ttl_ticks
        ]
        for tid in expired:
            del self.open_contracts[tid]
        return expired
