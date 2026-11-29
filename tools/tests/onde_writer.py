"""Helpers to write ONDE example files, shared by the test_et_*.py example tests.

The example tests build ONDE files with synthetic data, check them with tools/check_onde_file.py and check
properties specific to each example. The files are written in a temporary directory, or in the directory given by
the ONDE_EXAMPLES_DIR environment variable to keep them (python tools/tests/test_et_xxx.py also writes them, in
build/examples by default).

The files are reproducible: the random generators are seeded and the UUIDs are derived from the file and dataset
names.
"""

import os
import sys
import tempfile
import unittest
import uuid

try:
    import h5py
    import numpy as np
    HAVE_H5PY = True
except ImportError:  # the example tests are skipped
    h5py = np = None
    HAVE_H5PY = False

TOOLS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ROOT_DIR = os.path.join(TOOLS_DIR, "..")
sys.path.insert(0, TOOLS_DIR)

VERSION = "1.0.0"
DATE = "2026-11-28T10:00:00+00:00"
UUID_NAMESPACE = uuid.UUID("6f1c3d1e-7a63-4a0e-9f4e-0b5d2a8c9e10")


# ---------------------------------------------------------------------------
# Low level
# ---------------------------------------------------------------------------

def STR():
    return h5py.string_dtype("utf-8")


def set_type(group, *chain, tags=None):
    """Write ONDE:TYPE (base class first) and, if any, ONDE:TYPE_TAGS."""
    group.attrs.create("ONDE:TYPE", np.array(chain, dtype=object), dtype=STR())
    if tags:
        group.attrs.create("ONDE:TYPE_TAGS", np.array(tags, dtype=object), dtype=STR())


def attr_str(group, name, value):
    group.attrs.create(name, value, dtype=STR())


def attr_ref(group, name, target):
    group.attrs.create(name, target.ref, dtype=h5py.ref_dtype)


def dataset_refs(group, name, targets):
    group.create_dataset(name, data=np.array([t.ref for t in targets], dtype=h5py.ref_dtype), dtype=h5py.ref_dtype)


def dataset_str(group, name, values):
    group.create_dataset(name, data=np.array(values, dtype=object), dtype=STR())


def frame(offset=(0.0, 0.0, 0.0), quaternion=(1.0, 0.0, 0.0, 0.0)):
    """A frame as (x, y, z, q0, q1, q2, q3)."""
    return np.array(list(offset) + list(quaternion), dtype=np.float64)


def khz(frequency):
    return f"{int(round(frequency / 1e3))}kHz"


# ---------------------------------------------------------------------------
# ONDE objects
# ---------------------------------------------------------------------------

def write_root(f):
    f.attrs.create("ONDE:FILETYPE", np.array(["ONDE_DATASET", "ONDE_ET"], dtype=object), dtype=STR())
    attr_str(f, "ONDE:VERSION", VERSION)


def component(f, name, subclass, label, conductivity, permeability):
    """A component (ONDE_PLANE or ONDE_CYLINDER) with its ET material."""
    comp = f.create_group(name)
    set_type(comp, "ONDE_COMPONENT", subclass, tags=["ONDE_MATERIAL_ET"])
    attr_str(comp, "ONDE_COMPONENT:LABEL", label)
    comp.attrs["ONDE_COMPONENT:COMPONENT_FRAME"] = frame()
    comp.attrs["ONDE_MATERIAL_ET:CONDUCTIVITY"] = conductivity
    comp.attrs["ONDE_MATERIAL_ET:PERMEABILITY"] = permeability
    return comp


def tube(f, outer_diameter, thickness, length, label, conductivity=1.0e6, permeability=1.0):
    comp = component(f, "component", "ONDE_CYLINDER", label, conductivity, permeability)
    comp.attrs["ONDE_CYLINDER:DIMENSIONS"] = np.array([outer_diameter, thickness, length])
    return comp


