"""Typed Tool Registry with Pydantic input/output schemas, risk tiers, timeouts, retries, and DB audit logging."""
import asyncio
from dataclasses import dataclass
import time
from typing import Any, Callable, Type

from pydantic import BaseModel, Field

from .models import ToolExecution


class ToolPermissionError(PermissionError):
    pass


class ToolExecutionError(RuntimeError):
    pass


class EmptyToolInput(BaseModel):
    pass


class ScheduleRemindersInput(BaseModel):
    mode: str = Field(pattern="^(deadline|verification|skip)$")


class PrepareEmailInput(BaseModel):
    mode: str = Field(pattern="^(application|clarification|skip)$")


class NotificationInput(BaseModel):
    priority: str = Field(default="normal", pattern="^(high|normal|low)$")


class MoveFileInput(BaseModel):
    bucket: str = Field(pattern="^(eligible|needs_verification|not_eligible|failed|duplicates)$")


class SendExternalEmailInput(BaseModel):
    draft_id: int


class GenericToolOutput(BaseModel):
    status: str = "ok"
    summary: str = ""
    data: dict[str, Any] = {}


@dataclass
class ToolSpec:
    name: str
    description: str
    risk_tier: str  # READ_ONLY | SAFE_LOCAL_WRITE | EXTERNAL_REQUIRES_APPROVAL
    requires_approval: bool
    input_model: Type[BaseModel]
    output_model: Type[BaseModel]
    timeout_seconds: float
    max_retries: int
    handler: Callable[..., Any]

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": f"[{self.risk_tier}] {self.description}",
                "parameters": self.input_model.model_json_schema(),
            },
        }


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def list_specs(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def to_openai_tools(self, allow_external: bool = False) -> list[dict[str, Any]]:
        return [
            spec.to_openai_schema()
            for spec in self._tools.values()
            if allow_external or spec.risk_tier != "EXTERNAL_REQUIRES_APPROVAL"
        ]

    async def execute(
        self,
        name: str,
        raw_args: dict[str, Any] | None = None,
        *,
        context: dict[str, Any] | None = None,
        db=None,
        execution_id: int | None = None,
        authorized_external: bool = False,
    ) -> dict[str, Any]:
        spec = self.get(name)
        if not spec:
            if db is not None and execution_id is not None:
                db.add(
                    ToolExecution(
                        execution_id=execution_id,
                        tool_name=name,
                        risk_tier="UNKNOWN",
                        status="blocked",
                        input_payload=raw_args or {},
                        error_message=f"Unknown tool '{name}' rejected by registry.",
                    )
                )
                db.commit()
            raise ToolPermissionError(f"Unknown tool '{name}' rejected.")

        if (spec.requires_approval or spec.risk_tier == "EXTERNAL_REQUIRES_APPROVAL") and not authorized_external:
            msg = f"Tool '{name}' ({spec.risk_tier}) requires explicit human approval."
            if db is not None and execution_id is not None:
                db.add(
                    ToolExecution(
                        execution_id=execution_id,
                        tool_name=name,
                        risk_tier=spec.risk_tier,
                        status="blocked",
                        input_payload=raw_args or {},
                        error_message=msg,
                    )
                )
                db.commit()
            raise ToolPermissionError(msg)

        validated_in = spec.input_model.model_validate(raw_args or {})
        last_exc: Exception | None = None
        for attempt in range(1, spec.max_retries + 2):
            t0 = time.perf_counter()
            try:
                maybe_coro = spec.handler(validated_in, context or {})
                if asyncio.iscoroutine(maybe_coro):
                    raw_out = await asyncio.wait_for(maybe_coro, timeout=spec.timeout_seconds)
                else:
                    raw_out = maybe_coro
                validated_out = spec.output_model.model_validate(raw_out).model_dump()
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                if db is not None and execution_id is not None:
                    db.add(
                        ToolExecution(
                            execution_id=execution_id,
                            tool_name=name,
                            risk_tier=spec.risk_tier,
                            status=validated_out["status"],
                            attempt=attempt,
                            input_payload=validated_in.model_dump(),
                            output_payload=validated_out,
                            duration_ms=elapsed_ms,
                        )
                    )
                    db.commit()
                return {**validated_out, "duration_ms": elapsed_ms, "risk_tier": spec.risk_tier}
            except Exception as exc:
                last_exc = exc
                if db is not None:
                    db.rollback()
                if attempt <= spec.max_retries:
                    await asyncio.sleep(0.05 * attempt)
                    continue
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                if db is not None and execution_id is not None:
                    db.add(
                        ToolExecution(
                            execution_id=execution_id,
                            tool_name=name,
                            risk_tier=spec.risk_tier,
                            status="failed",
                            attempt=attempt,
                            input_payload=validated_in.model_dump(),
                            error_message=str(exc),
                            duration_ms=elapsed_ms,
                        )
                    )
                    db.commit()
        raise ToolExecutionError(f"Tool '{name}' failed after {spec.max_retries + 1} attempt(s): {last_exc}")


def build_default_registry(handlers: dict[str, Callable[..., Any]] | None = None) -> ToolRegistry:
    h = handlers or {}
    noop = lambda inp, ctx: {"status": "ok", "summary": "Dry-run", "data": {}}
    registry = ToolRegistry()
    specs = [
        ToolSpec(
            name="lookup_student_memory",
            description="Recall student profile, preferences, skill gaps, and prior company history.",
            risk_tier="READ_ONLY",
            requires_approval=False,
            input_model=EmptyToolInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=0,
            handler=h.get("lookup_student_memory", noop),
        ),
        ToolSpec(
            name="evaluate_eligibility",
            description="Deterministically compare job criteria against student profile and memory.",
            risk_tier="READ_ONLY",
            requires_approval=False,
            input_model=EmptyToolInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=0,
            handler=h.get("evaluate_eligibility", noop),
        ),
        ToolSpec(
            name="upsert_opportunity_tracker",
            description="Create or deduplicate/update the canonical opportunity record in SQLite.",
            risk_tier="SAFE_LOCAL_WRITE",
            requires_approval=False,
            input_model=EmptyToolInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=1,
            handler=h.get("upsert_opportunity_tracker", noop),
        ),
        ToolSpec(
            name="sync_tracker_sheet",
            description="Regenerate placement_tracker.csv from canonical database records.",
            risk_tier="SAFE_LOCAL_WRITE",
            requires_approval=False,
            input_model=EmptyToolInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=1,
            handler=h.get("sync_tracker_sheet", noop),
        ),
        ToolSpec(
            name="create_calendar_event",
            description="Write an RFC 5545 .ics event file on disk when a confirmed deadline exists.",
            risk_tier="SAFE_LOCAL_WRITE",
            requires_approval=False,
            input_model=EmptyToolInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=1,
            handler=h.get("create_calendar_event", noop),
        ),
        ToolSpec(
            name="schedule_reminders",
            description="Create persistent deadline or verification reminders.",
            risk_tier="SAFE_LOCAL_WRITE",
            requires_approval=False,
            input_model=ScheduleRemindersInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=1,
            handler=h.get("schedule_reminders", noop),
        ),
        ToolSpec(
            name="prepare_email_draft",
            description="Prepare an approval-gated application or clarification email draft.",
            risk_tier="SAFE_LOCAL_WRITE",
            requires_approval=False,
            input_model=PrepareEmailInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=1,
            handler=h.get("prepare_email_draft", noop),
        ),
        ToolSpec(
            name="dispatch_student_notification",
            description="Persist an in-app notification and write to outbox/webhook.",
            risk_tier="SAFE_LOCAL_WRITE",
            requires_approval=False,
            input_model=NotificationInput,
            output_model=GenericToolOutput,
            timeout_seconds=10.0,
            max_retries=1,
            handler=h.get("dispatch_student_notification", noop),
        ),
        ToolSpec(
            name="route_and_move_file",
            description="Safely move an inbox document into the routed archive folder.",
            risk_tier="SAFE_LOCAL_WRITE",
            requires_approval=False,
            input_model=MoveFileInput,
            output_model=GenericToolOutput,
            timeout_seconds=5.0,
            max_retries=1,
            handler=h.get("route_and_move_file", noop),
        ),
        ToolSpec(
            name="send_external_email",
            description="Dispatch an outbound email externally. Blocked without explicit human approval.",
            risk_tier="EXTERNAL_REQUIRES_APPROVAL",
            requires_approval=True,
            input_model=SendExternalEmailInput,
            output_model=GenericToolOutput,
            timeout_seconds=15.0,
            max_retries=0,
            handler=h.get("send_external_email", noop),
        ),
    ]
    for s in specs:
        registry.register(s)
    return registry
