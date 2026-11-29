#!/usr/bin/env python3
#
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "h5py",
#   "numpy",
#   "pyyaml",
#   "pydantic",
# ]
# ///
"""Check an ONDE HDF5 file against the YAML schemas of class_definitions/.

Usage: python tools/check_onde_file.py FILE.onde [FILE.onde ...]

For the root group (modality fields) and for every group carrying ONDE:TYPE, the checker verifies:
- ONDE:TYPE: the class exists and the list is its inheritance chain, base class first;
- ONDE:TYPE_TAGS: the accessory classes are allowed for the class;
- every required field is present (fields of the class, of its ancestors and of its accessories);
- the storage (attribute or dataset), the HDF5 type class and the rank / literal sizes of the dimensions;
- allowed_values / required_values;
- references: the target exists and its ONDE:TYPE contains the expected class;
- fields named like ONDE fields but unknown to the schema (warning).

Symbolic dimensions (N_U<m>, ...) are only checked for their rank, except for the ET rules below.

ET rules (described in the YAML descriptions, not expressible in the schema):
- N_SENSOR<g> is defined by SENSOR_NUMBER, the number of sensors of the sensor group. It is checked in the sensor
  group (SENSORS_POSITION, ...), in the acquisition group (through its SENSOR_GROUP) and in the ET datasets
  (through SETUP -> ACQUISITION_GROUP -> SENSOR_GROUP);
- an ET dataset whose setup has no ACQUISITION_GROUP holds data computed from several acquisition groups: it must
  then have a COMPUTATION field;
- the k-th time sample of a raw dataset is acquired at the k-th position of the trajectory of its probe: when this
  trajectory is an acquisition grid, N_Time<m> = N_U<m> x N_V<m> (N_V<m> = 1 without V_GRID_DATA).

The exit code is 1 if an error is found.
"""

import glob
import json
import os
import sys

