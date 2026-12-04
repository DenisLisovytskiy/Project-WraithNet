"""Phase 62: coordination by radio only (lifecycle, claims, link model, boundary)."""

import ast
import asyncio
from pathlib import Path

import pytest

from wraithnet import config
from wraithnet.agents import JetAgentRuntime
from wraithnet.broker import MessageBroker
from wraithnet.config import BROADCAST_ID
from wraithnet.schemas import Message
from wraithnet.world import WraithNetModel
from tests.conftest import observation as _obs, set_observation as _set_obs, target_info as _target


async def _settle(n: int = 8) -> None:
    for _ in range(n):
        await asyncio.sleep(0)


def _see(jet, position, payload, tick, hp=5):
    target = _target(hp_remaining=hp)
    _set_obs(jet, _obs(jet.agent_id, position, payload, [target], tick=tick))


def _events(jet, name):
    return [e for e in jet.negotiation_events if e["event"] == name]


async def _award(broker, manager_id="Jet_M", contractor_id="Jet_C"):
    """A zero-payload coordinator hands Target_A to a JDAM contractor at tick 0."""
    mgr = JetAgentRuntime(manager_id, broker)
    con = JetAgentRuntime(contractor_id, broker)
    tasks = [mgr.start(), con.start()]
    _see(mgr, (70.0, 70.0), {"JDAM": 0}, 0)
    _see(con, (72.0, 70.0), {"JDAM": 4}, 0)
    await mgr.scan_and_negotiate()
    await _settle()
    assert con.role == "CONTRACTOR" and con.committed_manager_id == manager_id
    return mgr, con, tasks


async def _stop(jets, tasks):
    for jet in jets:
        jet.stop()
    await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_contractor_out_of_rounds_reports_failed_and_manager_reopens(monkeypatch):
    monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", True)
    broker = MessageBroker()
    mgr, con, tasks = await _award(broker)
    try:
        # Every committed round has left the rail; the bunker still stands.
        con.committed_payload = 0
        _see(con, (75.0, 75.0), {"JDAM": 0}, 4)
        con.decide_intent()
        await _settle()
        [report] = _events(mgr, "report")
        assert report["status"] == "FAILED" and report["rounds_expended"] > 0
        _see(mgr, (70.0, 70.0), {"JDAM": 0}, 5)
        await mgr.scan_and_negotiate()
        reopened = [e for e in _events(mgr, "cfp") if e["tick"] == 5]
        assert reopened and 5 < broker.claim_ttl_ticks
    finally:
        await _stop([mgr, con], tasks)


@pytest.mark.asyncio
async def test_missed_heartbeats_trigger_reauction_and_late_report_is_a_no_op(monkeypatch):
    monkeypatch.setattr(config, "RADIO_CONTRACT_LIFECYCLE", True)
    broker = MessageBroker()
    mgr, con, tasks = await _award(broker)
    limit = config.CONTRACT_HEARTBEAT_TICKS * config.CONTRACT_HEARTBEAT_MISS_LIMIT
    try:
        broker.set_jammed("Jet_C", True)
        for tick in range(1, limit + 2):
            _see(con, (72.0, 70.0 - tick * 0.1), {"JDAM": 4}, tick)
            con.check_contract_progress()  # its heartbeats die in the jamming
            _see(mgr, (70.0, 70.0), {"JDAM": 0}, tick)
            mgr.check_contract_progress()
            await _settle(2)
        assert len(_events(mgr, "heartbeat_lost")) == 1
        assert "Target_A" in mgr._reopen
        broker.set_jammed("Jet_C", False)
        con.committed_payload = 0
        _see(con, (75.0, 75.0), {"JDAM": 0}, limit + 2)
        con.decide_intent()  # REPORT FAILED arrives after the write-off
        await _settle()
        assert _events(mgr, "report") == []
        assert len(_events(mgr, "heartbeat_lost")) == 1
    finally:
        await _stop([mgr, con], tasks)


