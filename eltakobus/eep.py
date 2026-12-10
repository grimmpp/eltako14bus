import inspect
import json
import re
from collections import namedtuple
from dataclasses import dataclass
from enum import Enum, IntEnum, IntFlag

from eltakobus.util import DefaultEnum

from .error import NotImplementedError, WrongOrgError
from .message import Regular1BSMessage, Regular4BSMessage, RPSMessage, VLDMessage


def _json_value(value):
    """Return a JSON-safe view without changing constructor defaults."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if hasattr(value, "__dict__"):
        return {str(key).lstrip("_"): _json_value(item)
                for key, item in value.__dict__.items()}
    return value


class EEPFieldMetadata(namedtuple(
        "EEPFieldMetadataBase",
        "name description unit value_range values data_type")):
    """Metadata describing one decoded/encoded EEP value.

    ``value_range`` describes the physical or logical value exposed by the
    Python property, not the raw byte range on the wire. ``values`` is useful
    for enumerations and bit fields. The metadata is descriptive; encoding
    and decoding continue to be implemented by the EEP classes themselves.
    """

    __slots__ = ()

    def __new__(cls, name, description="", unit=None, value_range=None,
                values=None, data_type="number"):
        return super(EEPFieldMetadata, cls).__new__(
            cls, name, description, unit, value_range, values, data_type)

    def as_dict(self) -> dict:
        result = {
            "name": self.name,
            "description": self.description,
            "unit": self.unit,
            "value_range": self.value_range,
            "values": dict(self.values) if self.values is not None else None,
            "data_type": self.data_type,
        }
        return result


class D2_01MeasurementUnit(IntEnum):
    """Wire units used by D2-01 CMD 0x7 measurement responses.

    The value is transmitted directly in the EEP ``UN`` field.  The raw
    measurement value is therefore already expressed in this unit; no hidden
    device-specific scale factor is applied.  ``normalized_value`` converts
    energy to Wh and power to W for consumers that need one stable base unit.
    """

    ENERGY_WS = 0x00
    ENERGY_WH = 0x01
    ENERGY_KWH = 0x02
    POWER_W = 0x03
    POWER_KW = 0x04

    @classmethod
    def from_wire(cls, value):
        try:
            return cls(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "D2-01 field 'measurement_unit' value %r is invalid; "
                "valid values are 0..4 (0=Ws, 1=Wh, 2=kWh, 3=W, 4=kW)" % value
            ) from exc

    @property
    def label(self) -> str:
        return ("Ws", "Wh", "kWh", "W", "kW")[self.value]

    @property
    def quantity(self) -> str:
        return "energy" if self.value <= self.ENERGY_KWH else "power"

    @property
    def normalized_unit(self) -> str:
        return "Wh" if self.quantity == "energy" else "W"

    def normalize(self, raw_value: int) -> float:
        if isinstance(raw_value, bool) or not isinstance(raw_value, int):
            raise TypeError("measurement_value must be an integer")
        if not 0 <= raw_value <= 0xFFFFFFFF:
            raise ValueError("measurement_value must be in range 0..4294967295")
        if self is self.ENERGY_WS:
            return raw_value / 3600.0
        if self is self.ENERGY_KWH:
            return raw_value * 1000.0
        if self is self.POWER_KW:
            return raw_value * 1000.0
        return float(raw_value)


@dataclass(frozen=True)
class D2_01Measurement:
    """Validated CMD 0x7 value with raw and normalized representations."""

    raw_value: int
    unit: D2_01MeasurementUnit

    def __post_init__(self):
        if not isinstance(self.unit, D2_01MeasurementUnit):
            object.__setattr__(self, "unit", D2_01MeasurementUnit.from_wire(self.unit))
        if isinstance(self.raw_value, bool) or not isinstance(self.raw_value, int):
            raise TypeError("measurement_value must be an integer")
        if not 0 <= self.raw_value <= 0xFFFFFFFF:
            raise ValueError("measurement_value must be in range 0..4294967295")

    @property
    def value(self) -> int:
        """Raw value exactly as transmitted by the EEP."""
        return self.raw_value

    @property
    def normalized_value(self) -> float:
        """Energy in Wh or power in W, depending on ``normalized_unit``."""
        return self.unit.normalize(self.raw_value)

    @property
    def normalized_unit(self) -> str:
        return self.unit.normalized_unit


class EEPMetadata(namedtuple(
        "EEPMetadataBase", "eep name description org fields default_values")):
    """Human- and machine-readable description of an EEP profile."""

    __slots__ = ()

    def __new__(cls, eep, name, description, org, fields=(), default_values=None):
        return super(EEPMetadata, cls).__new__(
            cls, eep, name, description, org, fields,
            dict(default_values or {}))

    def with_eep(self, eep):
        return self._replace(eep=eep)

    def field(self, name: str) -> EEPFieldMetadata:
        """Return metadata for *name* or raise ``KeyError``."""
        for field in self.fields:
            if field.name == name:
                return field
        raise KeyError(name)

    def as_dict(self) -> dict:
        """Return a JSON-friendly representation of this metadata."""
        return {
            "eep": self.eep,
            "name": self.name,
            "description": self.description,
            "org": self.org,
            "fields": [field.as_dict() for field in self.fields],
            "default_values": _json_value(self.default_values),
        }

class EEP:
    """Base class for decoded EEP telegrams.

    Every concrete EEP below has a short, machine-readable description in
    ``metadata``.  Consumers should use ``get_metadata()`` for a compact
    summary of the telegram's purpose, fields, units and value ranges.
    """
    __sublasses_by_string = {}
    metadata = EEPMetadata(
        eep="",
        name="Unknown EEP",
        description="No metadata has been declared for this profile.",
        org=None,
    )
    DEFAULT_VALUES = {}
    ENCODABLE = None
    PAYLOAD_LENGTHS = ()
    TRANSPORT = None
    CAPABILITY_FIELD_ALIASES = {}

    @classmethod
    def decode_message(cls, msg):
        raise NotImplementedError

    def encode_message(self, address):
        raise NotImplementedError
    

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        
        if re.match("^([0-9a-zA-Z]{2})_([0-9a-zA-Z]{2})_([0-9a-zA-Z]{2})$", cls.__name__):
            cls.eep_string = cls.__name__.replace("_", "-")
            # Copy inherited metadata onto the concrete profile so callers
            # can use either ``Profile.metadata`` or ``Profile.get_metadata``.
            declared_defaults = getattr(cls, "DEFAULT_VALUES", {})
            defaults = (dict(declared_defaults) if declared_defaults
                        else cls._constructor_defaults())
            cls.metadata = cls.metadata.with_eep(cls.eep_string)._replace(
                default_values=defaults)
            cls.__sublasses_by_string[cls.eep_string] = cls

    @classmethod
    def _constructor_defaults(cls):
        """Return literal constructor defaults without instantiating a profile."""
        result = {}
        try:
            parameters = inspect.signature(cls).parameters.values()
        except (TypeError, ValueError):
            return result
        for parameter in parameters:
            if parameter.kind in (parameter.VAR_POSITIONAL,
                                  parameter.VAR_KEYWORD):
                continue
            if parameter.default is not inspect.Parameter.empty:
                result[parameter.name] = parameter.default
        return result

    @classmethod
    def default_values(cls):
        """Return valid, machine-readable constructor defaults for this EEP.

        Decode-only profiles expose an empty mapping.  Profiles that support
        encoding advertise defaults that can be passed to their constructor;
        D2 actuator profiles additionally provide an explicit valid command.
        """
        return dict(cls.metadata.default_values)

    @classmethod
    def profile_defaults(cls, eep):
        """Return defaults for the canonical profile identified by *eep*."""
        return cls.find(eep).default_values()

    @classmethod
    def capabilities(cls):
        """Return the stable integration-facing capability contract."""
        metadata = cls.get_metadata()
        defaults = cls.default_values()
        encodable = cls.ENCODABLE
        if encodable is None:
            encodable = bool(defaults)
            if encodable:
                try:
                    instance = cls(**defaults)
                    instance.encode_message(bytes(4))
                except Exception:
                    encodable = False
        transport = cls.TRANSPORT
        if transport is None:
            transport = "ESP3" if metadata.org == 0xD2 else "ESP2"
        result = metadata.as_dict()
        field_aliases = dict(getattr(cls, "CAPABILITY_FIELD_ALIASES", {}))
        capability_fields = []
        for field in result["fields"]:
            field = dict(field)
            field["name"] = field_aliases.get(field["name"], field["name"])
            capability_fields.append(field)
        result["fields"] = capability_fields
        parameters = []
        required_parameters = []
        try:
            signature = inspect.signature(cls)
            for parameter in signature.parameters.values():
                if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
                    continue
                parameters.append(parameter.name)
                if parameter.default is inspect.Parameter.empty:
                    required_parameters.append(parameter.name)
        except (TypeError, ValueError):
            pass
        result.update({
            "eep_string": cls.eep_string,
            "rorg": metadata.org,
            "decodable": cls.decode_message is not EEP.decode_message,
            "encodable": bool(encodable),
            "transport": transport,
            "payload_lengths": list(cls.PAYLOAD_LENGTHS),
            "default_values": _json_value(defaults),
            "constructor_parameters": parameters,
            "required_constructor_parameters": required_parameters,
            "field_aliases": field_aliases,
            "valid_channel_range": getattr(cls, "VALID_CHANNEL_RANGE", None),
            "reserved_values": getattr(cls, "RESERVED_VALUES", {}),
            "deprecation": getattr(cls, "DEPRECATION", None),
            "spec_reference": getattr(cls, "SPEC_REFERENCE", None),
        })
        if encodable and not result["payload_lengths"]:
            try:
                encoded = cls(**defaults).encode_message(bytes(4))
                result["payload_lengths"] = [len(bytes(encoded.data))]
            except Exception:
                # The explicit ``encodable`` flag remains authoritative for
                # decode-only or variant-specific profiles whose defaults are
                # intentionally incomplete.
                pass
        if hasattr(cls, "COMMANDS"):
            result["commands"] = dict(cls.COMMANDS)
            result["encodable_commands"] = list(cls.ENCODABLE_COMMANDS)
        for name in (
            "supports_measurement", "supports_power_measurement",
            "supports_energy_measurement", "channel_count",
            "supported_measurement_units", "native_esp3",
        ):
            if hasattr(cls, name):
                value = getattr(cls, name)
                if name == "supported_measurement_units":
                    value = [item.value if isinstance(item, Enum) else item for item in value]
                result[name] = value
        if hasattr(cls, "CONTROL_ENCODER"):
            result["control_encoder"] = cls.CONTROL_ENCODER
        if hasattr(cls, "TEACH_IN"):
            result["teach_in_payload"] = bytes(cls.TEACH_IN).hex()
        if hasattr(cls, "TEACH_IN_RESPONSE"):
            result["teach_in_response_payload"] = bytes(cls.TEACH_IN_RESPONSE).hex()
        return json.loads(json.dumps(result, default=str))

    @classmethod
    def get_metadata(cls) -> EEPMetadata:
        """Return structured metadata for this EEP class.

        Metadata is available both on concrete classes and on the result of
        :meth:`find`. The returned object always contains the concrete EEP
        identifier, including when the metadata is inherited from a shared
        implementation class.
        """
        return cls.metadata

    @classmethod
    def find(cls, eep_string):
        eep = cls.__sublasses_by_string[eep_string]
        
        if eep is None:
            raise NotImplementedError
        return eep

    @classmethod
    def registry(cls):
        """Return the canonical profiles in deterministic EEP order."""
        return {name: cls.__sublasses_by_string[name]
                for name in sorted(cls.__sublasses_by_string)}

    @classmethod
    def all_profiles(cls):
        """Return each public canonical EEP profile exactly once."""
        return tuple(cls.registry().values())

    @classmethod
    def find_all(cls, eep_string=None):
        """Return all canonical profiles, or the matching profile as a tuple."""
        if eep_string is None:
            return cls.all_profiles()
        try:
            return (cls.find(eep_string),)
        except KeyError:
            return ()

    @classmethod
    def profiles(cls):
        """Return a copy of the registered EEP profile mapping."""
        return cls.registry()

# ======================================
# MARK: - Rocker switch
# ======================================


class _switch_button(EEP):
    metadata = EEPMetadata("", "One-button switch", "A single-button RPS switch telegram.", 0x05, (
        EEPFieldMetadata("button_pushed", "Whether the button is pressed.", data_type="boolean", value_range=(0, 1)),
    ))
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x05:
            raise WrongOrgError
        
        button_pushed = msg.data[0] == 0x10
        
        return cls(button_pushed)

    def encode_message(self, address):
        data = bytearray([0])

        if self._button_pushed:
            data[0] = 0x10
        
        status = 0x20
        
        return RPSMessage(address, status, data, True)
    
    @property
    def button_pushed(self):
        return self._button_pushed
    
    def __init__(self, button_pushed:bool=True):
        self._button_pushed = button_pushed


class F6_01_01(_switch_button):
    """one button switch"""


class _RockerSwitch(EEP):
    metadata = EEPMetadata("", "Two-rocker switch", "A two-part rocker switch using the RPS profile.", 0x05, (
        EEPFieldMetadata("rocker_first_action", "Action of the first rocker.", value_range=(0, 7)),
        EEPFieldMetadata("energy_bow", "Energy bow flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("rocker_second_action", "Action of the second rocker.", value_range=(0, 7)),
        EEPFieldMetadata("second_action", "Second action flag.", data_type="boolean", value_range=(0, 1)),
    ))
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x05:
            raise WrongOrgError
        
        rocker_first_action = (msg.data[0] & 0xE0) >> 5
        energy_bow = (msg.data[0] & 0x10) >> 4
        rocker_second_action = (msg.data[0] & 0x0E) >> 1
        second_action = msg.data[0] & 0x01
        
        return cls(rocker_first_action, energy_bow, rocker_second_action, second_action)

    def encode_message(self, address):
        data = bytearray([0])
        data[0] = data[0] | self.second_action
        data[0] = data[0] | (self.rocker_second_action << 1)
        data[0] = data[0] | (self.energy_bow << 4)
        data[0] = data[0] | (self.rocker_first_action << 5)
        
        status = 0x30
        
        return RPSMessage(address, status, data, True)

    @property
    def rocker_first_action(self):
        return self._rocker_first_action

    @property
    def energy_bow(self):
        return self._energy_bow

    @property
    def rocker_second_action(self):
        return self._rocker_second_action

    @property
    def second_action(self):
        return self._second_action

    def __init__(self, rocker_first_action, energy_bow, rocker_second_action, second_action):
        self._rocker_first_action = rocker_first_action
        self._energy_bow = energy_bow
        self._rocker_second_action = rocker_second_action
        self._second_action = second_action

class F6_02_01(_RockerSwitch):
    DEFAULT_VALUES = {"rocker_first_action": 0, "energy_bow": 0,
                      "rocker_second_action": 0, "second_action": 0}
    """2-part Rocker switch, Application Style 1 (European, bottom switches
    on)"""
    
class F6_02_02(_RockerSwitch):
    DEFAULT_VALUES = F6_02_01.DEFAULT_VALUES
    """2-part Rocker switch, Application Style 2 (US, top switches on)"""



# ======================================
# MARK: - Window handle
# ======================================

class WindowHandlePosition(int, Enum):
    CLOSED = 0
    OPEN = 1
    TILT = 2

    @classmethod
    def get_position(cls, movement:int):
        # left  to down 0b1111
        # right to down 0b1111
        if movement == 0xF: 
            return WindowHandlePosition.CLOSED
        # up to left    0b11X0
        # down to left  0b11X0
        # up to right   0b11X0
        # down to right 0b11X0
        elif movement == 0xC or movement == 0xE:
            return WindowHandlePosition.OPEN
        # right to up 0b1101
        # left to up  0b1101
        elif movement == 0xD:
            return WindowHandlePosition.TILT
        
        raise Exception(f"Movement data ({movement}) not handled")

class _WindowHandle(EEP):
    metadata = EEPMetadata("", "Window handle", "Window handle movement and position telegram.", 0x05, (
        EEPFieldMetadata("movement", "Raw four-bit movement code.", value_range=(0, 15), data_type="integer"),
        EEPFieldMetadata("handle_position", "Interpreted handle position.", data_type="enum",
                         values={0: "closed", 1: "open", 2: "tilt"}),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x05:
            raise WrongOrgError
        
        movement = msg.data[0]
        
        handle_position = WindowHandlePosition.get_position(movement >> 4)

        return cls(movement, handle_position)

    def encode_message(self, address):
        data = bytearray([0])
        data[0] = self.movement
        
        status = 0x20
        
        return RPSMessage(address, status, data, True)

    @property
    def movement(self):
        return self._movement
    
    @property
    def handle_position(self):
        return self._handle_position

    def __init__(self, movement:int=0, handle_position:WindowHandlePosition=WindowHandlePosition.CLOSED):
        self._movement = movement
        self._handle_position = handle_position

class F6_10_00(_WindowHandle):
    """Windows handle"""
    
# ======================================
# MARK: - Single input contact
# ======================================

class _SingleInputContact(EEP):
    metadata = EEPMetadata("", "Single input contact", "A one-bit contact input with learn-button state.", 0x06, (
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("contact", "Contact state.", data_type="boolean", value_range=(0, 1)),
    ))
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x06:
            raise WrongOrgError
        
        learn_button = (msg.data[0] & 0x08) >> 3
        contact = msg.data[0] & 0x01
        
        return cls(learn_button, contact)

    def encode_message(self, address):
        data = bytearray([0])
        data[0] = data[0] | self.contact
        data[0] = data[0] | (self.learn_button << 3)

        status = 0x00
        
        return Regular1BSMessage(address, status, data, True)

    @property
    def learn_button(self):
        return self._learn_button

    @property
    def contact(self):
        return self._contact

    def __init__(self, learn_button:int=1, contact:int=9):
        self._learn_button = learn_button
        self._contact = contact

class D5_00_01(_SingleInputContact):
    """Single input contact"""

# ======================================
# MARK: - Light, Temperature and Occupancy sensor
# ======================================

class _LightTemperatureOccupancySensor(EEP):
    metadata = EEPMetadata("", "Light, temperature and occupancy sensor",
        "Sensor telegram containing supply voltage, illumination, temperature and PIR state.", 0x07, (
        EEPFieldMetadata("supply_voltage", "Sensor supply voltage.", "V", (0.0, 5.1)),
        EEPFieldMetadata("illumination", "Measured illumination.", "lx", (0.0, 510.0)),
        EEPFieldMetadata("temperature", "Measured temperature.", "°C", (0.0, 51.0)),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("pir_status", "Raw PIR status.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("occupancy_button", "Occupancy button flag.", data_type="boolean", value_range=(0, 1)),
    ))
    temp_min = 0.0
    temp_max = 51.0
    illu_min = 0.0
    illu_max = 510.0
    volt_min = 0.0
    volt_max = 5.1

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        occupancy_button = msg.data[3] & 0x01
        pir_status = (msg.data[3] & 0x02) >> 1
        learn_button = (msg.data[3] & 0x08) >> 3
        
        temperature = cls.temp_min + ((msg.data[2] / 255.0) * (cls.temp_max - cls.temp_min))
        illumination = cls.illu_min + ((msg.data[1] / 255.0) * (cls.illu_max - cls.illu_min))
        supply_voltage = cls.volt_min + ((msg.data[0] / 255.0) * (cls.volt_max - cls.volt_min))
        
        return cls(supply_voltage, illumination, temperature, learn_button, pir_status, occupancy_button)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        
        data[3] = data[3] | self.occupancy_button
        data[3] = data[3] | (self.pir_status << 1)
        data[3] = data[3] | (self.learn_button << 3)
        
        data[2] = int(((self.temperature - self.temp_min) / (self.temp_max - self.temp_min)) * 255.0)
        data[1] = int(((self.illumination - self.illu_min) / (self.illu_max - self.illu_min)) * 255.0)
        data[0] = int(((self.supply_voltage - self.volt_min) / (self.volt_max - self.volt_min)) * 255.0)

        status = 0x00
        
        return Regular4BSMessage(address, status, data, True)

    @property
    def supply_voltage(self):
        return self._supply_voltage
        
    @property
    def illumination(self):
        return self._illumination
        
    @property
    def temperature(self):
        return self._temperature
    
    @property
    def current_temperature(self):
        return self._temperature
        
    @property
    def learn_button(self):
        return self._learn_button

    @property
    def pir_status(self):
        return self._pir_status

    @property
    def occupancy_button(self):
        return self._occupancy_button

    def __init__(self, supply_voltage:int=0, illumination:int=0, temperature:int=0, learn_button:int=1, pir_status:int=0, occupancy_button:int=0):
        self._supply_voltage = supply_voltage
        self._illumination = illumination
        self._temperature = temperature
        self._learn_button = learn_button
        self._pir_status = pir_status
        self._occupancy_button = occupancy_button

class A5_08_01(_LightTemperatureOccupancySensor):
    """Light, Temperature and Occupancy sensor"""
    

class VOC_Unit(Enum):

    def __new__(cls, index:int, label:str):
        obj = object.__new__(cls)
        obj._value_ = index
        obj._label = label
        return obj
    
    @property
    def index(self) -> int:
        return self._value_

    @property
    def label(self) -> str:
        return self._label

    PPB = (0, "ppb")
    MGM3 = (1, "µg/m3")


class VOC_SubstancesType(Enum):

    def __new__(cls, index:int, name_de:str, name_en:str, formula:str, unit:str):
        obj = object.__new__(cls)
        obj._value_ = index
        obj._name = name_en
        obj._name_de = name_de
        obj._name_en = name_en
        obj._formula = formula
        obj._unit = unit
        return obj

    @property
    def index(self) -> int:
        return self._value_

    @property
    def name(self) -> str:
        return self._name

    @property
    def name_de(self) -> str:
        return self._name_de

    @property
    def name_en(self) -> str:
        return self._name_en

    @property
    def unit(self) -> str:
        return self._unit
    
    @property
    def formula(self) -> str:
        return self._formula

    # index, de-name, en-name, formula, unit
    VOCT_TOTAL = 0, 'VOCT Total', 'VOCT Total', '', VOC_Unit.PPB.label
    Formaldehyde = 1, 'Formaldehyd', 'Formaldehyde', 'CH2O', ''
    BENZENE = 2, 'Benzol', 'Benzene', 'C6H6', ''
    STYRENE = 3, 'Styren', 'Styrene', 'C8H8', ''
    TOLUENE = 4, 'Toluol', 'Toluene', 'IUPAC', ''
    TETRACHLOROETHYLENE = 5, 'Tetrachlorethen', 'Tetrachloroethylene', 'C4CI4', ''
    XYLENE = 6, 'Hexan', 'Xylene', 'C8H10', ''
    HEXANE  = 7, 'Styren', 'Hexane', 'C6H14', ''
    OCTANE = 8, 'Octane', 'Octane', 'C8H18', ''
    CYCLOPENTANE  = 9, 'Cyclopentan', 'Cyclopentane', 'C5H10', ''
    METHANOL = 10, 'Methanol', 'Methanol', 'CH3OH', ''
    ETHANOL = 11, 'Ethanol', 'Ethanol', 'C2H6O', ''
    PENTANOL_1 = 12, '1-Pentanol', '1-Pentanol', 'C5H12O', ''
    ACETONE = 13, 'Aceton', 'Acetone', 'C3H6O', ''
    ETHYLENE_OXIDE = 14, 'Ethylenoxid', 'ethylene Oxide', 'C2H4O', ''
    ACETALDEHYDE = 15, 'Acetaldehyd', 'Acetaldehyde ue', 'CH3-CHO', ''
    ACETIC_ACID = 16, 'Essigsäure', 'Acetic Acid', 'CH3COOH', ''
    PROPIOICE_ACID = 17, 'Propionsäure', 'Propionice Acid', 'C3H6O2', ''
    VALERIC_ACID = 18, 'Valeriansäure', 'Valeric Acid', 'C5H10O2', ''
    BUTYRIC_ACID = 19, 'Buttersäure', 'Butyric Acid', 'C4H8O2', ''
    AMMONIAC = 20, 'Ammoniak', 'Ammoniac', 'NH3', ''
    HYDROGEN_SULFIDE = 22, 'Schwefelwasserstoff', 'Hydrogen Sulfide', 'H2S', ''
    DIMETHYLSULFIDE = 23, 'Dimethylsulfid', 'Dimethylsulfide', 'C2H6S', ''
    BUTYL_ALCOHOL = 24, '1-Butanol', '2-Butanol butyl Alcohol', 'C4H10O', ''
    METHYLPROPANOL_2 = 25, '2-Methyl-1-propanol', '2-Methylpropanol', 'C4H10O', ''
    DIETHYL_ETHER = 26, 'Diethylether', 'Diethyl ether', 'C2H52O', ''
    NAPHTHALENE = 27, 'Naphthalin', 'Naphthalene', 'C10H8', ''
    PHENYLCYCLOHEXENE_4 = 28, '4-Phenylcyclohexene', '4-Phenylcyclohexene', 'C12H14', ''
    LIMONENE = 29, 'Limonenen', 'Limonene', 'C10H16', ''
    TRICHLOROETHYLENE = 30, 'Trichlorethen', 'Trichloroethylene', 'C2HCl3', ''
    ISOVALERIC = 31, 'Isovaleriansäure', 'Isovaleric acid', 'C5H10O2', ''
    INDOLE = 32, 'Indol', 'Indole', 'C8H7N', ''
    CADAVERINE = 33, 'Cadaverin', 'Cadaverine', 'C5H14N2', ''
    PUTRESCINE = 34, 'Putrescin', 'Putrescine', 'C4H12N2', ''
    CAPROIC_ACID = 35, 'Capronsäure', 'Caproic acid', 'C6H12O2', ''
    OZONE = 255, 'Ozon', 'Ozone', 'O3', ''


class _AirQualitySensor(EEP):
    metadata = EEPMetadata("", "Air quality sensor", "VOC concentration with substance type and unit.", 0x07, (
        EEPFieldMetadata("concentration", "VOC concentration.", value_range=(0.0, 167769.6)),
        EEPFieldMetadata("voc_type", "Measured VOC substance.", data_type="enum"),
        EEPFieldMetadata("voc_unit", "Concentration unit.", data_type="enum", values={0: "ppb", 1: "µg/m3"}),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        concentration:float = msg.data[0] * 255 + msg.data[1]
        
        voc_substance_type = None
        for t in VOC_SubstancesType:
            if t.index == int(msg.data[2]):
                voc_substance_type = t

        learn_button = (msg.data[3] & 0x08) >> 3

        if (msg.data[3] & 0x04) == 0:
            voc_substance_unit = VOC_Unit.PPB
        else:
            voc_substance_unit = VOC_Unit.MGM3

        multi:float = 0.01 * 10** int(msg.data[3] & 0x3)
        
        return cls(concentration*multi, voc_substance_type, voc_substance_unit, learn_button)

    def encode_message(self, address):
        raise Exception("NOT IMPLEMENTED!")

    def __init__(self, concentration:float=0, voc_type:VOC_SubstancesType=VOC_SubstancesType.VOCT_TOTAL, voc_unit:VOC_Unit=VOC_Unit.PPB, learn_button:int=1):
        self._concentration = concentration
        self._voc_type = voc_type
        self._voc_unit = voc_unit
        self._learn_button = learn_button
        
    @property
    def concentration(self):
        return self._concentration

    @property
    def voc_type(self) -> VOC_SubstancesType:
        return self._voc_type
    
    @property
    def voc_unit(self) -> VOC_Unit:
        return self._voc_unit
    
    @property
    def concentration(self) -> float:
        return self._concentration

class A5_09_0C(_AirQualitySensor):
    """Air quality sensor"""

class _CO2TemperatureHumiditySensor(EEP):
    metadata = EEPMetadata("", "CO2, temperature and humidity sensor",
        "Indoor-air sensor telegram with carbon dioxide, temperature and relative humidity.", 0x07, (
        EEPFieldMetadata("humidity", "Relative humidity.", "%", (0.0, 100.0)),
        EEPFieldMetadata("co2", "Carbon dioxide concentration.", "ppm", (0, 2550)),
        EEPFieldMetadata("temperature", "Measured temperature.", "°C", (0.0, 51.0)),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError

        # Data_byte3 = Humidity 0..100% (0..200)
        humidity = (msg.data[0] / 200.0) * 100.0

        # Data_byte2 = CO2 value 0..2550ppm (0..255)
        co2 = msg.data[1] * 10

        # Data_byte1 = Temperature 0..51°C (0..255)
        temperature = (msg.data[2] / 255.0) * 51.0

        learn_button = (msg.data[3] & 0x08) >> 3

        return cls(humidity=humidity, co2=co2, temperature=temperature, learn_button=learn_button)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])

        hum_val = int((self.humidity / 100.0) * 200.0)
        data[0] = min(max(hum_val, 0), 200)

        co2_val = int(self.co2 / 10.0)
        data[1] = min(max(co2_val, 0), 255)

        temp_val = int((self.temperature / 51.0) * 255.0)
        data[2] = min(max(temp_val, 0), 255)

        data[3] = (self.learn_button << 3)

        status = 0x00

        return Regular4BSMessage(address, status, data, True)

    def __init__(self, humidity:float=0, co2:int=0, temperature:float=0, learn_button:int=1):
        self._humidity = humidity
        self._co2 = co2
        self._temperature = temperature
        self._learn_button = learn_button

    @property
    def humidity(self):
        return self._humidity

    @property
    def co2(self):
        return self._co2

    @property
    def temperature(self):
        return self._temperature
    
    @property
    def current_temperature(self):
        return self._temperature

    @property
    def learn_button(self):
        return self._learn_button
    
class A5_09_04(_CO2TemperatureHumiditySensor):
    """CO2, Temperature and Humidity Sensor"""


class _EltakoVOCSensor(EEP):
    """Eltako FLT58 VOC telegram (the Eltako A5-09-05 variant)."""
    metadata = EEPMetadata("", "VOC sensor",
        "Eltako VOC concentration from 0 to 500 (A5-09-05 telegram).", 0x07, (
        EEPFieldMetadata("concentration", "VOC concentration.", None, (0.0, 500.0)),
        EEPFieldMetadata("profile_marker", "Eltako profile marker (DB1/DB0).", data_type="integer", value_range=(0, 255)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        raw = (msg.data[0] << 8) | msg.data[1]
        concentration = raw / 65535.0 * 500.0
        return cls(concentration, msg.data[2], msg.data[3])

    def encode_message(self, address):
        if not 0.0 <= self.concentration <= 500.0:
            raise ValueError("VOC concentration must be between 0 and 500")
        raw = int(self.concentration / 500.0 * 65535.0)
        data = bytearray((raw >> 8, raw & 0xFF, self.profile_marker, self.profile_type))
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def concentration(self):
        return self._concentration

    @property
    def profile_marker(self):
        return self._profile_marker

    @property
    def profile_type(self):
        return self._profile_type

    def __init__(self, concentration=0.0, profile_marker=0x1B, profile_type=0x0A):
        self._concentration = concentration
        self._profile_marker = profile_marker
        self._profile_type = profile_type


class A5_09_05(_EltakoVOCSensor):
    """Eltako VOC sensor telegram used by FLT58."""

# ======================================
# MARK: - Central Command
# ======================================

class _CentralCommand(EEP):
    metadata = EEPMetadata("", "Central command", "Central gateway command for switching, dimming and controller functions.", 0x07, (
        EEPFieldMetadata("command", "Command variant.", data_type="enum", values={1: "switching", 2: "dimming", 3: "setpoint shift", 4: "basic setpoint", 5: "control variable", 6: "fan stage", 7: "blind/shutter"}),
        EEPFieldMetadata("switching", "Switching parameters: time, switch, delay/duration and optional actuator lock.", data_type="object"),
        EEPFieldMetadata("dimming", "Dimming command parameters.", data_type="object"),
        EEPFieldMetadata("setpoint_shift", "Relative temperature setpoint shift.", "K", (-12.7, 12.8)),
        EEPFieldMetadata("basic_setpoint", "Absolute basic setpoint.", "°C", (0.0, 51.2)),
        EEPFieldMetadata("control_variable", "Controller output override.", "%", (0.0, 100.0)),
        EEPFieldMetadata("fan_stage", "Fan stage override parameters.", data_type="object"),
        EEPFieldMetadata("blind", "Blind/shutter central-command parameters.", data_type="object"),
        EEPFieldMetadata("learn_button", "Learn button flag for the selected command.", data_type="boolean", value_range=(0, 1)),
    ))
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        command = msg.data[0]
        
        if command == 0x01:
            time = ((msg.data[1] << 8) | msg.data[2]) / 10.0
            learn_button = (msg.data[3] & 0x08) >> 3
            lock = (msg.data[3] & 0x04) >> 2
            delay_or_duration = (msg.data[3] & 0x02) >> 1
            switching_command = msg.data[3] & 0x01
            
            switching = CentralCommandSwitching(time, learn_button, lock, delay_or_duration, switching_command)
            
            return cls(command=command, switching=switching)
        elif command == 0x02:
            dimming_value = msg.data[1]
            ramping_time = msg.data[2]
            learn_button = (msg.data[3] & 0x08) >> 3
            dimming_range = (msg.data[3] & 0x04) >> 2
            store_final_value = (msg.data[3] & 0x02) >> 1
            switching_command = msg.data[3] & 0x01
            
            dimming = CentralCommandDimming(dimming_value, ramping_time, learn_button, dimming_range, store_final_value, switching_command)
            
            return cls(command=command, dimming=dimming)
        elif command == 0x03:
            return cls(command=command, setpoint_shift=msg.data[2] / 10.0 - 12.7,
                       learn_button=(msg.data[3] >> 3) & 1)
        elif command == 0x04:
            return cls(command=command, basic_setpoint=msg.data[2] * 0.2,
                       learn_button=(msg.data[3] >> 3) & 1)
        elif command == 0x05:
            control = CentralCommandControlVariable(
                control_variable=msg.data[2] / 255.0 * 100.0,
                controller_mode=(msg.data[3] >> 5) & 0x03,
                controller_state=(msg.data[3] >> 4) & 1,
                learn_button=(msg.data[3] >> 3) & 1,
                energy_holdoff=(msg.data[3] >> 2) & 1,
                occupancy=msg.data[3] & 0x03)
            return cls(command=command, control_variable=control)
        elif command == 0x06:
            return cls(command=command, fan_stage=CentralCommandFanStage(
                fan_stage=msg.data[2], learn_button=(msg.data[3] >> 3) & 1))
        elif command == 0x07:
            return cls(command=command, blind=CentralCommandBlind(
                parameter_1=msg.data[1], parameter_2=msg.data[2],
                function=(msg.data[3] >> 4) & 0x0F,
                learn_button=(msg.data[3] >> 3) & 1,
                send_status=(msg.data[3] >> 2) & 1,
                position_angle=(msg.data[3] >> 1) & 1,
                service_mode=msg.data[3] & 1))
        else:
            raise NotImplementedError

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        
        data[0] = self.command

        if self.command == 0x01:
            data[3] = self.switching.switching_command
            data[3] = data[3] | (self.switching.delay_or_duration << 1)
            data[3] = data[3] | (self.switching.lock << 2)
            data[3] = data[3] | (self.switching.learn_button << 3)
            data[2] = int(self.switching.time * 10) & 0xFF
            data[1] = int(self.switching.time * 10) >> 8
        elif self.command == 0x02:
            data[3] = self.dimming.switching_command
            data[3] = data[3] | (self.dimming.store_final_value << 1)
            data[3] = data[3] | (self.dimming.dimming_range << 2)
            data[3] = data[3] | (self.dimming.learn_button << 3)
            data[2] = self.dimming.ramping_time
            data[1] = self.dimming.dimming_value
        elif self.command == 0x03:
            if not -12.7 <= self.setpoint_shift <= 12.8:
                raise ValueError("Setpoint shift must be between -12.7 and 12.8 K")
            data[2] = min(255, max(0, round((self.setpoint_shift + 12.7) * 10)))
            data[3] = self.learn_button << 3
        elif self.command == 0x04:
            if not 0.0 <= self.basic_setpoint <= 51.2:
                raise ValueError("Basic setpoint must be between 0 and 51.2 °C")
            data[2] = min(255, max(0, round(self.basic_setpoint / 0.2)))
            data[3] = self.learn_button << 3
        elif self.command == 0x05:
            control = self.control_variable
            if not 0.0 <= control.control_variable <= 100.0:
                raise ValueError("Control variable must be between 0 and 100 percent")
            if control.controller_mode not in range(4) or control.occupancy not in range(4):
                raise ValueError("Controller mode and occupancy must be 2-bit values")
            data[2] = round(control.control_variable / 100.0 * 255)
            data[3] = ((control.controller_mode & 0x03) << 5) | ((control.controller_state & 1) << 4) | \
                      ((control.learn_button & 1) << 3) | ((control.energy_holdoff & 1) << 2) | (control.occupancy & 0x03)
        elif self.command == 0x06:
            if self.fan_stage.fan_stage not in (0, 1, 2, 3, 255):
                raise ValueError("Fan stage must be 0..3 or 255 for automatic")
            data[2] = self.fan_stage.fan_stage
            data[3] = self.fan_stage.learn_button << 3
        elif self.command == 0x07:
            blind = self.blind
            for name in ("parameter_1", "parameter_2", "function"):
                if not 0 <= getattr(blind, name) <= 255:
                    raise ValueError(f"{name} must be a byte")
            if not 0 <= blind.function <= 11:
                raise ValueError("Blind function must be between 0 and 11")
            data[1] = blind.parameter_1
            data[2] = blind.parameter_2
            data[3] = ((blind.function & 0x0F) << 4) | ((blind.learn_button & 1) << 3) | \
                      ((blind.send_status & 1) << 2) | ((blind.position_angle & 1) << 1) | (blind.service_mode & 1)
        else:
            raise NotImplementedError

        status = 0x00

        return Regular4BSMessage(address, status, data, True)

    @property
    def command(self):
        return self._command
        
    @property
    def switching(self):
        return self._switching
        
    @property
    def dimming(self):
        return self._dimming

    @property
    def setpoint_shift(self):
        return self._setpoint_shift.value if self._setpoint_shift is not None else None

    @property
    def basic_setpoint(self):
        return self._basic_setpoint.value if self._basic_setpoint is not None else None

    @property
    def control_variable(self): return self._control_variable

    @property
    def fan_stage(self): return self._fan_stage

    @property
    def blind(self): return self._blind

    @property
    def learn_button(self):
        """LRN flag for command variants 0x03 through 0x06."""
        for value in (self._setpoint_shift, self._basic_setpoint, self._control_variable, self._fan_stage, self._blind):
            if value is not None:
                return value.learn_button
        return 0

    def __init__(self, command, switching=None, dimming=None, setpoint_shift=None,
                 basic_setpoint=None, control_variable=None, fan_stage=None,
                 learn_button=1, blind=None):
        self._command = command
        self._switching = (CentralCommandSwitching(**switching)
                           if isinstance(switching, dict) else switching)
        self._dimming = (CentralCommandDimming(**dimming)
                         if isinstance(dimming, dict) else dimming)
        self._setpoint_shift = setpoint_shift if isinstance(setpoint_shift, CentralCommandSetpointShift) else (CentralCommandSetpointShift(setpoint_shift, learn_button) if setpoint_shift is not None else None)
        self._basic_setpoint = basic_setpoint if isinstance(basic_setpoint, CentralCommandBasicSetpoint) else (CentralCommandBasicSetpoint(basic_setpoint, learn_button) if basic_setpoint is not None else None)
        self._control_variable = (CentralCommandControlVariable(**control_variable)
                                  if isinstance(control_variable, dict) else control_variable)
        self._fan_stage = (CentralCommandFanStage(**fan_stage)
                           if isinstance(fan_stage, dict) else
                           (fan_stage if isinstance(fan_stage, CentralCommandFanStage)
                            else (CentralCommandFanStage(fan_stage, learn_button)
                                  if fan_stage is not None else None)))
        self._blind = (CentralCommandBlind(**blind)
                       if isinstance(blind, dict) else blind)

class CentralCommandSwitching:
    """Parameters for A5-38-08 command 0x01 (switching).

    ``lock`` requests an actuator lock.  With ``lock=1`` the actuator accepts
    no other commands until the timer expires; ``time=0`` means an unlimited
    lock.  An explicit unlock command is the exception and remains accepted.
    The same timer is used as a delay or switching duration according to
    ``delay_or_duration`` when the command is not a lock operation.
    """
    @property
    def time(self):
        return self._time

    @property
    def learn_button(self):
        return self._learn_button

    @property
    def lock(self):
        """Whether the target actuator shall ignore commands temporarily."""
        return self._lock

    @property
    def delay_or_duration(self):
        return self._delay_or_duration

    @property
    def switching_command(self):
        return self._switching_command

    def __init__(self, time, learn_button, lock, delay_or_duration, switching_command):
        self._time = time
        self._learn_button = learn_button
        self._lock = lock
        self._delay_or_duration = delay_or_duration
        self._switching_command = switching_command

class CentralCommandDimming:
    """Parameters for A5-38-08 command 0x02 (absolute dimming)."""
    @property
    def dimming_value(self):
        return self._dimming_value

    @property
    def ramping_time(self):
        return self._ramping_time

    @property
    def learn_button(self):
        return self._learn_button

    @property
    def dimming_range(self):
        return self._dimming_range

    @property
    def store_final_value(self):
        return self._store_final_value

    @property
    def switching_command(self):
        return self._switching_command

    def __init__(self, dimming_value, ramping_time, learn_button, dimming_range, store_final_value, switching_command):
        self._dimming_value = dimming_value
        self._ramping_time = ramping_time
        self._learn_button = learn_button
        self._dimming_range = dimming_range
        self._store_final_value = store_final_value
        self._switching_command = switching_command


class CentralCommandSetpointShift:
    """Parameters for command 0x03, a relative setpoint shift in kelvin."""
    def __init__(self, value, learn_button=1):
        self.value = value
        self.learn_button = learn_button


class CentralCommandBasicSetpoint:
    """Parameters for command 0x04, an absolute basic setpoint in Celsius."""
    def __init__(self, value, learn_button=1):
        self.value = value
        self.learn_button = learn_button


class CentralCommandControlVariable:
    """Parameters for command 0x05, controller override and occupancy."""
    def __init__(self, control_variable=0.0, controller_mode=0, controller_state=0,
                 learn_button=1, energy_holdoff=0, occupancy=0):
        self.control_variable = control_variable
        self.controller_mode = controller_mode
        self.controller_state = controller_state
        self.learn_button = learn_button
        self.energy_holdoff = energy_holdoff
        self.occupancy = occupancy


class CentralCommandFanStage:
    """Parameters for command 0x06; stage 0..3 or 255 for automatic."""
    def __init__(self, fan_stage=255, learn_button=1):
        self.fan_stage = fan_stage
        self.learn_button = learn_button


class CentralCommandBlind:
    """Parameters for command 0x07, the common blind/shutter command."""
    def __init__(self, parameter_1=0, parameter_2=0, function=0,
                 learn_button=1, send_status=0, position_angle=0,
                 service_mode=0):
        self.parameter_1 = parameter_1
        self.parameter_2 = parameter_2
        self.function = function
        self.learn_button = learn_button
        self.send_status = send_status
        self.position_angle = position_angle
        self.service_mode = service_mode

class A5_38_08(_CentralCommand):
    """Central switching/dimming command for gateway-to-actuator control.

    Commands ``0x01`` through ``0x07`` cover switching, dimming, HVAC
    controller values, fan stages and blind/shutter control. This EEP
    represents commands, not a guaranteed feedback/status telegram.
    """
    DEFAULT_VALUES = {
        "command": 1,
        "switching": {
            "time": 0.0,
            "learn_button": 1,
            "lock": 0,
            "delay_or_duration": 0,
            "switching_command": 0,
        },
    }

# ======================================
# MARK: - Eltako Gateway Switching
# ======================================

class _EltakoSwitchingCommand(EEP):
    metadata = EEPMetadata("", "Eltako switching command", "RPS switching command used by an Eltako gateway.", 0x05, (
        EEPFieldMetadata("state", "Requested switch state.", data_type="boolean", value_range=(0, 1)),
    ))
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x05:
            raise WrongOrgError
        
        state = (msg.data[0] & 0x20) >> 5
        
        return cls(state)

    def encode_message(self, address):
        data = bytearray([0])
        data[0] = 0x50 | (self.state << 5)
        
        status = 0x30
        
        return RPSMessage(address, status, data, True)

    @property
    def state(self):
        return self._state

    def __init__(self, state):
        self._state = state

class M5_38_08(_EltakoSwitchingCommand):
    DEFAULT_VALUES = {"state": 0}
    """Eltako Gateway Switching - This is implemented pretty rudimentary"""


# ======================================
# MARK: - Heating and Cooling
# ======================================

class _TempControl(EEP):
    metadata = EEPMetadata("", "Thermostat", "Current and desired temperature control telegram.", 0x07, (
        EEPFieldMetadata("target_temperature", "Desired temperature.", "°C", (8.0, 30.0)),
        EEPFieldMetadata("current_temperature", "Current temperature.", "°C", (0.0, 40.0)),
    ))
    max_cur_temp:float = 40
    min_des_temp:float = 8
    max_des_temp:float = 30
    usr:float = 255.0 # unscaled range 

    @classmethod
    def decode_message(cls, msg):
        if msg.org == 0x07:

            
            # reversed range (from 40° to 0°)
            current_temp = ((cls.usr - msg.data[2]) / cls.usr) * cls.max_cur_temp
            # range from 8° to 30°
            target_temp = cls.min_des_temp + (msg.data[1] / cls.usr) * (cls.max_des_temp - cls.min_des_temp)

            return cls(target_temp, current_temp)
        else:
            raise WrongOrgError

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])

        # reversed range (from 40° to 0°)
        data[2] = int((self.max_cur_temp - self.current_temperature) / self.max_cur_temp * self.usr)
        # range from 8° to 30°
        data[1] = int((self.target_temperature - self.min_des_temp) / (self.max_des_temp - self.min_des_temp) * self.usr)
        
        status = 0x00

        return Regular4BSMessage(address, status, data, True)
    
    @property
    def target_temperature(self):
        return self._target_temp
    
    @property
    def current_temperature(self):
        return self._current_temp
    
    def __init__(self, target_temp:float=0, current_temp:float=0):
        self._target_temp = target_temp
        self._current_temp = current_temp


class A5_10_03(_TempControl):
    """Thermostat - current and desired temperature"""

class _HeatingCooling(EEP):
    metadata = EEPMetadata("", "Heating and cooling controller",
        "Temperature controller telegram with mode and controller priority.", 0x07, (
        EEPFieldMetadata("mode", "Heating/cooling operating mode.", data_type="enum"),
        EEPFieldMetadata("target_temperature", "Desired temperature.", "°C", (0.0, 40.0)),
        EEPFieldMetadata("current_temperature", "Current temperature.", "°C", (0.0, 40.0)),
        EEPFieldMetadata("priority", "Controller priority.", data_type="enum"),
    ))
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    CAPABILITY_FIELD_ALIASES = {
        "target_temperature": "target_temp",
        "current_temperature": "current_temp",
    }
    min_temp:float = 0
    max_temp:float = 40
    usr:float = 255.0 # unscaled range 

    class ControllerPriority(DefaultEnum):
        ## TT = Target Temperature
        ## CT = Current Temperature
        AUTO = (1, 0x0E, 'Auto')                      # 00-TT-00-0E   no Priority (thermostat and controller have same prio)
        HOME_AUTOMATION = (2, 0x08, 'Home Assistant') # 00-TT-00-08   only values from softare controller, registered in actuator, are considered 
        THERMOSTAT = (3, 0x0E, 'Thermostat')          # 00-00-00-0E   only values from thermostat, registered in actuator, are considered (disables softeare controller)
        LIMIT = (4, 0x0A, 'Limited Thermostat Range (±3°K)') # 00-TT-00-0A   Controller defines target temperature and thermostat can change it in a range of -3 to + 3 degree
        ACTUATOR_ACK = (5, 0x0F, 'Actuator Response') # 00-TT-CT-0F

        # DB0.1 = 1: no Prio [0E]
        # DB0.1 = 0: Prio   [0A,08]
        # DB0.2 = 1: limits thermostat range to +/-3°K [0A]

    class HeaterMode(Enum):
        NORMAL = 0x70                       # normal mode
        STAND_BY_2_DEGREES = 0x30           # -2°K degree off-set mode              
        NIGHT_SET_BACK_4_DEGREES = 0x50     # night set back (-4°K)
        OFF = 0x10                          # Off
        UNKNOWN = 0x00

    @classmethod
    def decode_message(cls, msg):
        if msg.org == 0x07:

            priority = cls.ControllerPriority.find_by_code(msg.data[3])
            # reversed range (from 40° to 0°)
            current_temp = ((cls.usr - msg.data[2]) / cls.usr) * cls.max_temp
            target_temp = (msg.data[1] / cls.usr) * cls.max_temp
            
            try:
                mode = cls.HeaterMode(msg.data[0])
                if mode.value == 0 and target_temp == 0:
                    mode = cls.HeaterMode.OFF
            except:
                mode = cls.HeaterMode.UNKNOWN

            return cls(mode, target_temp, current_temp, priority)
        else:
            raise WrongOrgError

    def encode_message(self, address):
        if not self.min_temp <= self.current_temperature <= self.max_temp:
            raise ValueError(
                "%s field 'current_temp' must be between %s and %s °C; got %r"
                % (self.eep_string, self.min_temp, self.max_temp, self.current_temperature)
            )
        if not self.min_temp <= self.target_temperature <= self.max_temp:
            raise ValueError(
                "%s field 'target_temp' must be between %s and %s °C; got %r"
                % (self.eep_string, self.min_temp, self.max_temp, self.target_temperature)
            )
        data = bytearray([0, 0, 0, 0])

        data[3] = self.priority.code

        # reversed range (from 40° to 0°)
        data[2] = int((self.max_temp - self.current_temperature) / self.max_temp * self.usr)

        data[1] = int(self.target_temperature / self.max_temp * self.usr)
        
        data[0] = self.mode.value
        
        status = 0x80

        return Regular4BSMessage(address, status, data, True)

    @classmethod
    def encode_priority_command(cls, address, priority, *, target_temp=None,
                                current_temp=0.0, mode=None):
        """Encode a priority-only A5-10-06 command.

        ``THERMOSTAT`` is represented by the documented ``00-00-00-0E``
        payload and therefore does not require a synthetic 40 °C target.
        Other priorities require an explicit target temperature.  This keeps
        the wire-level distinction available to integrations without changing
        the historical constructor or ``encode_message`` API.
        """
        if not isinstance(priority, cls.ControllerPriority):
            priority = cls.ControllerPriority.find_by_code(priority) or cls.ControllerPriority(priority)
        if mode is None:
            mode = cls.HeaterMode.NORMAL
        if priority is cls.ControllerPriority.THERMOSTAT:
            target_temp = 0.0 if target_temp is None else target_temp
        elif target_temp is None:
            raise ValueError(
                "%s field 'target_temp' is required for priority %s"
                % (cls.eep_string, priority.name)
            )
        return cls(mode, target_temp, current_temp, priority).encode_message(address)

    @property
    def mode(self) -> HeaterMode:
        if self._mode is None or self._mode == 0:
            return self.HeaterMode.NORMAL
        return self._mode
    
    @property
    def target_temperature(self):
        return self._target_temp
    
    @property
    def current_temperature(self):
        return self._current_temp
    
    @property
    def priority(self) -> ControllerPriority:
        if self._priority is None or self._priority == 0:
            return self.ControllerPriority.AUTO
        return self._priority

    def __init__(self, mode:HeaterMode=HeaterMode.NORMAL, target_temp:float=40, current_temp:float=min_temp, priority: ControllerPriority=ControllerPriority.AUTO):
        # Keep the historical ``0`` sentinel accepted by the constructor;
        # the property exposes it as NORMAL for backwards compatibility.
        self._mode  = (mode if isinstance(mode, self.HeaterMode) or mode == 0
                       else self.HeaterMode(mode))
        self._target_temp = target_temp
        self._current_temp = current_temp
        # ``0`` was historically accepted as the AUTO sentinel.  Do not
        # tighten that legacy constructor input while advertising the valid
        # wire default (0x0E) through the capability contract.
        self._priority = (priority if isinstance(priority, self.ControllerPriority)
                          or priority in (None, 0) else
                          self.ControllerPriority.find_by_code(priority) or
                          self.ControllerPriority(priority))


class A5_10_06(_HeatingCooling):
    """Heating and Cooling"""

    DEFAULT_VALUES = {"mode": 0x70, "target_temp": 40.0,
                      "current_temp": 0.0, "priority": 0x0E}

class _HeatingCoolingHumidity(EEP):
    metadata = EEPMetadata("", "Heating, cooling and humidity controller",
        "Temperature and humidity values for heating/cooling control.", 0x07, (
        EEPFieldMetadata("current_temperature", "Current temperature.", "°C"),
        EEPFieldMetadata("target_temperature", "Desired temperature.", "°C"),
        EEPFieldMetadata("humidity", "Relative humidity.", "%", (0.0, 100.0)),
    ))
    temp_min = 0.0
    temp_max = 40.0
    usr = 250.0 # unscaled range 
    usr_tt = 255.0 # unscaled range for target temperature

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        target_temperature = (msg.data[0] / cls.usr) * (cls.temp_max - cls.temp_min) + cls.temp_min
        # 0 .. 100%
        humidity = (msg.data[1] / cls.usr) * 100.0
        # -20°C .. +60°C
        current_temperature = (msg.data[2] / cls.usr) * (cls.temp_max - cls.temp_min) + cls.temp_min
        
        return cls(current_temperature, target_temperature, humidity)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        data[0] = int((self._target_temperature / (self.temp_max - self.temp_min)) * self.usr)
        data[1] = int((self._humidity / 100.0) * self.usr)
        data[2] = int((self._current_temperature / (self.temp_max - self.temp_min)) * self.usr)
        data[3] = 8 # data telegram
        
        status = 0x00

        return Regular4BSMessage(address, status, data, True)

    @property
    def current_temperature(self):
        return self._current_temperature
    
    @property
    def target_temperature(self):
        return self._target_temperature
    
    @property
    def humidity(self):
        return self._humidity
    
    def __init__(self, current_temperature:int=0, target_temperature:int=0, humidity:int=0):
        self._current_temperature = current_temperature
        self._target_temperature = target_temperature
        self._humidity = humidity


class A5_10_12(_HeatingCoolingHumidity):
    """Temperature Controller Command"""


class _ValveAndTemperatureSensor(EEP):
    """Eltako FKS-H A5-20-04 status telegram."""
    metadata = EEPMetadata("", "Valve and temperature sensor",
        "FKS-H valve position, actual temperature and selected status data.", 0x07, (
        EEPFieldMetadata("valve_position", "Valve position.", "%", (0.0, 100.0)),
        EEPFieldMetadata("actual_temperature", "Actual room temperature from DB1.", "°C", (10.0, 30.0)),
        EEPFieldMetadata("temperature", "Feed or setpoint temperature selected by DB0.", "°C"),
        EEPFieldMetadata("feed_temperature", "Feed temperature when DB0 is 0x08.", "°C", (20.0, 80.0)),
        EEPFieldMetadata("setpoint_temperature", "Setpoint temperature when DB0 is 0x0A.", "°C", (10.0, 30.0)),
        EEPFieldMetadata("error_code", "FKS-H error code when DB0 is 0x09.", data_type="integer", value_range=(0, 255)),
        EEPFieldMetadata("status", "FKS-H status marker (DB0).", data_type="enum", values={0x08: "feed temperature", 0x09: "error", 0x0A: "setpoint temperature"}),
        EEPFieldMetadata("battery_empty", "Battery-empty error status.", data_type="boolean", value_range=(0, 1)),
    ))
    DEFAULT_VALUES = {"valve_position": 0.0, "temperature": 20.0,
                      "status": 0x08, "actual_temperature": 20.0}
    ENCODABLE = True
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    STATUS_FEED = 0x08
    STATUS_ERROR = 0x09
    STATUS_SETPOINT = 0x0A
    TEACH_IN = bytes.fromhex("80 20 45 80")

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        if len(msg.data) != 4:
            raise ValueError("A5-20-04 payload length must be exactly 4 bytes")
        status = msg.data[3]
        if status not in (cls.STATUS_FEED, cls.STATUS_ERROR, cls.STATUS_SETPOINT):
            raise ValueError("A5-20-04 field 'status' must be 0x08, 0x09 or 0x0A")
        valve_position = float(msg.data[0])
        actual_temperature = 10.0 + msg.data[2] / 255.0 * 20.0
        if status == cls.STATUS_FEED:
            temperature = 20.0 + msg.data[1] / 255.0 * 60.0
        elif status == cls.STATUS_SETPOINT:
            temperature = 10.0 + msg.data[1] / 255.0 * 20.0
        else:
            temperature = float(msg.data[1])
        return cls(valve_position, temperature, status, actual_temperature,
                   msg.data[1] if status == cls.STATUS_ERROR else None)

    def encode_message(self, address):
        if not 0.0 <= self.valve_position <= 100.0:
            raise ValueError("Valve position must be between 0 and 100 percent")
        if self.status not in (self.STATUS_FEED, self.STATUS_ERROR, self.STATUS_SETPOINT):
            raise ValueError("A5-20-04 field 'status' must be 0x08, 0x09 or 0x0A")
        if not 10.0 <= self.actual_temperature <= 30.0:
            raise ValueError("A5-20-04 field 'actual_temperature' must be between 10 and 30 °C")
        if self.status == self.STATUS_FEED:
            if not 20.0 <= self.temperature <= 80.0:
                raise ValueError("A5-20-04 field 'temperature' must be between 20 and 80 °C for status 0x08")
            raw_temperature = (self.temperature - 20.0) / 60.0 * 255.0
        elif self.status == self.STATUS_SETPOINT:
            if not 10.0 <= self.temperature <= 30.0:
                raise ValueError("A5-20-04 field 'temperature' must be between 10 and 30 °C for status 0x0A")
            raw_temperature = (self.temperature - 10.0) / 20.0 * 255.0
        else:
            if not 0 <= self.error_code <= 255:
                raise ValueError("A5-20-04 field 'error_code' must be between 0 and 255")
            raw_temperature = self.error_code
        actual_raw = (self.actual_temperature - 10.0) / 20.0 * 255.0
        data = bytearray((int(self.valve_position), int(raw_temperature),
                          int(actual_raw), self.status))
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def valve_position(self):
        return self._valve_position

    @property
    def temperature(self):
        return self._temperature

    @property
    def actual_temperature(self):
        return self._actual_temperature

    @property
    def feed_temperature(self):
        return self.temperature if self.status == self.STATUS_FEED else None

    @property
    def setpoint_temperature(self):
        return self.temperature if self.status == self.STATUS_SETPOINT else None

    @property
    def error_code(self):
        return self._error_code

    @property
    def status(self):
        return self._status

    @property
    def battery_empty(self):
        return self.status == 0x09 and self.temperature == 0x12

    def __init__(self, valve_position=0.0, temperature=20.0, status=0x08,
                 actual_temperature=20.0, error_code=None):
        self._valve_position = valve_position
        self._temperature = temperature
        self._status = status
        self._actual_temperature = actual_temperature
        self._error_code = (temperature if status == self.STATUS_ERROR and error_code is None
                            else (0 if error_code is None else error_code))


class A5_20_04(_ValveAndTemperatureSensor):
    """Eltako FKS-H valve and temperature telegram."""


class MD15Reply(Regular4BSMessage):
    """Outgoing A5-20-01 message for a bidirectional MD15 actuator."""


# Descriptive alias retained for callers that prefer the generic message name.
MD15Message = MD15Reply


class A5_20_01(EEP):
    """MD15-FTL-HE battery-powered bidirectional heating actuator.

    The actuator reports status with an A5 4BS telegram.  The payload is
    ``DB3..DB0``: valve position, diagnostics, internal temperature and the
    LRN/emergency-mode flags.  Controller-to-actuator telegrams reuse the
    same EEP: DB3 selects either a valve position or a 0..40 °C setpoint,
    DB2 carries the inverted room temperature, and DB1 contains service and
    setpoint-selection flags.

    The public control encoder is explicit because the profile has two wire
    directions and no single constructor representation for both of them.
    The documented MD15 teach-in request is ``80 08 0A 87`` and its response
    is ``80 08 0A F0``.
    """

    metadata = EEPMetadata("", "MD15 heating actuator",
        "Bidirectional battery-powered heating valve actuator.", 0x07, (
        EEPFieldMetadata("valve_position", "Current valve position.", "%", (0.0, 100.0)),
        EEPFieldMetadata("current_temperature", "Internal actuator temperature.", "°C", (0.0, 40.0)),
        EEPFieldMetadata("service_mode", "Service mode is active.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("battery_ok", "Battery capacity is at least 10%.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("low_battery", "Battery capacity is below 10%.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("cover_open", "Battery cover contact is open.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("temperature_sensor_failure", "Internal temperature sensor failure.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("window_open", "Window-open detection is active.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("actuator_obstructed", "Actuator obstruction is reported.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "LRN/data telegram flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("self_controlled_mode", "Emergency/self-controlled mode.", data_type="boolean", value_range=(0, 1)),
    ))
    DEFAULT_VALUES = {}
    ENCODABLE = False
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    CONTROL_ENCODER = "encode_control_message"
    TEACH_IN = bytes.fromhex("80 08 0A 87")
    TEACH_IN_RESPONSE = bytes.fromhex("80 08 0A F0")

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        if len(msg.data) != 4:
            raise ValueError("A5-20-01 payload length must be exactly 4 bytes")

        db3, db2, db1, db0 = msg.data
        if db3 > 100:
            raise ValueError("A5-20-01 field 'valve_position' raw value must be 0..100")
        return cls(
            valve_position=float(db3),
            current_temperature=db1 * 40.0 / 255.0,
            service_mode=bool(db2 & 0x80),
            battery_ok=bool(db2 & 0x10),
            cover_open=bool(db2 & 0x08),
            temperature_sensor_failure=bool(db2 & 0x04),
            window_open=bool(db2 & 0x02),
            actuator_obstructed=bool(db2 & 0x01),
            learn_button=bool(db0 & 0x08),
            self_controlled_mode=bool(db0 & 0x04),
        )

    @classmethod
    def encode_teach_in_response(cls, address, *, status=0):
        """Build the MD15 response to ``80 08 0A 87`` teach-in."""
        return MD15Message(address, status, cls.TEACH_IN_RESPONSE, True)

    @classmethod
    def encode_control_message(cls, address, target_temperature,
                               room_temperature, *, valve_position=None,
                               valve_closed=False, summer_mode=False,
                               run_init=False, lift_set=False,
                               open_valve=False, setpoint_inverse=False,
                               service_mode=False, learn_button=True):
        """Build a controller-to-actuator A5-20-01 telegram.

        By default DB3 contains a temperature setpoint.  Pass
        ``valve_position`` to select the 0..100% position mode instead.
        ``valve_closed`` is retained as a convenient compatibility alias for
        the documented DB1 ``close valve`` bit.
        """
        cls._validate_temperature(target_temperature, "target_temperature")
        cls._validate_temperature(room_temperature, "room_temperature")
        if valve_position is not None and not 0.0 <= float(valve_position) <= 100.0:
            raise ValueError("A5-20-01 field 'valve_position' must be between 0 and 100 percent")
        if not isinstance(learn_button, bool) and learn_button not in (0, 1):
            raise ValueError("A5-20-01 field 'learn_button' must be 0 or 1")

        if valve_position is None:
            db3 = int(float(target_temperature) / 40.0 * 255.0)
            setpoint_temperature = True
        else:
            db3 = int(float(valve_position) / 100.0 * 100.0)
            setpoint_temperature = False
        db2 = int((40.0 - float(room_temperature)) / 40.0 * 255.0)
        db1 = ((0x80 if run_init else 0) | (0x40 if lift_set else 0) |
               (0x20 if open_valve else 0) | (0x10 if valve_closed else 0) |
               (0x08 if summer_mode else 0) | (0x04 if setpoint_temperature else 0) |
               (0x02 if setpoint_inverse else 0) | (0x01 if service_mode else 0))
        db0 = 0x08 if bool(learn_button) else 0x00
        return MD15Message(address, 0, bytes((db3, db2, db1, db0)), True)

    @staticmethod
    def _validate_temperature(value, field):
        if not 0.0 <= float(value) <= 40.0:
            raise ValueError("A5-20-01 field '%s' must be between 0 and 40 °C" % field)

    def __init__(self, valve_position=0.0, current_temperature=0.0,
                 service_mode=False, battery_ok=True, cover_open=False,
                 temperature_sensor_failure=False, window_open=False,
                 actuator_obstructed=False, learn_button=True,
                 self_controlled_mode=False):
        self.valve_position = float(valve_position)
        self.current_temperature = float(current_temperature)
        self.service_mode = bool(service_mode)
        self.battery_ok = bool(battery_ok)
        self.low_battery = not self.battery_ok
        self.cover_open = bool(cover_open)
        self.temperature_sensor_failure = bool(temperature_sensor_failure)
        self.window_open = bool(window_open)
        self.actuator_obstructed = bool(actuator_obstructed)
        self.learn_button = bool(learn_button)
        self.self_controlled_mode = bool(self_controlled_mode)

# ======================================
# MARK: - Weather station
# ======================================

class _WeatherStation(EEP):
    metadata = EEPMetadata("", "Weather station",
        "Weather station telegram with wind, temperature, light and rain data.", 0x07, (
        EEPFieldMetadata("identifier", "Weather telegram variant.", data_type="enum", values={1: "weather", 2: "sun position"}),
        EEPFieldMetadata("dawn_sensor", "Dawn/light sensor value.", value_range=(0.0, 999.0)),
        EEPFieldMetadata("temperature", "Measured temperature.", "°C"),
        EEPFieldMetadata("wind_speed", "Wind speed.", "m/s", (0.0, 70.0)),
        EEPFieldMetadata("day_night", "Day/night flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("rain_indication", "Rain indication.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("sun_west", "West-facing sunlight.", "%", (0.0, 150.0)),
        EEPFieldMetadata("sun_south", "South-facing sunlight.", "%", (0.0, 150.0)),
        EEPFieldMetadata("sun_east", "East-facing sunlight.", "%", (0.0, 150.0)),
        EEPFieldMetadata("hemisphere", "Hemisphere flag.", data_type="boolean", value_range=(0, 1)),
    ))
    temp_min = -40.0
    temp_max = 80.0
    
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        identifier = (msg.data[3] & 0xF0) >> 4
        learn_button = (msg.data[3] & 0x08) >> 3

        if identifier == 0x01:
            dawn_sensor = (msg.data[0] / 255.0) * 999.0
            temperature = cls.temp_min + ((msg.data[1] / 255.0) * (cls.temp_max - cls.temp_min))
            wind_speed = (msg.data[2] / 255.0) * 70.0
            day_night = (msg.data[3] & 0x04) >> 2
            rain_indication = (msg.data[3] & 0x02) >> 1
            
            return cls(identifier=identifier, learn_button=learn_button, dawn_sensor=dawn_sensor, temperature=temperature, wind_speed=wind_speed, day_night=day_night, rain_indication=rain_indication)
        elif identifier == 0x02:
            sun_west = (msg.data[0] / 255.0) * 150.0
            sun_south = (msg.data[1] / 255.0) * 150.0
            sun_east = (msg.data[2] / 255.0) * 150.0
            hemisphere = (msg.data[3] & 0x04) >> 2
            
            return cls(identifier=identifier, learn_button=learn_button, sun_west=sun_west, sun_south=sun_south, sun_east=sun_east, hemisphere=hemisphere)
        else:
            raise NotImplementedError

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        data[3] = (self.identifier & 0x0F) << 4
        
        if self.identifier == 0x01:
            data[3] = data[3] | (self.rain_indication << 1)
            data[3] = data[3] | (self.day_night << 2)
            data[3] = data[3] | (self.learn_button << 3)
            data[2] = int((self.wind_speed / 70.0) * 255.0)
            data[1] = int(((self.temperature - self.temp_min) / (self.temp_max - self.temp_min)) * 255.0)
            data[0] = int((self.dawn_sensor / 999.0) * 255.0)
        elif self.identifier == 0x02:
            data[3] = data[3] | (self.hemisphere << 2)
            data[3] = data[3] | (self.learn_button << 3)
            data[2] = int((self.sun_east / 150.0) * 255.0)
            data[1] = int((self.sun_south / 150.0) * 255.0)
            data[0] = int((self.sun_west / 150.0) * 255.0)
        else:
            raise NotImplementedError

        status = 0x00

        return Regular4BSMessage(address, status, data, True)

    @property
    def dawn_sensor(self):
        return self._dawn_sensor

    @property
    def temperature(self):
        return self._temperature

    @property
    def wind_speed(self):
        return self._wind_speed

    @property
    def identifier(self):
        return self._identifier

    @property
    def learn_button(self):
        return self._learn_button

    @property
    def day_night(self):
        return self._day_night

    @property
    def rain_indication(self):
        return self._rain_indication

    @property
    def sun_west(self):
        return self._sun_west

    @property
    def sun_south(self):
        return self._sun_south

    @property
    def sun_east(self):
        return self._sun_east

    @property
    def hemisphere(self):
        return self._hemisphere

    def __init__(self, identifier:int=1, learn_button:int=1,
        dawn_sensor=None, temperature=None, wind_speed=None, day_night=None, rain_indication=None,
        sun_west=None, sun_south=None, sun_east=None, hemisphere=None):
        self._dawn_sensor = dawn_sensor
        self._temperature = temperature
        self._wind_speed = wind_speed
        self._identifier = identifier
        self._learn_button = learn_button
        self._day_night = day_night
        self._rain_indication = rain_indication
        self._sun_west = sun_west
        self._sun_south = sun_south
        self._sun_east = sun_east
        self._hemisphere = hemisphere

class A5_13_01(_WeatherStation):
    """Weather station"""


class A5_13_02(_WeatherStation):
    """Sun-position telegram with west, south and east light sensors."""
    metadata = EEPMetadata("", "Sun-position sensor",
        "Three directional sunlight measurements and hemisphere indication.", 0x07, (
        EEPFieldMetadata("sun_west", "West-facing sunlight.", "klx", (0.0, 150.0)),
        EEPFieldMetadata("sun_south", "South-facing sunlight.", "klx", (0.0, 150.0)),
        EEPFieldMetadata("sun_east", "East-facing sunlight.", "klx", (0.0, 150.0)),
        EEPFieldMetadata("hemisphere", "Hemisphere flag (0 north, 1 south).", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "Learn bit.", data_type="boolean", value_range=(0, 1)),
    ))


class A5_13_04(EEP):
    """Clock and weekday telegram used by Eltako time transmitters."""
    metadata = EEPMetadata("", "Time and weekday",
        "Weekday, 24-hour/12-hour clock and teach-in indicator.", 0x07, (
        EEPFieldMetadata("weekday", "Weekday, Monday=1 through Sunday=7.", data_type="integer", value_range=(1, 7)),
        EEPFieldMetadata("hour", "Hour as transmitted on the wire.", "h", (0, 23), data_type="integer"),
        EEPFieldMetadata("minute", "Minute.", "min", (0, 59), data_type="integer"),
        EEPFieldMetadata("second", "Second.", "s", (0, 59), data_type="integer"),
        EEPFieldMetadata("time_format", "Clock format.", data_type="enum", values={0: "24h", 1: "12h"}),
        EEPFieldMetadata("am_pm", "AM/PM bit for 12-hour display.", data_type="enum", values={0: "AM", 1: "PM"}),
        EEPFieldMetadata("learn_button", "Learn bit.", data_type="boolean", value_range=(0, 1)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        identifier = (msg.data[3] >> 4) & 0x0F
        if identifier != 0x04:
            raise NotImplementedError
        return cls(
            weekday=(msg.data[0] >> 5) & 0x07,
            hour=msg.data[0] & 0x1F,
            minute=msg.data[1] & 0x3F,
            second=msg.data[2] & 0x3F,
            learn_button=(msg.data[3] >> 3) & 1,
            time_format=(msg.data[3] >> 2) & 1,
            am_pm=(msg.data[3] >> 1) & 1,
        )

    def encode_message(self, address):
        if not 1 <= self.weekday <= 7 or not 0 <= self.hour <= 23:
            raise ValueError("weekday/hour is outside the A5-13-04 range")
        if not 0 <= self.minute <= 59 or not 0 <= self.second <= 59:
            raise ValueError("minute/second is outside the A5-13-04 range")
        data = bytes(((self.weekday << 5) | self.hour, self.minute,
                      self.second, 0x40 | (self.learn_button << 3) |
                      (self.time_format << 2) | (self.am_pm << 1)))
        return Regular4BSMessage(address, 0, data, True)

    def __init__(self, weekday=1, hour=0, minute=0, second=0,
                 learn_button=1, time_format=0, am_pm=0):
        self.weekday = weekday
        self.hour = hour
        self.minute = minute
        self.second = second
        self.learn_button = learn_button
        self.time_format = time_format
        self.am_pm = am_pm

# ======================================
# MARK: -  temperature + humidity sensor
# ======================================
class _TemperatureAndHumiditySensor(EEP):
    metadata = EEPMetadata("", "Temperature and humidity sensor",
        "Temperature and relative humidity sensor with a -20 to 60 degree range.", 0x07, (
        EEPFieldMetadata("current_temperature", "Measured temperature.", "°C", (-20.0, 60.0)),
        EEPFieldMetadata("humidity", "Relative humidity.", "%", (0.0, 100.0)),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
    ))
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    CAPABILITY_FIELD_ALIASES = {"current_temperature": "temperature"}
    temp_min = -20.0
    temp_max = 60.0
    usr = 250.0 # unscaled range 

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        learn_button = (msg.data[3] & 0x08) >> 3

        # 0 .. 100%
        humidity = (msg.data[1] / cls.usr) * 100.0
        # -20°C .. +60°C
        temperature = ((msg.data[2] / cls.usr) * (cls.temp_max - cls.temp_min)) + cls.temp_min
        

        return cls(temperature,humidity,learn_button)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        data[0] = 0x00
        data[1] = int((self.humidity / 100.0) * self.usr)
        data[2] = int(((self.current_temperature - self.temp_min) / (self.temp_max - self.temp_min)) * self.usr)
        data[3] = (self.learn_button << 3)
        
        status = 0x00

        return Regular4BSMessage(address, status, data, True)

    @property
    def current_temperature(self):
        return self._temperature
    
    @property
    def humidity(self):
        return self._humidity
    
    @property
    def learn_button(self):
        return self._learn_button
    
    def __init__(self, temperature:int=0, humidity:int=0, learn_button:int=1):
        self._temperature = temperature
        self._humidity = humidity
        self._learn_button = learn_button

class A5_04_02(_TemperatureAndHumiditySensor):
    """Temperature and Humidity Sensor"""


class _TemperatureAndHumiditySensor2(EEP):
    metadata = EEPMetadata("", "Temperature and humidity sensor (0 to 40 °C)",
        "Temperature and relative humidity sensor with temperature availability.", 0x07, (
        EEPFieldMetadata("current_temperature", "Measured temperature.", "°C", (0.0, 40.0)),
        EEPFieldMetadata("humidity", "Relative humidity.", "%", (0.0, 100.0)),
        EEPFieldMetadata("temp_availability", "Temperature value available.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
    ))
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    CAPABILITY_FIELD_ALIASES = {"current_temperature": "temperature"}
    temp_min = 0.0
    temp_max = 40.0
    usr = 250.0 # unscaled range 

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        learn_button = (msg.data[3] & 0x08) >> 3

        temp_availability = (msg.data[3] & 0x02) >> 1

        # 0 .. 100%
        humidity = (msg.data[1] / cls.usr) * 100.0
        # -20°C .. +60°C
        temperature = (msg.data[2] / cls.usr) * cls.temp_max
        
        return cls(temperature, humidity, learn_button, temp_availability)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        data[0] = 0x00
        data[1] = int((self.humidity / 100.0) * self.usr)
        data[2] = int((self.current_temperature / self.temp_max) * self.usr)
        data[3] = (self.learn_button << 3) | (self.temp_availability << 1)
        
        status = 0x00

        return Regular4BSMessage(address, status, data, True)

    @property
    def current_temperature(self):
        return self._temperature
    
    @property
    def humidity(self):
        return self._humidity
    
    @property
    def temp_availability(self):
        return self._temp_availability
    
    @property
    def learn_button(self):
        return self._learn_button

    def __init__(self, temperature:int=0, humidity:int=0, learn_button:int=1, temp_availability:int=1):
        self._temperature = temperature
        self._humidity = humidity
        self._learn_button = learn_button
        self._temp_availability = temp_availability

class A5_04_01(_TemperatureAndHumiditySensor2):
    """Temperature and Humidity Sensor"""


class _TemperatureAndHumiditySensor3(EEP):
    metadata = EEPMetadata("", "Temperature and humidity sensor (extended)",
        "Temperature and relative humidity sensor with heartbeat/event telegram type.", 0x07, (
        EEPFieldMetadata("current_temperature", "Measured temperature.", "°C", (-20.0, 60.0)),
        EEPFieldMetadata("humidity", "Relative humidity.", "%", (0.0, 100.0)),
        EEPFieldMetadata("telegram_type", "Heartbeat or event telegram.", data_type="enum", values={0: "heartbeat", 1: "event"}),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
    ))
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    CAPABILITY_FIELD_ALIASES = {"current_temperature": "temperature"}
    temp_min = -20.0
    temp_max = 60.0
    usr = 255.0 # unscaled range 

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        learn_button = (msg.data[3] & 0x08) >> 3

        telegram_type = (msg.data[3] & 0x01)

        # A5-04-03 uses DB3 for humidity and DB2.1..DB1.0 for the
        # 10-bit temperature value (DB2 contains the two MSBs).
        humidity = (msg.data[0] / cls.usr) * 100.0
        raw_temp = ((msg.data[1] & 0x03) << 8) | msg.data[2]
        temperature = ((raw_temp / 1023.0) * (cls.temp_max - cls.temp_min)) + cls.temp_min

        return cls(temperature,humidity,learn_button, telegram_type)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        if not 0.0 <= self.humidity <= 100.0:
            raise ValueError("Humidity must be between 0 and 100 %")
        if not self.temp_min <= self.current_temperature <= self.temp_max:
            raise ValueError(
                f"Temperature must be between {self.temp_min} and {self.temp_max} °C")
        raw_temp = round((self.current_temperature - self.temp_min)
                         / (self.temp_max - self.temp_min) * 1023)
        data[0] = int((self.humidity / 100.0) * self.usr)
        data[1] = (raw_temp >> 8) & 0x03
        data[2] = raw_temp & 0xFF
        data[3] = (self.learn_button << 3) + self.telegram_type
        
        status = 0x00

        return Regular4BSMessage(address, status, data, True)

    @property
    def current_temperature(self):
        return self._temperature
    
    @property
    def humidity(self):
        return self._humidity
    
    @property
    def learn_button(self):
        return self._learn_button
    
    # 0 = heartbeat, 1 = event triggered
    @property
    def telegram_type(self):
        return self._telegram_type
    
    def __init__(self, temperature:int=-20, humidity:int=0, learn_button:int=1, telegram_type:int=1):
        self._temperature = temperature
        self._humidity = humidity
        self._learn_button = learn_button
        self._telegram_type = telegram_type

class A5_04_03(_TemperatureAndHumiditySensor3):
    """Temperature and Humidity Sensor"""


class _TemperatureSensor(EEP):
    """Pure temperature sensor using the A5-02 linear temperature encoding."""
    metadata = EEPMetadata("", "Temperature sensor",
        "Pure temperature sensor with a 0 to 40 degree Celsius range.", 0x07, (
        EEPFieldMetadata("current_temperature", "Measured temperature.", "°C", (0.0, 40.0)),
        EEPFieldMetadata("profile_marker", "Eltako profile marker (DB0).", value_range=(0, 255), data_type="integer"),
    ))
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    CAPABILITY_FIELD_ALIASES = {"current_temperature": "temperature"}
    temp_min = 0.0
    temp_max = 40.0
    usr = 255.0

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError

        temperature = cls.temp_min + ((cls.usr - msg.data[2]) / cls.usr) * (cls.temp_max - cls.temp_min)
        return cls(temperature, msg.data[3])

    def encode_message(self, address):
        if not self.temp_min <= self.current_temperature <= self.temp_max:
            raise ValueError(
                f"Temperature must be between {self.temp_min} and {self.temp_max} °C")

        data = bytearray(4)
        data[2] = int((self.temp_max - self.current_temperature)
                      / (self.temp_max - self.temp_min) * self.usr)
        data[3] = self.profile_marker
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def current_temperature(self):
        return self._temperature

    @property
    def profile_marker(self):
        return self._profile_marker

    def __init__(self, temperature: float = 0.0, profile_marker: int = 0x0F):
        self._temperature = temperature
        self._profile_marker = profile_marker


class A5_02_05(_TemperatureSensor):
    """Temperature Sensor, 0 to 40 °C (e.g. EnOcean STM 330)."""


# The A5-02 family uses the same 8-bit linear field (DB1), but each profile
# declares a different physical range.  Keep the concrete profile names
# available through ``EEP.find()`` instead of making callers duplicate this
# mapping themselves.
_A5_02_RANGES = {
    "A5_02_01": (-40.0, 0.0),
    "A5_02_02": (-30.0, 10.0),
    "A5_02_03": (-20.0, 20.0),
    "A5_02_04": (-10.0, 30.0),
    "A5_02_06": (10.0, 50.0),
    "A5_02_07": (20.0, 60.0),
    "A5_02_08": (30.0, 70.0),
    "A5_02_09": (40.0, 80.0),
    "A5_02_0A": (50.0, 90.0),
    "A5_02_0B": (60.0, 100.0),
    "A5_02_10": (-60.0, 20.0),
    "A5_02_11": (-50.0, 30.0),
    "A5_02_12": (-40.0, 40.0),
    "A5_02_13": (-30.0, 50.0),
    "A5_02_14": (-20.0, 60.0),
    "A5_02_15": (-10.0, 70.0),
    "A5_02_16": (0.0, 80.0),
    "A5_02_17": (10.0, 90.0),
    "A5_02_18": (20.0, 100.0),
    "A5_02_19": (30.0, 110.0),
    "A5_02_1A": (40.0, 120.0),
    "A5_02_1B": (50.0, 130.0),
}

for _profile_name, (_minimum, _maximum) in _A5_02_RANGES.items():
    globals()[_profile_name] = type(
        _profile_name,
        (_TemperatureSensor,),
        {
            "temp_min": _minimum,
            "temp_max": _maximum,
            "DEFAULT_VALUES": {
                "temperature": _minimum,
                "profile_marker": 0x0F,
            },
            "metadata": _TemperatureSensor.metadata._replace(
                fields=(EEPFieldMetadata(
                    "current_temperature", "Measured temperature.", "°C",
                    (_minimum, _maximum)),
                    _TemperatureSensor.metadata.field("profile_marker"))),
            "__doc__": f"Temperature sensor, {_minimum:g} to {_maximum:g} °C.",
        },
    )


class _TemperatureSensor10Bit(EEP):
    """A5-02 10-bit temperature encoding (DB2.1..DB1.0)."""
    metadata = EEPMetadata("", "10-bit temperature sensor",
        "Temperature sensor using the A5-02 10-bit linear encoding.", 0x07, (
        EEPFieldMetadata("current_temperature", "Measured temperature.", "°C"),
    ))
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    CAPABILITY_FIELD_ALIASES = {"current_temperature": "temperature"}
    temp_min = 0.0
    temp_max = 40.0

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        raw = ((msg.data[1] & 0x03) << 8) | msg.data[2]
        temperature = cls.temp_min + (1023 - raw) / 1023 * (cls.temp_max - cls.temp_min)
        return cls(temperature)

    def encode_message(self, address):
        if not self.temp_min <= self.current_temperature <= self.temp_max:
            raise ValueError(
                f"Temperature must be between {self.temp_min} and {self.temp_max} °C")
        raw = round((self.temp_max - self.current_temperature) /
                    (self.temp_max - self.temp_min) * 1023)
        data = bytearray(4)
        data[1] = (raw >> 8) & 0x03
        data[2] = raw & 0xFF
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def current_temperature(self):
        return self._temperature

    def __init__(self, temperature=0.0):
        self._temperature = temperature


class A5_02_20(_TemperatureSensor10Bit):
    """10-bit temperature sensor, -10 to +41.2 °C."""
    temp_min = -10.0
    temp_max = 41.2
    metadata = _TemperatureSensor10Bit.metadata._replace(fields=(
        EEPFieldMetadata("current_temperature", "Measured temperature.", "°C", (-10.0, 41.2)),
    ))


class A5_02_30(_TemperatureSensor10Bit):
    """10-bit temperature sensor, -40 to +62.3 °C."""
    temp_min = -40.0
    temp_max = 62.3
    metadata = _TemperatureSensor10Bit.metadata._replace(fields=(
        EEPFieldMetadata("current_temperature", "Measured temperature.", "°C", (-40.0, 62.3)),
    ))


class _OccupancySensorWithIllumination(EEP):
    """A5-07 occupancy sensor with supply voltage and 10-bit illumination."""
    metadata = EEPMetadata("", "Occupancy and illumination sensor",
        "Occupancy sensor with super-capacitor voltage and 0 to 1000 lx illumination.", 0x07, (
        EEPFieldMetadata("supply_voltage", "Supply or super-capacitor voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("illumination", "Measured illumination.", "lx", (0.0, 1000.0)),
        EEPFieldMetadata("motion_detected", "Whether motion is detected.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("error_code", "Supply voltage error code, if present.", value_range=(0, 255), data_type="integer"),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError

        # ESP2 data is exposed as DB3..DB0 by Regular4BSMessage.  A5-07-03
        # places supply voltage in DB3, illumination in DB2.7..DB1.6 and
        # occupancy in DB0.7.
        supply_raw = msg.data[0]
        error_code = supply_raw if supply_raw >= 251 else 0
        supply_voltage = min(supply_raw, 250) / 250.0 * 5.0
        illumination_raw = (msg.data[1] << 2) | (msg.data[2] >> 6)
        illumination = min(illumination_raw, 1000)
        motion_detected = (msg.data[3] & 0x80) >> 7
        return cls(supply_voltage, illumination, motion_detected, error_code)

    def encode_message(self, address):
        if not 0.0 <= self.supply_voltage <= 5.0:
            raise ValueError("Supply voltage must be between 0 and 5 V")
        if not 0.0 <= self.illumination <= 1000.0:
            raise ValueError("Illumination must be between 0 and 1000 lx")

        supply_raw = min(250, int(self.supply_voltage / 5.0 * 250))
        illumination_raw = int(self.illumination)
        data = bytearray(4)
        data[0] = supply_raw
        data[1] = (illumination_raw >> 2) & 0xFF
        data[2] = (illumination_raw & 0x03) << 6
        data[3] = (int(bool(self.motion_detected)) << 7)
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def supply_voltage(self):
        return self._supply_voltage

    @property
    def illumination(self):
        return self._illumination

    @property
    def motion_detected(self):
        return self._motion_detected

    @property
    def error_code(self):
        return self._error_code

    def __init__(self, supply_voltage=0.0, illumination=0.0, motion_detected=0, error_code=0):
        self._supply_voltage = supply_voltage
        self._illumination = illumination
        self._motion_detected = motion_detected
        self._error_code = error_code


class A5_07_03(_OccupancySensorWithIllumination):
    """Occupancy with supply voltage monitor and 10-bit illumination."""


class _OccupancySensorWithRequiredSupply(EEP):
    """Standard A5-07-02 occupancy telegram."""
    metadata = EEPMetadata("", "Occupancy sensor with supply voltage",
        "Occupancy sensor with required supply-voltage monitoring.", 0x07, (
        EEPFieldMetadata("supply_voltage", "Supply or super-capacitor voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("motion_detected", "Whether motion is detected.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("error_code", "Supply-voltage error code, if present.", value_range=(0, 255), data_type="integer"),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        supply_raw = msg.data[0]
        error_code = supply_raw if supply_raw >= 251 else 0
        supply_voltage = min(supply_raw, 250) / 250.0 * 5.0
        motion_detected = bool(msg.data[3] & 0x80)
        return cls(supply_voltage, motion_detected, error_code)

    def encode_message(self, address):
        if not 0.0 <= self.supply_voltage <= 5.0:
            raise ValueError("Supply voltage must be between 0 and 5 V")
        data = bytearray(4)
        data[0] = min(250, int(self.supply_voltage / 5.0 * 250))
        data[3] = int(bool(self.motion_detected)) << 7
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def supply_voltage(self):
        return self._supply_voltage

    @property
    def motion_detected(self):
        return self._motion_detected

    @property
    def error_code(self):
        return self._error_code

    def __init__(self, supply_voltage=0.0, motion_detected=False, error_code=0):
        self._supply_voltage = supply_voltage
        self._motion_detected = motion_detected
        self._error_code = error_code


class A5_07_02(_OccupancySensorWithRequiredSupply):
    """Occupancy with supply voltage monitor (standard EEP A5-07-02)."""


class _EltakoWindowContact(EEP):
    """Eltako 4BS window contact status used by FFGB and mTronic."""
    metadata = EEPMetadata("", "Window contact",
        "Window state with supply voltage and optional alarm flag.", 0x07, (
        EEPFieldMetadata("supply_voltage", "Supply voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("window_state", "Window position.", data_type="enum",
                         values={0x08: "closed", 0x0A: "tilted", 0x0E: "open"}),
        EEPFieldMetadata("alarm", "Tamper or alarm flag.", data_type="boolean", value_range=(0, 1)),
    ))
    CLOSED = 0x08
    TILTED = 0x0A
    OPEN = 0x0E

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        status = msg.data[3]
        return cls(msg.data[0] / 250.0 * 5.0, status & 0xFE, status & 0x01)

    def encode_message(self, address):
        if not 0.0 <= self.supply_voltage <= 5.0:
            raise ValueError("Supply voltage must be between 0 and 5 V")
        if self.window_state not in (self.CLOSED, self.TILTED, self.OPEN):
            raise ValueError("Window state must be 0x08, 0x0A, or 0x0E")
        data = bytearray((int(self.supply_voltage / 5.0 * 250.0), 0, 0,
                          self.window_state | int(bool(self.alarm))))
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def supply_voltage(self): return self._supply_voltage
    @property
    def window_state(self): return self._window_state
    @property
    def alarm(self): return self._alarm

    def __init__(self, supply_voltage=0.0, window_state=CLOSED, alarm=0):
        self._supply_voltage = supply_voltage
        self._window_state = window_state
        self._alarm = alarm


class A5_14_09(_EltakoWindowContact):
    """Eltako FFGB window contact status."""


class A5_14_0A(_EltakoWindowContact):
    """Eltako mTronic window contact status with alarm flag."""


class _A514ContactSensor(EEP):
    """Shared decoder for Eltako's supply-voltage/contact 4BS profiles."""
    voltage_error_values = range(251, 256)

    @classmethod
    def _common(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        raw = msg.data[0]
        return min(raw, 250) / 250.0 * 5.0, (raw if raw in cls.voltage_error_values else 0), (msg.data[3] >> 3) & 1

    def _encode_common(self, address, db0):
        if not 0.0 <= self.supply_voltage <= 5.0:
            raise ValueError("Supply voltage must be between 0 and 5 V")
        raw = min(250, int(round(self.supply_voltage / 5.0 * 250.0)))
        return Regular4BSMessage(address, 0, bytes((raw, 0, 0, db0 | (self.learn_button << 3))), True)

    @property
    def supply_voltage(self): return self._supply_voltage
    @property
    def error_code(self): return self._error_code
    @property
    def learn_button(self): return self._learn_button

    def __init__(self, supply_voltage=0.0, error_code=0, learn_button=1):
        self._supply_voltage = supply_voltage
        self._error_code = error_code
        self._learn_button = learn_button


class A5_14_01(_A514ContactSensor):
    """Contact and supply voltage sensor."""
    metadata = EEPMetadata("", "Contact sensor",
        "Contact state with supply-voltage monitoring.", 0x07, (
        EEPFieldMetadata("supply_voltage", "Supply voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("contact", "Contact state (0 closed, 1 open).", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "Learn bit.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("error_code", "Supply-voltage error code, 251..255.", data_type="integer", value_range=(0, 255)),
    ))
    @classmethod
    def decode_message(cls, msg):
        voltage, error, learn = cls._common(msg)
        return cls(voltage, (msg.data[3] & 1), learn, error)
    def encode_message(self, address):
        return self._encode_common(address, self.contact & 1)
    @property
    def contact(self): return self._contact
    def __init__(self, supply_voltage=0.0, contact=0, learn_button=1, error_code=0):
        super().__init__(supply_voltage, error_code, learn_button); self._contact = int(bool(contact))


class A5_14_03(_A514ContactSensor):
    """Contact and vibration sensor."""
    metadata = A5_14_01.metadata._replace(eep="", name="Contact and vibration sensor",
        description="Contact, vibration and supply-voltage status.", fields=(
        EEPFieldMetadata("supply_voltage", "Supply voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("contact", "Contact state (0 closed, 1 open).", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("vibration", "Vibration detected.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "Learn bit.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("error_code", "Supply-voltage error code, 251..255.", data_type="integer", value_range=(0, 255)),))
    @classmethod
    def decode_message(cls, msg):
        voltage, error, learn = cls._common(msg)
        return cls(voltage, msg.data[3] & 1, (msg.data[3] >> 1) & 1, learn, error)
    def encode_message(self, address): return self._encode_common(address, self.contact | (self.vibration << 1))
    @property
    def contact(self): return self._contact
    @property
    def vibration(self): return self._vibration
    def __init__(self, supply_voltage=0.0, contact=0, vibration=0, learn_button=1, error_code=0):
        super().__init__(supply_voltage, error_code, learn_button); self._contact=int(bool(contact)); self._vibration=int(bool(vibration))


class A5_14_05(A5_14_03):
    """Vibration sensor with supply-voltage monitoring."""
    metadata = A5_14_03.metadata._replace(eep="", name="Vibration sensor",
        description="Vibration and supply-voltage status.", fields=tuple(f for f in A5_14_03.metadata.fields if f.name != "contact"))
    @classmethod
    def decode_message(cls, msg):
        voltage, error, learn = cls._common(msg)
        return cls(voltage, 0, (msg.data[3] >> 1) & 1, learn, error)
    def encode_message(self, address): return self._encode_common(address, self.vibration << 1)


class A5_14_07(A5_14_03):
    """Door and lock contact sensor."""
    metadata = A5_14_03.metadata._replace(eep="", name="Door and lock contact",
        description="Door contact, lock contact and supply-voltage status.", fields=(
        EEPFieldMetadata("supply_voltage", "Supply voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("door_contact", "Door state (0 closed, 1 open).", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("lock_contact", "Lock state (0 locked, 1 unlocked).", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "Learn bit.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("error_code", "Supply-voltage error code, 251..255.", data_type="integer", value_range=(0, 255)),))
    @classmethod
    def decode_message(cls, msg):
        voltage, error, learn = cls._common(msg)
        return cls(voltage, msg.data[3] >> 2 & 1, msg.data[3] >> 1 & 1, learn, error)
    def encode_message(self, address): return self._encode_common(address, (self.door_contact << 2) | (self.lock_contact << 1))
    @property
    def door_contact(self): return self._contact
    @property
    def lock_contact(self): return self._vibration
    def __init__(self, supply_voltage=0.0, door_contact=0, lock_contact=0, learn_button=1, error_code=0):
        super().__init__(supply_voltage, door_contact, lock_contact, learn_button, error_code)


class A5_14_08(A5_14_07):
    """Door, lock and vibration contact sensor."""
    metadata = A5_14_07.metadata._replace(eep="", name="Door, lock and vibration sensor",
        description="Door contact, lock contact, vibration and supply-voltage status.", fields=A5_14_07.metadata.fields + (
        EEPFieldMetadata("vibration", "Vibration detected.", data_type="boolean", value_range=(0, 1)),))
    @classmethod
    def decode_message(cls, msg):
        voltage, error, learn = cls._common(msg)
        return cls(voltage, msg.data[3] >> 2 & 1, msg.data[3] >> 1 & 1, msg.data[3] & 1, learn, error)
    def encode_message(self, address): return self._encode_common(address, (self.door_contact << 2) | (self.lock_contact << 1) | self.vibration)
    @property
    def vibration(self): return self._vibration_extra
    def __init__(self, supply_voltage=0.0, door_contact=0, lock_contact=0, vibration=0, learn_button=1, error_code=0):
        super().__init__(supply_voltage, door_contact, lock_contact, learn_button, error_code); self._vibration_extra=int(bool(vibration))


class _SmokeDetector(EEP):
    """RPS smoke detector status used by Eltako FRW and compatible devices."""
    metadata = EEPMetadata("", "Smoke detector",
        "Smoke detector alarm and low-battery status telegram.", 0x05, (
        EEPFieldMetadata("status", "Raw smoke detector status.", value_range=(0, 255), data_type="integer"),
        EEPFieldMetadata("smoke_alarm", "Whether the smoke alarm is active.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("low_battery", "Whether the low-battery status is reported.", data_type="boolean", value_range=(0, 1)),
    ))
    PAYLOAD_LENGTHS = (1,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    NORMAL = 0x00
    ALARM = 0x10
    LOW_BATTERY = 0x30

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x05:
            raise WrongOrgError
        return cls(msg.data[0])

    def encode_message(self, address):
        return RPSMessage(address, 0x30, bytes((self.status,)), True)

    @property
    def status(self):
        return self._status

    @property
    def smoke_alarm(self):
        return self.status == self.ALARM

    @property
    def low_battery(self):
        return self.status == self.LOW_BATTERY

    def __init__(self, status=0):
        if not 0 <= status <= 255:
            raise ValueError("Smoke detector status must be a byte")
        self._status = status


class F6_05_02(_SmokeDetector):
    """Smoke detector status (e.g. Eltako FRW)."""


class _WaterLeakageDetector(EEP):
    """Eltako FWS81 water-leakage RPS status telegram."""
    metadata = EEPMetadata("", "Water leakage detector",
        "Water/no-water status telegram from an Eltako water detector.", 0x05, (
        EEPFieldMetadata("status", "Raw water detector status.", value_range=(0, 255), data_type="integer"),
        EEPFieldMetadata("water_detected", "Whether water is detected.", data_type="boolean", value_range=(0, 1)),
    ))
    PAYLOAD_LENGTHS = (1,)
    TRANSPORT = "ESP2"
    ENCODABLE = True
    WATER = 0x30
    NO_WATER = 0x20

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x05:
            raise WrongOrgError
        return cls(msg.data[0])

    def encode_message(self, address):
        return RPSMessage(address, 0x30, bytes((self.status,)), True)

    @property
    def status(self):
        return self._status

    @property
    def water_detected(self):
        return self.status == self.WATER

    def __init__(self, status=NO_WATER):
        if not 0 <= status <= 255:
            raise ValueError("Water detector status must be a byte")
        self._status = status


class F6_05_01(_WaterLeakageDetector):
    """Water leakage sensor (e.g. Eltako FWS81)."""


# ======================================
# MARK: - Automated Meter Reading
# ======================================

class _AutomatedMeterReading(EEP):
    metadata = EEPMetadata("", "Automated meter reading",
        "Meter reading with measurement channel, data type and decimal divisor.", 0x07, (
        EEPFieldMetadata("meter_reading", "Raw cumulative meter reading.", value_range=(0, 16777215), data_type="integer"),
        EEPFieldMetadata("measurement_channel", "Meter measurement channel.", value_range=(0, 15), data_type="integer"),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("data_type", "Meter data type.", value_range=(0, 1), data_type="integer"),
        EEPFieldMetadata("divisor", "Decimal divisor code.", value_range=(0, 3), data_type="integer"),
    ))
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        meter_reading = (msg.data[0] << 16) | (msg.data[1] << 8) | msg.data[2]
        measurement_channel = msg.data[3] >> 4
        learn_button = (msg.data[3] & 0x08) >> 3
        data_type = (msg.data[3] & 0x04) >> 2
        divisor = msg.data[3] & 0x03
        
        return cls(meter_reading, measurement_channel, learn_button, data_type, divisor)

    def encode_message(self, address):
        if isinstance(self.meter_reading, bool) or not 0 <= self.meter_reading <= 0xFFFFFF:
            raise ValueError("%s field 'meter_reading' must be between 0 and 16777215; got %r" % (self.eep_string, self.meter_reading))
        if isinstance(self.measurement_channel, bool) or not 0 <= self.measurement_channel <= 0x0F:
            raise ValueError("%s field 'measurement_channel' must be between 0 and 15; got %r" % (self.eep_string, self.measurement_channel))
        if self.learn_button not in (0, 1) or self.data_type not in (0, 1):
            raise ValueError("%s fields 'learn_button' and 'data_type' must be 0 or 1" % self.eep_string)
        if isinstance(self.divisor, bool) or not 0 <= self.divisor <= 3:
            raise ValueError("%s field 'divisor' must be between 0 and 3; got %r" % (self.eep_string, self.divisor))
        data = bytearray([0, 0, 0, 0])
        
        data[0] = (self.meter_reading & 0xFF0000) >> 16
        data[1] = (self.meter_reading & 0x00FF00) >> 8
        data[2] = (self.meter_reading & 0x0000FF)
        # DB0: channel in bits 7..4, learn in bit 3, data type in bit 2,
        # decimal divisor in bits 1..0.
        data[3] = data[3] | (self.measurement_channel << 4)
        data[3] = data[3] | (self.learn_button << 3)
        data[3] = data[3] | (self.data_type << 2)
        data[3] = data[3] | self.divisor

        status = 0x00
        
        return Regular4BSMessage(address, status, data, True)

    @property
    def meter_reading(self):
        return self._meter_reading

    @property
    def measurement_channel(self):
        return self._measurement_channel

    @property
    def learn_button(self):
        return self._learn_button

    @property
    def data_type(self):
        return self._data_type

    @property
    def divisor(self):
        return self._divisor

    @property
    def scaled_meter_reading(self):
        """Return the reading after applying the decimal divisor.

        The EEP expresses the divisor as a power of ten.  The raw integer is
        retained in :attr:`meter_reading` so integrations can choose their
        own unit and precision.
        """
        return self.meter_reading / (10 ** self.divisor)

    def __init__(self, meter_reading, measurement_channel, learn_button, data_type, divisor):
        self._meter_reading = meter_reading
        self._measurement_channel = measurement_channel
        self._learn_button = learn_button
        self._data_type = data_type
        self._divisor = divisor

class A5_12_01(_AutomatedMeterReading):
    DEFAULT_VALUES = {"meter_reading": 0, "measurement_channel": 0,
                      "learn_button": 1, "data_type": 0, "divisor": 0}
    """Automated Meter Reading - Electricity"""

class A5_12_02(_AutomatedMeterReading):
    DEFAULT_VALUES = A5_12_01.DEFAULT_VALUES
    """Automated Meter Reading - Gas"""

class A5_12_03(_AutomatedMeterReading):
    DEFAULT_VALUES = A5_12_01.DEFAULT_VALUES
    """Automated Meter Reading - Water"""

# ======================================
# MARK: - Eltako Shutter Status
# ======================================

class _EltakoShutterStatus(EEP):
    metadata = EEPMetadata("", "Shutter status", "Shutter state or movement status telegram.", None, (
        EEPFieldMetadata("state", "Raw shutter state.", value_range=(0, 255), data_type="integer"),
        EEPFieldMetadata("time", "Movement time.", "s", (0, 65535), data_type="integer"),
        EEPFieldMetadata("direction", "Movement direction.", value_range=(0, 255), data_type="integer"),
    ))
    @classmethod
    def decode_message(cls, msg):
        if msg.org == 0x05:
            state = msg.data[0]
            return cls(state=state)
        elif msg.org == 0x07:
            time = msg.data[0] << 8 | msg.data[1]
            direction = msg.data[2]
            return cls(time=time, direction=direction)
        else:
            raise WrongOrgError

    def encode_message(self, address):
        if self.state is not None:
            data = bytearray([0])
            data[0] = self.state
            
            status = 0x30
            
            return RPSMessage(address, status, data, True)
        else:
            data = bytearray([0, 0, 0, 0])
            data[0] = self.time >> 8
            data[1] = self.time & 0xFF
            data[2] = self.direction
            data[3] = 0x0A
            
            status = 0x00

            return Regular4BSMessage(address, status, data, True)

    @property
    def state(self):
        return self._state
        
    @property
    def time(self):
        return self._time

    @property
    def direction(self):
        return self._direction

    def __init__(self, state=None, time=None, direction=None):
        self._state = state
        self._time = time
        self._direction = direction

class G5_3F_7F(_EltakoShutterStatus):
    """Eltako Shutters"""

# ======================================
# MARK: - Eltako Shutter Command
# ======================================

class _EltakoShutterCommand(EEP):
    metadata = EEPMetadata("", "Shutter command", "Shutter movement command with time and command code.", 0x07, (
        EEPFieldMetadata("time", "Requested movement time; resolution is selected by send_time_in_seconds.", "s", (0, 6553.5), data_type="number"),
        EEPFieldMetadata("command", "Shutter command code.", value_range=(0, 255), data_type="integer"),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("send_time_in_seconds", "Encode movement time in whole seconds when true, otherwise in 100-ms units.", data_type="boolean", value_range=(0, 1)),
    ))
    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        send_time_in_seconds = not (msg.data[3] & 0x02)
        if send_time_in_seconds:
            time = msg.data[1]
        else:
            time = ((msg.data[0] << 8) | msg.data[1]) / 10.0
        command = msg.data[2]
        learn_button = (msg.data[3] & 0x08) >> 3

        return cls(time, command, learn_button, send_time_in_seconds)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        
        if self.send_time_in_seconds:
            if not isinstance(self.time, int) or isinstance(self.time, bool):
                raise ValueError("Cover drive time must be an integer in seconds")
            if not 0 <= self.time <= 255:
                raise ValueError("Cover drive time must be between 0 and 255 seconds")
            data[1] = self.time
        else:
            time_100ms = round(self.time * 10)
            if not 0 <= time_100ms <= 0xffff:
                raise ValueError("Cover drive time must be between 0 and 6553.5 seconds")
            data[0] = (time_100ms >> 8) & 0xff
            data[1] = time_100ms & 0xff
            data[3] = 0x02
        data[2] = self.command
        data[3] = data[3] | (self.learn_button << 3)

        status = 0x00
        
        return Regular4BSMessage(address, status, data, True)

    @property
    def time(self):
        return self._time

    @property
    def command(self):
        return self._command

    @property
    def learn_button(self):
        return self._learn_button

    @property
    def send_time_in_seconds(self):
        return self._send_time_in_seconds

    def __init__(self, time, command, learn_button, send_time_in_seconds=True):
        self._time = time
        self._command = command
        self._learn_button = learn_button
        self._send_time_in_seconds = send_time_in_seconds

class H5_3F_7F(_EltakoShutterCommand):
    """Eltako Shutter Command"""

    COMMANDS = {0: "stop", 1: "open/up", 2: "close/down"}
    ENCODABLE_COMMANDS = (0, 1, 2)
    DEFAULT_VALUES = {"time": 0, "command": 0, "learn_button": 1,
                      "send_time_in_seconds": True}
    metadata = _EltakoShutterCommand.metadata._replace(fields=(
        EEPFieldMetadata("time", "Requested movement time.", "s", (0, 6553.5), data_type="number"),
        EEPFieldMetadata("command", "Shutter command code.", data_type="enum",
                         values={0: "stop", 1: "open/up", 2: "close/down"}),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("send_time_in_seconds", "Use DB2 seconds or DB3/DB2 100-ms units.",
                         data_type="boolean", value_range=(0, 1)),
    ))

    def encode_message(self, address):
        if isinstance(self.command, bool) or self.command not in self.ENCODABLE_COMMANDS:
            raise ValueError(
                "%s field 'command' value %r is invalid; valid values are %s" %
                (self.eep_string, self.command, list(self.ENCODABLE_COMMANDS)))
        if isinstance(self.learn_button, bool) is False and self.learn_button not in (0, 1):
            raise ValueError("%s field 'learn_button' must be 0 or 1" % self.eep_string)
        return super().encode_message(address)


class FJ62Command(IntEnum):
    """FJ62 GFVS command values in A5-3F-7F DB1."""

    STOP = 0x00
    UP = 0x01
    DOWN = 0x02


class A5_3F_7F(EEP):
    """FJ62/FJ62NP GFVS shutter control profile ``A5-3F-7F``.

    ELTAKO documents this manufacturer-specific use of the universal A5
    profile as an ORG ``0x07`` (4BS) telegram.  The payload is DB3..DB0:

    * DB3/DB2: runtime in 100 ms units when DB0 bit 1 is set; otherwise DB2
      contains a runtime in seconds (1..255) and DB3 is zero;
    * DB1: ``0x00`` stop, ``0x01`` up, ``0x02`` down;
    * DB0 bit 5: GFVS learn-mode request, bit 3: learn button, bit 2:
      actuator/button lock, bit 1: 100-ms runtime mode.

    The documented GFVS teach-in payload is ``FF F8 0D 80``.  The official
    device manual describes the resulting actuator confirmation as a short
    down/stop status telegram (G5-3F-7F); it does not define a separate A5
    confirmation payload.
    """

    metadata = EEPMetadata("", "FJ62 GFVS shutter control",
        "ELTAKO FJ62/FJ62NP direct GFVS travel command with runtime.", 0x07, (
        EEPFieldMetadata("time", "Requested travel time.", "s", (0, 6553.5), data_type="number"),
        EEPFieldMetadata("command", "DB1 shutter command.", data_type="enum",
                         values={0: "stop", 1: "up", 2: "down"}),
        EEPFieldMetadata("learn_button", "DB0 learn-button bit.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("block", "DB0 actuator/button lock bit.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("gfvs_learn", "DB0 GFVS learn-mode request bit.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("send_time_in_seconds", "Use DB2 seconds instead of DB3/DB2 100-ms units.",
                         data_type="boolean", value_range=(0, 1)),
    ))
    ORG = 0x07
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    native_esp3 = True
    ENCODABLE = True
    SPEC_REFERENCE = "ELTAKO Gesamtkatalog 2021, T-14/T-15; FJ62NP manual"
    TEACH_IN = bytes.fromhex("FF F8 0D 80")
    GFVS_LEARN_MODE_UNLOCK = bytes.fromhex("00 00 00 28")
    DEFAULT_VALUES = {
        "time": 0,
        "command": FJ62Command.STOP,
        "learn_button": 1,
        "block": 0,
        "gfvs_learn": 0,
        "send_time_in_seconds": True,
    }

    @classmethod
    def _data(cls, msg):
        if getattr(msg, "org", None) != cls.ORG:
            raise WrongOrgError("%s expects ORG 0x07 (4BS), not %r" % (cls.eep_string, getattr(msg, "org", None)))
        data = bytes(getattr(msg, "data", b""))
        if len(data) != 4:
            raise ValueError("%s payload length %d is invalid; expected exactly 4 bytes" % (cls.eep_string, len(data)))
        return data

    @staticmethod
    def _bit(value, mask):
        return 1 if value & mask else 0

    @classmethod
    def _validate_command(cls, command):
        if isinstance(command, IntEnum):
            command = int(command)
        if isinstance(command, bool) or not isinstance(command, int):
            raise TypeError("%s field 'command' must be an integer" % cls.eep_string)
        if command not in (0, 1, 2):
            raise ValueError("%s field 'command' value 0x%02X is invalid; valid values are 0x00, 0x01, 0x02" %
                             (cls.eep_string, command))
        return command

    @classmethod
    def _validate_flag(cls, name, value):
        if isinstance(value, bool):
            return int(value)
        if value not in (0, 1):
            raise ValueError("%s field '%s' value %r must be 0 or 1" % (cls.eep_string, name, value))
        return value

    @classmethod
    def decode_message(cls, msg):
        data = cls._data(msg)
        if data == cls.TEACH_IN:
            return cls(message_type="teach_in", raw_data=data)
        if data == cls.GFVS_LEARN_MODE_UNLOCK:
            return cls(message_type="gfvs_unlock", raw_data=data)
        # Defined DB0 bits are 5 (GFVS), 3 (learn), 2 (block), and 1 (time
        # base). Bits 7, 6, 4 and 0 are reserved by the catalog description.
        if data[3] & 0xD1:
            raise ValueError("%s DB0 contains unsupported/reserved bits: 0x%02X" % (cls.eep_string, data[3]))
        command = cls._validate_command(data[2])
        seconds_mode = not (data[3] & 0x02)
        if seconds_mode:
            if data[0] != 0:
                raise ValueError("%s seconds-mode DB3 must be 0x00, got 0x%02X" % (cls.eep_string, data[0]))
            time = data[1]
        else:
            time = ((data[0] << 8) | data[1]) / 10.0
        return cls(time=time, command=command,
                   learn_button=cls._bit(data[3], 0x08),
                   block=cls._bit(data[3], 0x04),
                   gfvs_learn=cls._bit(data[3], 0x20),
                   send_time_in_seconds=seconds_mode, raw_data=data)

    def encode_message(self, address):
        if self.message_type == "teach_in":
            data = self.TEACH_IN
        elif self.message_type == "gfvs_unlock":
            data = self.GFVS_LEARN_MODE_UNLOCK
        else:
            command = self._validate_command(self.command)
            learn_button = self._validate_flag("learn_button", self.learn_button)
            block = self._validate_flag("block", self.block)
            gfvs_learn = self._validate_flag("gfvs_learn", self.gfvs_learn)
            if self.send_time_in_seconds:
                if isinstance(self.time, bool) or not isinstance(self.time, int):
                    raise ValueError("%s field 'time' must be an integer in seconds" % self.eep_string)
                if not 0 <= self.time <= 255:
                    raise ValueError("%s field 'time' value %r is outside the valid range 0..255 seconds" %
                                     (self.eep_string, self.time))
                db3, db2 = 0, self.time
            else:
                if isinstance(self.time, bool) or not isinstance(self.time, (int, float)):
                    raise ValueError("%s field 'time' must be numeric seconds" % self.eep_string)
                time_100ms = round(self.time * 10)
                if not 0 <= time_100ms <= 0xFFFF:
                    raise ValueError("%s field 'time' value %r is outside the valid range 0..6553.5 seconds" %
                                     (self.eep_string, self.time))
                db3, db2 = time_100ms >> 8, time_100ms & 0xFF
            db0 = (learn_button << 3) | (block << 2) | (0 if self.send_time_in_seconds else 0x02) | (gfvs_learn << 5)
            data = bytes((db3, db2, command, db0))
        return Regular4BSMessage(address, 0x00, data, True)

    def __init__(self, time=0, command=FJ62Command.STOP, learn_button=1,
                 block=0, gfvs_learn=0, send_time_in_seconds=True,
                 message_type="data", raw_data=None):
        self.time = time
        self.command = command
        self.learn_button = learn_button
        self.block = block
        self.gfvs_learn = gfvs_learn
        self.send_time_in_seconds = send_time_in_seconds
        self.message_type = message_type
        self.raw_data = bytes(raw_data) if raw_data is not None else None

    def to_esp3_frame(self, address, destination):
        """Build an addressed native ESP3 RADIO_ERP1 frame."""
        from .esp3_frame import ESP3Frame, ESP3PacketType
        from .radio import RadioTelegram, TelegramDirection
        if destination is None:
            raise ValueError("A5-3F-7F ESP3 transport requires a four-byte destination")
        message = self.encode_message(address)
        telegram = RadioTelegram(rorg=0xA5, payload=message.data, sender=message.address,
                                 status=message.status, direction=TelegramDirection.OUTGOING,
                                 destination=bytes(destination), subtelegram_count=3,
                                 rssi_dbm=-255, security_level=0)
        return telegram.to_esp3_packet(lambda data, optional: ESP3Frame(
            ESP3PacketType.RADIO_ERP1, bytes(data), bytes(optional)))


class Free3F7FDeviceType(str, Enum):
    """Device family using the Eltako free profile ``07-3F-7F``."""

    FRGBW = "FRGBW"
    FWWKW = "FWWKW"


class Free3F7FChannel(IntFlag):
    """Channel bits used by relative free-profile dimming commands."""

    RED_OR_WARM_WHITE = 0x01
    GREEN_OR_COLD_WHITE = 0x02
    BLUE = 0x04
    WHITE = 0x08


class Free3F7FCommand(IntEnum):
    """DB0 command values for the free RGBW/WWKW profile."""

    CONFIRMATION = 0x0E
    CONTROLLER = 0x0F
    ABSOLUTE_CHANNEL_0 = 0x10
    ABSOLUTE_CHANNEL_1 = 0x11
    ABSOLUTE_CHANNEL_2 = 0x12
    ABSOLUTE_CHANNEL_3 = 0x13
    DIM_UP = 0x30
    DIM_DOWN = 0x31
    DIM_STOP = 0x32


class H7_3F_7F(EEP):
    """Eltako free RGBW/WWKW profile ``07-3F-7F``.

    The wire payload is four bytes in DB3..DB0 order.  ``FRGBW`` uses
    channels red, green, blue and white; ``FWWKW`` uses warm-white and
    cold-white.  Absolute values occupy DB3..DB2 as an unsigned 10-bit value,
    while relative commands use DB3 as speed and DB2 as a channel mask.

    Although the EEP is written ``07-3F-7F`` in Eltako documentation, its
    telegram is ORG ``0x07`` (the library's 4BS model), not native D2 VLD.
    ESP3 callers should convert the returned ``Regular4BSMessage`` through the
    native ESP3 adapter, which emits RADIO_ERP1 RORG ``0xA5`` without losing
    sender, status or destination metadata.
    """

    metadata = EEPMetadata("", "Free RGBW/WWKW controller",
        "Eltako FRGBW14/71L and FWWKW71L 10-bit colour-channel control.", 0x07, (
        EEPFieldMetadata("device_type", "FRGBW or FWWKW device family.", data_type="enum",
                         values={"FRGBW": "RGBW", "FWWKW": "warm-white/cold-white"}),
        EEPFieldMetadata("command", "DB0 command or absolute channel selector.", data_type="enum",
                         values={0x0E: "confirmation", 0x0F: "controller",
                                 0x10: "absolute channel 0", 0x11: "absolute channel 1",
                                 0x12: "absolute channel 2", 0x13: "absolute channel 3",
                                 0x30: "dim up", 0x31: "dim down", 0x32: "dim stop"}),
        EEPFieldMetadata("channel", "Absolute channel selector.", data_type="integer", value_range=(0, 3)),
        EEPFieldMetadata("channel_mask", "Relative dimming channel mask.", data_type="integer", value_range=(1, 15)),
        EEPFieldMetadata("dim_value", "Absolute 10-bit dimming value.", "%", (0, 1023)),
        EEPFieldMetadata("dim_speed", "Relative dimming speed byte.", data_type="integer", value_range=(0, 255)),
        EEPFieldMetadata("confirmation_request", "Confirmation request marker.", data_type="integer", value_range=(0, 255)),
    ))
    ORG = 0x07
    PAYLOAD_LENGTHS = (4,)
    TRANSPORT = "ESP2"
    native_esp3 = True
    ENCODABLE = True
    SPEC_REFERENCE = "ELTAKO free profile 07-3F-7F"
    TEACH_IN = bytes.fromhex("FF F8 0D 87")
    CONFIRMATION = bytes.fromhex("FF F8 0D 86")
    DEFAULT_VALUES = {
        "device_type": "FRGBW",
        "command": Free3F7FCommand.ABSOLUTE_CHANNEL_0,
        "channel": 0,
        "dim_value": 0,
        "dim_speed": 0,
        "channel_mask": int(Free3F7FChannel.RED_OR_WARM_WHITE),
        "confirmation_request": 2,
    }

    @classmethod
    def _normalize_device_type(cls, device_type):
        try:
            return Free3F7FDeviceType(device_type)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "%s field 'device_type' value %r is invalid; valid values are FRGBW and FWWKW" %
                (cls.eep_string, device_type)) from exc

    @classmethod
    def _validate_payload(cls, msg):
        if getattr(msg, "org", None) != cls.ORG:
            raise WrongOrgError("%s expects ORG 0x07" % cls.eep_string)
        data = bytes(msg.data)
        if len(data) != 4:
            raise ValueError(
                "%s payload length %d is invalid; expected exactly 4 bytes" %
                (cls.eep_string, len(data)))
        return data

    @classmethod
    def _validate_channel(cls, device_type, channel):
        if isinstance(channel, bool) or not isinstance(channel, int):
            raise TypeError("%s field 'channel' must be an integer" % cls.eep_string)
        maximum = 3 if device_type is Free3F7FDeviceType.FRGBW else 1
        if not 0 <= channel <= maximum:
            raise ValueError(
                "%s field 'channel' value %r is outside the valid range 0..%d for %s" %
                (cls.eep_string, channel, maximum, device_type.value))

    @classmethod
    def _validate_mask(cls, device_type, channel_mask):
        if isinstance(channel_mask, bool) or not isinstance(channel_mask, int):
            raise TypeError("%s field 'channel_mask' must be an integer bit mask" % cls.eep_string)
        maximum = 0x0F if device_type is Free3F7FDeviceType.FRGBW else 0x03
        if not 1 <= channel_mask <= maximum or channel_mask & ~maximum:
            raise ValueError(
                "%s field 'channel_mask' value 0x%X contains unsupported channel bits; valid mask is 0x01..0x%02X for %s" %
                (cls.eep_string, channel_mask, maximum, device_type.value))

    @classmethod
    def _validate_dim_value(cls, dim_value):
        if isinstance(dim_value, bool) or not isinstance(dim_value, int):
            raise TypeError("%s field 'dim_value' must be an integer in range 0..1023" % cls.eep_string)
        if not 0 <= dim_value <= 1023:
            raise ValueError(
                "%s field 'dim_value' value %r is outside the valid range 0..1023" %
                (cls.eep_string, dim_value))

    @classmethod
    def decode_message(cls, msg, device_type=Free3F7FDeviceType.FRGBW):
        device_type = cls._normalize_device_type(device_type)
        data = cls._validate_payload(msg)
        if data == cls.TEACH_IN:
            return cls(device_type=device_type, command=0x87, message_type="teach_in", raw_data=data)
        if data == cls.CONFIRMATION:
            return cls(device_type=device_type, command=0x86, message_type="confirmation", raw_data=data)
        command = data[3]
        if command == Free3F7FCommand.CONFIRMATION:
            if data[:2] != b"\x00\x00" or data[2] != 0x02:
                raise ValueError(
                    "%s confirmation request has invalid data bytes; expected 00 00 02 0E" % cls.eep_string)
            return cls(device_type=device_type, command=command, confirmation_request=data[2], raw_data=data)
        if command == Free3F7FCommand.CONTROLLER:
            return cls(device_type=device_type, command=command, raw_data=data)
        if command in (Free3F7FCommand.ABSOLUTE_CHANNEL_0,
                       Free3F7FCommand.ABSOLUTE_CHANNEL_1,
                       Free3F7FCommand.ABSOLUTE_CHANNEL_2,
                       Free3F7FCommand.ABSOLUTE_CHANNEL_3):
            channel = int(command) - int(Free3F7FCommand.ABSOLUTE_CHANNEL_0)
            cls._validate_channel(device_type, channel)
            if data[1] & 0x3F:
                raise ValueError(
                    "%s absolute command DB2 contains reserved bits: 0x%02X" %
                    (cls.eep_string, data[1]))
            if data[2] != 0:
                raise ValueError("%s absolute command DB1 must be 0x00" % cls.eep_string)
            return cls(device_type=device_type, command=command, channel=channel,
                       dim_value=(data[0] << 2) | (data[1] >> 6), raw_data=data)
        if command in (Free3F7FCommand.DIM_UP, Free3F7FCommand.DIM_DOWN,
                       Free3F7FCommand.DIM_STOP):
            if data[2] != 0:
                raise ValueError("%s relative command DB1 must be 0x00" % cls.eep_string)
            cls._validate_mask(device_type, data[1])
            return cls(device_type=device_type, command=command, dim_speed=data[0],
                       channel_mask=data[1], raw_data=data)
        raise ValueError(
            "%s field 'command' value 0x%02X is unknown; valid values are 0x0E, 0x0F, 0x10..0x13, 0x30..0x32" %
            (cls.eep_string, command))

    def encode_message(self, address):
        device_type = self._normalize_device_type(self.device_type)
        command = self.command
        if isinstance(command, IntEnum):
            command = int(command)
        if isinstance(command, bool) or not isinstance(command, int):
            raise TypeError("%s field 'command' must be an integer" % self.eep_string)
        if command == 0x87:
            data = self.TEACH_IN
        elif command == 0x86:
            data = self.CONFIRMATION
        elif command == Free3F7FCommand.CONFIRMATION:
            if self.confirmation_request != 0x02:
                raise ValueError("%s confirmation request field must be 0x02" % self.eep_string)
            data = bytes((0, 0, 0x02, 0x0E))
        elif 0x10 <= command <= 0x13:
            self._validate_channel(device_type, self.channel)
            expected = 0x10 + self.channel
            if command != expected:
                raise ValueError("%s command 0x%02X does not match channel %d" %
                                 (self.eep_string, command, self.channel))
            self._validate_dim_value(self.dim_value)
            data = bytes((self.dim_value >> 2, (self.dim_value & 0x03) << 6, 0, command))
        elif command in (0x30, 0x31, 0x32):
            if isinstance(self.dim_speed, bool) or not isinstance(self.dim_speed, int) or not 0 <= self.dim_speed <= 255:
                raise ValueError("%s field 'dim_speed' must be in range 0..255" % self.eep_string)
            self._validate_mask(device_type, self.channel_mask)
            data = bytes((self.dim_speed, self.channel_mask, 0, command))
        else:
            raise ValueError("%s field 'command' value 0x%02X is unknown and not encodable" %
                             (self.eep_string, command))
        return Regular4BSMessage(address, 0, data, True)

    def __init__(self, device_type=Free3F7FDeviceType.FRGBW, command=Free3F7FCommand.ABSOLUTE_CHANNEL_0,
                 channel=0, dim_value=0, dim_speed=0, channel_mask=1, confirmation_request=2,
                 message_type="data", raw_data=None, **values):
        self.device_type = self._normalize_device_type(device_type)
        self.command = command
        self.channel = channel
        self.dim_value = dim_value
        self.dim_speed = dim_speed
        self.channel_mask = channel_mask
        self.confirmation_request = confirmation_request
        self.message_type = message_type
        self.raw_data = bytes(raw_data) if raw_data is not None else None
        for name, value in values.items():
            setattr(self, name, value)

    def to_esp3_frame(self, address, destination):
        """Build an addressed native ESP3 RADIO_ERP1 frame for this telegram."""
        from .esp3_frame import ESP3Frame, ESP3PacketType
        from .radio import RadioTelegram, TelegramDirection
        message = self.encode_message(address)
        telegram = RadioTelegram(
            rorg=0xA5, payload=message.data, sender=message.address,
            status=message.status, direction=TelegramDirection.OUTGOING,
            destination=bytes(destination), subtelegram_count=3,
            rssi_dbm=-255, security_level=0)
        packet = telegram.to_esp3_packet(lambda data, optional: ESP3Frame(
            ESP3PacketType.RADIO_ERP1, bytes(data), bytes(optional)))
        return packet


# ======================================
# MARK: - Occupancy Sensor
# ======================================
    
class _OccupancySensor(EEP):
    metadata = EEPMetadata("", "Occupancy sensor", "PIR occupancy sensor with supply-voltage status.", 0x07, (
        EEPFieldMetadata("support_voltage", "Sensor supply voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("pir_status", "Raw PIR status.", value_range=(0, 255), data_type="integer"),
        EEPFieldMetadata("pir_status_on", "Whether occupancy is detected.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("support_volrage_availability", "Supply-voltage value available.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        
        support_voltage = msg.data[0] / 250.0 * 5.0
        
        pir_status = msg.data[2]
        pir_status_on = pir_status >= 128
        
        learn_button = (msg.data[3] & 0x08) >> 3
        support_volrage_availability = msg.data[3] & 0x01

        return cls(support_voltage, pir_status, pir_status_on, learn_button, support_volrage_availability)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        
        data[0] = int( self.support_voltage * 255.0 / 5.0 )
        data[1] = 0
        data[2] = self._pir_status
        data[3] = (self.learn_button << 3) | self._support_volrage_availability

        status = 0x00
        
        return Regular4BSMessage(address, status, data, True)

    @property
    def support_volrage_availability(self):
        return self._support_volrage_availability

    @property
    def support_voltage(self):
        return self._support_voltage

    @property
    def learn_button(self):
        return self._learn_button

    @property
    def pir_status(self):
        return self._pir_status
    
    @property
    def pir_status_on(self):
        return self._pir_status_on

    def __init__(self, support_voltage, pir_status, pir_status_on, learn_button, support_volrage_availability):
        self._support_voltage = support_voltage
        self._pir_status = pir_status
        self._pir_status_on = pir_status_on
        self._learn_button = learn_button
        self._support_volrage_availability = support_volrage_availability

class A5_07_01(_OccupancySensor):
    DEFAULT_VALUES = {"support_voltage": 0, "pir_status": 0,
                      "pir_status_on": 0, "learn_button": 1,
                      "support_volrage_availability": 1}
    """Occupancy Sensor"""

class _BrightnessTwilightSensor(EEP):
    metadata = EEPMetadata("", "Brightness and twilight sensor",
        "Brightness sensor with a twilight value and a daylight illumination range.", 0x07, (
        EEPFieldMetadata("twilight", "Twilight threshold/value.", "lx", (0, 255), data_type="integer"),
        EEPFieldMetadata("day_light", "Daylight illumination.", "lx", (300, 30000)),
        EEPFieldMetadata("illumination", "Selected illumination value.", "lx", (0, 30000)),
    ))
    # ORG = 0x07
    # Data_byte3 = Brightness 0..100 lux (0..100)
    # (only if DB2 = 0x00)
    # Data_byte2 = Brightness 300..30.000 lux (0..255)
    # Data_byte1 = -
    # Data_byte0 = 0x0F
    # Lerntelegramm: 0x18080D87

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        twilight = msg.data[0]
        day_light = msg.data[1] / 255.0 * (30000 - 300) + 300
        illumination = twilight if msg.data[1] == 0 else day_light

        return cls(twilight, day_light, illumination)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        
        data[0] = self.twilight
        data[1] = max(0, min(255, int( (self.day_light - 300) / (30000 - 300) * 255 )))
        data[2] = 0x00
        data[3] = 0x0F

        status = 0x00
        
        return Regular4BSMessage(address, status, data, True)
    
    @property
    def day_light(self):
        return self._day_light
    
    @property
    def twilight(self):
        return self._twilight
    
    @property
    def illumination(self):
        return self._illumination

    def __init__(self, twilight:int=0, day_light:int=300, illumination:int=300):
        self._twilight = twilight
        self._day_light = day_light
        self._illumination = illumination

class A5_06_01(_BrightnessTwilightSensor):
    """Brightness Twilight Sensor"""


class _EltakoLightVoltageSensor(EEP):
    """Eltako FHD65SB variant documented as A5-06-02."""
    metadata = EEPMetadata("", "Light and supply-voltage sensor",
        "Eltako illumination and supply-voltage telegram, 0 to 1020 lx and 0 to 5.1 V.", 0x07, (
        EEPFieldMetadata("supply_voltage", "Supply voltage.", "V", (0.0, 5.1)),
        EEPFieldMetadata("illumination", "Illumination.", "lx", (0.0, 1020.0)),
        EEPFieldMetadata("profile_marker", "Eltako profile marker (DB0).", data_type="integer", value_range=(0, 255)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        return cls(msg.data[0] / 255.0 * 5.1, msg.data[1] / 255.0 * 1020.0, msg.data[3])

    def encode_message(self, address):
        if not 0.0 <= self.supply_voltage <= 5.1:
            raise ValueError("Supply voltage must be between 0 and 5.1 V")
        if not 0.0 <= self.illumination <= 1020.0:
            raise ValueError("Illumination must be between 0 and 1020 lx")
        data = bytearray((int(self.supply_voltage / 5.1 * 255.0),
                          int(self.illumination / 1020.0 * 255.0), 0, self.profile_marker))
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def supply_voltage(self):
        return self._supply_voltage

    @property
    def illumination(self):
        return self._illumination

    @property
    def profile_marker(self):
        return self._profile_marker

    def __init__(self, supply_voltage=0.0, illumination=0.0, profile_marker=0x0F):
        self._supply_voltage = supply_voltage
        self._illumination = illumination
        self._profile_marker = profile_marker


class A5_06_02(_EltakoLightVoltageSensor):
    """Eltako FHD65SB light and supply-voltage telegram."""


class _LightSensor10Bit(EEP):
    """Standard A5-06-03 10-bit illumination sensor."""
    metadata = EEPMetadata("", "10-bit light sensor",
        "Light sensor with 1 lx resolution and a 0 to 1000 lx range.", 0x07, (
        EEPFieldMetadata("supply_voltage", "Supply or super-capacitor voltage.", "V", (0.0, 5.0)),
        EEPFieldMetadata("illumination", "Measured illumination.", "lx", (0.0, 1000.0)),
        EEPFieldMetadata("error_code", "Supply-voltage error code, if present.", value_range=(0, 255), data_type="integer"),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        supply_raw = msg.data[0]
        error_code = supply_raw if supply_raw >= 251 else 0
        supply_voltage = min(supply_raw, 250) / 250.0 * 5.0
        illumination_raw = (msg.data[1] << 2) | (msg.data[2] >> 6)
        illumination = min(illumination_raw, 1000)
        return cls(supply_voltage, illumination, error_code)

    def encode_message(self, address):
        if not 0.0 <= self.supply_voltage <= 5.0:
            raise ValueError("Supply voltage must be between 0 and 5 V")
        if not 0.0 <= self.illumination <= 1000.0:
            raise ValueError("Illumination must be between 0 and 1000 lx")
        illumination_raw = int(self.illumination)
        data = bytearray(4)
        data[0] = min(250, int(self.supply_voltage / 5.0 * 250))
        data[1] = (illumination_raw >> 2) & 0xFF
        data[2] = (illumination_raw & 0x03) << 6
        return Regular4BSMessage(address, 0x00, data, True)

    @property
    def supply_voltage(self):
        return self._supply_voltage

    @property
    def illumination(self):
        return self._illumination

    @property
    def error_code(self):
        return self._error_code

    def __init__(self, supply_voltage=0.0, illumination=0.0, error_code=0):
        self._supply_voltage = supply_voltage
        self._illumination = illumination
        self._error_code = error_code


class A5_06_03(_LightSensor10Bit):
    """10-bit light sensor with 0 to 1000 lx range."""

class _DigitalInputAndBattery(EEP):
    """Digital Input regarding A5-30-01"""
    metadata = EEPMetadata("", "Digital input with battery status",
        "Digital contact input with battery and contact status bytes.", 0x07, (
        EEPFieldMetadata("battery_status", "Raw battery status.", value_range=(0, 255), data_type="integer"),
        EEPFieldMetadata("low_battery", "Whether the battery is low.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("contact_status", "Raw contact status.", value_range=(0, 255), data_type="integer"),
        EEPFieldMetadata("contact_closed", "Whether the contact is closed.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("learn_button", "Learn button flag.", data_type="boolean", value_range=(0, 1)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        battery_status = msg.data[1]
        contact_status = msg.data[2]
        learn_button = (msg.data[3] & 0x08) >> 3

        return cls(battery_status, contact_status, learn_button)

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        
        data[0] = 0
        data[1] = self.battery_status
        data[2] = self.contact_status
        data[3] = self.learn_button

        status = 0x00
        
        return Regular4BSMessage(address, status, data, True)
    
    @property
    def low_battery(self):
        return self._low_battery

    @property
    def contact_closed(self):
        return self._contact_closed

    @property
    def battery_status(self):
        return self._battery_status
    
    @property
    def contact_status(self):
        return self._contact_status
    
    @property
    def learn_button(self):
        return self._learn_button

    def __init__(self, battery_status, contact_status, learn_button):
        self._battery_status = battery_status
        self._contact_status = contact_status
        self._low_battery = self._battery_status < 121
        self._contact_closed = self._contact_status < 196
        self._learn_button = learn_button

class A5_30_01(_DigitalInputAndBattery):
    DEFAULT_VALUES = {"battery_status": 255, "contact_status": 0,
                      "learn_button": 1}
    """Digital Input with battery status"""

class _DigitalInputsAndTemperature(EEP):
    """4 Digital Inputs and Temperature"""
    metadata = EEPMetadata("", "Four digital inputs and temperature",
        "Eltako FHMB/FRWB temperature and smoke alarm telegram.", 0x07, (
        EEPFieldMetadata("temperature", "Measured temperature.", "°C", (0.0, 40.0)),
        EEPFieldMetadata("alarm_status", "Eltako alarm marker (0x0F alarm, 0x1F no alarm).", data_type="integer", value_range=(0, 255)),
        EEPFieldMetadata("alarm", "Whether the alarm is active.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("profile_marker", "Eltako profile marker (DB0).", data_type="integer", value_range=(0, 255)),
    ))

    @classmethod
    def decode_message(cls, msg):
        if msg.org != 0x07:
            raise WrongOrgError
        
        temperature = (255 - msg.data[1]) / 255 * 40
        alarm_status = msg.data[2]
        return cls(temperature, alarm_status, msg.data[3])
    

    def encode_message(self, address):
        data = bytearray([0, 0, 0, 0])
        
        data[1] = int((255 - self._temperature / 40 * 255))
        data[2] = self.alarm_status
        data[3] = self.profile_marker

        status = 0x00
        
        return Regular4BSMessage(address, status, data, True)
    
    @property
    def alarm_status(self):
        return self._alarm_status

    @property
    def temperature(self):
        return self._temperature

    @property
    def alarm(self):
        return self.alarm_status == 0x0F

    @property
    def profile_marker(self):
        return self._profile_marker

    # Legacy names remain available as aliases for applications that used the
    # former generic interpretation of this profile.
    @property
    def digital_input_0(self): return self.alarm_status & 0x01
    @property
    def digital_input_1(self): return (self.alarm_status >> 1) & 0x01
    @property
    def digital_input_2(self): return (self.alarm_status >> 2) & 0x01
    @property
    def digital_input_3(self): return (self.alarm_status >> 3) & 0x01
    @property
    def status_of_wake(self): return (self.alarm_status >> 4) & 0x01
    @property
    def learn_button(self): return (self.profile_marker >> 3) & 0x01

    def __init__(self, temperature=0.0, alarm_status=0x1F, profile_marker=0x08):
        self._temperature = temperature
        self._alarm_status = alarm_status
        self._profile_marker = profile_marker

class A5_30_03(_DigitalInputsAndTemperature):
    """Digital Inputs"""


# ======================================
# MARK: - VLD profiles (ESP3 RORG D2)
# ======================================

def _vld_bits(data, offset, size):
    """Read an MSB-first bit field from a VLD payload."""
    if len(data) * 8 < offset + size:
        raise ValueError("VLD payload is shorter than the EEP profile")
    value = 0
    for bit in range(size):
        absolute = offset + bit
        value = (value << 1) | ((data[absolute // 8] >> (7 - absolute % 8)) & 1)
    return value


def _vld_message_data(msg, minimum):
    if getattr(msg, "org", None) != 0xD2:
        raise WrongOrgError
    data = bytes(msg.data)
    if len(data) < minimum:
        raise ValueError("VLD payload is too short")
    return data


def _linear_or_none(raw, maximum, minimum, physical_max):
    return None if raw > maximum else minimum + (raw / float(maximum)) * (physical_max - minimum)


class D2_01_0E(EEP):
    """Electronic switch with power and energy measurement.

    D2-01 telegrams are command-oriented VLD messages.  The command id is
    stored in bits 4..7 of the first byte; the remaining fields are defined
    independently for each command.  This implementation covers the
    commands needed by single-channel smart plugs (including the NodOn
    Micro Smart Plug): output, status and measurement query/response.
    """
    metadata = EEPMetadata("", "Electronic switch with energy measurement",
        "D2-01 VLD actuator commands and responses for a metering switch.", 0xD2, (
        EEPFieldMetadata("command", "D2-01 command identifier.", data_type="enum",
                         values={1: "set output", 3: "status query", 4: "status response",
                                 6: "measurement query", 7: "measurement response"}),
        EEPFieldMetadata("channel", "I/O channel.", data_type="integer", value_range=(0, 31)),
        EEPFieldMetadata("output_value", "Output value (0=off, 1..100=on/percent).",
                         data_type="integer", value_range=(0, 100)),
        EEPFieldMetadata("dim_value", "Dimming action.", data_type="integer", value_range=(0, 7)),
        EEPFieldMetadata("local_control", "Whether local control is enabled.", data_type="boolean"),
        EEPFieldMetadata("measurement_unit", "Measurement unit.", data_type="enum",
                         values={0: "Ws", 1: "Wh", 2: "kWh", 3: "W", 4: "kW"}),
        EEPFieldMetadata("measurement_value", "Unsigned measurement value.", data_type="integer",
                         value_range=(0, 0xFFFFFFFF)),
    ))

    SET_OUTPUT = 0x01
    STATUS_QUERY = 0x03
    STATUS_RESPONSE = 0x04
    MEASUREMENT_QUERY = 0x06
    MEASUREMENT_RESPONSE = 0x07
    COMMANDS = {
        SET_OUTPUT: "set output",
        STATUS_QUERY: "status query",
        STATUS_RESPONSE: "status response (decode-only)",
        MEASUREMENT_QUERY: "measurement query",
        MEASUREMENT_RESPONSE: "measurement response (decode-only)",
    }
    ENCODABLE_COMMANDS = (SET_OUTPUT, STATUS_QUERY, MEASUREMENT_QUERY)
    max_channel = 31
    channel_count = 32
    supports_measurement = True
    supports_power_measurement = True
    supports_energy_measurement = True
    supported_measurement_units = tuple(D2_01MeasurementUnit)
    DEFAULT_VALUES = {
        "command": SET_OUTPUT,
        "channel": 0,
        "output_value": 0,
        "dim_value": 0,
        "local_control": False,
        "measurement_unit": 0,
        "measurement_value": 0,
    }
    PAYLOAD_LENGTHS = (2, 3, 6)
    TRANSPORT = "ESP3"
    ENCODABLE = True
    VALID_CHANNEL_RANGE = (0, 31)
    RESERVED_VALUES = {"measurement_unit": [5, 6, 7]}
    SPEC_REFERENCE = "EnOcean Equipment Profile D2-01"

    @staticmethod
    def _command(data):
        return _vld_bits(data, 4, 4)

    @classmethod
    def decode_message(cls, msg):
        data = _vld_message_data(msg, 2)
        command = cls._command(data)
        values = {"command": command, "raw_data": data}
        if command == cls.SET_OUTPUT:
            data = cls._exact_payload(msg, 3)
            values.update(dim_value=_vld_bits(data, 8, 3),
                          channel=_vld_bits(data, 11, 5),
                          output_value=_vld_bits(data, 17, 7))
            cls._validate_channel(values["channel"])
            cls._validate_output(values["output_value"])
        elif command == cls.STATUS_QUERY:
            data = cls._exact_payload(msg, 2)
            values["channel"] = _vld_bits(data, 11, 5)
            cls._validate_channel(values["channel"])
        elif command == cls.STATUS_RESPONSE:
            data = cls._exact_payload(msg, 3)
            values.update(power_failure=bool(_vld_bits(data, 0, 1)),
                          power_failure_detected=bool(_vld_bits(data, 1, 1)),
                          over_current=bool(_vld_bits(data, 8, 1)),
                          error_level=_vld_bits(data, 9, 2),
                          channel=_vld_bits(data, 11, 5),
                          local_control=bool(_vld_bits(data, 16, 1)),
                          output_value=_vld_bits(data, 17, 7))
            cls._validate_channel(values["channel"])
            cls._validate_output(values["output_value"])
        elif command == cls.MEASUREMENT_QUERY:
            data = cls._exact_payload(msg, 2)
            values.update(power_query=bool(_vld_bits(data, 10, 1)),
                          channel=_vld_bits(data, 11, 5))
            cls._validate_channel(values["channel"])
        elif command == cls.MEASUREMENT_RESPONSE:
            data = cls._exact_payload(msg, 6)
            unit = _vld_bits(data, 8, 3)
            D2_01MeasurementUnit.from_wire(unit)
            values.update(measurement_unit=_vld_bits(data, 8, 3),
                          channel=_vld_bits(data, 11, 5),
                          measurement_value=_vld_bits(data, 16, 32))
            cls._validate_channel(values["channel"])
        else:
            raise NotImplementedError("D2-01-0E command 0x%X is not implemented" % command)
        return cls(**values)

    @classmethod
    def _exact_payload(cls, msg, length):
        if getattr(msg, "org", None) != 0xD2:
            raise WrongOrgError
        data = bytes(msg.data)
        if len(data) != length:
            raise ValueError(
                "%s command payload length %d is invalid; expected exactly %d bytes" %
                (cls.eep_string, len(data), length))
        return data

    @classmethod
    def _validate_channel(cls, channel):
        if isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= cls.max_channel:
            raise ValueError(
                "%s field 'channel' value %r is outside the valid range 0..%d" %
                (cls.eep_string, channel, cls.max_channel))

    @classmethod
    def _validate_output(cls, output_value):
        if isinstance(output_value, bool) or not isinstance(output_value, int) or not 0 <= output_value <= 100:
            raise ValueError(
                "%s field 'output_value' value %r is invalid; valid range is 0..100" %
                (cls.eep_string, output_value))

    @staticmethod
    def _put(data, offset, size, value):
        if not 0 <= value < (1 << size):
            raise ValueError("D2-01-0E value does not fit its wire field")
        for bit in range(size):
            absolute = offset + bit
            if value & (1 << (size - bit - 1)):
                data[absolute // 8] |= 1 << (7 - absolute % 8)

    def encode_message(self, address):
        command = self.command
        if isinstance(command, bool) or not isinstance(command, int):
            raise TypeError(
                "%s field 'command' must be an integer; valid values are %s" %
                (self.eep_string, sorted(self.COMMANDS)))
        if command not in self.COMMANDS:
            raise ValueError(
                "%s field 'command' value %r is invalid; valid values are %s" %
                (self.eep_string, command, sorted(self.COMMANDS)))
        if command not in self.ENCODABLE_COMMANDS:
            raise ValueError(
                "%s field 'command' value %r is decode-only; encodable values are %s" %
                (self.eep_string, command, list(self.ENCODABLE_COMMANDS)))
        if isinstance(self.channel, bool) or not isinstance(self.channel, int):
            raise TypeError(
                "%s field 'channel' must be an integer in range 0..%d" %
                (self.eep_string, self.max_channel))
        if not 0 <= self.channel <= self.max_channel:
            raise ValueError(
                "%s field 'channel' value %r is outside the valid range 0..%d" %
                (self.eep_string, self.channel, self.max_channel))
        sizes = {self.SET_OUTPUT: 3, self.STATUS_QUERY: 2, self.MEASUREMENT_QUERY: 2}
        data = bytearray(sizes[command])
        self._put(data, 4, 4, command)
        if command == self.SET_OUTPUT:
            if isinstance(self.dim_value, bool) or not isinstance(self.dim_value, int) or not 0 <= self.dim_value <= 7:
                raise ValueError(
                    "%s field 'dim_value' value %r is outside the valid range 0..7" %
                    (self.eep_string, self.dim_value))
            if isinstance(self.output_value, bool) or not isinstance(self.output_value, int) or not 0 <= self.output_value <= 127:
                raise ValueError(
                    "%s field 'output_value' value %r is outside the valid range 0..127" %
                    (self.eep_string, self.output_value))
            self._put(data, 8, 3, self.dim_value)
            self._put(data, 11, 5, self.channel)
            self._put(data, 17, 7, self.output_value)
        elif command == self.STATUS_QUERY:
            self._put(data, 11, 5, self.channel)
        else:
            self._put(data, 10, 1, int(bool(self.power_query)))
            self._put(data, 11, 5, self.channel)
        return VLDMessage(address, 0, data, True)

    @classmethod
    def build_status_query(cls, address, channel=0):
        """Build a native VLD CMD 0x3 status query for *channel*."""
        return cls(command=cls.STATUS_QUERY, channel=channel).encode_message(address)

    @classmethod
    def build_measurement_query(cls, address, channel=0, power=True):
        """Build a native VLD CMD 0x6 power or energy query.

        ``power=True`` encodes ``power_query=1``; ``False`` requests energy.
        The returned :class:`VLDMessage` must be converted with
        ``to_esp3_frame(destination=...)`` so the ESP3 destination is retained.
        """
        if not isinstance(power, bool):
            raise TypeError("power must be a boolean")
        return cls(command=cls.MEASUREMENT_QUERY, channel=channel,
                   power_query=power).encode_message(address)

    @property
    def measurement_unit_enum(self):
        """Return the validated unit enum for a CMD 0x7 response."""
        if self.command != self.MEASUREMENT_RESPONSE:
            raise ValueError("%s field 'measurement_unit' is only valid for CMD 0x7" % self.eep_string)
        return D2_01MeasurementUnit.from_wire(self.measurement_unit)

    @property
    def measurement(self):
        """Return a validated raw and normalized CMD 0x7 measurement."""
        return D2_01Measurement(self.measurement_value, self.measurement_unit_enum)

    def __init__(self, command=SET_OUTPUT, channel=0, output_value=0, dim_value=0,
                 local_control=False, measurement_unit=0, measurement_value=0,
                 switch=None, **values):
        self.command = command
        self.channel = channel
        self.output_value = int(bool(switch)) * 100 if switch is not None else output_value
        self.dim_value = dim_value
        self.local_control = local_control
        self.measurement_unit = measurement_unit
        self.measurement_value = measurement_value
        for name, value in values.items():
            setattr(self, name, value)

    @property
    def switch(self):
        """Convenient boolean view of the output value for switch actuators."""
        return self.output_value != 0


class _D2_01_NoMetering(D2_01_0E):
    """D2-01 actuator variant without energy-measurement commands.

    The EEP specification reuses the D2-01 command layouts for these
    profiles, but the devices do not implement commands 0x5..0x7.  Keeping
    the restriction in the profile class prevents accidentally sending a
    measurement query to a NodOn relay that cannot answer it.
    """
    max_channel = 0
    channel_count = 1
    supports_measurement = False
    supports_power_measurement = False
    supports_energy_measurement = False
    supported_measurement_units = ()
    metadata = D2_01_0E.metadata._replace(
        name="Electronic switch without energy measurement",
        description="D2-01 VLD actuator commands and responses without metering.",
        fields=tuple(field for field in D2_01_0E.metadata.fields
                     if field.name not in ("measurement_unit", "measurement_value")),
    )
    COMMANDS = {
        D2_01_0E.SET_OUTPUT: "set output",
        D2_01_0E.STATUS_QUERY: "status query",
        D2_01_0E.STATUS_RESPONSE: "status response (decode-only)",
    }
    ENCODABLE_COMMANDS = (D2_01_0E.SET_OUTPUT, D2_01_0E.STATUS_QUERY)
    DEFAULT_VALUES = {
        "command": D2_01_0E.SET_OUTPUT,
        "channel": 0,
        "output_value": 0,
        "dim_value": 0,
        "local_control": False,
    }
    VALID_CHANNEL_RANGE = (0, 0)
    RESERVED_VALUES = {}

    @classmethod
    def decode_message(cls, msg):
        decoded = super().decode_message(msg)
        if decoded.command in (cls.MEASUREMENT_QUERY, cls.MEASUREMENT_RESPONSE):
            raise NotImplementedError(
                "%s does not support D2-01 measurement commands" % cls.eep_string)
        if getattr(decoded, "channel", 0) > cls.max_channel:
            raise ValueError(
                "%s field 'channel' value %r is outside the valid range 0..%d" %
                (cls.eep_string, decoded.channel, cls.max_channel))
        return decoded

    def encode_message(self, address):
        if self.channel > self.max_channel:
            raise ValueError(
                "%s field 'channel' value %r is outside the valid range 0..%d" %
                (self.eep_string, self.channel, self.max_channel))
        if self.command in (self.MEASUREMENT_QUERY, self.MEASUREMENT_RESPONSE):
            raise ValueError(
                "%s field 'command' value %r is not encodable: this profile "
                "does not support D2-01 measurement commands" %
                (self.eep_string, self.command))
        return super().encode_message(address)


class D2_01_0D(_D2_01_NoMetering):
    """D2-01 single-channel micro smart plug without metering."""


class D2_01_0F(_D2_01_NoMetering):
    """NodOn single-channel slot-in/in-wall actuator without metering."""


class D2_01_12(_D2_01_NoMetering):
    """NodOn two-channel slot-in/in-wall actuator without metering."""
    max_channel = 1
    channel_count = 2
    VALID_CHANNEL_RANGE = (0, 1)


class D2_06_01(EEP):
    """Multisensor window handle, alarm and optional environment sensors."""
    ENCODABLE = False
    PAYLOAD_LENGTHS = (10,)
    TRANSPORT = "ESP3"
    metadata = EEPMetadata("", "Multisensor window handle",
        "Window-handle, alarm, button and optional environment sensor values.", 0xD2, (
        EEPFieldMetadata("message_type", "VLD message type; only sensor values are decoded.",
                         data_type="enum", values={0: "sensor values"}),
        EEPFieldMetadata("burglary_alarm", "Burglary alarm state.", data_type="enum", values={0: "not triggered", 1: "triggered", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("protection_alarm", "Protection-plus alarm state.", data_type="enum", values={0: "not triggered", 1: "triggered", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("handle_position", "Window-handle position.", data_type="enum", values={0: "undefined", 1: "up", 2: "down", 3: "left", 4: "right", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("window_state", "Window state.", data_type="enum", values={0: "undefined", 1: "not tilted", 2: "tilted", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("button_right", "Right button state.", data_type="enum", values={0: "no change", 1: "pressed", 2: "released", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("button_left", "Left button state.", data_type="enum", values={0: "no change", 1: "pressed", 2: "released", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("motion", "Motion state.", data_type="enum", values={0: "not triggered", 1: "triggered", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("vacation_mode", "Vacation mode state.", data_type="enum", values={0: "no change", 1: "locally switched on", 2: "locally switched off", 14: "invalid", 15: "unsupported"}),
        EEPFieldMetadata("temperature", "Measured temperature.", "°C", (-20.0, 60.0)),
        EEPFieldMetadata("humidity", "Relative humidity.", "%", (0.0, 100.0)),
        EEPFieldMetadata("illumination", "Illumination.", "lx", (0.0, 60000.0)),
        EEPFieldMetadata("battery_state", "Battery state.", "%", (0.0, 100.0)),
    ))
    @classmethod
    def decode_message(cls, msg):
        data = _vld_message_data(msg, 10)
        if data[0] != 0:
            raise NotImplementedError(
                "D2-06-01 message type 0x%02X is not implemented; only sensor values 0x00 are supported" % data[0])
        raw_temperature = _vld_bits(data, 40, 8)
        raw_humidity = _vld_bits(data, 48, 8)
        raw_illumination = _vld_bits(data, 56, 16)
        return cls(
            message_type=data[0], burglary_alarm=_vld_bits(data, 8, 4),
            protection_alarm=_vld_bits(data, 12, 4), handle_position=_vld_bits(data, 16, 4),
            window_state=_vld_bits(data, 20, 4), button_right=_vld_bits(data, 24, 4),
            button_left=_vld_bits(data, 28, 4), motion=_vld_bits(data, 32, 4),
            vacation_mode=_vld_bits(data, 36, 4), temperature=_linear_or_none(raw_temperature, 250, -20, 60),
            humidity=None if raw_humidity >= 201 else raw_humidity / 2.0,
            illumination=None if raw_illumination > 60000 else float(raw_illumination),
            battery_state=None if _vld_bits(data, 72, 5) > 20 else _vld_bits(data, 72, 5) * 5,
            temperature_raw=raw_temperature, humidity_raw=raw_humidity,
            illumination_raw=raw_illumination, battery_state_raw=_vld_bits(data, 72, 5))

    def __init__(self, **values):
        for name, value in values.items(): setattr(self, name, value)


class D2_00_01_LegacyWindowHandle(D2_06_01):
    """Compatibility name for the pre-v2 decoder that was labelled D2-00-01.

    The old implementation actually decoded the D2-06-01 sensor-values
    layout.  This deliberately non-EEP-shaped class name keeps it out of the
    EEP registry while giving affected callers an explicit migration path.
    New code should use :class:`D2_06_01`.
    """


class D2_00_01(EEP):
    """Bidirectional room-control-panel messages A through E.

    This decoder follows the corrected byte order published with EEP 2.6.8.
    It decodes the five documented message IDs but does not implement Smart
    Ack timing, chaining or transmission; those belong to a transaction layer.
    """
    ENCODABLE = False
    PAYLOAD_LENGTHS = (2, 3, 4, 5, 6)
    TRANSPORT = "ESP3"
    metadata = EEPMetadata("", "RCP with temperature measurement and display",
        "Bidirectional room-control-panel messages with user actions, display content, measurements and configuration.", 0xD2, (
        EEPFieldMetadata("message_id", "Message ID in the low three bits of the first byte.", data_type="enum",
                         values={1: "A - first user action", 2: "B - display content",
                                 3: "C - repeated user action", 4: "D - measurement result",
                                 5: "E - sensor configuration"}),
        EEPFieldMetadata("message_type", "Human-readable message variant A through E.", data_type="string"),
        EEPFieldMetadata("direction", "Direction defined by the profile.", data_type="string"),
        EEPFieldMetadata("config_valid", "Whether the RCP has valid configuration data.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("user_action", "First user action code.", data_type="enum",
                         values={0: "not used", 1: "presence", 2: "set point down",
                                 5: "set point up", 6: "fan"}),
        EEPFieldMetadata("fan_manual", "Whether manual fan operation is displayed.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("fan_speed", "Displayed or selected fan-speed code.", data_type="integer", value_range=(0, 7)),
        EEPFieldMetadata("more_data", "Whether another chained gateway message follows.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("presence", "Displayed or selected presence code.", data_type="integer", value_range=(0, 7)),
        EEPFieldMetadata("figure_type", "Display figure type code.", data_type="integer", value_range=(0, 31)),
        EEPFieldMetadata("figure_value_raw", "Unscaled little-endian display value.", data_type="integer", value_range=(0, 65535)),
        EEPFieldMetadata("figure_value", "Display value scaled according to figure_type.", data_type="number"),
        EEPFieldMetadata("user_notification", "Optional user-notification display symbol.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("window_open", "Optional open-window display symbol.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("no_dew_point_warning", "Optional dew-point symbol state; false means warning.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("cooling", "Optional cooling display symbol.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("heating", "Optional heating display symbol.", data_type="boolean", value_range=(0, 1)),
        EEPFieldMetadata("setpoint_type", "Repeated user-action set-point type.", data_type="integer", value_range=(0, 31)),
        EEPFieldMetadata("setpoint_raw", "Signed little-endian set-point value in hundredths of a degree.", data_type="integer", value_range=(-32768, 32767)),
        EEPFieldMetadata("setpoint", "Repeated set-point adjustment when type 5 is used.", "°", (-12.7, 12.7)),
        EEPFieldMetadata("channel_type", "Measurement channel type; zero denotes temperature.", data_type="integer", value_range=(0, 15)),
        EEPFieldMetadata("measurement_raw", "Unscaled 12-bit measurement value.", data_type="integer", value_range=(0, 4095)),
        EEPFieldMetadata("measurement", "Temperature measurement when channel type 0 is used.", "°C", (0.0, 40.0)),
        EEPFieldMetadata("setpoint_range_raw", "Raw symmetrical set-point range in tenths of a degree.", data_type="integer", value_range=(0, 127)),
        EEPFieldMetadata("setpoint_range", "Symmetrical set-point range configured by message E.", "°", (0.1, 12.7)),
        EEPFieldMetadata("setpoint_steps", "Number of set-point steps between zero and the range limit.", data_type="integer", value_range=(0, 127)),
        EEPFieldMetadata("measurement_interval_raw", "Raw six-bit temperature measurement interval.", data_type="integer", value_range=(0, 63)),
        EEPFieldMetadata("measurement_interval", "Configured measurement interval; None means disabled or reserved.", "s", (10, 600)),
        EEPFieldMetadata("presence_levels", "Number of presence levels available to the user.", data_type="integer", value_range=(0, 7)),
        EEPFieldMetadata("fan_levels", "Number of fan-speed levels available to the user.", data_type="integer", value_range=(0, 7)),
        EEPFieldMetadata("significant_temperature_difference", "Temperature change that triggers message D.", "°C", (0.0, 3.0)),
        EEPFieldMetadata("keep_alive_measurements", "Measurements between keep-alive transmissions; zero means every measurement.", data_type="integer", value_range=(0, 70)),
    ))

    _MESSAGE_LENGTHS = {1: 2, 2: 5, 3: 4, 4: 3, 5: 6}
    _MESSAGE_TYPES = {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}
    _DIRECTIONS = {
        1: "sensor_to_gateway", 2: "gateway_to_sensor",
        3: "sensor_to_gateway", 4: "sensor_to_gateway",
        5: "gateway_to_sensor",
    }

    @staticmethod
    def _require_zero(value, description):
        if value:
            raise ValueError("D2-00-01 %s must be zero" % description)

    @classmethod
    def decode_message(cls, msg):
        data = _vld_message_data(msg, 1)
        message_id = data[0] & 0x07
        if message_id not in cls._MESSAGE_LENGTHS:
            raise NotImplementedError(
                "D2-00-01 message ID %d is not defined; supported IDs are 1 through 5" % message_id)
        minimum = cls._MESSAGE_LENGTHS[message_id]
        if len(data) < minimum:
            raise ValueError(
                "D2-00-01 message %s requires at least %d payload bytes" %
                (cls._MESSAGE_TYPES[message_id], minimum))

        common = {
            "message_id": message_id,
            "message_type": cls._MESSAGE_TYPES[message_id],
            "direction": cls._DIRECTIONS[message_id],
            "raw_data": data,
        }

        if message_id == 1:
            cls._require_zero(data[0] & 0xF8, "message A header reserved bits")
            cls._require_zero(data[1] & 0x60, "message A reserved bits")
            return cls(config_valid=bool(data[1] & 0x80),
                       user_action=data[1] & 0x1F, **common)

        if message_id == 2:
            figure_type = data[1] & 0x1F
            figure_value_raw = int.from_bytes(data[2:4], "little")
            figure_value = (figure_value_raw / 100.0
                            if 1 <= figure_type <= 7 or figure_type in (14, 16)
                            else figure_value_raw)
            return cls(
                fan_manual=bool(data[0] & 0x80), fan_speed=(data[0] >> 4) & 0x07,
                more_data=bool(data[0] & 0x08), presence=(data[1] >> 5) & 0x07,
                figure_type=figure_type, figure_value_raw=figure_value_raw,
                figure_value=figure_value, user_notification=bool(data[4] & 0x10),
                window_open=bool(data[4] & 0x08), no_dew_point_warning=bool(data[4] & 0x04),
                cooling=bool(data[4] & 0x02), heating=bool(data[4] & 0x01), **common)

        if message_id == 3:
            cls._require_zero(data[0] & 0x88, "message C reserved bits")
            setpoint_type = data[1] & 0x1F
            setpoint_raw = int.from_bytes(data[2:4], "little", signed=True)
            return cls(
                fan_speed=(data[0] >> 4) & 0x07, presence=(data[1] >> 5) & 0x07,
                setpoint_type=setpoint_type, setpoint_raw=setpoint_raw,
                setpoint=setpoint_raw / 100.0 if setpoint_type == 5 and -1270 <= setpoint_raw <= 1270 else None,
                **common)

        if message_id == 4:
            cls._require_zero(data[0] & 0xF8, "message D header reserved bits")
            channel_type = (data[2] >> 4) & 0x0F
            measurement_raw = data[1] | ((data[2] & 0x0F) << 8)
            return cls(
                channel_type=channel_type, measurement_raw=measurement_raw,
                measurement=measurement_raw / 100.0
                if channel_type == 0 and measurement_raw <= 4000 else None,
                **common)

        cls._require_zero(data[0] & 0xF0, "message E header reserved bits")
        cls._require_zero(data[1] & 0x80, "message E set-point reserved bit")
        cls._require_zero(data[2] & 0x80, "message E step-count reserved bit")
        cls._require_zero(data[3] & 0x0F, "message E timing reserved bits")
        cls._require_zero(data[5] & 0x08, "message E final reserved bit")
        setpoint_range_raw = data[1] & 0x7F
        measurement_interval_raw = ((data[4] & 0x03) << 4) | (data[3] >> 4)
        return cls(
            more_data=bool(data[0] & 0x08), setpoint_range_raw=setpoint_range_raw,
            setpoint_range=setpoint_range_raw / 10.0 if setpoint_range_raw else None,
            setpoint_steps=data[2] & 0x7F,
            measurement_interval_raw=measurement_interval_raw,
            measurement_interval=(measurement_interval_raw * 10
                                  if 1 <= measurement_interval_raw <= 60 else None),
            presence_levels=(data[4] >> 5) & 0x07, fan_levels=(data[4] >> 2) & 0x07,
            significant_temperature_difference=((data[5] >> 4) & 0x0F) * 0.2,
            keep_alive_measurements=(data[5] & 0x07) * 10,
            **common)

    def __init__(self, **values):
        for name, value in values.items(): setattr(self, name, value)


class _D2_14(EEP):
    ENCODABLE = False
    PAYLOAD_LENGTHS = (9,)
    TRANSPORT = "ESP3"
    metadata = EEPMetadata("", "Indoor multisensor",
        "Temperature, humidity, illumination and three-axis acceleration VLD telegram.", 0xD2, (
        EEPFieldMetadata("temperature", "Measured temperature.", "°C", (-40.0, 60.0)),
        EEPFieldMetadata("humidity", "Relative humidity.", "%", (0.0, 100.0)),
        EEPFieldMetadata("illumination", "Illumination.", "lx", (0.0, 100000.0)),
        EEPFieldMetadata("acceleration_status", "Acceleration event status.", data_type="enum", values={0: "periodic", 1: "threshold 1", 2: "threshold 2", 3: "reserved"}),
        EEPFieldMetadata("acceleration_x", "Acceleration X.", "g", (-2.5, 2.5)),
        EEPFieldMetadata("acceleration_y", "Acceleration Y.", "g", (-2.5, 2.5)),
        EEPFieldMetadata("acceleration_z", "Acceleration Z.", "g", (-2.5, 2.5)),
    ))
    @classmethod
    def _decode_common(cls, msg):
        data = _vld_message_data(msg, 9)
        raws = [_vld_bits(data, 0, 10), _vld_bits(data, 10, 8), _vld_bits(data, 18, 17),
                _vld_bits(data, 35, 2), _vld_bits(data, 37, 10), _vld_bits(data, 47, 10), _vld_bits(data, 57, 10)]
        return data, raws
    @staticmethod
    def _physical(raw, maximum, minimum, maximum_value):
        return _linear_or_none(raw, maximum, minimum, maximum_value)
    def __init__(self, temperature, humidity, illumination, acceleration_status,
                 acceleration_x, acceleration_y, acceleration_z, contact=None, **raws):
        self.temperature = temperature; self.humidity = humidity; self.illumination = illumination
        self.acceleration_status = acceleration_status; self.acceleration_x = acceleration_x
        self.acceleration_y = acceleration_y; self.acceleration_z = acceleration_z
        if contact is not None: self.contact = contact
        for name, value in raws.items(): setattr(self, name, value)


class D2_14_40(_D2_14):
    """Indoor multisensor proposal profile without a contact bit."""
    @classmethod
    def decode_message(cls, msg):
        data, r = cls._decode_common(msg)
        return cls(cls._physical(r[0], 1000, -40, 60), None if r[1] >= 201 else r[1] / 2.0,
                   None if r[2] > 100000 else float(r[2]), r[3],
                   cls._physical(r[4], 1000, -2.5, 2.5), cls._physical(r[5], 1000, -2.5, 2.5),
                   cls._physical(r[6], 1000, -2.5, 2.5), temperature_raw=r[0], humidity_raw=r[1],
                   illumination_raw=r[2], acceleration_x_raw=r[4], acceleration_y_raw=r[5], acceleration_z_raw=r[6])


class D2_14_41(_D2_14):
    """Indoor multisensor proposal profile with a window/contact bit."""
    metadata = _D2_14.metadata._replace(eep="", name="Indoor multisensor with contact",
        description="Temperature, humidity, illumination, acceleration and contact VLD telegram.", fields=_D2_14.metadata.fields + (
        EEPFieldMetadata("contact", "Contact state (0 open, 1 closed).", data_type="boolean", value_range=(0, 1)),))
    @classmethod
    def decode_message(cls, msg):
        data, r = cls._decode_common(msg)
        return cls(cls._physical(r[0], 1000, -40, 60), None if r[1] >= 201 else r[1] / 2.0,
                   None if r[2] > 100000 else float(r[2]), r[3],
                   cls._physical(r[4], 1000, -2.5, 2.5), cls._physical(r[5], 1000, -2.5, 2.5),
                   cls._physical(r[6], 1000, -2.5, 2.5), contact=bool(_vld_bits(data, 67, 1)),
                   temperature_raw=r[0], humidity_raw=r[1], illumination_raw=r[2],
                   acceleration_x_raw=r[4], acceleration_y_raw=r[5], acceleration_z_raw=r[6])