def plate(f, dimensions, label, conductivity=1.4e6, permeability=1.0):
    comp = component(f, "component", "ONDE_PLANE", label, conductivity, permeability)
    comp.attrs["ONDE_PLANE:PLATE_DIMENSIONS"] = np.array(dimensions)
    return comp


def probe(f, subclass, label, **attrs):
    """An ET probe; attrs are the fields of the subclass, given by their short name (DIAMETER=...)."""
    p = f.create_group("probe")
    set_type(p, "ONDE_PROBE", "ONDE_ET_PROBE", subclass)
    attr_str(p, "ONDE_PROBE:LABEL", label)
    attr_str(p, "ONDE_PROBE:MANUFACTURER", "Example")
    p.attrs["ONDE_ET_PROBE:INDEX_POINT_FRAME"] = frame()
    for key, value in attrs.items():
        p.attrs[f"{subclass}:{key}"] = value
    return p


def sensor_group(parent, name, subclass, label, probe_group, positions, coverage=None, polarity=None,
                 dead=None, lift_off=None, central_frequency=None):
    """A sensor group; positions is [N_SENSOR, 2] (plane, cylindrical) or [N_SENSOR, 7] (random)."""
    positions = np.asarray(positions, dtype=np.float64)
    n = positions.shape[0]
    sg = parent.create_group(name)
    set_type(sg, "ONDE_ET_SENSOR_GROUP", subclass)
    attr_str(sg, "ONDE_ET_SENSOR_GROUP:LABEL", label)
    sg.attrs["ONDE_ET_SENSOR_GROUP:SENSOR_NUMBER"] = np.int32(n)
    attr_ref(sg, "ONDE_ET_SENSOR_GROUP:PROBE", probe_group)
    sg.create_dataset(f"{subclass}:SENSORS_POSITION", data=positions)
    if coverage is not None:
        sg.create_dataset(f"{subclass}:COVERAGE", data=np.asarray(coverage, dtype=np.float64))
    if polarity is not None:
        sg.create_dataset("ONDE_ET_SENSOR_GROUP:SENSOR_POLARITY", data=np.asarray(polarity, dtype=np.int8))
    if dead is not None:
        sg.create_dataset("ONDE_ET_SENSOR_GROUP:DEAD_ELEMENT", data=np.asarray(dead, dtype=np.int8))
    if lift_off is not None:
        sg.create_dataset("ONDE_ET_SENSOR_GROUP:MANUFACTURING_LIFT_OFF", data=np.full(n, lift_off))
    if central_frequency is not None:
        sg.create_dataset("ONDE_ET_SENSOR_GROUP:CENTRAL_FREQUENCY", data=np.full(n, central_frequency))
    return sg


def n_sensors(sg):
    return int(sg.attrs["ONDE_ET_SENSOR_GROUP:SENSOR_NUMBER"])


def acquisition_group(parent, name, frequency, sg, label, rate=1000.0, drive="VOLTAGE"):
    ag = parent.create_group(name)
    set_type(ag, "ONDE_ET_ACQUISITION_GROUP")
    attr_str(ag, "ONDE_ET_ACQUISITION_GROUP:LABEL", label)
    ag.attrs["ONDE_ET_ACQUISITION_GROUP:FREQUENCY"] = frequency
    attr_ref(ag, "ONDE_ET_ACQUISITION_GROUP:SENSOR_GROUP", sg)
    attr_str(ag, "ONDE_ET_ACQUISITION_GROUP:PROBE_DRIVE_TYPE", drive)
    n = n_sensors(sg)
    ag.create_dataset("ONDE_ET_ACQUISITION_GROUP:PROBE_DRIVE_VALUE", data=np.full(n, 2.0))
    ag.create_dataset("ONDE_ET_ACQUISITION_GROUP:GAIN_HARD", data=np.full(n, 30.0))
    ag.attrs["ONDE_ET_ACQUISITION_GROUP:MEASUREMENT_RATE"] = rate
    return ag