@pytest.mark.asyncio
async def test_partitioned_same_tick_claims_resolve_to_one_contract_on_reconnect(monkeypatch):
    monkeypatch.setattr(config, "RADIO_CLAIMS", True)
    pos = {"Jet_M1": (10.0, 10.0), "Jet_C1": (12.0, 10.0), "Jet_M2": (190.0, 10.0), "Jet_C2": (188.0, 10.0)}
    broker = MessageBroker(position_of=pos.get, radio_range=20.0)
    jets = {name: JetAgentRuntime(name, broker) for name in pos}
    tasks = [j.start() for j in jets.values()]
    try:
        for name, jet in jets.items():  # 4 JDAM cover the 4 HP: claims stay open
            _see(jet, pos[name], {"JDAM": 0 if "M" in name else 4}, 0, hp=4)
        await asyncio.gather(jets["Jet_M1"].scan_and_negotiate(), jets["Jet_M2"].scan_and_negotiate())
        await _settle()
        assert jets["Jet_C1"].committed_manager_id == "Jet_M1"
        assert jets["Jet_C2"].committed_manager_id == "Jet_M2"
        pos.update({"Jet_M2": (14.0, 10.0), "Jet_C2": (16.0, 10.0)})  # partition heals
        tick = config.CONTRACT_HEARTBEAT_TICKS
        for name in ("Jet_M1", "Jet_M2"):
            _see(jets[name], pos[name], {"JDAM": 0}, tick, hp=4)
            jets[name].check_contract_progress()  # re-announces the live claim
        await _settle()
        holders = {n for n, j in jets.items() if j.claims.get("Target_A", ("",))[0] == n}
        assert holders == {"Jet_M1"}  # same tick: smaller manager_id wins
        assert jets["Jet_C1"].role == "CONTRACTOR"
        assert jets["Jet_C2"].role == "IDLE" and _events(jets["Jet_C2"], "contract_released")
        assert broker.open_contracts == {}
    finally:
        await _stop(jets.values(), tasks)


def _cfp(sender="A", tick=0, message_id="m1"):
    return Message(
        message_id=message_id, tick=tick, sender_id=sender, receiver_id=BROADCAST_ID,
        message_type="CFP", target_id="T", contract_id="c", hp_remaining=1,
    )


def _net(ids, **kwargs):
    broker = MessageBroker(**kwargs)
    for agent_id in ids:
        broker.register(agent_id)
    return broker


def test_out_of_range_jet_hears_nothing_and_relay_bridges_two_hops():
    pos = {"A": (0.0, 0.0), "B": (15.0, 0.0), "C": (30.0, 0.0)}
    direct = _net(pos, position_of=pos.get, radio_range=20.0)
    direct.post(_cfp())
    assert (direct.inbox_size("B"), direct.inbox_size("C")) == (1, 0)
    relayed = _net(pos, position_of=pos.get, radio_range=20.0, relay=True)
    relayed.post(_cfp())
    assert relayed.inbox_size("C") == 1


def test_latency_two_delays_a_cfp_by_exactly_two_ticks():
    broker = _net(["A", "B"], latency_ticks=2)
    broker.advance(10)
    broker.post(_cfp(tick=10))
    broker.advance(11)
    assert broker.inbox_size("B") == 0
    broker.advance(12)
    assert broker.inbox_size("B") == 1


def test_loss_is_reproducible_per_seed_and_differs_across_seeds():
    def delivered(seed):
        broker = _net(["A", "B"], loss_probability=0.5, combat_seed=seed)
        for i in range(64):
            broker.post(_cfp(message_id=f"m{i}"))
        return [broker._mailboxes["B"].get_nowait().message_id for _ in range(broker.inbox_size("B"))]

    assert delivered(1) == delivered(1)
    assert delivered(1) != delivered(2)
    assert 0 < len(delivered(1)) < 64


def test_agents_module_never_touches_the_world_model():
    tree = ast.parse(Path("wraithnet/agents.py").read_text(encoding="utf-8"))
    guarded = {
        id(node)
        for block in ast.walk(tree)
        if isinstance(block, ast.If) and "TYPE_CHECKING" in ast.unparse(block.test)
        for stmt in block.body
        for node in ast.walk(stmt)
    }
    leaks = [
        node.lineno
        for node in ast.walk(tree)
        if id(node) not in guarded
        and (isinstance(node, ast.Name) and node.id == "WraithNetModel"
             or isinstance(node, ast.alias) and node.name.endswith("WraithNetModel")
             or isinstance(node, ast.Attribute) and node.attr == "_model")
    ]
    assert leaks == []


@pytest.mark.asyncio
async def test_no_runtime_holds_the_model_and_the_broker_holds_no_claims(monkeypatch):
    from wraithnet.main import run_scenario
    from tests.conftest import tiny_scenario

    for name in ("RADIO_CONTRACT_LIFECYCLE", "RADIO_CLAIMS", "RADIO_MISSION_BY_KNOWLEDGE"):
        monkeypatch.setattr(config, name, True)
    seen_claims = []
    original = MessageBroker.advance

    def advance(self, tick):
        seen_claims.append(dict(self.open_contracts))
        original(self, tick)

    monkeypatch.setattr(MessageBroker, "advance", advance)
    bridge = await run_scenario(tiny_scenario(), max_ticks=200, trace=False)
    assert bridge.model.targets["Near_Bunker"].is_destroyed
    assert all(c == {} for c in seen_claims) and seen_claims
    for agent in bridge.agents.values():
        assert not any(isinstance(v, WraithNetModel) for v in vars(agent).values())
