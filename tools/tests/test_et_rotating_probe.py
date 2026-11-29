"""Example ONDE_ET files: rotating probe inside a tube.

The probe head rotates while moving along the tube axis: the probe positions follow a helix, described by a 2D
acquisition grid on the inner surface of the tube. The U axis is the rotation angle (degrees, varying fastest:
one grid line per revolution, UV_GRID_FRAME = (0, 0, 90) turning U towards the theta direction), the V axis the
axial position of each revolution (meters). Following the positioning rule of ONDE_DATASET_ET_RAW, the k-th time
sample corresponds to the probe position (u, v) with k = v x N_U + u.

Progressive examples:

1. et_rotating_1_plus_point.onde: a single +point sensor at one frequency: raw signal and direct Cscan (one value
   per probe position, [N_U, N_V, 1]).
2. et_rotating_2_three_sensors.onde: three different sensors (pancake, +point, high frequency pancake), hence three
   sensor groups of one sensor, used at several frequencies: 5 acquisition groups, each with its raw dataset and
   its direct Cscan.
3. et_rotating_3_gridding.onde: example 2 plus Cscans reconstructed on a grid of the tube surface. The rotating
   probe records many more samples than the Cscan displays: the samples of each cell are gathered and one value is
   kept (ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING, SELECTION = MAX_AMPLITUDE). The reconstructed Cscans are
   [N_U, N_V, 1] on the surface grid.

Run `python tools/tests/test_et_rotating_probe.py [out_dir]` to write the files (default: build/examples).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import onde_writer as w  # noqa: E402
from onde_writer import np  # noqa: E402

TUBE_OD, TUBE_THICKNESS = 0.01905, 0.00109
INNER_RADIUS = TUBE_OD / 2 - TUBE_THICKNESS
SAMPLES_PER_TURN = 180            # 2 degrees between two samples
TURNS = 40
PITCH = 0.5e-3                    # axial advance per revolution (m)
DEFECT = (90.0, 10e-3)            # (theta in degrees, z in m)

# (name, label, theta offset in degrees, z offset in m, frequencies)
SENSORS_LEVEL_1 = [("plus_point", "+point", 0.0, 0.0, (300e3,))]
SENSORS_LEVEL_2 = [
    ("pancake", "Pancake", 0.0, 0.0, (300e3, 100e3)),
    ("plus_point", "+point", 120.0, 0.0, (300e3, 100e3)),
    ("pancake_hf", "High frequency pancake", 240.0, 0.0, (600e3,)),
]


def sample_positions(theta_offset, z_offset):
    """Surface positions (theta in degrees, z in m) of the samples of a sensor, in acquisition order."""
    k = np.arange(SAMPLES_PER_TURN * TURNS)
    u, v = k % SAMPLES_PER_TURN, k // SAMPLES_PER_TURN
    theta = (u * 360.0 / SAMPLES_PER_TURN + theta_offset) % 360.0
    z = v * PITCH + u * PITCH / SAMPLES_PER_TURN + z_offset           # helix
    return theta, z


def response(rng, theta, z, frequency):
    """Response of a round defect (radius 1 mm) seen by a sensor at the given positions."""
    arc = np.deg2rad(theta) * INNER_RADIUS
    positions = np.stack([arc, z], axis=-1)
    center = (np.deg2rad(DEFECT[0]) * INNER_RADIUS, DEFECT[1])
    return w.defect_map(rng, positions, center, 1e-3, amplitude=1.0, phase_deg=40 + 20 * (frequency / 1e5))


def build_rotating(path, level):
    rng = np.random.default_rng(100 + level)
    file_id = os.path.basename(path)
    sensors = SENSORS_LEVEL_1 if level == 1 else SENSORS_LEVEL_2
    with w.h5py.File(path, "w") as f:
        w.write_root(f)
        specimen = w.tube(f, TUBE_OD, TUBE_THICKNESS, 1.0, "Steam generator tube 19.05 x 1.09 mm")
        p = w.probe(f, "ONDE_ET_PROBE_TUBE", "Rotating probe head", DIAMETER=0.0155, LENGTH=0.04)

        # One sensor group per sensor: the sensors are different (one acquisition group refers to one sensor group)
        sensor_groups = {}
        for name, label, theta0, z0, _ in sensors:
            sensor_groups[name] = w.sensor_group(
                p, f"sensor_group_{name}", "ONDE_ET_SENSOR_GROUP_CYLINDRICAL", label, p,
                positions=[[theta0, z0]], coverage=[[theta0 - 5, theta0 + 5, z0 - 1e-3, z0 + 1e-3, 0.0, 0.0]])

        # Helical trajectory of the probe: U = rotation angle (fastest), V = axial position of each revolution
        u = np.arange(SAMPLES_PER_TURN) * 360.0 / SAMPLES_PER_TURN
        v = np.arange(TURNS) * PITCH
        trajectory = np.zeros((SAMPLES_PER_TURN, TURNS, 7))
        trajectory[..., 2] = v[None, :] + u[:, None] / 360.0 * PITCH
        half = np.deg2rad(u)[:, None] / 2                          # rotation of the probe around the tube axis (z)
        trajectory[..., 3] = np.cos(half)
        trajectory[..., 6] = np.sin(half)
        grid = w.acquisition_grid(f, "trajectory", specimen, u=u, v=v, cylinder="INNER", uv_frame=[0.0, 0.0, 90.0],
                                  trajectory=trajectory)
        geo = w.geometric_setup(f, specimen, p, grid)

        settings = f.create_group("acquisition_groups")
        setups = f.create_group("setups")
        datasets = f.create_group("datasets")
        store = f.create_group("cscan_data")
        if level == 3:
            comp = f.create_group("computations")
            cell_theta = np.arange(0.0, 360.0, 4.0)                  # cells of 4 degrees x 1 mm
            cell_z = np.arange(0.0, TURNS * PITCH, 1e-3)
            surface = w.acquisition_grid(f, "surface_grid", specimen, u=cell_theta, v=cell_z, cylinder="INNER",
                                         uv_frame=[0.0, 0.0, 90.0])

        for name, label, theta0, z0, frequencies in sensors:
            theta, z = sample_positions(theta0, z0)
            for fr in frequencies:
                tag = f"{name}_{w.khz(fr)}"
                ag = w.acquisition_group(settings, tag, fr, sensor_groups[name], f"{label} at {w.khz(fr)}",
                                         rate=SAMPLES_PER_TURN * 20.0)
                setup = w.et_setup(setups, tag, geo, ag)
                signal = response(rng, theta, z, fr)
                raw = w.raw_dataset(datasets, f"raw_{tag}", setup, f"{label} signal at {w.khz(fr)}", file_id,
                                    signal[None, :])
                # Direct Cscan: one value per probe position (u, v) and per sensor, k = v x N_U + u
                direct = signal.reshape(TURNS, SAMPLES_PER_TURN).T[:, :, None]
                w.cscan_dataset(datasets, store, f"cscan_{tag}", setup, f"{label} direct Cscan at {w.khz(fr)}",
                                file_id, direct, grid, underlying=raw)
                if level == 3:
                    init = w.init_computation(comp, f"init_{tag}", raw)
                    gridding = w.gridding_computation(comp, f"gridding_{tag}", init, "MAX_AMPLITUDE")
                    rebuilt = w.grid_samples(theta, z, signal, cell_theta, cell_z, "MAX_AMPLITUDE")
                    w.cscan_dataset(datasets, store, f"cscan_gridded_{tag}", setup,
                                    f"{label} Cscan reconstructed on the tube surface at {w.khz(fr)}", file_id,
                                    rebuilt, surface, underlying=raw, computation=gridding)


def build_rotating_1(path):
    build_rotating(path, 1)


def build_rotating_2(path):
    build_rotating(path, 2)


def build_rotating_3(path):
    build_rotating(path, 3)


EXAMPLES = [
    ("et_rotating_1_plus_point.onde", build_rotating_1),
    ("et_rotating_2_three_sensors.onde", build_rotating_2),
    ("et_rotating_3_gridding.onde", build_rotating_3),
]


class RotatingProbeTest(w.ExampleTestCase):
    EXAMPLES = EXAMPLES

    def check_helix(self, f):
        grid = f["trajectory"]
        n_u = grid["ONDE_ACQUISITION_GRID:U_GRID_DATA"].shape[0]
        n_v = grid["ONDE_ACQUISITION_GRID:V_GRID_DATA"].shape[0]
        self.assertEqual((n_u, n_v), (SAMPLES_PER_TURN, TURNS))
        for name, ds in f["datasets"].items():
            if name.startswith("raw_"):
                self.assertEqual(self.data_shape(f, ds), (1, n_u * n_v), name)      # N_Time = N_U x N_V
            elif not name.startswith("cscan_gridded_"):
                self.assertEqual(self.data_shape(f, ds), (n_u, n_v, 1), name)        # direct Cscan
                raw = self.deref(f, ds, "ONDE_DATASET_ET_CSCAN:UNDERLYING_DATA")
                cscan = self.deref(f, ds, "ONDE_DATASET:DATA")[()]
                signal = raw["ONDE_DATASET:DATA"][0]
                k = 3 * n_u + 17                                                       # v = 3, u = 17
                self.assertEqual(cscan[17, 3, 0], signal[k])

    def test_level_1_plus_point(self):
        f = self.build(*EXAMPLES[0])
        self.check_helix(f)
        self.assertEqual(sorted(f["datasets"]), ["cscan_plus_point_300kHz", "raw_plus_point_300kHz"])

    def test_level_2_three_sensors(self):
        f = self.build(*EXAMPLES[1])
        self.check_helix(f)
        self.assertEqual(len([n for n in f["probe"] if n.startswith("sensor_group_")]), 3)
        self.assertEqual(len(f["acquisition_groups"]), 5)
        for name, ds in f["datasets"].items():
            sg = self.sensor_group_of(f, ds)
            self.assertEqual(int(sg.attrs["ONDE_ET_SENSOR_GROUP:SENSOR_NUMBER"]), 1, name)

    def test_level_3_gridding(self):
        f = self.build(*EXAMPLES[2])
        self.check_helix(f)
        surface = f["surface_grid"]
        shape = (surface["ONDE_ACQUISITION_GRID:U_GRID_DATA"].shape[0],
                 surface["ONDE_ACQUISITION_GRID:V_GRID_DATA"].shape[0], 1)
        gridded = [ds for n, ds in f["datasets"].items() if n.startswith("cscan_gridded_")]
        self.assertEqual(len(gridded), 5)
        for ds in gridded:
            self.assertEqual(self.data_shape(f, ds), shape)                           # reconstructed: [N_U, N_V, 1]
            self.assertEqual(self.deref(f, ds, "ONDE_DATASET_ET_CSCAN:CSCAN_GRID").name, "/surface_grid")
            gridding = f[ds["ONDE_DATASET_ET:COMPUTATION"][0]]
            self.assertEqual(self.onde_type(gridding)[-1], "ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING")
            self.assertEqual(gridding.attrs["ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING:SELECTION"], "MAX_AMPLITUDE")
            values = self.deref(f, ds, "ONDE_DATASET:DATA")[()]
            # Many samples per cell (2 samples per 4 degrees cell and per turn, 2 turns per mm): no empty cell
            self.assertFalse(np.isnan(values).any())
            # The maximum of the reconstructed Cscan is at the defect
            i, j, _ = np.unravel_index(np.nanargmax(np.abs(values)), values.shape)
            cell_theta = surface["ONDE_ACQUISITION_GRID:U_GRID_DATA"][i]
            cell_z = surface["ONDE_ACQUISITION_GRID:V_GRID_DATA"][j]
            self.assertLessEqual(abs(cell_theta - DEFECT[0]), 4.0)
            self.assertLessEqual(abs(cell_z - DEFECT[1]), 1.5e-3)


if __name__ == "__main__":
    w.write_examples(EXAMPLES, sys.argv[1] if len(sys.argv) > 1 else None)
