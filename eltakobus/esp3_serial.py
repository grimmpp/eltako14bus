"""Native ESP3 serial and TCP gateway interfaces.

These interfaces intentionally expose the small, thread based bus contract used by
existing ESP2 integrations while keeping framing, packet decoding and ESP2
conversion in :mod:`eltakobus`.  No ``enocean`` packet objects are involved.
"""

from __future__ import annotations

import asyncio
import logging
import queue
import socket
import threading
import time
from typing import Callable

from .const import DEFAULT_RECONNECTION_TIMEOUT
from .esp3 import ESP3MessageAdapter
from .esp3_frame import ESP3Frame, ESP3FrameParser, ESP3PacketType
from .esp3_packet import ESP3Response, decode_esp3_packet
from .esp3_transport import ESP3CommandError, ESP3TransportError
from .message import ESP2Message, VLDMessage
from .transport_metrics import TransportMetrics


class _ESP3ThreadTransport:
    def __init__(
        self,
        *,
        callback: Callable | None = None,
        logger: logging.Logger | None = None,
        auto_reconnect: bool = True,
        reconnection_timeout: float = 10.0,
        esp2_translation_enabled: bool = True,
        receive_queue_size: int = 0,
        raw_queue_size: int | None = None,
        packet_queue_size: int | None = None,
        response_queue_size: int = 0,
        transmit_queue_size: int = 0,
        metrics: TransportMetrics | None = None,
    ) -> None:
        reconnection_timeout = (DEFAULT_RECONNECTION_TIMEOUT
                                if reconnection_timeout is None else reconnection_timeout)
        if reconnection_timeout < 0:
            raise ValueError("reconnection_timeout must be non-negative")
        if receive_queue_size < 0:
            raise ValueError("receive_queue_size must be non-negative")
        for name, value in (("raw_queue_size", raw_queue_size),
                            ("packet_queue_size", packet_queue_size),
                            ("response_queue_size", response_queue_size),
                            ("transmit_queue_size", transmit_queue_size)):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 0
            ):
                raise ValueError(f"{name} must be a non-negative integer")
        self._callback = callback
        self.metrics = metrics
        self.log = logger or logging.getLogger("eltakobus.esp3_transport")
        self._auto_reconnect = auto_reconnect
        self._reconnection_timeout = float(reconnection_timeout)
        self.esp2_translation_enabled = esp2_translation_enabled
        self._stop_flag = threading.Event()
        self._reconnect_flag = threading.Event()
        self.is_serial_connected = threading.Event()
        self.status_changed_handler = None
        self.receive = queue.Queue(
            maxsize=packet_queue_size if packet_queue_size is not None else receive_queue_size
        )
        self.received_packets = queue.Queue(
            maxsize=raw_queue_size if raw_queue_size is not None else receive_queue_size
        )
        self.transmit_queue_size = transmit_queue_size
        self._transmit: queue.Queue[ESP3Frame] = queue.Queue(maxsize=transmit_queue_size)
        self._parser = ESP3FrameParser()
        self._adapter = ESP3MessageAdapter(logger=self.log)
        self._thread: threading.Thread | None = None
        self.daemon = True
        self._io = None
        self._write_lock = threading.Lock()
        self._response_queue: queue.Queue[ESP3Response] = queue.Queue(maxsize=response_queue_size)
        self._command_lock = asyncio.Lock()
        self._base_id: bytes | None = None

    @property
    def base_id(self) -> bytes | None:
        return self._base_id

    @property
    def async_base_id(self):
        async def read():
            if self._base_id is None:
                await self.send_base_id_request()
            return self._base_id
        return read()

    def set_callback(self, callback):
        self._callback = callback

    def set_status_changed_handler(self, handler) -> None:
        self.status_changed_handler = handler
        self._fire_status_change_handler(self.is_active())

    def _fire_status_change_handler(self, connected: bool) -> None:
        try:
            if self.status_changed_handler:
                self.status_changed_handler(connected)
        except Exception:
            self.log.exception("ESP3 status callback failed")

    def is_active(self) -> bool:
        return not self._stop_flag.is_set() and self.is_serial_connected.is_set()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_flag.clear()
        self._thread = threading.Thread(target=self.run, name="eltakobus-esp3", daemon=self.daemon)
        self._thread.start()

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)

    def stop(self) -> None:
        self._stop_flag.set()
        self._close_io()

    def close(self) -> None:
        self.stop()
        self.join(2.0)

    def reconnect(self) -> None:
        self._reconnect_flag.set()
        self._close_io()

    def request_reconnect(self) -> bool:
        if self._stop_flag.is_set():
            return False
        self.reconnect()
        return True

    async def send(self, message) -> bool:
        if isinstance(message, ESP3Frame):
            frame = message
        elif isinstance(message, VLDMessage):
            frame = message.to_esp3_frame()
        elif isinstance(message, ESP2Message):
            frame = self._adapter.convert_esp2_to_esp3_frame(message)
            if frame is None:
                raise ValueError("ESP3 transport cannot encode this ESP2 message")
        else:
            raise TypeError("ESP3 transport accepts ESP3Frame or ESP2/VLD messages")
        if self._thread is None or not self._thread.is_alive():
            self.start()
        try:
            self._transmit.put_nowait(frame)
        except queue.Full as exc:
            if self.metrics is not None:
                self.metrics.record_message("dropped")
            raise BufferError(
                "ESP3 transmit queue is full (limit %d); apply backpressure or increase "
                "transmit_queue_size" % self.transmit_queue_size
            ) from exc
        if self.metrics is not None:
            self.metrics.record_message("sent")
        return True

    async def send_common_command(self, command: int, data: bytes = b"", timeout: float = 1.0):
        if isinstance(command, bool) or not isinstance(command, int) or not 0 <= command <= 0xFF:
            raise ValueError(f"ESP3 common command must be an integer in range 0..255: {command!r}")
        if timeout <= 0:
            raise ValueError("ESP3 common command timeout must be positive")
        frame = ESP3Frame(ESP3PacketType.COMMON_COMMAND, bytes((command,)) + bytes(data))
        async with self._command_lock:
            while True:
                try:
                    self._response_queue.get_nowait()
                except queue.Empty:
                    break
            await self.send(frame)
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("ESP3 common command 0x%02X timed out" % command)
                try:
                    response = self._response_queue.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(min(remaining, 0.01))
                    continue
                if not response.successful:
                    raise ESP3CommandError(command, response.return_code)
                return response

    async def send_base_id_request(self):
        response = await self.send_common_command(0x08)
        if len(response.data) != 4:
            raise ESP3TransportError("ESP3 base-id response has invalid payload length")
        self._base_id = bytes(response.data)
        return self._base_id

    async def send_version_request(self):
        return await self.send_common_command(0x03)

    async def send_repeater_mode_request(self):
        return await self.send_common_command(0x05)

    async def send_repeater_mode(self, mode: int):
        if isinstance(mode, bool) or not isinstance(mode, int) or not 0 <= mode <= 2:
            raise ValueError("ESP3 repeater mode must be 0, 1 or 2")
        return await self.send_common_command(0x06, bytes((mode,)))

    def _handle_frame(self, frame: ESP3Frame) -> None:
        try:
            packet = decode_esp3_packet(frame)
        except Exception as exc:
            self.log.warning("Ignoring malformed ESP3 packet: %s", exc)
            return
        if self.metrics is not None:
            self.metrics.record_message("received")
        try:
            self.received_packets.put_nowait(packet)
        except queue.Full:
            self.log.warning("Dropping raw ESP3 packet because packet queue is full")
        if isinstance(packet, ESP3Response):
            try:
                self._response_queue.put_nowait(packet)
            except queue.Full:
                self.log.error("Dropping ESP3 response because response queue is full")
        message = packet
        if self.esp2_translation_enabled:
            message = self._adapter.convert_esp3_to_esp2(packet)
        if message is None:
            return
        if self._callback is None:
            try:
                self.receive.put_nowait(message)
            except queue.Full:
                self.log.warning("Dropping ESP3 message because receive queue is full")
            return
        try:
            self._callback(message)
        except Exception:
            self.log.exception("ESP3 receive callback failed")

    def _close_io(self):
        io = self._io
        self._io = None
        if io is not None:
            try:
                io.close()
            except Exception:
                self.log.debug("Error while closing ESP3 transport", exc_info=True)

    def _open_io(self):
        raise NotImplementedError

    def _read(self) -> bytes:
        raise NotImplementedError

    def _write(self, data: bytes) -> None:
        raise NotImplementedError

    def run(self):
        self._fire_status_change_handler(False)
        while not self._stop_flag.is_set():
            try:
                if self._reconnect_flag.is_set():
                    self._reconnect_flag.clear()
                    self._close_io()
                    if not self._auto_reconnect:
                        break
                    self._stop_flag.wait(self._reconnection_timeout)
                    continue
                if self._io is None:
                    self._open_io()
                    self.is_serial_connected.set()
                    if self.metrics is not None:
                        self.metrics.record_connection(True)
                    self._fire_status_change_handler(True)
                while True:
                    try:
                        frame = self._transmit.get_nowait()
                    except queue.Empty:
                        break
                    self._write(frame.to_bytes())
                data = self._read()
                if data:
                    for frame in self._parser.feed(data):
                        self._handle_frame(frame)
                    for error in self._parser.pop_errors():
                        self.log.warning("Discarded malformed ESP3 frame: %s", error)
                else:
                    self._stop_flag.wait(0.01)
            except (OSError, IOError, EOFError, ESP3TransportError) as exc:
                self.is_serial_connected.clear()
                if self.metrics is not None:
                    self.metrics.record_connection(False, reason=str(exc))
                self._fire_status_change_handler(False)
                self._close_io()
                if not self._auto_reconnect:
                    break
                self.log.warning("ESP3 connection lost: %s", exc)
                self._stop_flag.wait(self._reconnection_timeout)
        self.is_serial_connected.clear()
        if self.metrics is not None:
            self.metrics.record_connection(False, reason="stopped")
        self._close_io()
        self._fire_status_change_handler(False)


