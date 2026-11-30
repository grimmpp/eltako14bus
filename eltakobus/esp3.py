"""ESP3 conversion helpers for ESP2 gateway adapters.

The adapter is dependency-free by default.  Its outbound result deliberately
has the historic packet attributes (``data``, ``optional``, ``rorg`` and
``packet_type``), so existing gateway code can consume it without importing a
third-party ESP3 implementation.  Applications that still need a concrete
legacy ``enocean.protocol.packet.Packet`` can pass an explicit ``packet_factory``
or use :meth:`ESP3MessageAdapter.legacy_enocean_packet_factory` after installing
that package themselves.

Incoming packets are converted defensively: malformed or unsupported packets
are logged and ignored instead of terminating the communicator thread.
"""

import logging

from .esp3_frame import ESP3_PACKET_RADIO_ERP1, ESP3Frame
from .message import (
    ESP2Message,
    Regular1BSMessage,
    Regular4BSMessage,
    RPSMessage,
    VLDMessage,
    prettify,
)
from .radio import RadioTelegram, TelegramDirection


class _NativeESP3Packet:
    """Small enocean-compatible RADIO_ERP1 packet shape.

    This is intentionally private: callers should generally use the native
    ``RadioTelegram`` and ESP3 packet models.  It exists to preserve the
    attribute-level contract of the old adapter return value without making
    the dependency-free core instantiate a third-party class.
    """

    packet_type = 1

    def __init__(self, data, optional):
        self.data = list(data)
        self.optional = list(optional)
        self.rorg = self.data[0] if self.data else None


def _native_packet_factory(data, optional):
    return _NativeESP3Packet(data, optional)


