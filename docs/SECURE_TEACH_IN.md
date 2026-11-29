# Secure teach-in boundary

Plain UTE is not cryptographic authentication. `eltakobus.secure_teach_in`
therefore does not implement a home-grown signature scheme. It defines the
explicit boundary where an application or gateway verifier supplies opaque
proof evidence.

```python
from eltakobus.secure_teach_in import SecureTeachInPolicy, SecureTeachInProof

policy = SecureTeachInPolicy(
    gateway.verify_ute_proof,
    allowed_algorithms={"gateway-ed25519"},
    max_age=30,
)
proof = SecureTeachInProof(
    algorithm="gateway-ed25519",
    key_id="installation-key-1",
    signature=signature_bytes,
    issued_at=issued_at,
    expires_at=expires_at,
)
decision = await policy.authorize(request, proof)
result = await session.respond(request, decision)
```

The policy fails closed when proof is missing, expired, uses an unapproved
algorithm, or the external verifier fails. It records immutable audit entries
but does not enroll devices, persist keys, or perform cryptographic operations.
The verifier must bind the proof to the complete UTE request and installation
scope; otherwise a valid proof could be replayed for another request.
