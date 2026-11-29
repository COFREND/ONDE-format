import json
import re
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, field_validator

# ---------------------------------------------------------------------------
# Grammar of the field properties (see specification/data_model.md)
# ---------------------------------------------------------------------------

#: Accepted values of the `storage` property
STORAGE_VALUES = ("attribute", "dataset", "A or D")

#: HDF5 type classes accepted in `hdf5_type`, besides H5T_STD_REF_OBJ<...>
HDF5_BASE_TYPES = ("H5T_INTEGER", "H5T_FLOAT", "H5T_STRING", "H5T_COMPLEX", "H5T_COMPOUND", "H5T_OPAQUE")

#: Target of a reference that is not an ONDE class (any HDF5 dataset)
GENERIC_REF_TARGET = "data"

#: Indices allowed after a symbolic dimension (N_Elem<p>, N_DF<m>, ...)
DIMENSION_INDICES = ("m", "p", "k", "g")

CLASS_NAME_RE = re.compile(r"^ONDE_[A-Z0-9_]+$")
FULL_NAME_RE = re.compile(r"^ONDE(_[A-Z0-9]+)*:[A-Z0-9_]+$")
REF_RE = re.compile(r"^H5T_STD_REF_OBJ<(\w+)>$")
SYMBOL_RE = re.compile(r"^(N_\w+?)(?:<(\w+)>)?$")
FIELD_REF_RE = re.compile(r"^(ONDE_\w+):(\w+)$")
ALTERNATIVE_SEP_RE = re.compile(r"\s+or\s+")


def split_alternatives(value: str) -> List[str]:
    """Split a property value made of alternatives separated by ' or '."""
    return [alt.strip() for alt in ALTERNATIVE_SEP_RE.split(value.strip())]


def parse_hdf5_type(value: str) -> List[tuple]:
    """Return the alternatives of an hdf5_type as (base_type, ref_target) tuples.

    ref_target is None for the base types. Raises ValueError if an alternative is invalid.
    """
    result = []
    for alt in split_alternatives(value):
        if alt in HDF5_BASE_TYPES:
            result.append((alt, None))
            continue
        match = REF_RE.match(alt)
        if not match:
            raise ValueError(
                f"invalid hdf5_type alternative '{alt}': expected one of {', '.join(HDF5_BASE_TYPES)} "
                "or H5T_STD_REF_OBJ<CLASS>")
        result.append(("H5T_STD_REF_OBJ", match.group(1)))
    return result


def parse_dimensions(value: str) -> List[Optional[List[str]]]:
    """Return the alternatives of a dimensions property.

    Each alternative is None for a scalar ('1') or the list of the tokens between brackets
    (empty list for '[]'). Raises ValueError if the syntax is invalid.
    """
    result = []
    for alt in split_alternatives(value):
        if alt == "1":
            result.append(None)
            continue
        if not (alt.startswith("[") and alt.endswith("]")):
            raise ValueError(f"invalid dimensions alternative '{alt}': expected '1' or '[...]'")
        inner = alt[1:-1].strip()
        tokens = [tok.strip() for tok in inner.split(",")] if inner else []
        for tok in tokens:
            if not tok:
                raise ValueError(f"empty dimension in '{alt}'")
            if not (tok.isdigit() or tok == "*" or SYMBOL_RE.match(tok) or FIELD_REF_RE.match(tok)):
                raise ValueError(
                    f"invalid dimension '{tok}' in '{alt}': expected an integer, '*', a symbol "
                    "(N_xxx or N_xxx<index>) or a field reference (CLASS:FIELD)")
            sym = SYMBOL_RE.match(tok)
            if sym and sym.group(2) is not None and sym.group(2) not in DIMENSION_INDICES:
                raise ValueError(
                    f"invalid index '<{sym.group(2)}>' in '{tok}': expected one of "
                    + ", ".join(f"<{i}>" for i in DIMENSION_INDICES))
        result.append(tokens)
    return result


def parse_value_list(value: str) -> list:
    """Parse allowed_values / required_values: a non-empty JSON list of strings or numbers."""
    try:
        values = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"'{value}' is not a JSON list (expected for instance '[\"A\", \"B\"]'): {exc.msg}")
    if not isinstance(values, list) or not values:
        raise ValueError(f"'{value}' must be a non-empty JSON list")
    for v in values:
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            raise ValueError(f"'{value}': values must be strings or numbers")
    if len(set(map(json.dumps, values))) != len(values):
        raise ValueError(f"'{value}' contains duplicate values")
    return values


# ---------------------------------------------------------------------------
# YAML schema models
# ---------------------------------------------------------------------------

class OndeField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str
    required: bool = False
    storage: Literal[STORAGE_VALUES]
    hdf5_type: str
    description: str = ""
    short_description: Optional[str] = None
    dimensions: Optional[str] = None
    allowed_values: Optional[str] = None
    required_values: Optional[str] = None
    min_value: Optional[str] = None
    max_value: Optional[str] = None

    @field_validator("full_name")
    @classmethod
    def _check_full_name(cls, v):
        if not FULL_NAME_RE.match(v):
            raise ValueError(f"invalid full_name '{v}': expected PREFIX:FIELD_NAME (for instance ONDE_PROBE:LABEL)")
        return v

    @field_validator("hdf5_type")
    @classmethod
    def _check_hdf5_type(cls, v):
        parse_hdf5_type(v)
        return v

    @field_validator("dimensions")
    @classmethod
    def _check_dimensions(cls, v):
        if v is not None:
            parse_dimensions(v)
        return v

    @field_validator("allowed_values", "required_values")
    @classmethod
    def _check_value_list(cls, v):
        if v is not None:
            parse_value_list(v)
        return v

    @field_validator("min_value", "max_value")
    @classmethod
    def _check_number(cls, v):
        if v is not None:
            try:
                float(v)
            except ValueError:
                raise ValueError(f"'{v}' is not a number")
        return v


class OndeAccessory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required: bool


class OndeClass(BaseModel):
    model_config = ConfigDict(extra="forbid")

    onde_class: str
    inherits: List[str] = []
    accessories: Dict[str, OndeAccessory] = {}
    description: str = ""
    fields: Dict[str, OndeField] = {}

    @field_validator("onde_class")
    @classmethod
    def _check_name(cls, v):
        if not CLASS_NAME_RE.match(v):
            raise ValueError(f"invalid class name '{v}': expected ONDE_ followed by capital letters, digits or '_'")
        return v


class OndeModality(BaseModel):
    model_config = ConfigDict(extra="forbid")

    modality: str
    description: str = ""
    expected_classes: List[str] = []
    fields: Dict[str, OndeField] = {}

    @field_validator("modality")
    @classmethod
    def _check_name(cls, v):
        if not CLASS_NAME_RE.match(v):
            raise ValueError(f"invalid modality name '{v}': expected ONDE_ followed by capital letters, digits or '_'")
        return v
