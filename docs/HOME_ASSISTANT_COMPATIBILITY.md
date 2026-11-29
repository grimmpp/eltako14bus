# Home Assistant integration compatibility

## Result of the Issue 204 audit

The public ESP2 message API used by home-assistant-eltako remains compatible.
Existing RPSMessage, Regular1BSMessage, Regular4BSMessage, ESP2Message,
EEP.find() and EEP constructors are still available.

The library now also provides a dependency-free native ESP3 send path:

~~~
from eltakobus.esp3 import ESP3MessageAdapter

frame = ESP3MessageAdapter().convert_esp2_to_esp3_frame(message)
await dispatcher.send_frame(frame)
~~~

For addressed VLD messages, such as D2-01 actuators, use:

~~~
frame = ESP3MessageAdapter().convert_vld_to_esp3_frame(
    message,
    destination=bytes.fromhex("051C0D4F"),
)
await dispatcher.send_frame(frame)
~~~

These methods do not import or parse enocean's EEP.xml. They preserve the
RADIO_ERP1 payload and optional data, including the ESP3 destination.

## Remaining integration work

The current home-assistant-eltako main branch is not yet using this path.
Its manifest still pins eltako14bus==0.0.73 and esp2_gateway_adapter==0.2.15;
its MGW-LAN gateway still sends through TCP2SerialCommunicator with ESP2
translation enabled.

Therefore this library release is API-compatible for the existing ESP2
integration code, but it is not a drop-in fix for MGW-LAN until the integration
switches its send path to ESP3TCPTransport/ESP3Dispatcher or a small
compatibility wrapper around ESP3MessageAdapter.

The blocking EEP.xml warning and the Home Assistant unit error for Messages
are integration/dependency issues and are not fixed by the library alone.
