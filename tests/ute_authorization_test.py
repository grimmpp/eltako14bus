"""Tests for bounded, fail-closed UTE authorization."""

import asyncio
import json
import tempfile
import unittest

import eltakobus
from eltakobus.teach_in_session import UTESessionStatus, UTETeachInSession
from eltakobus.ute import UTEResponseCode
from eltakobus.ute_authorization import UTEAuthorizationPolicy
from eltakobus.secure_teach_in import SecureTeachInPolicy, SecureTeachInProof
from tests.teach_in_session_test import FakeTransport, GATEWAY, query


class TestUTEAuthorizationPolicy(unittest.TestCase):
    def test_secure_policy_requires_external_proof_and_audits_decision(self):
        async def scenario():
            policy = SecureTeachInPolicy(
                lambda request, proof: proof.key_id == "gateway-key",
                allowed_algorithms={"gateway-ed25519"},
                clock=lambda: 100.0,
            )
            request = query()
            parsed = request
            # ``query`` is the test telegram; the session helper exposes the
            # parsed request through the same UTE model used by production.
            from eltakobus.ute import UTERequest
            ute_request = UTERequest.from_telegram(parsed)
            denied = await policy(ute_request)
            proof = SecureTeachInProof("gateway-ed25519", "gateway-key", b"sig", 99.0, 110.0)
            accepted = await policy.authorize(ute_request, proof)
            return policy, denied, accepted

        policy, denied, accepted = asyncio.run(scenario())
        self.assertEqual(UTEResponseCode.NOT_ACCEPTED, denied)
        self.assertEqual(UTEResponseCode.TEACH_IN_ACCEPTED, accepted)
        self.assertEqual(["proof_missing", "verified"],
                         [entry.reason for entry in policy.audit])

    def test_allow_lists_and_scope_are_audited(self):
        async def scenario():
            transport = FakeTransport()
            policy = UTEAuthorizationPolicy(
                allowed_senders=[bytes.fromhex("0582f709")],
                allowed_manufacturers=[0x046],
                allowed_eeps=["D2-01-0E"],
                allowed_channels=[1],
                installation_scope="test-installation",
                authorizer=lambda request, scope: UTEResponseCode.TEACH_IN_ACCEPTED,
            )
            await transport.received.put(query())
            session = UTETeachInSession(transport, local_sender=GATEWAY)
            result = await session.process_once(policy=policy, timeout=0.1)
            return result, policy

        result, policy = asyncio.run(scenario())
        self.assertEqual(UTESessionStatus.RESPONSE_SENT, result.status)
        self.assertEqual("authorized", policy.audit[0].reason)
        self.assertEqual("test-installation", policy.audit[0].installation_scope)
        self.assertEqual(policy.audit[0].as_dict(), policy.audit_dicts()[0])

    def test_duplicate_request_is_rejected_without_second_acceptance(self):
        async def scenario():
            transport = FakeTransport()
            calls = []

            def authorize(request, scope):
                calls.append(request.sender)
                return UTEResponseCode.TEACH_IN_ACCEPTED

            policy = UTEAuthorizationPolicy(authorizer=authorize)
            session = UTETeachInSession(transport, local_sender=GATEWAY)
            await transport.received.put(query())
            first = await session.process_once(policy=policy, timeout=0.1)
            await transport.received.put(query())
            second = await session.process_once(policy=policy, timeout=0.1)
            return first, second, calls, policy

        first, second, calls, policy = asyncio.run(scenario())
        self.assertEqual(UTESessionStatus.RESPONSE_SENT, first.status)
        self.assertEqual(UTEResponseCode.NOT_ACCEPTED, second.decision)
        self.assertEqual(1, len(calls))
        self.assertEqual("replay", policy.audit[-1].reason)

    def test_no_authorizer_and_unknown_eep_fail_closed(self):
        async def scenario():
            transport = FakeTransport()
            policy = UTEAuthorizationPolicy(allowed_eeps=["A5-02-05"])
            session = UTETeachInSession(transport, local_sender=GATEWAY)
            await transport.received.put(query())
            result = await session.process_once(policy=policy, timeout=0.1)
            return result, policy

        result, policy = asyncio.run(scenario())
        self.assertEqual(UTEResponseCode.EEP_NOT_SUPPORTED, result.decision)
        self.assertEqual("eep_not_allowed", policy.audit[0].reason)

    def test_authorizer_failure_is_audited_and_does_not_send(self):
        async def scenario():
            transport = FakeTransport()
            policy = UTEAuthorizationPolicy(
                authorizer=lambda request, scope: (_ for _ in ()).throw(RuntimeError("blocked")),
            )
            session = UTETeachInSession(transport, local_sender=GATEWAY)
            await transport.received.put(query())
            with self.assertRaises(RuntimeError):
                await session.process_once(policy=policy, timeout=0.1)
            return transport, policy

        transport, policy = asyncio.run(scenario())
        self.assertEqual([], transport.sent)
        self.assertEqual("authorizer_error", policy.audit[0].reason)

    def test_policy_is_exported_from_package(self):
        self.assertIs(UTEAuthorizationPolicy, eltakobus.UTEAuthorizationPolicy)

    def test_audit_persistence_is_versioned_and_atomic(self):
        policy = UTEAuthorizationPolicy()
        with tempfile.TemporaryDirectory() as directory:
            path = directory + "/audit.json"
            policy.save_audit(path)
            with open(path, encoding="utf-8") as source:
                document = json.load(source)
        self.assertEqual(1, document["schema_version"])
        self.assertEqual([], document["records"])


if __name__ == "__main__":
    unittest.main()