class ESP3MessageAdapter:
    """Translate between ESP2 messages and ESP3 RADIO_ERP1 packet shapes."""

    def __init__(self, logger=None):
        self.log = logger or logging.getLogger("eltakobus.esp3")

    @staticmethod
    def legacy_enocean_packet_factory():
        """Return a factory producing legacy ``enocean`` Packet objects.

        ``enocean`` is no longer a project dependency.  This opt-in helper is
        kept for applications that still integrate directly with that
        library; install it in the application environment before calling
        this method.  The normal adapter path never imports it.
        """
        try:
            from enocean.protocol.packet import PACKET, RORG, Packet
        except ImportError as exc:
            raise RuntimeError(
                "legacy enocean support requires installing the 'enocean' "
                "package in the application environment"
            ) from exc

        def factory(data, optional):
            return Packet(PACKET.RADIO_ERP1, data, optional)

        factory.rorgs = RORG
        return factory

    def convert_esp2_to_esp3(self, message, packet_factory=None):
        """Return an ESP3 RADIO_ERP1 packet or ``None`` for unsupported input.

        RADIO_ERP1 optional data is always seven bytes: sub-telegram,
        destination, signal quality, and security level.  The final security
        byte is required by the ESP3 specification even when it is zero.
        """
        # Numeric ESP3 values are part of the wire protocol.  An explicit
        # factory remains the compatibility hook for enocean or other packet
        # implementations.
        if packet_factory is None:
            packet_factory = _native_packet_factory
        radio_erp1 = 1
        rorg_rps, rorg_bs1, rorg_bs4 = 0xF6, 0xD5, 0xA5

        try:
            if isinstance(message, RPSMessage):
                rorg, data = rorg_rps, [message.data[0]]
            elif isinstance(message, Regular1BSMessage):
                rorg, data = rorg_bs1, [message.data[0]]
            elif isinstance(message, Regular4BSMessage):
                rorg, data = rorg_bs4, list(message.data)
            else:
                self.log.warning("Cannot convert unsupported ESP2 message: %r", message)
                return None

            if len(message.address) != 4 or len(data) not in (1, 4):
                raise ValueError("invalid ESP2 radio data or address length")
            command = [rorg] + data + list(message.address) + [message.status]
            sub_telegram = 3 if getattr(message, "outgoing", False) else 0
            optional = [sub_telegram, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00]
            packet = packet_factory(command, optional)
            packet.rorg = rorg
            packet.packet_type = radio_erp1
            return packet
        except (TypeError, ValueError, IndexError, AttributeError) as exc:
            self.log.warning("Ignoring ESP2-to-ESP3 conversion error: %s", exc)
            return None

    def convert_esp2_to_esp3_frame(self, message):
        """Convert a legacy radio message into a native ESP3 frame.

        This is the dependency-free send path for applications migrating from
        the old esp2_gateway_adapter. Unlike the legacy adapter it does not
        parse EEP.xml and therefore does not trigger blocking import-time work.
        """
        packet = self.convert_esp2_to_esp3(message)
        if packet is None:
            return None
        return ESP3Frame(
            packet_type=ESP3_PACKET_RADIO_ERP1,
            data=bytes(packet.data),
            optional=bytes(packet.optional),
        )

    def convert_vld_to_esp3(
        self,
        message,
        destination=None,
        packet_factory=None,
        *,
        rssi_dbm=-255,
        security_level=0,
        subtelegram_count=3,
    ):
        """Build an addressed outbound ESP3 RADIO_ERP1 VLD packet.

        VLD telegrams cannot be represented by the fixed-size ESP2 message
        classes.  In particular, D2-01 actuators use the ESP3 optional data
        field for the destination ID.  This helper keeps that information
        intact and is the send-path counterpart to
        :meth:`convert_esp3_to_esp2`.
        """
        if not isinstance(message, VLDMessage):
            raise TypeError("message must be a VLDMessage")
        if packet_factory is None:
            packet_factory = _native_packet_factory
        optional_data = getattr(message, "optional_data", b"")
        if destination is None and not optional_data:
            raise ValueError(
                "VLDMessage transport error: an ESP3 destination with exactly "
                "4 bytes is required for outbound VLD transmission")
        if destination is not None and len(bytes(destination)) != 4:
            raise ValueError(
                "VLDMessage transport field 'destination' must contain exactly "
                "4 bytes")
        if optional_data:
            telegram = RadioTelegram(
                rorg=0xD2,
                payload=message.data,
                sender=message.address,
                status=message.status,
                direction=TelegramDirection.OUTGOING,
                destination=destination,
                raw_optional_data=optional_data,
            )
        else:
            telegram = RadioTelegram(
                rorg=0xD2,
                payload=message.data,
                sender=message.address,
                status=message.status,
                direction=TelegramDirection.OUTGOING,
                destination=destination,
                subtelegram_count=subtelegram_count,
                rssi_dbm=rssi_dbm,
                security_level=security_level,
            )
        packet = telegram.to_esp3_packet(packet_factory)
        packet.rorg = 0xD2
        packet.packet_type = 1
        return packet

    def convert_vld_to_esp3_frame(
        self,
        message,
        destination=None,
        *,
        rssi_dbm=-255,
        security_level=0,
        subtelegram_count=3,
    ):
        """Convert an addressed VLD message into a native ESP3 frame."""
        packet = self.convert_vld_to_esp3(
            message,
            destination,
            rssi_dbm=rssi_dbm,
            security_level=security_level,
            subtelegram_count=subtelegram_count,
        )
        return ESP3Frame(
            packet_type=ESP3_PACKET_RADIO_ERP1,
            data=bytes(packet.data),
            optional=bytes(packet.optional),
        )

    def convert_esp3_to_esp2(self, packet):
        """Return a prettified ESP2 message, or ``None`` on bad input.

        This method intentionally never raises for malformed packets received
        from a radio module.  The caller can continue processing subsequent
        telegrams.
        """
        try:
            raw_rorg = getattr(packet, "rorg", None)
            if raw_rorg is None:
                return self._convert_response(packet)
            rorg = int(raw_rorg)
            if isinstance(packet, RadioTelegram):
                data = [rorg] + list(packet.payload) + list(packet.sender) + [packet.status]
            else:
                data = list(packet.data)
            optional = list(getattr(packet, "optional", getattr(packet, "raw_optional_data", b"")) or [])
            if rorg == 0xF6:
                org = 0x05
            elif rorg == 0xD5:
                org = 0x06
            elif rorg == 0xA5:
                org = 0x07
            elif rorg == 0xD2:
                if len(data) < 6:
                    raise ValueError("ESP3 VLD radio packet has too few data bytes")
                sub_telegram = optional[0] if optional else 0
                message = VLDMessage(
                    address=bytes(data[-5:-1]),
                    status=data[-1],
                    data=bytes(data[1:-5]),
                    outgoing=sub_telegram == 3,
                    optional_data=bytes(optional) if len(optional) == 7 else b"",
                )
                self._attach_rssi(message, optional)
                return message
            else:
                return self._convert_response(packet)

            if len(data) < (10 if org == 0x07 else 7):
                raise ValueError("ESP3 radio packet has too few data bytes")
            sub_telegram = optional[0] if optional else 0
            h_seq = 0x6B if sub_telegram == 3 else 0x0B
            if org == 0x07:
                body = bytes([h_seq, org] + data[1:])
            else:
                body = bytes([h_seq, org] + data[1:2] + [0, 0, 0] + data[2:])
            if len(body) != 11:
                raise ValueError("converted ESP2 body has invalid length")
            message = prettify(ESP2Message(body))
            self._attach_rssi(message, optional)
            return message
        except (TypeError, ValueError, IndexError, AttributeError) as exc:
            self.log.warning("Ignoring ESP3-to-ESP2 conversion error: %s", exc)
            return None

    @staticmethod
    def _attach_rssi(message, optional):
        """Preserve ESP3 RSSI on the legacy message object when available."""
        if len(optional) == 7 and 0 < optional[5] <= 0xFF:
            message.dBm = -int(optional[5])

    def _convert_response(self, packet):
        """Convert known successful common-command responses."""
        try:
            response = int(getattr(packet, "response", getattr(packet, "return_code")))
            response_data = list(getattr(packet, "response_data", getattr(packet, "data", b"")))
            if response != 0:
                self.log.warning(
                    "Ignoring ESP3 response with return code %s", response
                )
                return None
            if len(response_data) == 4:
                org, payload = 0x98, response_data + [0, 0, 0, 0]
            elif len(response_data) == 32:
                org, payload = 0x8C, response_data[4:8] + response_data[12:16]
            elif len(response_data) == 2:
                org, payload = 0x99, response_data + [0, 0]
            else:
                self.log.warning(
                    "Ignoring unsupported ESP3 response payload length: %d",
                    len(response_data),
                )
                return None
            if org == 0x98:
                body = [0x8B, org] + payload + [0]
            elif org == 0x8C:
                body = [0x8B, org] + payload + [0]
            else:
                body = [0x8B, org] + payload + [0, 0, 0, 0, 0]
            return prettify(ESP2Message(bytes(body)))
        except (TypeError, ValueError, IndexError, AttributeError) as exc:
            self.log.warning("Ignoring ESP3 response conversion error: %s", exc)
            return None

    def handle_packet(self, packet, callback, translate=True):
        """Deliver a packet while isolating conversion failures.

        Returns the converted message when one was delivered, otherwise
        ``None``.  Callback exceptions are also logged so the receive worker
        remains alive.
        """
        try:
            message = self.convert_esp3_to_esp2(packet) if translate else packet
        except Exception:
            self.log.exception("Unexpected ESP3 conversion failure; packet ignored")
            return None
        if message is None or callback is None:
            return message
        try:
            callback(message)
        except Exception:
            self.log.exception("ESP3 receive callback failed")
        return message
