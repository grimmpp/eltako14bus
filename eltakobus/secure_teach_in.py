"""Fail-closed boundary for gateway-backed or cryptographic UTE teach-in.

The library does not implement cryptography or claim that a plain UTE frame is
authenticated.  Deployments provide a verifier (for example a gateway HSM or
an application using its own cryptographic library) and pass the resulting
proof through this explicit policy boundary.
"""

from __future__ import annotations

import inspect
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .ute import UTERequest, UTEResponseCode


class SecureTeachInError(ValueError):
    """A proof is malformed, expired, or not accepted by the verifier."""


@dataclass(frozen=True, slots=True)
class SecureTeachInProof:
    """Opaque verifier evidence for one UTE request.

    ``signature`` is deliberately opaque bytes.  The transport and library
    never attempt to interpret it as a particular cryptographic format.
    """

    algorithm: str
    key_id: str
    signature: bytes
    issued_at: float
    expires_at: float
    nonce: bytes = b""

    def __post_init__(self) -> None:
        if not self.algorithm or not isinstance(self.algorithm, str):
            raise ValueError("algorithm must be a non-empty string")
        if not self.key_id or not isinstance(self.key_id, str):
            raise ValueError("key_id must be a non-empty string")
        object.__setattr__(self, "signature", bytes(self.signature))
        object.__setattr__(self, "nonce", bytes(self.nonce))
        if not self.signature:
            raise ValueError("signature must not be empty")
        if self.expires_at <= self.issued_at:
            raise ValueError("proof expires_at must be greater than issued_at")

    def as_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "key_id": self.key_id,
            "signature": self.signature.hex(),
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "nonce": self.nonce.hex(),
        }


SecureProofVerifier = Callable[[UTERequest, SecureTeachInProof], Any]


@dataclass(frozen=True, slots=True)
class SecureTeachInAudit:
    """One decision made at the secure authorization boundary."""

    request_id: str
    key_id: Optional[str]
    algorithm: Optional[str]
    allowed: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "key_id": self.key_id,
            "algorithm": self.algorithm,
            "allowed": self.allowed,
            "reason": self.reason,
        }


class SecureTeachInPolicy:
    """Verify externally supplied proof before permitting UTE teach-in.

    Calling the policy without a proof always returns ``NOT_ACCEPTED``.  A
    verifier exception is also fail-closed and recorded as an audit decision.
    The policy can be used directly with :meth:`UTETeachInSession.respond`
    after an application has obtained proof from its gateway or crypto layer.
    """

    def __init__(
        self,
        verifier: SecureProofVerifier,
        *,
        allowed_algorithms: Optional[set[str]] = None,
        max_age: float = 30.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not callable(verifier):
            raise TypeError("verifier must be callable")
        if max_age <= 0:
            raise ValueError("max_age must be greater than zero")
        self.verifier = verifier
        self.allowed_algorithms = None if allowed_algorithms is None else frozenset(allowed_algorithms)
        self.max_age = float(max_age)
        self.clock = clock
        self._audit: list[SecureTeachInAudit] = []

    @property
    def audit(self) -> tuple[SecureTeachInAudit, ...]:
        return tuple(self._audit)

    @staticmethod
    def request_id(request: UTERequest) -> str:
        return ":".join((request.sender.hex(), request.profile.eep,
                          str(request.channel_count), request.request_type.name))

    def _record(self, request: UTERequest, proof: Optional[SecureTeachInProof],
                allowed: bool, reason: str) -> bool:
        self._audit.append(SecureTeachInAudit(
            self.request_id(request),
            None if proof is None else proof.key_id,
            None if proof is None else proof.algorithm,
            allowed,
            reason,
        ))
        return allowed

    async def authorize(self, request: UTERequest,
                        proof: Optional[SecureTeachInProof]) -> UTEResponseCode:
        if not isinstance(request, UTERequest):
            raise TypeError("request must be a UTERequest")
        if proof is None:
            self._record(request, None, False, "proof_missing")
            return UTEResponseCode.NOT_ACCEPTED
        if not isinstance(proof, SecureTeachInProof):
            self._record(request, None, False, "proof_invalid")
            return UTEResponseCode.NOT_ACCEPTED
        now = float(self.clock())
        if self.allowed_algorithms is not None and proof.algorithm not in self.allowed_algorithms:
            self._record(request, proof, False, "algorithm_not_allowed")
            return UTEResponseCode.NOT_ACCEPTED
        if proof.issued_at > now or proof.expires_at <= now or now - proof.issued_at > self.max_age:
            self._record(request, proof, False, "proof_expired_or_not_yet_valid")
            return UTEResponseCode.NOT_ACCEPTED
        try:
            result = self.verifier(request, proof)
            if inspect.isawaitable(result):
                result = await result
        except Exception:
            self._record(request, proof, False, "verifier_error")
            return UTEResponseCode.NOT_ACCEPTED
        if not result:
            self._record(request, proof, False, "verifier_rejected")
            return UTEResponseCode.NOT_ACCEPTED
        accepted = (UTEResponseCode.DELETE_ACCEPTED
                    if request.request_type.name == "DELETE"
                    else UTEResponseCode.TEACH_IN_ACCEPTED)
        self._record(request, proof, True, "verified")
        return accepted

    async def __call__(self, request: UTERequest) -> UTEResponseCode:
        """Fail-closed compatibility callback when no proof is supplied."""
        return await self.authorize(request, None)


__all__ = [
    "SecureTeachInAudit",
    "SecureTeachInError",
    "SecureTeachInPolicy",
    "SecureTeachInProof",
    "SecureProofVerifier",
]