def time_trajectory(f, rate):
    traj = f.create_group("trajectory")
    set_type(traj, "ONDE_ACQUISITION_TRAJECTORY", "ONDE_TIME_TRAJECTORY")
    traj.attrs["ONDE_TIME_TRAJECTORY:ACQUISITION_RATE"] = rate
    return traj


def acquisition_grid(parent, name, specimen, u, v=None, scan_type="COMB", uv_frame=None, cylinder=None,
                     trajectory=None, u_encoder=None, v_encoder=None):
    """An acquisition grid; v None for a 1D grid (N_V = 1)."""
    grid = parent.create_group(name)
    set_type(grid, "ONDE_ACQUISITION_TRAJECTORY", "ONDE_SPATIAL_TRAJECTORY", "ONDE_ACQUISITION_GRID")
    attr_ref(grid, "ONDE_ACQUISITION_GRID:REFERENCE_SPECIMEN", specimen)
    attr_str(grid, "ONDE_ACQUISITION_GRID:SCAN_TYPE", scan_type)
    if cylinder is not None:
        attr_str(grid, "ONDE_ACQUISITION_GRID:CYLINDER_DEFINITION", cylinder)
    if uv_frame is not None:
        grid.attrs["ONDE_ACQUISITION_GRID:UV_GRID_FRAME"] = np.asarray(uv_frame, dtype=np.float64)
    grid.create_dataset("ONDE_ACQUISITION_GRID:U_GRID_DATA", data=np.asarray(u, dtype=np.float64))
    if v is not None:
        grid.create_dataset("ONDE_ACQUISITION_GRID:V_GRID_DATA", data=np.asarray(v, dtype=np.float64))
    if trajectory is not None:
        grid.create_dataset("ONDE_SPATIAL_TRAJECTORY:TRAJECTORY", data=trajectory)
    if u_encoder is not None:
        grid.create_dataset("ONDE_ACQUISITION_GRID:U_ENCODER", data=u_encoder)
    if v_encoder is not None:
        grid.create_dataset("ONDE_ACQUISITION_GRID:V_ENCODER", data=v_encoder)
    return grid


def geometric_setup(f, specimen, probe_group, trajectory):
    geo = f.create_group("geometric_setup")
    set_type(geo, "ONDE_GEOMETRIC_SETUP")
    attr_ref(geo, "ONDE_GEOMETRIC_SETUP:COMPONENT", specimen)
    dataset_refs(geo, "ONDE_GEOMETRIC_SETUP:PROBE_LIST", [probe_group])
    dataset_refs(geo, "ONDE_GEOMETRIC_SETUP:ACQUISITION_TRAJECTORY", [trajectory])
    return geo


def et_setup(parent, name, geo, ag=None):
    """An ET setup describes one acquisition group; none for data computed from several groups."""
    setup = parent.create_group(name)
    set_type(setup, "ONDE_SETUP", "ONDE_SETUP_ET")
    attr_ref(setup, "ONDE_SETUP:GEOMETRIC_SETUP", geo)
    if ag is not None:
        attr_ref(setup, "ONDE_SETUP_ET:ACQUISITION_GROUP", ag)
    return setup


def dataset(parent, name, subclass, setup, label, file_id):
    ds = parent.create_group(name)
    set_type(ds, "ONDE_DATASET", "ONDE_DATASET_ET", subclass)
    attr_str(ds, "ONDE_DATASET:LABEL", label)
    attr_str(ds, "ONDE:UUID", f"urn:uuid:{uuid.uuid5(UUID_NAMESPACE, f'{file_id}/{name}')}")
    attr_str(ds, "ONDE_DATASET:DATE_AND_TIME", DATE)
    attr_str(ds, "ONDE_DATASET:OPERATOR", "ONDE example generator")
    attr_ref(ds, "ONDE_DATASET:SETUP", setup)
    return ds


