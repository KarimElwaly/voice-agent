"""LLM function tools and testable logic for triage, SOPs, suggestions, and handoffs."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal

import httpx
from livekit import agents, api
from livekit.agents import Agent, RunContext, function_tool

from agent.config import AppSettings
from agent.prompts import SYSTEM_INSTRUCTIONS
from agent.sop_engine import SopEngine
from agent.state import CallSessionState

log = logging.getLogger(__name__)

SipTransferFn = Callable[[str, str, str], Awaitable[None]]


async def default_sip_transfer(room_name: str, participant_identity: str, target: str) -> None:
    """Execute a real LiveKit SIP REFER transfer for an active VoIP caller."""
    job_ctx = agents.get_job_context()
    await job_ctx.api.sip.transfer_sip_participant(
        api.TransferSIPParticipantRequest(
            room_name=room_name,
            participant_identity=participant_identity,
            transfer_to=target,
            play_dialtone=True,
        )
    )


class SupportLogic:
    """Testable core handlers backing the LiveKit `@function_tool` methods."""

    def __init__(
        self,
        *,
        state: CallSessionState,
        sop_engine: SopEngine,
        settings: AppSettings,
        sip_transfer_fn: SipTransferFn | None = None,
    ) -> None:
        self.state = state
        self.sop_engine = sop_engine
        self.settings = settings
        self.sip_transfer_fn = sip_transfer_fn or default_sip_transfer

    async def _timed(
        self, name: str, summary: str, coro: Awaitable[dict[str, Any]]
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        result = await coro
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        await self.state.record_tool_call(name, elapsed_ms, summary)
        return result

    async def classify_intent(
        self,
        *,
        intent: Literal["troubleshooting", "suggestion", "general_inquiry", "human_handoff"],
        language: str,
        summary: str,
    ) -> dict[str, Any]:
        async def _run() -> dict[str, Any]:
            self.state.intent = intent
            self.state.detected_language = language.strip() or self.state.detected_language
            self.state.summary = summary.strip() or self.state.summary
            await self.state.sync_call_row()
            await self.state.emit_event(
                "state.updated",
                {"intent": intent, "language": self.state.detected_language, "summary": summary},
            )
            return {
                "ok": True,
                "intent": intent,
                "language": self.state.detected_language,
            }

        return await self._timed("classify_intent", f"{intent} ({language})", _run())

    async def find_troubleshooting_sop(self, *, issue_description: str) -> dict[str, Any]:
        async def _run() -> dict[str, Any]:
            match = self.sop_engine.match_sop(issue_description)
            if match is None:
                return {
                    "found": False,
                    "message": (
                        "No matching troubleshooting SOP found. Apologize briefly and offer "
                        "to transfer the caller to a human support specialist."
                    ),
                }

            sop = match.sop
            self.state.intent = "troubleshooting"
            self.state.active_sop_id = sop.id
            self.state.active_sop_title = sop.title_en
            self.state.current_step_index = 1
            self.state.total_steps = len(sop.steps)
            self.state.completed_steps.clear()
            await self.state.sync_call_row()
            await self.state.emit_event(
                "state.updated",
                {"sop_id": sop.id, "step": 1, "total_steps": len(sop.steps)},
            )

            step1 = self.sop_engine.get_step(sop.id, 1)
            return {
                "found": True,
                "match_score": round(match.score, 1),
                **(step1 or {}),
                "rule": "Read ONLY step 1 now and wait for the caller to try it and confirm.",
            }

        return await self._timed("find_troubleshooting_sop", issue_description[:80], _run())

    async def advance_sop_step(
        self, *, previous_step_resolved: bool, caller_feedback: str
    ) -> dict[str, Any]:
        async def _run() -> dict[str, Any]:
            sop_id = self.state.active_sop_id
            if not sop_id:
                return {
                    "error": "no_active_sop",
                    "instruction": "Call find_troubleshooting_sop first or offer human handoff.",
                }
            sop = self.sop_engine.get_sop(sop_id)
            if sop is None:
                return {"error": "sop_not_found"}

            completed_num = max(1, self.state.current_step_index)
            self.state.completed_steps.append(
                {
                    "step_number": completed_num,
                    "resolved": previous_step_resolved,
                    "feedback": caller_feedback.strip(),
                }
            )

            if previous_step_resolved:
                ticket_code = ""
                if self.state.db is not None:
                    ticket_code = await self.state.db.create_ticket(
                        call_id=self.state.call_id,
                        sop_id=sop.id,
                        sop_title=sop.title_en,
                        status="resolved",
                        steps_completed=completed_num,
                        total_steps=len(sop.steps),
                        notes=caller_feedback.strip() or f"Resolved at step {completed_num}",
                    )
                await self.state.sync_call_row(status="resolved")
                await self.state.emit_event(
                    "state.updated",
                    {"resolved": True, "ticket_code": ticket_code, "step": completed_num},
                )
                return {
                    "resolved": True,
                    "ticket_code": ticket_code,
                    "instruction": (
                        "Confirm the issue is resolved, thank the caller warmly, and ask if "
                        "they need help with anything else."
                    ),
                }

            next_step_num = self.state.current_step_index + 1
            if next_step_num <= len(sop.steps):
                self.state.current_step_index = next_step_num
                await self.state.sync_call_row()
                await self.state.emit_event(
                    "state.updated",
                    {"sop_id": sop.id, "step": next_step_num, "total_steps": len(sop.steps)},
                )
                step_payload = self.sop_engine.get_step(sop.id, next_step_num)
                return {
                    "resolved": False,
                    **(step_payload or {}),
                    "rule": f"Read ONLY step {next_step_num} now and ask the caller to confirm.",
                }

            # All SOP steps exhausted
            ticket_code = ""
            if self.state.db is not None:
                ticket_code = await self.state.db.create_ticket(
                    call_id=self.state.call_id,
                    sop_id=sop.id,
                    sop_title=sop.title_en,
                    status="escalated",
                    steps_completed=len(sop.steps),
                    total_steps=len(sop.steps),
                    notes=caller_feedback.strip() or "Unresolved after all SOP steps",
                )
            await self.state.sync_call_row(status="escalated")
            await self.state.emit_event(
                "state.updated",
                {"all_steps_exhausted": True, "ticket_code": ticket_code},
            )
            return {
                "resolved": False,
                "all_steps_exhausted": True,
                "ticket_code": ticket_code,
                "escalation_note": sop.escalation_note,
                "instruction": (
                    "All troubleshooting steps are exhausted. Apologize briefly and call "
                    "transfer_to_human now with a clear summary."
                ),
            }

        return await self._timed(
            "advance_sop_step",
            f"resolved={previous_step_resolved}",
            _run(),
        )

    async def log_suggestion(
        self,
        *,
        category: str,
        summary: str,
        original_details: str,
        priority: str = "normal",
    ) -> dict[str, Any]:
        async def _run() -> dict[str, Any]:
            self.state.intent = "suggestion"
            self.state.summary = summary.strip()
            await self.state.sync_call_row()

            webhook_status = "skipped"
            code = "SUG-LOCAL"
            if self.state.db is not None:
                code = await self.state.db.create_suggestion(
                    call_id=self.state.call_id,
                    language=self.state.detected_language,
                    category=category.strip() or "general",
                    summary=summary.strip(),
                    details=original_details.strip(),
                    priority=priority.strip() or "normal",
                    webhook_status="pending" if self.settings.suggestion_webhook_url else "skipped",
                )

            webhook_url = self.settings.suggestion_webhook_url.strip()
            if webhook_url:
                try:
                    async with httpx.AsyncClient(timeout=4.0) as client:
                        resp = await client.post(
                            webhook_url,
                            json={
                                "suggestion_code": code,
                                "call_id": self.state.call_id,
                                "language": self.state.detected_language,
                                "category": category,
                                "summary": summary,
                                "details": original_details,
                                "priority": priority,
                            },
                        )
                        webhook_status = f"sent:{resp.status_code}"
                except Exception as exc:
                    webhook_status = f"failed:{type(exc).__name__}"
                if self.state.db is not None and code.startswith("SUG-"):
                    await self.state.db.update_suggestion_webhook_status(code, webhook_status)

            await self.state.emit_event(
                "state.updated",
                {
                    "suggestion_code": code,
                    "category": category,
                    "summary": summary,
                    "webhook_status": webhook_status,
                },
            )
            return {
                "logged": True,
                "suggestion_code": code,
                "webhook_status": webhook_status,
                "instruction": (
                    "Thank the caller warmly, confirm their feedback was logged under "
                    f"reference {code}, and ask if they need anything else."
                ),
            }

        return await self._timed("log_suggestion", f"{category}: {summary[:60]}", _run())

    async def search_faq(self, *, query: str) -> dict[str, Any]:
        async def _run() -> dict[str, Any]:
            hits = self.sop_engine.search_faq(query)
            if not hits:
                return {
                    "found": False,
                    "message": (
                        "No matching FAQ found. Offer to connect the caller with a human agent."
                    ),
                }
            return {
                "found": True,
                "matches": hits,
                "rule": "Answer concisely in 1-2 sentences using ONLY these facts.",
            }

        return await self._timed("search_faq", query[:80], _run())

    async def transfer_to_human(
        self,
        *,
        reason: str,
        summary: str,
        target_extension: str = "",
    ) -> dict[str, Any]:
        async def _run() -> dict[str, Any]:
            target = target_extension.strip() or self.settings.sip_default_transfer_target
            self.state.intent = "human_handoff"
            self.state.handoff_triggered = True
            self.state.summary = summary.strip() or self.state.summary

            if self.state.is_sip_call:
                mode = "sip_refer"
                status = "initiated"
                error_msg = ""
                try:
                    await self.sip_transfer_fn(
                        self.state.room_name,
                        self.state.participant_identity or self.state.caller_identity,
                        target,
                    )
                except Exception as exc:
                    status = "failed"
                    error_msg = str(exc)
                    log.error("SIP REFER transfer failed: %s", exc)

                handoff_code = "HND-LOCAL"
                if self.state.db is not None:
                    handoff_code = await self.state.db.create_handoff(
                        call_id=self.state.call_id,
                        mode=mode,
                        target_extension=target,
                        reason=reason,
                        summary=self.state.summary,
                        steps_tried=self.state.completed_steps,
                        status=status,
                    )
                await self.state.sync_call_row(status=f"handoff_{status}")
                await self.state.emit_event(
                    "handoff.sip",
                    {
                        "handoff_code": handoff_code,
                        "mode": mode,
                        "target_extension": target,
                        "reason": reason,
                        "summary": self.state.summary,
                        "steps_tried": self.state.completed_steps,
                        "status": status,
                        "error": error_msg,
                    },
                )
                return {
                    "transferred": status == "initiated",
                    "mode": mode,
                    "handoff_code": handoff_code,
                    "target_extension": target,
                    "status": status,
                    "error": error_msg,
                }

            # Local WebRTC test caller -> clean simulated handoff
            handoff_code = "HND-LOCAL"
            if self.state.db is not None:
                handoff_code = await self.state.db.create_handoff(
                    call_id=self.state.call_id,
                    mode="simulated",
                    target_extension=target,
                    reason=reason,
                    summary=self.state.summary,
                    steps_tried=self.state.completed_steps,
                    status="simulated",
                )
            await self.state.sync_call_row(status="handoff_simulated")
            await self.state.emit_event(
                "handoff.simulated",
                {
                    "handoff_code": handoff_code,
                    "mode": "simulated",
                    "target_extension": target,
                    "reason": reason,
                    "summary": self.state.summary,
                    "steps_tried": self.state.completed_steps,
                    "status": "simulated",
                },
            )
            return {
                "transferred": True,
                "mode": "simulated",
                "handoff_code": handoff_code,
                "target_extension": target,
                "instruction": (
                    "Inform the caller politely that you are transferring them now with all "
                    "details and steps already checked."
                ),
            }

        return await self._timed("transfer_to_human", reason[:80], _run())


class SupportAgent(Agent):
    """LiveKit Agent subclass exposing the 6 customer-support function tools."""

    def __init__(self, logic: SupportLogic) -> None:
        super().__init__(instructions=SYSTEM_INSTRUCTIONS)
        self.logic = logic

    @function_tool()
    async def classify_intent(
        self,
        ctx: RunContext,
        intent: Literal["troubleshooting", "suggestion", "general_inquiry", "human_handoff"],
        language: str,
        summary: str,
    ) -> dict[str, Any]:
        """Classify caller intent and detected language ('ar', 'en', or 'ar-en')."""
        return await self.logic.classify_intent(intent=intent, language=language, summary=summary)

    @function_tool()
    async def find_troubleshooting_sop(
        self,
        ctx: RunContext,
        issue_description: str,
    ) -> dict[str, Any]:
        """Find the best matching troubleshooting SOP and return ONLY Step 1."""
        return await self.logic.find_troubleshooting_sop(issue_description=issue_description)

    @function_tool()
    async def advance_sop_step(
        self,
        ctx: RunContext,
        previous_step_resolved: bool,
        caller_feedback: str,
    ) -> dict[str, Any]:
        """Record step outcome and advance to the next single step, resolve, or escalate."""
        return await self.logic.advance_sop_step(
            previous_step_resolved=previous_step_resolved,
            caller_feedback=caller_feedback,
        )

    @function_tool()
    async def log_suggestion(
        self,
        ctx: RunContext,
        category: str,
        summary: str,
        original_details: str,
        priority: str = "normal",
    ) -> dict[str, Any]:
        """Log a non-bug feature suggestion or feedback into the Suggestions database."""
        return await self.logic.log_suggestion(
            category=category,
            summary=summary,
            original_details=original_details,
            priority=priority,
        )

    @function_tool()
    async def search_faq(
        self,
        ctx: RunContext,
        query: str,
    ) -> dict[str, Any]:
        """Search the local FAQ knowledge base for hours, branches, payments, or SLA."""
        return await self.logic.search_faq(query=query)

    @function_tool()
    async def transfer_to_human(
        self,
        ctx: RunContext,
        reason: str,
        summary: str,
        target_extension: str = "",
    ) -> dict[str, Any]:
        """Transfer caller to a human agent (SIP REFER for VoIP, simulated for WebRTC).

        Leave target_extension empty '' to route to the default support queue.
        """
        if self.logic.state.is_sip_call:
            await ctx.session.generate_reply(
                instructions=(
                    "Briefly tell the caller you are transferring them to a human specialist now, "
                    "in their language, in 1 short sentence."
                )
            )
        return await self.logic.transfer_to_human(
            reason=reason,
            summary=summary,
            target_extension=target_extension,
        )