import h5py
import numpy as np
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schema_classes import (  # noqa: E402
    GENERIC_REF_TARGET, OndeClass, OndeModality, parse_dimensions, parse_hdf5_type,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_schema(schema_dir):
    classes, modalities = {}, {}
    for path in glob.glob(os.path.join(schema_dir, "*.yaml")):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if "modality" in data:
            m = OndeModality(**data)
            modalities[m.modality] = m
        else:
            c = OndeClass(**data)
            classes[c.onde_class] = c
    return classes, modalities


def chain_of(name, classes):
    """Inheritance chain of a class, base class first (single inheritance assumed)."""
    chain = [name]
    while classes[chain[0]].inherits:
        chain.insert(0, classes[chain[0]].inherits[0])
    return chain


def as_str(value):
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


def str_list(value):
    arr = np.atleast_1d(value)
    return [as_str(v) for v in arr]


class Checker:
    def __init__(self, classes, modalities):
        self.classes = classes
        self.modalities = modalities
        self.errors = []
        self.warnings = []

    def error(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warning(self, where, msg):
        self.warnings.append(f"{where}: {msg}")

    # -- type of a stored value -------------------------------------------------

    @staticmethod
    def type_class(obj):
        """HDF5 type class of an attribute or dataset, as an ONDE name."""
        tid = obj.id.get_type() if isinstance(obj, h5py.Dataset) else obj
        cls = tid.get_class()
        if cls == h5py.h5t.INTEGER:
            return "H5T_INTEGER"
        if cls == h5py.h5t.FLOAT:
            return "H5T_FLOAT"
        if cls == h5py.h5t.STRING:
            return "H5T_STRING"
        if cls == h5py.h5t.REFERENCE:
            return "H5T_STD_REF_OBJ"
        if cls == h5py.h5t.OPAQUE:
            return "H5T_OPAQUE"
        if cls == h5py.h5t.COMPOUND:
            # numpy complex numbers are stored by h5py as a compound (r, i)
            names = [tid.get_member_name(i) for i in range(tid.get_nmembers())]
            return "H5T_COMPLEX" if names == [b"r", b"i"] else "H5T_COMPOUND"
        if getattr(h5py.h5t, "COMPLEX", None) is not None and cls == h5py.h5t.COMPLEX:
            return "H5T_COMPLEX"
        return f"class {cls}"

    # -- one field ---------------------------------------------------------------

    def check_field(self, f, group, key, field, where):
        name = field.full_name
        loc = f"{where} {name}"
        in_attrs = name in group.attrs
        in_data = name in group and isinstance(group[name], h5py.Dataset)
        if not (in_attrs or in_data):
            if field.required:
                self.error(loc, "required field is missing")
            return
        if in_attrs and in_data:
            self.error(loc, "present both as an attribute and as a dataset")
            return
        stored = "attribute" if in_attrs else "dataset"
        if field.storage not in (stored, "A or D"):
            self.error(loc, f"stored as {stored}, expected {field.storage}")

        if in_attrs:
            tid = group.attrs.get_id(name).get_type()
            shape = group.attrs.get_id(name).shape
            value = group.attrs[name]
        else:
            tid = group[name].id.get_type()
            shape = group[name].shape
            value = group[name][()]
        tclass = self.type_class(tid)

        # Type class (a reference may point to the data when hdf5_type allows H5T_STD_REF_OBJ<data>)
        alternatives = parse_hdf5_type(field.hdf5_type)
        allowed_classes = {base for base, _ in alternatives}
        if tclass not in allowed_classes and not (tclass == "H5T_COMPLEX" and "H5T_COMPOUND" in allowed_classes):
            self.error(loc, f"type {tclass}, expected {field.hdf5_type}")
            return

        # Dimensions: rank and literal sizes; a reference to the data is not checked
        if tclass == "H5T_STD_REF_OBJ" and any(t == GENERIC_REF_TARGET for _, t in alternatives):
            pass
        elif field.dimensions:
            self.check_dimensions(loc, field.dimensions, shape)

        # References
        if tclass == "H5T_STD_REF_OBJ":
            targets = [t for b, t in alternatives if b == "H5T_STD_REF_OBJ"]
            for ref in np.atleast_1d(value):
                if not ref:
                    self.error(loc, "null reference")
                    continue
                obj = f[ref]
                if GENERIC_REF_TARGET in targets and isinstance(obj, h5py.Dataset):
                    continue
                obj_types = str_list(obj.attrs.get("ONDE:TYPE", []))
                if not any(t in obj_types for t in targets):
                    self.error(loc, f"refers to {obj.name} (ONDE:TYPE {obj_types}), expected {' or '.join(targets)}")

        # Values
        if field.allowed_values:
            allowed = json.loads(field.allowed_values)
            values = str_list(value) if tclass == "H5T_STRING" else np.atleast_1d(value).tolist()
            bad = sorted({v for v in values if v not in allowed}, key=str)
            if bad:
                self.error(loc, f"values {bad} not in allowed_values {allowed}")
        if field.required_values:
            required = json.loads(field.required_values)
            values = str_list(value)
            missing = [v for v in required if v not in values]
            if missing:
                self.error(loc, f"required values {missing} are missing")

    def check_dimensions(self, loc, dims, shape):
        for alt in parse_dimensions(dims):
            if alt is None:
                if shape in ((), (1,)):
                    return
                continue
            if len(alt) != len(shape):
                continue
            if all(not tok.isdigit() or int(tok) == size for tok, size in zip(alt, shape)):
                return
        self.error(loc, f"shape {shape} does not match dimensions {dims}")

    # -- groups ----------------------------------------------------------------

    def check_root(self, f):
        if "ONDE:FILETYPE" not in f.attrs:
            self.error("/", "ONDE:FILETYPE is missing: not an ONDE file")
            return
        tags = str_list(f.attrs["ONDE:FILETYPE"])
        found = [m for m in self.modalities if m in tags]
        if not found:
            self.error("/", f"ONDE:FILETYPE {tags} names no known modality")
        for name in found:
            for key, field in self.modalities[name].fields.items():
                self.check_field(f, f, key, field, f"/ [{name}]")

    def check_group(self, f, group):
        where = group.name
        types = str_list(group.attrs["ONDE:TYPE"])
        cls_name = types[-1]
        if cls_name not in self.classes:
            self.error(where, f"unknown class {cls_name}")
            return
        expected_chain = chain_of(cls_name, self.classes)
        if types != expected_chain:
            self.error(where, f"ONDE:TYPE {types}, expected {expected_chain}")

        fields = {}
        allowed_tags = set()
        for c in expected_chain:
            fields.update({f"{c}.{k}": v for k, v in self.classes[c].fields.items()})
            allowed_tags.update(self.classes[c].accessories)
        tags = str_list(group.attrs.get("ONDE:TYPE_TAGS", []))
        for tag in tags:
            if tag not in allowed_tags:
                self.error(where, f"accessory {tag} is not allowed for {cls_name}")
            elif tag in self.classes:
                fields.update({f"{tag}.{k}": v for k, v in self.classes[tag].fields.items()})
        for c in expected_chain:
            for acc, acc_obj in self.classes[c].accessories.items():
                if acc_obj.required and acc not in tags:
                    self.error(where, f"required accessory {acc} is missing")

        # A redefined field (same full_name in a subclass) replaces the field of the parent
        by_name = {}
        for key, field in fields.items():
            by_name[field.full_name] = (key.split(".", 1)[1], field)
        for full_name, (key, field) in by_name.items():
            self.check_field(f, group, key, field, where)

        self.check_et_rules(f, group, types, by_name, where)

        known = set(by_name) | {"ONDE:TYPE"}
        names = list(group.attrs) + [k for k in group if isinstance(group[k], h5py.Dataset)]
        for n in names:
            if n.startswith("ONDE") and ":" in n and n not in known:
                self.warning(where, f"{n} is not a field of {cls_name}")

    # -- ET rules ----------------------------------------------------------------

    @staticmethod
    def deref(f, group, name):
        """Object referenced by the scalar reference attribute `name`, or None."""
        ref = group.attrs.get(name)
        if ref is None or not isinstance(ref, h5py.Reference) or not ref:
            return None
        return f[ref]

    @staticmethod
    def stored_shape(f, group, name):
        """Shape of a field; for a reference to a dataset (DATA), the shape of the referenced dataset."""
        if name in group.attrs:
            value = group.attrs[name]
            if isinstance(value, h5py.Reference) and value and isinstance(f[value], h5py.Dataset):
                return f[value].shape
            return group.attrs.get_id(name).shape
        if name in group and isinstance(group[name], h5py.Dataset):
            return group[name].shape
        return None

    @staticmethod
    def sensor_count(sg):
        """N_SENSOR<g>: the SENSOR_NUMBER of the sensor group (None if absent, which is reported as a missing field)."""
        number = sg.attrs.get("ONDE_ET_SENSOR_GROUP:SENSOR_NUMBER")
        return int(np.atleast_1d(number)[0]) if number is not None else None

    def check_et_rules(self, f, group, types, by_name, where):
        sensor_group = None
        if "ONDE_ET_SENSOR_GROUP" in types:
            sensor_group = group
        elif "ONDE_ET_ACQUISITION_GROUP" in types:
            sensor_group = self.deref(f, group, "ONDE_ET_ACQUISITION_GROUP:SENSOR_GROUP")
        elif "ONDE_DATASET_ET" in types:
            setup = self.deref(f, group, "ONDE_DATASET:SETUP")
            if setup is None or "ONDE_SETUP_ET" not in str_list(setup.attrs.get("ONDE:TYPE", [])):
                return
            acq = self.deref(f, setup, "ONDE_SETUP_ET:ACQUISITION_GROUP")
            if acq is None:
                if self.stored_shape(f, group, "ONDE_DATASET_ET:COMPUTATION") is None:
                    self.error(where, f"its setup {setup.name} has no ACQUISITION_GROUP: the dataset must then "
                                      "hold computed data and have a COMPUTATION field")
                return
            sensor_group = self.deref(f, acq, "ONDE_ET_ACQUISITION_GROUP:SENSOR_GROUP")
            if "ONDE_DATASET_ET_RAW" in types and sensor_group is not None:
                self.check_raw_positions(f, group, setup, sensor_group, where)
        if sensor_group is None:
            return
        n = self.sensor_count(sensor_group)
        if n is None:
            return

        for full_name, (_, field) in by_name.items():
            if not field.dimensions or "N_SENSOR" not in field.dimensions:
                continue
            shape = self.stored_shape(f, group, full_name)
            if shape is None:
                continue
            # The field is correct if one of its alternatives of the same rank matches, N_SENSOR<g> being n
            candidates = [alt for alt in parse_dimensions(field.dimensions)
                          if alt is not None and len(alt) == len(shape)]
            if not candidates:
                continue
            def matches(alt):
                return all((size == n) if tok.startswith("N_SENSOR") else (not tok.isdigit() or int(tok) == size)
                           for tok, size in zip(alt, shape))
            if not any(matches(alt) for alt in candidates):
                self.error(f"{where} {full_name}",
                           f"shape {shape} does not match {field.dimensions} with N_SENSOR<g> = {n} "
                           f"(sensor group {sensor_group.name})")

    def check_raw_positions(self, f, group, setup, sensor_group, where):
        """N_Time = N_U x N_V when the trajectory of the probe of the sensor group is an acquisition grid."""
        geo = self.deref(f, setup, "ONDE_SETUP:GEOMETRIC_SETUP")
        probe = self.deref(f, sensor_group, "ONDE_ET_SENSOR_GROUP:PROBE")
        shape = self.stored_shape(f, group, "ONDE_DATASET:DATA")
        if geo is None or probe is None or not shape or len(shape) != 2:
            return
        probes = [f[r] for r in geo.get("ONDE_GEOMETRIC_SETUP:PROBE_LIST", [])]
        trajectories = [f[r] for r in geo.get("ONDE_GEOMETRIC_SETUP:ACQUISITION_TRAJECTORY", [])]
        for p, traj in zip(probes, trajectories):
            if p != probe or "ONDE_ACQUISITION_GRID" not in str_list(traj.attrs.get("ONDE:TYPE", [])):
                continue
            n_u = traj["ONDE_ACQUISITION_GRID:U_GRID_DATA"].shape[0] if "ONDE_ACQUISITION_GRID:U_GRID_DATA" in traj else None
            n_v = traj["ONDE_ACQUISITION_GRID:V_GRID_DATA"].shape[0] if "ONDE_ACQUISITION_GRID:V_GRID_DATA" in traj else 1
            if n_u is not None and shape[1] != n_u * n_v:
                self.error(f"{where} ONDE_DATASET:DATA",
                           f"{shape[1]} time samples, but the acquisition grid {traj.name} of the probe has "
                           f"N_U x N_V = {n_u} x {n_v} = {n_u * n_v} positions")

    def check_file(self, path):
        with h5py.File(path, "r") as f:
            self.check_root(f)
            groups = []
            f.visititems(lambda n, o: groups.append(o) if isinstance(o, h5py.Group) and "ONDE:TYPE" in o.attrs else None)
            for g in groups:
                self.check_group(f, g)
            return len(groups)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    classes, modalities = load_schema(os.path.join(ROOT_DIR, "class_definitions"))
    status = 0
    for path in argv[1:]:
        checker = Checker(classes, modalities)
        n = checker.check_file(path)
        for e in checker.errors:
            print(f"❌ {e}")
        for w in checker.warnings:
            print(f"⚠️  {w}")
        result = "OK" if not checker.errors else "FAILED"
        print(f"{path}: {n} ONDE groups, {len(checker.errors)} error(s), {len(checker.warnings)} warning(s) -> {result}\n")
        status |= bool(checker.errors)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
