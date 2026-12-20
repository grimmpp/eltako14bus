"""RS485SerialInterfaceV2 must not poll the serial port in a tight loop when idle."""
import threading
import time
import unittest
from unittest import mock

from eltakobus import serial as eserial
from eltakobus.message import ESP2Message


class _FakeSerial:
    def __init__(self):
        self.read_calls = 0
        self.written = []
        self.write_event = threading.Event()

    def read_all(self):
        self.read_calls += 1
        return b""

    def write(self, data):
        self.written.append(data)
        self.write_event.set()

    def close(self):
        pass


class SerialIdleTest(unittest.TestCase):

    def _start(self):
        fake = _FakeSerial()
        patcher = mock.patch.object(eserial.serial, "serial_for_url", return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        bus = eserial.RS485SerialInterfaceV2("/dev/null", disabled_echotest=True, delay_message=0)
        bus.start()
        self.addCleanup(bus.join, 2)
        self.addCleanup(bus.stop)
        self.assertTrue(bus.is_serial_connected.wait(2))
        return bus, fake

    def test_idle_loop_does_not_spin(self):
        bus, fake = self._start()
        start = fake.read_calls
        time.sleep(0.5)
        polls = fake.read_calls - start
        # 0.5 s at IDLE_POLL_INTERVAL = 10 ms is about 50 polls; the old
        # 10 us sleep produced several thousand.
        self.assertLess(polls, 200, f"{polls} read_all() calls in 0.5 s while idle")

    def test_send_wakes_idle_loop(self):
        bus, fake = self._start()
        time.sleep(0.05)
        msg = ESP2Message(bytes([0x0B, 0x05, 0x70, 0, 0, 0, 0, 0x00, 0x00, 0x10, 0x30]))
        t0 = time.monotonic()
        bus._send(msg)
        self.assertTrue(fake.write_event.wait(1))
        self.assertLess(time.monotonic() - t0, bus.IDLE_POLL_INTERVAL)
        self.assertEqual(fake.written[0], msg.serialize())

    def test_stop_is_prompt(self):
        bus, fake = self._start()
        t0 = time.monotonic()
        bus.stop()
        bus.join(1)
        self.assertFalse(bus.is_alive())
        self.assertLess(time.monotonic() - t0, 0.5)


if __name__ == "__main__":
    unittest.main()