class ESP3SerialInterface(_ESP3ThreadTransport):
    """Reconnectable ESP3-over-serial interface."""

    def __init__(self, filename: str, *, baud_rate: int = 57600, **kwargs):
        super().__init__(**kwargs)
        self.filename = filename
        self.baud_rate = baud_rate

    def _open_io(self):
        try:
            import serial
        except ImportError as exc:
            raise ESP3TransportError("ESP3 serial support requires pyserial") from exc
        self._io = serial.serial_for_url(
            self.filename, self.baud_rate, timeout=0.1, write_timeout=0.1
        )

    def _read(self) -> bytes:
        return self._io.read_all()

    def _write(self, data: bytes) -> None:
        with self._write_lock:
            self._io.write(data)


class ESP3TCPInterface(_ESP3ThreadTransport):
    """Reconnectable ESP3-over-TCP interface handling fragmented streams."""

    def __init__(self, host: str, port: int = 5000, *, connect_timeout: float = 5.0, **kwargs):
        super().__init__(**kwargs)
        if not host:
            raise ValueError("host must be a non-empty string")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("port must be between 1 and 65535")
        self.host = host
        self.port = port
        self.connect_timeout = connect_timeout

    def _open_io(self):
        sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
        sock.settimeout(0.1)
        self._io = sock

    def _read(self) -> bytes:
        try:
            data = self._io.recv(4096)
            if not data:
                raise EOFError("ESP3 TCP peer closed the connection")
            return data
        except socket.timeout:
            return b""

    def _write(self, data: bytes) -> None:
        with self._write_lock:
            self._io.sendall(data)


__all__ = ["ESP3TransportError", "ESP3SerialInterface", "ESP3TCPInterface"]
