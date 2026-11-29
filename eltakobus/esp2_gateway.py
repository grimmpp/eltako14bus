"""Backward-compatible import aliases for the ESP2-over-TCP transport.

Use :mod:`eltakobus.esp2_tcp` for new code.  This compatibility module keeps
the historical ``eltakobus.esp2_gateway`` import working for existing users.
"""

from .esp2_tcp import ESP2TCP2SerialCommunicator, ESP2TCPSerialInterface

__all__ = ["ESP2TCPSerialInterface", "ESP2TCP2SerialCommunicator"]
