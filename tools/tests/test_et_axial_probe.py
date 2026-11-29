"""Example ONDE_ET files: axial (bobbin) probe inside a tube.

Progressive examples:

1. et_axial_1_single.onde: one coil (one absolute sensor), one frequency, time trajectory.
2. et_axial_2_abs_diff.onde: two coils used in absolute and in differential modes at two frequencies. The sensor is
   an abstraction of a measurement channel: the absolute sensor group has two sensors (one per coil), the
   differential sensor group has one sensor (positioned midway between the coils). Hence 2 sensor groups x 2
   frequencies = 4 acquisition groups, 4 setups and 4 raw datasets. The differential signals are processed
   (filter, standardisation) and mixed (two-frequency mix): the mixed dataset has a setup without acquisition group.
3. et_axial_3_encoder.onde: example 2 with an axial encoder: the trajectory is a 1D acquisition grid along the tube
   axis (N_V = 1) with the measured encoder positions; each time sample corresponds to a grid position.

The builder is shared with test_et_encircling_probe.py (same structure, coil outside the component).

Run `python tools/tests/test_et_axial_probe.py [out_dir]` to write the files (default: build/examples).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import onde_writer as w  # noqa: E402
from onde_writer import np  # noqa: E402

FREQUENCIES = (100e3, 400e3)
COIL_GAP = 2e-3           # distance between the two coils (m)
COIL_WIDTH = 1e-3         # axial width of a coil (m)


def build_coil_probe(path, level, encircling=False):
    """Build a bobbin (internal) or encircling (external) coil example of the given level (1, 2 or 3)."""
    rng = np.random.default_rng(level + (10 if encircling else 0))
    file_id = os.path.basename(path)
    with w.h5py.File(path, "w") as f:
        w.write_root(f)

        if encircling:
            specimen = w.tube(f, outer_diameter=0.020, thickness=0.010, length=1.0,
                              label="Steel bar, diameter 20 mm", conductivity=5.0e6, permeability=1.0)
            p = w.probe(f, "ONDE_ET_PROBE_TUBE", "Encircling differential coil", DIAMETER=0.024, LENGTH=0.02)
            cylinder = "OUTER"
        else:
            specimen = w.tube(f, outer_diameter=0.01905, thickness=0.00109, length=1.0,
                              label="Steam generator tube 19.05 x 1.09 mm")
            p = w.probe(f, "ONDE_ET_PROBE_TUBE", "Differential bobbin probe", DIAMETER=0.0155, LENGTH=0.03)
            cylinder = "INNER"

        # Sensors (theta in degrees, z in meters, in the probe frame): zone of maximum sensitivity of each channel
        z1, z2 = -COIL_GAP / 2, COIL_GAP / 2
        cover = lambda z_min, z_max: [0.0, 360.0, z_min, z_max, 0.0, 0.0]  # noqa: E731
        groups = []
        if level == 1:
            groups.append(("absolute", "Absolute coil", w.sensor_group(
                p, "sensor_group_absolute", "ONDE_ET_SENSOR_GROUP_CYLINDRICAL", "Absolute coil", p,
                positions=[[0.0, 0.0]], coverage=[cover(-COIL_WIDTH / 2, COIL_WIDTH / 2)])))
        else:
            groups.append(("absolute", "Absolute coils", w.sensor_group(
                p, "sensor_group_absolute", "ONDE_ET_SENSOR_GROUP_CYLINDRICAL", "Absolute measurement, one sensor per coil",
                p, positions=[[0.0, z1], [0.0, z2]],
                coverage=[cover(z1 - COIL_WIDTH / 2, z1 + COIL_WIDTH / 2), cover(z2 - COIL_WIDTH / 2, z2 + COIL_WIDTH / 2)])))
            groups.append(("differential", "Differential", w.sensor_group(
                p, "sensor_group_differential", "ONDE_ET_SENSOR_GROUP_CYLINDRICAL",
                "Differential measurement of the two coils", p, positions=[[0.0, 0.0]],
                coverage=[cover(z1 - COIL_WIDTH / 2, z2 + COIL_WIDTH / 2)], polarity=[1])))

        # Trajectory: time trajectory, or 1D grid along the tube axis with the measured encoder positions
        n_time = 2000
        speed = 0.25                      # m/s
        rate = 2000.0                     # samples/s
        if level < 3:
            traj = w.time_trajectory(f, rate)
        else:
            u = np.arange(n_time) * speed / rate
            encoder = (u + 2e-5 * rng.standard_normal(n_time))[None, :]          # [N_V, N_U]
            trajectory = np.zeros((n_time, 1, 7))
            trajectory[:, 0, 2] = u
            trajectory[:, 0, 3] = 1.0
            traj = w.acquisition_grid(f, "trajectory", specimen, u=u, cylinder=cylinder,
                                      trajectory=trajectory, u_encoder=encoder)
        geo = w.geometric_setup(f, specimen, p, traj)

        settings = f.create_group("acquisition_groups")
        setups = f.create_group("setups")
        datasets = f.create_group("datasets")
        frequencies = FREQUENCIES[:1] if level == 1 else FREQUENCIES

        # Coil signals: the defect passes under the coils one after the other
        center = n_time / 2
        width = 0.002 / (speed / rate)    # defect length 2 mm in samples
        shift = COIL_GAP / (speed / rate)
        raws = {}
        for i, fr in enumerate(frequencies):
            phase = 30 + 90 * i
            coil1 = w.defect_signal(rng, n_time, center - shift / 2, width, 1.0, phase)
            coil2 = w.defect_signal(rng, n_time, center + shift / 2, width, 1.0, phase)
            signals = {"absolute": np.stack([coil1, coil2]) if level > 1 else coil1[None, :],
                       "differential": (coil1 - coil2)[None, :]}
            for mode, label, sg in groups:
                name = f"{mode}_{w.khz(fr)}"
                ag = w.acquisition_group(settings, name, fr, sg, f"{label} at {w.khz(fr)}", rate=rate)
                setup = w.et_setup(setups, name, geo, ag)
                raws[(mode, fr)] = w.raw_dataset(datasets, f"raw_{name}", setup, f"{label} signals at {w.khz(fr)}",
                                                 file_id, signals[mode])

        if level >= 2:
            # Processing of the differential channel, then two-frequency mix
            comp = f.create_group("computations")
            last = []
            for fr in frequencies:
                tag = w.khz(fr)
                init = w.init_computation(comp, f"init_{tag}", raws[("differential", fr)])
                filt = w.computation(comp, f"filter_{tag}", "ONDE_COMPUTATION_ELEMENTARY_FILTER", "Low-pass filter", init)
                w.dataset_str(filt, "ONDE_COMPUTATION_ELEMENTARY_FILTER:TYPE", ["LOW"])
                filt.create_dataset("ONDE_COMPUTATION_ELEMENTARY_FILTER:HICUT", data=np.array([50.0]))
                std = w.computation(comp, f"standardisation_{tag}", "ONDE_COMPUTATION_ELEMENTARY_STANDARDISATION",
                                    "Calibration on the reference tube", filt)
                std.create_dataset("ONDE_COMPUTATION_ELEMENTARY_STANDARDISATION:AMPLITUDE", data=np.array([2.5]))
                std.create_dataset("ONDE_COMPUTATION_ELEMENTARY_STANDARDISATION:PHASE", data=np.array([12.0]))
                std.create_dataset("ONDE_COMPUTATION_ELEMENTARY_STANDARDISATION:OFFSET", data=np.zeros(1, np.complex64))
                last.append(std)
            mix = w.computation(comp, "mix", "ONDE_COMPUTATION_ELEMENTARY_2FREQUENCIESMIX",
                                "Support plate suppression mix", last[0])
            w.attr_ref(mix, "ONDE_COMPUTATION_ELEMENTARY_2FREQUENCIESMIX:COMPUTATION2", last[1])
            mix.create_dataset("ONDE_COMPUTATION_ELEMENTARY_2FREQUENCIESMIX:COEFFICIENTS",
                               data=np.array([[1.0, 0.0, -0.8, 0.3]]))
            mixed = (raws[("differential", frequencies[0])]["ONDE_DATASET:DATA"][()]
                     - 0.8 * raws[("differential", frequencies[1])]["ONDE_DATASET:DATA"][()])
            # Computed from two acquisition groups: its setup has no acquisition group
            mix_setup = w.et_setup(setups, "mix", geo)
            mixed_ds = w.raw_dataset(datasets, "mix", mix_setup, "Differential mix 100/400 kHz", file_id, mixed)
            w.dataset_refs(mixed_ds, "ONDE_DATASET_ET:COMPUTATION", [mix])


def build_axial_1(path):
    build_coil_probe(path, 1)


def build_axial_2(path):
    build_coil_probe(path, 2)


def build_axial_3(path):
    build_coil_probe(path, 3)


EXAMPLES = [
    ("et_axial_1_single.onde", build_axial_1),
    ("et_axial_2_abs_diff.onde", build_axial_2),
    ("et_axial_3_encoder.onde", build_axial_3),
]


class CoilProbeAssertions(w.ExampleTestCase):
    """Assertions shared by the axial and the encircling examples."""

    PREFIX = "et_axial"
    CYLINDER = "INNER"

    def check_level_1(self, f):
        datasets = f["datasets"]
        self.assertEqual(list(datasets), ["raw_absolute_100kHz"])
        raw = datasets["raw_absolute_100kHz"]
        self.assertEqual(self.data_shape(f, raw), (1, 2000))
        sg = self.sensor_group_of(f, raw)
        self.assertEqual(sg["ONDE_ET_SENSOR_GROUP_CYLINDRICAL:SENSORS_POSITION"].shape, (1, 2))
        self.assertEqual(self.onde_type(f["trajectory"])[-1], "ONDE_TIME_TRAJECTORY")

    def check_level_2(self, f):
        datasets = f["datasets"]
        self.assertEqual(sorted(datasets), ["mix", "raw_absolute_100kHz", "raw_absolute_400kHz",
                                            "raw_differential_100kHz", "raw_differential_400kHz"])
        # Absolute: 2 sensors (one per coil); differential: 1 sensor between the coils
        for mode, n in (("absolute", 2), ("differential", 1)):
            for fr in ("100kHz", "400kHz"):
                raw = datasets[f"raw_{mode}_{fr}"]
                self.assertEqual(self.data_shape(f, raw), (n, 2000))
                self.assertEqual(self.sensor_group_of(f, raw).name, f"/probe/sensor_group_{mode}")
                freq = self.acquisition_group_of(f, raw).attrs["ONDE_ET_ACQUISITION_GROUP:FREQUENCY"]
                self.assertEqual(w.khz(freq), fr)
        diff_position = f["probe/sensor_group_differential/ONDE_ET_SENSOR_GROUP_CYLINDRICAL:SENSORS_POSITION"][()]
        abs_position = f["probe/sensor_group_absolute/ONDE_ET_SENSOR_GROUP_CYLINDRICAL:SENSORS_POSITION"][()]
        self.assertAlmostEqual(diff_position[0, 1], abs_position[:, 1].mean())
        self.assertEqual(len(f["acquisition_groups"]), 4)
        # The mix comes from two acquisition groups: no acquisition group, origin given by the computation chain
        mix = datasets["mix"]
        self.assertIsNone(self.acquisition_group_of(f, mix))
        last = f[mix["ONDE_DATASET_ET:COMPUTATION"][0]]
        self.assertEqual(self.onde_type(last)[-1], "ONDE_COMPUTATION_ELEMENTARY_2FREQUENCIESMIX")
        sources = set()
        for start in (last["ONDE_COMPUTATION_ELEMENTARY:COMPUTATION"][0],
                      last.attrs["ONDE_COMPUTATION_ELEMENTARY_2FREQUENCIESMIX:COMPUTATION2"]):
            node = f[start]
            while "ONDE_COMPUTATION_ELEMENTARY_INIT:DATA" not in node:
                node = f[node["ONDE_COMPUTATION_ELEMENTARY:COMPUTATION"][0]]
            sources.add(f[node["ONDE_COMPUTATION_ELEMENTARY_INIT:DATA"][0]].name)
        self.assertEqual(sources, {"/datasets/raw_differential_100kHz", "/datasets/raw_differential_400kHz"})

    def check_level_3(self, f):
        grid = f["trajectory"]
        self.assertEqual(self.onde_type(grid)[-1], "ONDE_ACQUISITION_GRID")
        self.assertEqual(grid.attrs["ONDE_ACQUISITION_GRID:CYLINDER_DEFINITION"], self.CYLINDER)
        n_u = grid["ONDE_ACQUISITION_GRID:U_GRID_DATA"].shape[0]
        self.assertNotIn("ONDE_ACQUISITION_GRID:V_GRID_DATA", grid)          # 1D grid, N_V = 1
        self.assertEqual(grid["ONDE_ACQUISITION_GRID:U_ENCODER"].shape, (1, n_u))
        # Each time sample corresponds to a grid position: N_Time = N_U x N_V
        for name, raw in f["datasets"].items():
            self.assertEqual(self.data_shape(f, raw)[1], n_u, name)


class AxialProbeTest(CoilProbeAssertions):
    EXAMPLES = EXAMPLES

    def test_level_1_single_coil(self):
        self.check_level_1(self.build(*EXAMPLES[0]))

    def test_level_2_absolute_and_differential(self):
        self.check_level_2(self.build(*EXAMPLES[1]))

    def test_level_3_axial_encoder(self):
        f = self.build(*EXAMPLES[2])
        self.check_level_2(f)
        self.check_level_3(f)


if __name__ == "__main__":
    w.write_examples(EXAMPLES, sys.argv[1] if len(sys.argv) > 1 else None)
