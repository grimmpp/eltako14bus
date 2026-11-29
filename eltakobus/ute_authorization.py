"""Fail-closed authorization helpers for UTE teach-in sessions.

This module evaluates policy only.  It never sends a response, enrolls a
device, or changes a registry.  Applications can pass
``UTEAuthorizationPolicy`` directly to ``UTETeachInSession.process_once``.
"""

from __future__ import annotations

import inspect
import json
import os
import tempfile
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

from .ute import UTERequest, UTEResponseCode


@dataclass(frozen=True, slots=True)
class UTEAuthorizationAudit:
    """One immutable, JSON-serializable authorization decision."""

    request_id: str
    sender: str
    eep: str
    channel_count: int
    request_type: str
    decision: Optional[str]
    allowed: bool
    reason: str
    installation_scope: Optional[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "sender": self.sender,
            "eep": self.eep,
            "channel_count": self.channel_count,
            "request_type": self.request_type,
            "decision": self.decision,
            "allowed": self.allowed,
            "reason": self.reason,
            "installation_scope": self.installation_scope,
        }


AuthorizationCallback = Callable[[UTERequest, Optional[str]], Any]


def _senders(values: Optional[Iterable[bytes]]) -> Optional[frozenset[bytes]]:
    if values is None:
        return None
    result = set()
    for value in values:
        try:
            normalized = bytes(value)
        except (TypeError, ValueError) as exc:
            raise TypeError("allowed_senders must contain bytes-like values") from exc
        if len(normalized) != 4:
            raise ValueError("allowed_senders entries must contain four bytes")
        result.add(normalized)
    return frozenset(result)


