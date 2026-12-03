import asyncio

from eltakobus.esp3_frame import ESP3Frame
from eltakobus.esp3_serial import ESP3SerialInterface, ESP3TCPInterface
from eltakobus.message import RPSMessage


def test_native_esp3_interfaces_have_integration_contract():
    serial = ESP3SerialInterface("loop://", auto_reconnect=False)
    tcp = ESP3TCPInterface("127.0.0.1", 5100, auto_reconnect=False)
    for transport in (serial, tcp):
        assert callable(transport.start)
        assert callable(transport.stop)
        assert callable(transport.set_status_changed_handler)
        assert callable(transport.is_active)


def test_native_transport_send_converts_legacy_rps_without_enocean():
    transport = ESP3SerialInterface("loop://", auto_reconnect=False)
    transport.start = lambda: None
    asyncio.run(transport.send(RPSMessage(b"\xff\x01\x02\x03", 0x30, b"\x70", True)))
    frame = transport._transmit.get_nowait()
    assert isinstance(frame, ESP3Frame)
    assert frame.data == bytes.fromhex("f6 70 ff 01 02 03 30")
    transport.stop()


class _FakeSerialPort:
    """Serial port double: read(n) behaves like pyserial, read_all() returns at once."""

    def __init__(self, chunks):
        self._chunks = list(chunks)
        self.read_calls = []
        self.read_all_calls = 0

    @property
    def in_waiting(self):
        return len(self._chunks[0]) if self._chunks else 0

    def read(self, size=1):
        self.read_calls.append(size)
        if not self._chunks:
            return b""          # port timeout elapsed, nothing received
        chunk = self._chunks[0]
        data, rest = chunk[:size], chunk[size:]
        if rest:
            self._chunks[0] = rest
        else:
            self._chunks.pop(0)
        return data

    def read_all(self):
        self.read_all_calls += 1
        return b""


def test_serial_read_waits_for_first_byte_instead_of_polling_read_all():
    transport = ESP3SerialInterface("loop://", auto_reconnect=False)
    transport._io = _FakeSerialPort([b""])
    assert transport._read() == b""
    # the blocking read(1) is what makes the receive loop wait for the port timeout
    assert transport._io.read_calls == [1]
    assert transport._io.read_all_calls == 0


def test_serial_read_returns_all_bytes_that_have_arrived():
    transport = ESP3SerialInterface("loop://", auto_reconnect=False)
    transport._io = _FakeSerialPort([b"\x55\x00\x01\x02"])
    assert transport._read() == b"\x55\x00\x01\x02"
    assert transport._io.read_all_calls == 0
