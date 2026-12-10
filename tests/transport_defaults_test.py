"""Optional transport settings use their documented defaults when passed as None."""

import unittest

from eltakobus.const import DEFAULT_MESSAGE_DELAY, DEFAULT_RECONNECTION_TIMEOUT
from eltakobus.esp2_tcp import ESP2TCPSerialInterface
from eltakobus.esp3_serial import ESP3SerialInterface, ESP3TCPInterface
from eltakobus.esp3_tcp import ESP3TCPTransport
from eltakobus.serial import RS485SerialInterfaceV2


class TransportDefaultsTest(unittest.TestCase):
    def test_esp2_serial_uses_message_delay_default_for_none(self):
        transport = RS485SerialInterfaceV2("not-opened", delay_message=None)
        self.assertEqual(DEFAULT_MESSAGE_DELAY, transport.delay_message)

    def test_esp2_tcp_uses_message_delay_default_for_none(self):
        transport = ESP2TCPSerialInterface("not-opened", delay_message=None)
        self.assertEqual(DEFAULT_MESSAGE_DELAY, transport.delay_message)

    def test_esp3_threaded_serial_uses_reconnection_default_for_none(self):
        transport = ESP3SerialInterface("not-opened", reconnection_timeout=None)
        self.assertEqual(DEFAULT_RECONNECTION_TIMEOUT, transport._reconnection_timeout)

    def test_esp3_threaded_tcp_uses_reconnection_default_for_none(self):
        transport = ESP3TCPInterface("not-opened", reconnection_timeout=None)
        self.assertEqual(DEFAULT_RECONNECTION_TIMEOUT, transport._reconnection_timeout)

    def test_esp3_async_tcp_uses_reconnect_default_for_none(self):
        transport = ESP3TCPTransport("not-opened", reconnect_delay=None)
        self.assertEqual(DEFAULT_RECONNECTION_TIMEOUT, transport.reconnect_delay)


if __name__ == "__main__":
    unittest.main()
