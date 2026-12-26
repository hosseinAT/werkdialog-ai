"""Only configures an isolated loopback LiveKit lab, never a public SIP trunk."""

import asyncio
import os

from livekit import api

LABEL = "werkdialog-loopback"
NUMBER = "7000"


def provisioning(trunk_id: str) -> api.CreateSIPDispatchRuleRequest:
    if not trunk_id:
        raise ValueError("A specific trunk is required")
    rule = api.SIPDispatchRule(
        dispatch_rule_individual=api.SIPDispatchRuleIndividual(room_prefix="werk-")
    )
    config = api.RoomConfiguration(
        agents=[api.RoomAgentDispatch(agent_name="werkdialog")], empty_timeout=40, departure_timeout=5
    )
    return api.CreateSIPDispatchRuleRequest(
        dispatch_rule=api.SIPDispatchRuleInfo(
            name=LABEL, rule=rule, trunk_ids=[trunk_id], hide_phone_number=True, room_config=config
        )
    )


async def provision() -> None:
    if os.environ.get("LIVEKIT_URL") != "ws://127.0.0.1:17880":
        raise ValueError("The included trunk is restricted to the loopback lab")
    async with api.LiveKitAPI() as client:
        inbound = await client.sip.list_sip_inbound_trunk(api.ListSIPInboundTrunkRequest())
        found = [t for t in inbound.items if t.name == LABEL]
        if found:
            trunk = found[0]
            if list(trunk.allowed_addresses) != ["127.0.0.1/32"] or list(trunk.numbers) != [NUMBER]:
                raise ValueError("Incompatible lab trunk")
        else:
            trunk = await client.sip.create_sip_inbound_trunk(
                api.CreateSIPInboundTrunkRequest(
                    trunk=api.SIPInboundTrunkInfo(
                        name=LABEL, numbers=[NUMBER], allowed_addresses=["127.0.0.1/32"]
                    )
                )
            )
        rules = await client.sip.list_sip_dispatch_rule(api.ListSIPDispatchRuleRequest())
        if not any(r.name == LABEL and list(r.trunk_ids) == [trunk.sip_trunk_id] for r in rules.items):
            await client.sip.create_sip_dispatch_rule(provisioning(trunk.sip_trunk_id))


if __name__ == "__main__":
    asyncio.run(provision())