class UTEAuthorizationPolicy:
    """Bounded, fail-closed UTE authorization with replay protection.

    Empty allow-lists are valid and deny every request.  If ``authorizer`` is
    supplied it runs only after the structural allow-list checks and may return
    a response code, ``None`` (ignore), or ``False`` (deny).  It may be sync or
    async; the session supplies its normal decision timeout.
    """

    def __init__(
        self,
        *,
        allowed_senders: Optional[Iterable[bytes]] = None,
        allowed_manufacturers: Optional[Iterable[int]] = None,
        allowed_eeps: Optional[Iterable[str]] = None,
        allowed_channels: Optional[Iterable[int]] = None,
        installation_scope: Optional[str] = None,
        authorizer: Optional[AuthorizationCallback] = None,
        replay_window: float = 30.0,
        max_replay_entries: int = 256,
    ) -> None:
        if replay_window <= 0:
            raise ValueError("replay_window must be greater than zero")
        if isinstance(max_replay_entries, bool) or max_replay_entries <= 0:
            raise ValueError("max_replay_entries must be greater than zero")
        if installation_scope is not None and not isinstance(installation_scope, str):
            raise TypeError("installation_scope must be a string or None")
        if authorizer is not None and not callable(authorizer):
            raise TypeError("authorizer must be callable")
        self.allowed_senders = _senders(allowed_senders)
        self.allowed_manufacturers = None if allowed_manufacturers is None else frozenset(allowed_manufacturers)
        self.allowed_eeps = None if allowed_eeps is None else frozenset(str(value).upper() for value in allowed_eeps)
        self.allowed_channels = None if allowed_channels is None else frozenset(allowed_channels)
        self.installation_scope = installation_scope
        self.authorizer = authorizer
        self.replay_window = float(replay_window)
        self.max_replay_entries = max_replay_entries
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._audit: list[UTEAuthorizationAudit] = []

    @property
    def audit(self) -> tuple[UTEAuthorizationAudit, ...]:
        """Return audit records without allowing callers to mutate history."""

        return tuple(self._audit)

    def audit_dicts(self) -> list[dict[str, Any]]:
        return [entry.as_dict() for entry in self._audit]

    def save_audit(self, path: str | os.PathLike[str]) -> None:
        """Atomically persist the current audit trail as versioned JSON."""

        target = os.fspath(path)
        parent = os.path.dirname(target) or "."
        os.makedirs(parent, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=os.path.basename(target) + ".", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                json.dump({"schema_version": 1, "records": self.audit_dicts()}, output, indent=2, sort_keys=True)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, target)
        except Exception:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise

    @staticmethod
    def request_id(request: UTERequest) -> str:
        """Return a stable identifier for replay detection and audit logs."""

        return ":".join((
            request.sender.hex(), request.profile.eep,
            str(request.profile.manufacturer), str(request.channel_count),
            str(int(request.communication)), str(int(request.request_type)),
            str(request.status), str(request.response_expected),
        ))

    def _record(self, request: UTERequest, request_id: str, decision: Any, allowed: bool, reason: str) -> Any:
        selected = None if decision is None else UTEResponseCode(decision)
        self._audit.append(UTEAuthorizationAudit(
            request_id=request_id, sender=request.sender.hex(), eep=request.profile.eep,
            channel_count=request.channel_count, request_type=request.request_type.name,
            decision=None if selected is None else selected.name, allowed=allowed,
            reason=reason, installation_scope=self.installation_scope,
        ))
        return decision

    async def __call__(self, request: UTERequest) -> Any:
        """Evaluate one request for use as a session policy callback."""

        if not isinstance(request, UTERequest):
            raise TypeError("request must be a UTERequest")
        now = time.monotonic()
        request_id = self.request_id(request)
        expired = [key for key, timestamp in self._seen.items() if now - timestamp >= self.replay_window]
        for key in expired:
            self._seen.pop(key, None)
        if request_id in self._seen:
            return self._record(request, request_id, UTEResponseCode.NOT_ACCEPTED, False, "replay")
        self._seen[request_id] = now
        while len(self._seen) > self.max_replay_entries:
            self._seen.popitem(last=False)

        if self.allowed_senders is not None and request.sender not in self.allowed_senders:
            return self._record(request, request_id, UTEResponseCode.NOT_ACCEPTED, False, "sender_not_allowed")
        if self.allowed_manufacturers is not None and request.profile.manufacturer not in self.allowed_manufacturers:
            return self._record(request, request_id, UTEResponseCode.NOT_ACCEPTED, False, "manufacturer_not_allowed")
        if self.allowed_eeps is not None and request.profile.eep.upper() not in self.allowed_eeps:
            return self._record(request, request_id, UTEResponseCode.EEP_NOT_SUPPORTED, False, "eep_not_allowed")
        if self.allowed_channels is not None and request.channel_count not in self.allowed_channels:
            return self._record(request, request_id, UTEResponseCode.NOT_ACCEPTED, False, "channel_not_allowed")
        if self.authorizer is None:
            return self._record(request, request_id, None, False, "no_authorizer")
        try:
            result = self.authorizer(request, self.installation_scope)
        except Exception:
            self._record(request, request_id, None, False, "authorizer_error")
            raise
        if inspect.isawaitable(result):
            try:
                result = await result
            except Exception:
                self._record(request, request_id, None, False, "authorizer_error")
                raise
        if result is None:
            return self._record(request, request_id, None, False, "ignored")
        if result is False:
            result = UTEResponseCode.NOT_ACCEPTED
        try:
            selected = UTEResponseCode(result)
        except (TypeError, ValueError) as exc:
            self._record(request, request_id, None, False, "invalid_authorizer_decision")
            raise ValueError("authorizer must return a UTEResponseCode, False, or None") from exc
        return self._record(request, request_id, selected, selected in (UTEResponseCode.TEACH_IN_ACCEPTED, UTEResponseCode.DELETE_ACCEPTED), "authorized" if selected in (UTEResponseCode.TEACH_IN_ACCEPTED, UTEResponseCode.DELETE_ACCEPTED) else "rejected")


__all__ = ["AuthorizationCallback", "UTEAuthorizationAudit", "UTEAuthorizationPolicy"]