def raw_dataset(parent, name, setup, label, file_id, data):
    ds = dataset(parent, name, "ONDE_DATASET_ET_RAW", setup, label, file_id)
    ds.create_dataset("ONDE_DATASET:DATA", data=np.asarray(data, dtype=np.complex64))
    return ds


def cscan_dataset(parent, store, name, setup, label, file_id, data, grid, underlying=None, computation=None):
    """A Cscan; its data are stored in `store` and referenced."""
    values = store.create_dataset(name, data=np.asarray(data, dtype=np.complex64))
    ds = dataset(parent, name, "ONDE_DATASET_ET_CSCAN", setup, label, file_id)
    attr_ref(ds, "ONDE_DATASET:DATA", values)
    attr_ref(ds, "ONDE_DATASET_ET_CSCAN:CSCAN_GRID", grid)
    if underlying is not None:
        attr_ref(ds, "ONDE_DATASET_ET_CSCAN:UNDERLYING_DATA", underlying)
    if computation is not None:
        dataset_refs(ds, "ONDE_DATASET_ET:COMPUTATION", [computation])
    return ds


def computation(parent, name, subclass, label=None, previous=None):
    chain = ("ONDE_COMPUTATION", "ONDE_COMPUTATION_ELEMENTARY") + ((subclass,) if subclass else ())
    c = parent.create_group(name)
    set_type(c, *chain)
    if label:
        attr_str(c, "ONDE_COMPUTATION_ELEMENTARY:LABEL", label)
    if previous is not None:
        dataset_refs(c, "ONDE_COMPUTATION_ELEMENTARY:COMPUTATION", [previous])
    return c


def init_computation(parent, name, data_group):
    c = computation(parent, name, "ONDE_COMPUTATION_ELEMENTARY_INIT")
    dataset_refs(c, "ONDE_COMPUTATION_ELEMENTARY_INIT:DATA", [data_group])
    return c


def gridding_computation(parent, name, previous, selection, sensor_selection=None):
    c = computation(parent, name, "ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING", f"Cscan gridding ({selection})",
                    previous)
    attr_str(c, "ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING:SELECTION", selection)
    if sensor_selection is not None:
        c.create_dataset("ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING:SENSOR_SELECTION",
                         data=np.asarray(sensor_selection, dtype=np.int8))
    return c


# ---------------------------------------------------------------------------
# Synthetic signals and gridding
# ---------------------------------------------------------------------------

def defect_signal(rng, n, center, width, amplitude, phase_deg, noise=0.02):
    """Complex impedance signature of a defect (a Lissajous-like loop) plus noise."""
    t = (np.arange(n) - center) / width
    loop = amplitude * np.exp(-t ** 2) * (np.sin(np.pi * t) + 0.3j * np.cos(np.pi * t))
    noise = noise * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    return (loop * np.exp(1j * np.deg2rad(phase_deg)) + noise).astype(np.complex64)


def defect_map(rng, positions, center, radius, amplitude, phase_deg, noise=0.02):
    """Complex response at given 2D positions ([..., 2]) of a round defect."""
    d2 = ((positions - np.asarray(center)) ** 2).sum(axis=-1) / radius ** 2
    shape = positions.shape[:-1]
    value = amplitude * np.exp(-d2) * np.exp(1j * np.deg2rad(phase_deg))
    value = value + noise * (rng.standard_normal(shape) + 1j * rng.standard_normal(shape))
    return value.astype(np.complex64)


