"""One-command LiveKit SIP inbound trunk & dispatch rule provisioner."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.config import get_app_settings  # noqa: E402


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def validate_sip_settings() -> tuple[list[str], dict]:
    settings = get_app_settings()
    errors: list[str] = []

    numbers = _split_csv(settings.sip_inbound_numbers)
    allowed_addresses = _split_csv(settings.sip_allowed_addresses)

    if not settings.sip_trunk_name.strip():
        errors.append("SIP_TRUNK_NAME is required.")
    if not numbers:
        errors.append("SIP_INBOUND_NUMBERS must contain at least one phone number or DID.")
    if not allowed_addresses and not (settings.sip_auth_user and settings.sip_auth_password):
        errors.append("Provide SIP_ALLOWED_ADDRESSES or both SIP_AUTH_USER and SIP_AUTH_PASSWORD.")
    if not settings.sip_default_transfer_target.strip():
        errors.append("SIP_DEFAULT_TRANSFER_TARGET is required for SIP REFER handoffs.")

    summary = {
        "livekit_http_url": settings.livekit_http_url,
        "trunk_name": settings.sip_trunk_name,
        "numbers": numbers,
        "allowed_addresses": allowed_addresses,
        "auth_username": settings.sip_auth_user or None,
        "agent_name": settings.agent_name,
        "default_transfer_target": settings.sip_default_transfer_target,
    }
    return errors, summary


async def provision_sip(dry_run: bool = False) -> int:
    errors, summary = validate_sip_settings()
    if errors:
        print("SIP configuration validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if dry_run:
        print("Dry-run valid. Planned LiveKit SIP provisioning:")
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    from livekit import api

    settings = get_app_settings()
    lk = api.LiveKitAPI(
        url=settings.livekit_http_url,
        api_key=settings.livekit_api_key,
        api_secret=settings.livekit_api_secret,
    )
    try:
        trunk_info = api.SIPInboundTrunkInfo(
            name=summary["trunk_name"],
            numbers=summary["numbers"],
            allowed_addresses=summary["allowed_addresses"],
            auth_username=settings.sip_auth_user or "",
            auth_password=settings.sip_auth_password or "",
            krisp_enabled=False,
        )
        trunk_resp = await lk.sip.create_sip_inbound_trunk(
            api.CreateSIPInboundTrunkRequest(trunk=trunk_info)
        )
        trunk_id = trunk_resp.sip_trunk_id
        print(f"Created Inbound SIP Trunk: {trunk_id}")

        rule = api.SIPDispatchRule(
            dispatch_rule_individual=api.SIPDispatchRuleIndividual(room_prefix="call-")
        )
        room_config = api.RoomConfiguration(
            agents=[api.RoomAgentDispatch(agent_name=settings.agent_name)]
        )
        dispatch_resp = await lk.sip.create_sip_dispatch_rule(
            api.CreateSIPDispatchRuleRequest(
                name=f"{summary['trunk_name']}-dispatch",
                trunk_ids=[trunk_id],
                rule=rule,
                room_config=room_config,
            )
        )
        print(f"Created SIP Dispatch Rule: {dispatch_resp.sip_dispatch_rule_id}")
        return 0
    finally:
        await lk.aclose()


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate .env SIP settings and print payload without contacting LiveKit.",
    )
    args = parser.parse_args()
    return asyncio.run(provision_sip(dry_run=args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
