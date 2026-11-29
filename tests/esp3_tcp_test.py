"""Offline tests for the native ESP3-over-TCP transport."""

import asyncio
import unittest

from eltakobus.esp3_frame import ESP3Frame
from eltakobus.esp3_tcp import ESP3TCPTransport


class FakeReader:
    def __init__(self, chunks=()):
        self.chunks = asyncio.Queue()
        self.closed = asyncio.Event()
        for chunk in chunks:
            self.chunks.put_nowait(chunk)

    async def read(self, _size):
        if self.closed.is_set():
            return b""
        return await self.chunks.get()


class FakeWriter:
    def __init__(self, on_write=None, on_close=None):
        self.sent = bytearray()
        self.on_write = on_write
        self.on_close = on_close

    def write(self, data):
        self.sent.extend(data)
        if self.on_write is not None:
            self.on_write(data)

    async def drain(self):
        return None

    def close(self):
        if self.on_close is not None:
            self.on_close()

    async def wait_closed(self):
        return None


class TestESP3TCPTransport(unittest.TestCase):
    def test_fragmented_frame_is_received_and_outgoing_frame_is_sent(self):
        async def scenario():
            incoming = ESP3Frame(4, b"\x04\x01")
            outgoing = ESP3Frame(5, b"\x08\x99")
            reader = FakeReader((incoming.to_bytes()[:3], incoming.to_bytes()[3:]))
            writer = FakeWriter()

            async def open_connection(_host, _port):
                return reader, writer

            transport = ESP3TCPTransport(
                "fake", reconnect=False, open_connection_factory=open_connection
            )
            try:
                await transport.start()
                received = await asyncio.wait_for(transport.receive(), 0.2)
                await transport.send(outgoing)
                return received, bytes(writer.sent)
            finally:
                reader.closed.set()
                await transport.close()

        received, sent = asyncio.run(scenario())
        self.assertEqual(ESP3Frame(4, b"\x04\x01"), received)
        self.assertEqual(ESP3Frame(5, b"\x08\x99").to_bytes(), sent)

    def test_transport_works_directly_with_dispatcher(self):
        async def scenario():
            from eltakobus.esp3_dispatcher import ESP3Dispatcher
            from eltakobus.esp3_packet import ESP3Command

            reader = FakeReader()

            def respond(data):
                request = ESP3Frame.from_bytes(data)
                reader.chunks.put_nowait(
                    ESP3Frame(2, b"\x00" + request.data[:1]).to_bytes()
                )

            writer = FakeWriter(respond)

            async def open_connection(_host, _port):
                return reader, writer

            transport = ESP3TCPTransport(
                "fake", reconnect=False, open_connection_factory=open_connection
            )
            try:
                async with ESP3Dispatcher(transport) as dispatcher:
                    return await dispatcher.execute(ESP3Command(8), timeout=0.2)
            finally:
                reader.closed.set()
                await transport.close()

        response = asyncio.run(scenario())
        self.assertEqual(b"\x08", response.data)

    def test_request_reconnect_wakes_reader_without_joining_it(self):
        async def scenario():
            readers = [FakeReader(), FakeReader()]
            opened = []

            async def open_connection(_host, _port):
                reader = readers[len(opened)]
                writer = FakeWriter(on_close=reader.closed.set)
                opened.append((reader, writer))
                return reader, writer

            transport = ESP3TCPTransport(
                "fake", reconnect_delay=0, open_connection_factory=open_connection
            )
            try:
                await transport.start()
                self.assertTrue(transport.request_reconnect())
                for _ in range(50):
                    if len(opened) == 2:
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(2, len(opened))
                self.assertTrue(transport.is_connected)
            finally:
                await transport.close()

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
