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
