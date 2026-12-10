"""Asynchronous ESP3-over-TCP transport.

The transport is intentionally separate from ESP3 framing and semantic packet
decoding.  It turns a TCP byte stream into :class:`ESP3Frame` objects and
implements the small ``send(frame)``/``receive()`` contract expected by
``ESP3Dispatcher``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Optional

from .const import DEFAULT_RECONNECTION_TIMEOUT
from .esp3_frame import ESP3Frame, ESP3FrameParser
from .transport_metrics import TransportMetrics


class ESP3TCPTransport:
    """Reconnectable asynchronous TCP transport for native ESP3 frames.

    ``start`` opens the connection and starts the reader.  ``send`` and
    ``receive`` can then be passed directly to :class:`ESP3Dispatcher`.
    Incoming TCP chunks may contain partial or multiple ESP3 frames; framing
    and CRC validation are handled by :class:`ESP3FrameParser`.
    """

    def __init__(
        self,
        host: str,
        port: int = 5000,
        *,
        reconnect: bool = True,
        reconnect_delay: float = 10.0,
        connect_timeout: float = 5.0,
        log: Optional[logging.Logger] = None,
        parser: Optional[ESP3FrameParser] = None,
        metrics: Optional[TransportMetrics] = None,
        receive_queue_size: int = 0,
        overflow_policy: str = "drop_newest",
        open_connection_factory: Optional[Callable[[str, int], Awaitable[Any]]] = None,
    ) -> None:
        if not isinstance(host, str) or not host:
            raise ValueError("host must be a non-empty string")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("port must be between 1 and 65535")
        reconnect_delay = (DEFAULT_RECONNECTION_TIMEOUT
                           if reconnect_delay is None else reconnect_delay)
        if reconnect_delay < 0 or connect_timeout <= 0:
            raise ValueError("reconnect_delay must be non-negative and connect_timeout positive")
        if (isinstance(receive_queue_size, bool) or
                not isinstance(receive_queue_size, int) or receive_queue_size < 0):
            raise ValueError("receive_queue_size must be a non-negative integer")
        if overflow_policy not in ("drop_newest",):
            raise ValueError("overflow_policy must be 'drop_newest'")
        self.host = host
        self.port = port
        self.reconnect = reconnect
        self.reconnect_delay = float(reconnect_delay)
        self.connect_timeout = float(connect_timeout)
        self.log = log or logging.getLogger("eltakobus.esp3_tcp")
        self.parser = parser or ESP3FrameParser()
        self.metrics = metrics
        self._open_connection = open_connection_factory or asyncio.open_connection
        self.receive_queue_size = receive_queue_size
        self.overflow_policy = overflow_policy
        self.received: asyncio.Queue[ESP3Frame] = asyncio.Queue(maxsize=receive_queue_size)
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task[None] | None = None
        self._connect_lock = asyncio.Lock()
        self._send_lock = asyncio.Lock()
        self._closed = False
        self._reconnect_requested = False
        self._terminal_error: BaseException | None = None
        self._terminal = asyncio.Event()
        self._connected = asyncio.Event()

    @property
    def is_connected(self) -> bool:
        """Whether the TCP stream is currently connected."""

        return self._connected.is_set()

    async def start(self) -> None:
        """Connect and start the background frame reader."""

        if self._closed:
            raise RuntimeError("ESP3 TCP transport is closed")
        if self._task is None:
            await self._connect()
            self._task = asyncio.create_task(self._run(), name="eltakobus-esp3-tcp")

    async def _connect(self) -> None:
        async with self._connect_lock:
            if self._writer is not None:
                return
            reader, writer = await asyncio.wait_for(
                self._open_connection(self.host, self.port), self.connect_timeout
            )
            self._reader = reader
            self._writer = writer
            self._connected.set()
            if self.metrics is not None:
                self.metrics.record_connection(True)

    async def _disconnect(self) -> None:
        was_connected = self._writer is not None
        writer, self._writer = self._writer, None
        self._reader = None
        self._connected.clear()
        if was_connected and self.metrics is not None:
            self.metrics.record_connection(False)
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, asyncio.CancelledError):
                pass

    async def _run(self) -> None:
        try:
            while not self._closed:
                try:
                    if self._reconnect_requested:
                        self._reconnect_requested = False
                        await self._disconnect()
                        if not self.reconnect:
                            self._terminal_error = ConnectionError(
                                "ESP3 TCP reconnect requested while reconnect is disabled"
                            )
                            self._terminal.set()
                            break
                        await asyncio.sleep(self.reconnect_delay)
                        continue
                    if self._reader is None:
                        await self._connect()
                    assert self._reader is not None
                    chunk = await self._reader.read(4096)
                    if not chunk:
                        raise ConnectionError("ESP3 TCP peer closed the connection")
                    for frame in self.parser.feed(chunk):
                        try:
                            self.received.put_nowait(frame)
                        except asyncio.QueueFull:
                            self.log.warning("Dropping ESP3 frame because receive queue is full")
                        if self.metrics is not None:
                            self.metrics.record_message("received")
                    for error in self.parser.pop_errors():
                        self.log.warning("Ignoring malformed ESP3 frame: %s", error)
                    if self._reconnect_requested:
                        continue
                except asyncio.CancelledError:
                    raise
                except (OSError, asyncio.TimeoutError, ConnectionError) as exc:
                    await self._disconnect()
                    if self._closed:
                        break
                    if not self.reconnect:
                        self._terminal_error = exc
                        self._terminal.set()
                        break
                    self.log.warning("ESP3 TCP connection lost: %s", exc)
                    if self.metrics is not None:
                        self.metrics.record_reconnect_failure()
                    await asyncio.sleep(self.reconnect_delay)
        except asyncio.CancelledError:
            raise
        finally:
            await self._disconnect()

    async def send(self, frame: ESP3Frame) -> None:
        """Serialize and send one ESP3 frame."""

        if not isinstance(frame, ESP3Frame):
            raise TypeError("frame must be an ESP3Frame")
        await self.start()
        async with self._send_lock:
            writer = self._writer
            if writer is None:
                raise ConnectionError("ESP3 TCP transport is not connected")
            try:
                writer.write(frame.to_bytes())
                await writer.drain()
            except (OSError, ConnectionError):
                await self._disconnect()
                raise
            if self.metrics is not None:
                self.metrics.record_message("sent")

    async def receive(self) -> ESP3Frame:
        """Wait for the next valid ESP3 frame or a terminal transport error."""

        await self.start()
        if not self.received.empty():
            return self.received.get_nowait()
        if self._terminal.is_set():
            assert self._terminal_error is not None
            raise self._terminal_error
        frame_task = asyncio.create_task(self.received.get())
        terminal_task = asyncio.create_task(self._terminal.wait())
        try:
            done, _ = await asyncio.wait(
                (frame_task, terminal_task), return_when=asyncio.FIRST_COMPLETED
            )
            if frame_task in done:
                return frame_task.result()
            if not self.received.empty():
                return self.received.get_nowait()
            assert self._terminal_error is not None
            raise self._terminal_error
        finally:
            for task in (frame_task, terminal_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(frame_task, terminal_task, return_exceptions=True)

    async def close(self) -> None:
        """Stop the reader and close the TCP stream."""

        self._closed = True
        self._terminal_error = ConnectionError("ESP3 TCP transport was closed")
        self._terminal.set()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        else:
            await self._disconnect()

    def request_reconnect(self) -> bool:
        """Request a reconnect without awaiting or joining the reader task.

        The reader loop owns reconnect sequencing.  Closing the current writer
        wakes a pending read; the loop then performs the normal disconnect and
        reconnect path.  This method is safe to call from callbacks running on
        the transport's event loop.
        """
        if self._closed:
            return False
        self._reconnect_requested = True
        writer = self._writer
        if writer is not None:
            writer.close()
        return True

    async def __aenter__(self) -> "ESP3TCPTransport":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        await self.close()


__all__ = ["ESP3TCPTransport"]
