"""Offline UTE authorization example; no hardware or optional dependency needed."""

import asyncio

from eltakobus.radio import RadioTelegram
from eltakobus.teach_in_session import UTETeachInSession
from eltakobus.ute import UTEResponseCode
from eltakobus.ute_authorization import UTEAuthorizationPolicy


SENDER = bytes.fromhex("0582f709")
GATEWAY = bytes.fromhex("ffdec801")


class OfflineTransport:
    def __init__(self):
        self.received = asyncio.Queue()
        self.sent = []

    async def send(self, message):
        self.sent.append(message)


def query():
    return RadioTelegram(
        0xD4,
        bytes((0x00, 1, 0x46, 0, 0x0E, 1, 0xD2)),
        SENDER,
        0,
    )


async def main():
    transport = OfflineTransport()
    policy = UTEAuthorizationPolicy(
        allowed_senders=[SENDER],
        allowed_manufacturers=[0x046],
        allowed_eeps=["D2-01-0E"],
        allowed_channels=[1],
        installation_scope="offline-demo",
        authorizer=lambda request, scope: UTEResponseCode.TEACH_IN_ACCEPTED,
    )
    session = UTETeachInSession(transport, local_sender=GATEWAY)

    await transport.received.put(query())
    first = await session.process_once(policy=policy, timeout=0.1)
    await transport.received.put(query())
    replay = await session.process_once(policy=policy, timeout=0.1)

    print("first:", first.status.value, first.decision.name)
    print("replay:", replay.status.value, replay.decision.name)
    print("sent responses:", len(transport.sent))
    print("audit:", policy.audit_dicts())


if __name__ == "__main__":
    asyncio.run(main())