def grid_samples(sample_u, sample_v, values, cell_u, cell_v, selection="MAX_AMPLITUDE"):
    """Gather samples in the cells centred on the nodes (cell_u, cell_v) and keep one value per cell.

    Returns a [N_cell_u, N_cell_v, 1] complex array, NaN for empty cells.
    """
    du = cell_u[1] - cell_u[0]
    dv = cell_v[1] - cell_v[0]
    iu = np.rint((sample_u - cell_u[0]) / du).astype(int)
    iv = np.rint((sample_v - cell_v[0]) / dv).astype(int)
    out = np.full((len(cell_u), len(cell_v), 1), np.nan + 1j * np.nan, dtype=np.complex64)
    inside = (iu >= 0) & (iu < len(cell_u)) & (iv >= 0) & (iv < len(cell_v))
    for i, j, value in zip(iu[inside], iv[inside], values[inside]):
        current = out[i, j, 0]
        if selection == "MAX_AMPLITUDE":
            if np.isnan(current) or abs(value) > abs(current):
                out[i, j, 0] = value
        elif selection == "LAST":
            out[i, j, 0] = value
        else:
            raise ValueError(selection)
    return out


# ---------------------------------------------------------------------------
# Test support
# ---------------------------------------------------------------------------

def check_file(path):
    """Check a file with tools/check_onde_file.py; returns (errors, warnings)."""
    from check_onde_file import Checker, load_schema
    classes, modalities = load_schema(os.path.join(ROOT_DIR, "class_definitions"))
    checker = Checker(classes, modalities)
    checker.check_file(path)
    return checker.errors, checker.warnings


@unittest.skipUnless(HAVE_H5PY, "h5py and numpy are required for the example tests")
class ExampleTestCase(unittest.TestCase):
    """Base class of the example tests: build a file, check it, give it to the test for further checks."""

    #: list of (file name, builder) of the module, set by the subclass
    EXAMPLES = []

    def setUp(self):
        keep = os.environ.get("ONDE_EXAMPLES_DIR")
        if keep:
            os.makedirs(keep, exist_ok=True)
            self.out_dir = keep
        else:
            self._tmp = tempfile.TemporaryDirectory()
            self.out_dir = self._tmp.name
            self.addCleanup(self._tmp.cleanup)

    def build(self, file_name, builder):
        """Build an example, check that it is a valid ONDE file and return it opened in read mode."""
        path = os.path.join(self.out_dir, file_name)
        builder(path)
        errors, warnings = check_file(path)
        self.assertEqual(errors, [], f"{file_name} is not a valid ONDE file")
        self.assertEqual(warnings, [], f"{file_name} has warnings")
        f = h5py.File(path, "r")
        self.addCleanup(f.close)
        return f

    # -- helpers for the assertions ------------------------------------------

    @staticmethod
    def deref(f, group, name):
        return f[group.attrs[name]]

    def data_shape(self, f, ds):
        if "ONDE_DATASET:DATA" in ds.attrs:
            return self.deref(f, ds, "ONDE_DATASET:DATA").shape
        return ds["ONDE_DATASET:DATA"].shape

    def acquisition_group_of(self, f, ds):
        setup = self.deref(f, ds, "ONDE_DATASET:SETUP")
        if "ONDE_SETUP_ET:ACQUISITION_GROUP" not in setup.attrs:
            return None
        return self.deref(f, setup, "ONDE_SETUP_ET:ACQUISITION_GROUP")

    def sensor_group_of(self, f, ds):
        ag = self.acquisition_group_of(f, ds)
        return None if ag is None else self.deref(f, ag, "ONDE_ET_ACQUISITION_GROUP:SENSOR_GROUP")

    @staticmethod
    def onde_type(group):
        return [t.decode() if isinstance(t, bytes) else t for t in group.attrs["ONDE:TYPE"]]


def write_examples(examples, out_dir=None):
    """Write the examples of a module (used by `python tools/tests/test_et_xxx.py [out_dir]`)."""
    out_dir = out_dir or os.path.join(ROOT_DIR, "build", "examples")
    os.makedirs(out_dir, exist_ok=True)
    for file_name, builder in examples:
        path = os.path.join(out_dir, file_name)
        builder(path)
        errors, _ = check_file(path)
        print(f"{'OK    ' if not errors else 'ERROR '} {os.path.normpath(path)}")
        for e in errors:
            print(f"   {e}")
