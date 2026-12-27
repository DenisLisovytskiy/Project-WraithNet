"""The Hybrid Bridge: connects the synchronous Mesa World to the asynchronous
agent negotiation loops. One coroutine, one event loop, no threads.
"""

from __future__ import annotations

import asyncio

from wraithnet import config
from wraithnet.agents import JetAgentRuntime
from wraithnet.allocators import allocate, make_allocator
from wraithnet.broker import MessageBroker
from wraithnet.scenario_schema import ScenarioConfig
from wraithnet.trace_sink import TraceSink
from wraithnet.world import WraithNetModel


class WraithNetBridge:
    def __init__(
        self,
        sinks: list[TraceSink] | None = None,
        scenario: ScenarioConfig | None = None,
        allocator: str = "cnp",
    ) -> None:
        self.model = WraithNetModel(scenario=scenario)
        # Phase 61 yardsticks replace negotiation (step 2) with a central rule.
        self.allocator = (
            None if allocator == "cnp" else make_allocator(allocator, self.model.combat_seed)
        )
        self.broker = MessageBroker(
            claim_ttl_ticks=config.contract_claim_ttl_for_grid(
                self.model._scenario.grid_width,
                self.model._scenario.grid_height,
            ),
            position_of=self._jet_position,
            radio_range=config.RADIO_RANGE,
            relay=config.RADIO_RELAY,
            latency_ticks=config.RADIO_LATENCY_TICKS,
            loss_probability=config.RADIO_LOSS_PROBABILITY,
            combat_seed=self.model.combat_seed,
        )
        # combat_seed is loaded on the model from the scenario (Phase 37).
        assert self.model.combat_seed == int(
            getattr(self.model._scenario, "combat_seed", 0) or 0
        )
        # Jetless scenarios: zero CNP runtimes; world still ticks via step().
        self.agents: dict[str, JetAgentRuntime] = {
            agent_id: JetAgentRuntime(agent_id, self.broker)
            for agent_id in self.model.jets
        }
        for agent in self.agents.values():
            agent._tick_clock = lambda: self.model.tick
            agent._negotiation_log = self.model.negotiation_events.append
            agent.sam_emission_control = bool(
                self.model._scenario.reactive_sam.emission_control
            )
        self._tasks: list[asyncio.Task] = []
        # Loss notifications and negotiations that span ticks (latency > 0).
        self._background: list[asyncio.Future] = []
        self.sinks: list[TraceSink] = sinks or []
        for sink in self.sinks:
            sink.record_header(self)
            sink.record_tick(self)  # tick-0 baseline, mirrors DataCollector's own tick-0 collect() call

    def start_agent_loops(self) -> None:
        """Start each agent's message-receive loop (handle_message dispatch)
        as a background task. Must be called once before run()."""
        self._tasks = [agent.start() for agent in self.agents.values()]

    async def stop_agent_loops(self) -> None:
        for agent in self.agents.values():
            agent.stop()
        for task in self._background:
            task.cancel()
        await asyncio.gather(*self._tasks, *self._background, return_exceptions=True)

    async def run(self, max_ticks: int = 1000) -> None:
        """Advance ticks until the scenario is solved or max_ticks is hit.
        max_ticks is a safety cap against an unforeseen infinite loop — it
        should never actually be reached if Phase 3's CNP logic is correct
        for this scenario."""
        self.start_agent_loops()
        try:
            for _ in range(max_ticks):
                await self._tick()
                if not self.model.running:
                    break
        finally:
            await self.stop_agent_loops()

    def _jet_position(self, agent_id: str) -> tuple[float, float] | None:
        jet = self.model.jets.get(agent_id)
        if jet is None or jet.on_ground:
            return None
        return (float(jet.pos[0]), float(jet.pos[1]))

    def _airborne_ids(self) -> list[str]:
        return [
            aid
            for aid in sorted(self.agents)
            if aid in self.model.jets and not self.model.jets[aid].on_ground
        ]

    def _agents_in_id_order(self) -> list[JetAgentRuntime]:
        return [self.agents[aid] for aid in sorted(self.agents)]

    async def _tick(self) -> None:
        # Jetless / no CNP runtimes: still advance the staged world wrapper.
        if not self.agents:
            self.model.step({})
            for sink in self.sinks:
                sink.record_tick(self)
            return

        # 0. Deliver radio traffic due this tick (Phase 62 Part C latency).
        self.broker.advance(self.model.tick)

        # 1. Broadcast state (+ push jamming status to the Broker — Phase 9)
        for agent_id in sorted(self.agents):
            agent = self.agents[agent_id]
            jet = self.model.jets.get(agent_id)
            if jet is None:
                continue
            if jet.on_ground:
                agent.role = "TURNAROUND"
                self.broker.set_jammed(agent_id, True)
                continue
            obs = self.model.build_observation(agent_id, self.broker)
            agent.set_observation(obs)
            self.broker.set_jammed(agent_id, obs.comms_jammed)

        # 1b. Refresh world-view memory and share new contacts (Phase 7 — all agents)
        await asyncio.gather(
            *(
                self.agents[aid].share_new_contacts()
                for aid in self._airborne_ids()
            )
        )
        await asyncio.sleep(0)  # let run() loops drain freshly-broadcast DATALINK_CONTACTs

        # 1c. Self-heal any CONTRACTOR_PENDING bid that's timed out (Phase 9)
        for aid in self._airborne_ids():
            agent = self.agents[aid]
            agent.check_pending_bid_timeout()
            agent.check_contract_progress()

        # 1d. Bingo-fuel check — before negotiation so a jet that just decided
        # to RTB this tick doesn't also try to bid/manage this same tick.
        began_rtb_this_tick: set[str] = set()
        for agent_id in self._airborne_ids():
            agent = self.agents[agent_id]
            jet = self.model.jets[agent_id]
            if agent.bingo_fuel_reached():
                agent.begin_rtb()
                jet.is_rtb = True
                jet.rtb_reason = agent.rtb_reason
                began_rtb_this_tick.add(agent_id)
            elif agent.winchester():
                agent.begin_rtb("WINCHESTER")
                jet.is_rtb = True
                jet.rtb_reason = agent.rtb_reason
                began_rtb_this_tick.add(agent_id)
            elif agent.cancel_winchester():
                jet.is_rtb = False
                jet.recovery_phase = None

        # 1e. End-of-mission RTB — once required DESTROY objectives are done,
        # every remaining friendly recovers before SUCCESS (RETURN objective).
        # Phase 62 Part D: each jet decides that from what it knows instead.
        if config.RADIO_MISSION_BY_KNOWLEDGE:
            for agent_id in self._airborne_ids():
                agent = self.agents[agent_id]
                if agent.mission_complete():
                    agent.begin_rtb("MISSION_COMPLETE")
                    self.model.jets[agent_id].is_rtb = True
                    began_rtb_this_tick.add(agent_id)
        elif self.model.required_destroy_objectives_complete():
            for agent_id in self._airborne_ids():
                if agent_id in began_rtb_this_tick:
                    continue
                agent = self.agents[agent_id]
                if agent.role == "RTB":
                    continue
                agent.begin_rtb("MISSION_COMPLETE")
                if agent_id in self.model.jets:
                    self.model.jets[agent_id].is_rtb = True
                began_rtb_this_tick.add(agent_id)

        # 2. Negotiate (idle agents only), bounded by a count of scheduling
        # rounds, never by seconds: a slow machine must get the same tick.
        idle_agents = [
            self.agents[aid] for aid in self._airborne_ids() if self.agents[aid].may_negotiate()
        ]
        if self.allocator is not None:
            if idle_agents:
                allocate(self.allocator, self.model, self.broker, self.agents)
        elif idle_agents and self.broker.latency_ticks > 0:
            # Bids take real ticks: negotiations outlive this tick.
            for agent in idle_agents:
                task = agent._negotiation_task
                if task is None or task.done():
                    agent._negotiation_task = asyncio.ensure_future(agent.scan_and_negotiate())
                    self._background.append(agent._negotiation_task)
            self._background = [t for t in self._background if not t.done()]
            for _ in range(config.MAX_TICK_NEGOTIATION_YIELDS // 32):
                await asyncio.sleep(0)
        elif idle_agents:
            await self._negotiate(idle_agents)

        # 3. Collect intents (pull, synchronous) in stable agent-id order
        intents = {
            agent_id: self.agents[agent_id].decide_intent()
            for agent_id in self._airborne_ids()
        }

        # 4. Physics tick — staged methods already run inside step()
        alive_before = set(self.model.jets)
        grounded_before = {
            aid for aid, jet in self.model.jets.items() if jet.on_ground
        }
        self.model.step(intents)
        destroyed_this_tick = alive_before - set(self.model.jets)
        for aid, jet in self.model.jets.items():
            if aid not in self.agents:
                continue
            if jet.on_ground:
                self.agents[aid].role = "TURNAROUND"
            elif aid in grounded_before:
                self.agents[aid].begin_sortie()

        # 4b. Cancel destroyed/landed runtimes and trigger Manager Fallback
        # (Phase 8). RTB-this-tick IDs reuse the same notify path (design §2.5)
        # so a contractor flying home doesn't strand its manager; those jets
        # stay in self.agents until they later land or run dry.
        if destroyed_this_tick:
            for agent_id in destroyed_this_tick:
                self.agents[agent_id].stop()
        leaving = destroyed_this_tick | began_rtb_this_tick
        # Phase 62 Part A: managers learn of losses from REPORTs and missed
        # heartbeats; the bridge no longer tells them.
        if leaving and not config.RADIO_CONTRACT_LIFECYCLE:
            if self.broker.latency_ticks > 0:
                self._background.append(
                    asyncio.ensure_future(self._notify_managers_of_losses(leaving))
                )
            else:
                await self._notify_managers_of_losses(leaving)
        if destroyed_this_tick:
            for agent_id in destroyed_this_tick:
                del self.agents[agent_id]

        # 5. Contract cleanup (registry claims only; Part B claims age out in
        # each jet's own table).
        if not config.RADIO_CLAIMS:
            for target_id, target in self.model.targets.items():
                if target.is_destroyed:
                    self.broker.close_contract(target_id)
            # A claim whose manager left play would block its target until the TTL.
            for target_id, claim in list(self.broker.open_contracts.items()):
                if claim["manager_id"] not in self.agents:
                    self.broker.close_contract(target_id)
            self.broker.expire_stale_contracts(self.model.tick)
        for sink in self.sinks:
            sink.record_tick(self)

    async def _negotiate(self, idle_agents: list[JetAgentRuntime]) -> None:
        """Run this tick's negotiation, cut off after a fixed number of yields.

        The cut-off is a count of scheduling rounds, so it falls at the same
        point on any machine. A cancelled manager releases its claim; an agent
        that is still IDLE afterwards simply decides an IDLE intent.
        """
        negotiation = asyncio.gather(*(a.scan_and_negotiate() for a in idle_agents))
        cut_off = False

        async def watchdog() -> None:
            nonlocal cut_off
            for _ in range(config.MAX_TICK_NEGOTIATION_YIELDS):
                await asyncio.sleep(0)
            cut_off = True
            negotiation.cancel()

        guard = asyncio.ensure_future(watchdog())
        try:
            await negotiation
        except asyncio.CancelledError:
            # Our own cut-off cancels the gather, not this task. If this task
            # was cancelled too (from outside), that must still propagate.
            if not cut_off or asyncio.current_task().cancelling():
                raise
        finally:
            guard.cancel()

    async def _notify_managers_of_losses(self, destroyed_agent_ids: set[str]) -> None:
        # Only surviving managers may re-open bidding. A manager destroyed this
        # same tick is still in self.agents (del happens after this call) but
        # must not receive notify_contractor_lost — its run() loop is already
        # cancelled and calling notify would broadcast a zombie CFP (see
        # docs/05_Code_Review_Phases_6-8.md §1). When manager and contractor
        # die together, nobody re-tasks immediately; expire_stale_contracts
        # reclaims the claim after CONTRACT_CLAIM_TTL_TICKS.
        notifications = [
            manager.notify_contractor_lost(lost_id, target_id)
            for manager_id, manager in sorted(self.agents.items())
            if manager_id not in destroyed_agent_ids
            for target_id, contractor_ids in manager.managed_contracts.items()
            for lost_id in destroyed_agent_ids & contractor_ids
        ]
        if notifications:
            await asyncio.gather(*notifications)
