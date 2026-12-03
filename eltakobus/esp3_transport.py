"""Shared public contracts for native ESP3 transports.

The serial and asynchronous TCP implementations intentionally have different
execution models, but they use the same frame-level vocabulary and error type.
Keeping these definitions in one module makes the transport boundary explicit
for integrations without changing the legacy ESP2 interfaces.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .esp3_frame import ESP3Frame


class ESP3TransportError(RuntimeError):
    """A native ESP3 transport could not send or receive a frame."""


class ESP3CommandError(ESP3TransportError):
    """A common command received a non-success ESP3 return code."""

    def __init__(self, command: int, return_code: int) -> None:
        self.command = command
        self.return_code = return_code
        super().__init__(
            "ESP3 common command 0x%02X failed with return code 0x%02X"
            % (command, return_code)
        )


@runtime_checkable
class ESP3FrameTransport(Protocol):
    """Common asynchronous frame transport contract used by dispatchers."""

    @property
    def is_connected(self) -> bool: ...

    async def start(self) -> None: ...

    async def send(self, frame: ESP3Frame) -> None: ...

    async def receive(self) -> ESP3Frame: ...

    async def close(self) -> None: ...

    def request_reconnect(self) -> bool: ...


__all__ = ["ESP3CommandError", "ESP3FrameTransport", "ESP3TransportError"]
