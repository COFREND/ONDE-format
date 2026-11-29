"""Example ONDE_ET files: flat array probe on a plate.

The probe has one row of 8 sensors, 2 mm apart along y (probe frame). Progressive examples:

1. et_flat_1_no_encoder.onde: no encoder: time trajectory, one frequency, raw dataset [8, N_Time].
2. et_flat_2_1d_scan.onde: 1D scan along x with an encoder (1D acquisition grid, N_V = 1), two frequencies, one dead
   sensor and the manufacturing lift-off; for each frequency a raw dataset [8, N_U] and a direct Cscan [N_U, 1, 8]
   (one value per probe position and per sensor, as in UT).
3. et_flat_3_2d_overlap.onde: 2D RASTER scan: passes along x, index of 12 mm along y between the passes while the
   probe covers 16 mm, hence an overlap of 4 mm between two passes. Raw dataset [8, N_U x N_V], direct Cscan
   [N_U, N_V, 8], and a Cscan reconstructed on a grid of the plate surface (cells of 0.5 mm x 1 mm), keeping the
   sample of largest amplitude in each cell and ignoring the dead sensor (ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING).

Run `python tools/tests/test_et_flat_probe.py [out_dir]` to write the files (default: build/examples).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import onde_writer as w  # noqa: E402
from onde_writer import np  # noqa: E402

N_SENSORS = 8
PITCH = 2e-3
SENSOR_Y = (np.arange(N_SENSORS) - (N_SENSORS - 1) / 2) * PITCH
DEAD = 5                                   # index of the dead sensor (levels 2 and 3)
STEP = 0.5e-3                              # scan step along x
INDEX = 12e-3                              # index between two passes (level 3)
ORIGIN = (0.02, 0.03)                      # grid origin on the plate (x, y)
DEFECTS = [((0.05, 0.03), 1e-3), ((0.06, 0.037), 1e-3)]   # (x, y), radius; the second one in the overlap
FREQUENCIES = (100e3, 300e3)


def response(rng, x, y, frequency, dead=None):
    """Response of the defects at the plate positions (x, y) ([N_SENSOR, N] arrays)."""
    positions = np.stack([x, y], axis=-1)
    value = sum(w.defect_map(rng, positions, c, r, 1.0, 40 + 60 * (frequency / 1e5), noise=0.0) for c, r in DEFECTS)
    value = value + 0.02 * (rng.standard_normal(x.shape) + 1j * rng.standard_normal(x.shape))
    if dead is not None:
        value[dead] = 0.0
    return value.astype(np.complex64)


def build_flat(path, level):
    rng = np.random.default_rng(200 + level)
    file_id = os.path.basename(path)
    with w.h5py.File(path, "w") as f:
        w.write_root(f)
        specimen = w.plate(f, [0.2, 0.1, 0.005], "Inconel plate 200 x 100 x 5 mm")
        p = w.probe(f, "ONDE_ET_PROBE_PLANE", "Planar array probe, 8 sensors",
                    BOX_LENGTH=0.02, BOX_WIDTH=0.02, BOX_HEIGHT=0.01)
        dead = [1 if (level >= 2 and s == DEAD) else 0 for s in range(N_SENSORS)]
        sg = w.sensor_group(p, "sensor_group", "ONDE_ET_SENSOR_GROUP_PLANE", "Main row", p,
                            positions=np.column_stack([np.zeros(N_SENSORS), SENSOR_Y]),
                            coverage=[[-1e-3, 1e-3, y - 1e-3, y + 1e-3, 0.0, 0.0] for y in SENSOR_Y],
                            polarity=np.ones(N_SENSORS), dead=dead if level >= 2 else None,
                            lift_off=0.2e-3 if level >= 2 else None, central_frequency=200e3)

        # Probe positions
        if level == 1:
            n_u, n_v = 160, 1
            traj = w.time_trajectory(f, 100.0)
        else:
            n_u, n_v = 160, (1 if level == 2 else 4)
            u = np.arange(n_u) * STEP
            v = np.arange(n_v) * INDEX if n_v > 1 else None
            scan_type = "COMB" if level == 2 else "RASTER"
            vv = v if v is not None else np.zeros(1)
            encoder_u = np.tile(u, (n_v, 1)) + 1e-5 * rng.standard_normal((n_v, n_u))
            trajectory = np.zeros((n_u, n_v, 7))
            trajectory[..., 0] = ORIGIN[0] + u[:, None]
            trajectory[..., 1] = ORIGIN[1] + vv[None, :]
            trajectory[..., 3] = 1.0
            traj = w.acquisition_grid(f, "trajectory", specimen, u=u, v=v, scan_type=scan_type,
                                      uv_frame=[ORIGIN[0], ORIGIN[1], 0.0], trajectory=trajectory,
                                      u_encoder=encoder_u,
                                      v_encoder=np.tile(vv[:, None], (1, n_u)) if n_v > 1 else None)
        geo = w.geometric_setup(f, specimen, p, traj)

        # Acquisition order of the probe positions (rule of ONDE_DATASET_ET_RAW: k = v x N_U + u, RASTER reversed
        # every second line)
        k = np.arange(n_u * n_v)
        kv, ku = k // n_u, k % n_u
        if level == 3:
            ku = np.where(kv % 2 == 1, n_u - 1 - ku, ku)
        probe_x = ORIGIN[0] + ku * STEP
        probe_y = ORIGIN[1] + kv * INDEX
        sensor_x = np.tile(probe_x, (N_SENSORS, 1))                       # [N_SENSOR, N_Time]
        sensor_y = probe_y[None, :] + SENSOR_Y[:, None]

        settings = f.create_group("acquisition_groups")
        setups = f.create_group("setups")
        datasets = f.create_group("datasets")
        store = f.create_group("cscan_data")
        frequencies = FREQUENCIES[:1] if level == 1 else FREQUENCIES
        if level == 3:
            comp = f.create_group("computations")
            cell_x = np.arange(0.0, n_u * STEP, STEP)
            cell_y = np.arange(SENSOR_Y[0], (n_v - 1) * INDEX + SENSOR_Y[-1] + 1e-9, 1e-3)
            surface = w.acquisition_grid(f, "surface_grid", specimen, u=cell_x, v=cell_y,
                                         uv_frame=[ORIGIN[0], ORIGIN[1], 0.0])

        for fr in frequencies:
            tag = w.khz(fr)
            ag = w.acquisition_group(settings, tag, fr, sg, f"Main row at {tag}", rate=100.0)
            setup = w.et_setup(setups, tag, geo, ag)
            signals = response(rng, sensor_x, sensor_y, fr, dead=DEAD if level >= 2 else None)
            raw = w.raw_dataset(datasets, f"raw_{tag}", setup, f"Raw signals at {tag}", file_id, signals)
            if level == 1:
                continue
            # Direct Cscan: value of each sensor at each probe position (u, v)
            direct = np.zeros((n_u, n_v, N_SENSORS), dtype=np.complex64)
            direct[ku, kv, :] = signals.T
            w.cscan_dataset(datasets, store, f"cscan_{tag}", setup, f"Direct Cscan at {tag}", file_id, direct,
                            traj, underlying=raw)
            if level == 3:
                selection = [0 if d else 1 for d in dead]
                init = w.init_computation(comp, f"init_{tag}", raw)
                gridding = w.gridding_computation(comp, f"gridding_{tag}", init, "MAX_AMPLITUDE", selection)
                used = np.array(selection, dtype=bool)
                rebuilt = w.grid_samples((sensor_x[used] - ORIGIN[0]).ravel(), (sensor_y[used] - ORIGIN[1]).ravel(),
                                         signals[used].ravel(), cell_x, cell_y, "MAX_AMPLITUDE")
                w.cscan_dataset(datasets, store, f"cscan_gridded_{tag}", setup,
                                f"Cscan reconstructed on the plate at {tag}", file_id, rebuilt, surface,
                                underlying=raw, computation=gridding)


def build_flat_1(path):
    build_flat(path, 1)


def build_flat_2(path):
    build_flat(path, 2)


def build_flat_3(path):
    build_flat(path, 3)


EXAMPLES = [
    ("et_flat_1_no_encoder.onde", build_flat_1),
    ("et_flat_2_1d_scan.onde", build_flat_2),
    ("et_flat_3_2d_overlap.onde", build_flat_3),
]


class FlatProbeTest(w.ExampleTestCase):
    EXAMPLES = EXAMPLES

    def test_level_1_no_encoder(self):
        f = self.build(*EXAMPLES[0])
        self.assertEqual(self.onde_type(f["trajectory"])[-1], "ONDE_TIME_TRAJECTORY")
        self.assertEqual(sorted(f["datasets"]), ["raw_100kHz"])
        self.assertEqual(self.data_shape(f, f["datasets/raw_100kHz"]), (N_SENSORS, 160))

    def test_level_2_1d_scan(self):
        f = self.build(*EXAMPLES[1])
        grid = f["trajectory"]
        self.assertNotIn("ONDE_ACQUISITION_GRID:V_GRID_DATA", grid)          # 1D grid, N_V = 1
        self.assertEqual(f["probe/sensor_group/ONDE_ET_SENSOR_GROUP:DEAD_ELEMENT"][DEAD], 1)
        for tag in ("100kHz", "300kHz"):
            raw, cscan = f[f"datasets/raw_{tag}"], f[f"datasets/cscan_{tag}"]
            self.assertEqual(self.data_shape(f, raw), (N_SENSORS, 160))
            self.assertEqual(self.data_shape(f, cscan), (160, 1, N_SENSORS))  # direct Cscan
            self.assertEqual(self.deref(f, cscan, "ONDE_DATASET_ET_CSCAN:CSCAN_GRID").name, "/trajectory")
            # Raw and direct Cscan share the setup (same acquisition group)
            self.assertEqual(self.acquisition_group_of(f, raw), self.acquisition_group_of(f, cscan))

    def test_level_3_2d_overlap(self):
        f = self.build(*EXAMPLES[2])
        grid = f["trajectory"]
        self.assertEqual(grid.attrs["ONDE_ACQUISITION_GRID:SCAN_TYPE"], "RASTER")
        n_u = grid["ONDE_ACQUISITION_GRID:U_GRID_DATA"].shape[0]
        v = grid["ONDE_ACQUISITION_GRID:V_GRID_DATA"][()]
        # The passes overlap: index smaller than the width covered by the sensors
        self.assertLess(v[1] - v[0], SENSOR_Y[-1] - SENSOR_Y[0] + PITCH)
        raw = f["datasets/raw_100kHz"]
        self.assertEqual(self.data_shape(f, raw), (N_SENSORS, n_u * len(v)))
        # RASTER: the second line is acquired backwards, its first sample is at u = N_U - 1
        direct = self.deref(f, f["datasets/cscan_100kHz"], "ONDE_DATASET:DATA")[()]
        self.assertEqual(direct.shape, (n_u, len(v), N_SENSORS))
        self.assertEqual(direct[n_u - 1, 1, 0], raw["ONDE_DATASET:DATA"][0, n_u])
        # Reconstructed Cscan: [N_U, N_V, 1] on the surface grid, dead sensor excluded
        rebuilt = f["datasets/cscan_gridded_100kHz"]
        surface = self.deref(f, rebuilt, "ONDE_DATASET_ET_CSCAN:CSCAN_GRID")
        shape = (surface["ONDE_ACQUISITION_GRID:U_GRID_DATA"].shape[0],
                 surface["ONDE_ACQUISITION_GRID:V_GRID_DATA"].shape[0], 1)
        self.assertEqual(self.data_shape(f, rebuilt), shape)
        gridding = f[rebuilt["ONDE_DATASET_ET:COMPUTATION"][0]]
        selection = gridding["ONDE_COMPUTATION_ELEMENTARY_CSCAN_GRIDDING:SENSOR_SELECTION"][()]
        self.assertEqual(selection[DEAD], 0)
        # The defect in the overlap is seen by the two passes: by the last sensor of the first pass and by the second
        # sensor of the second pass (y = 37 mm for both), then found in the reconstructed Cscan
        (x, y), _ = DEFECTS[1]
        iu = int(round((x - ORIGIN[0]) / STEP))
        self.assertGreater(abs(direct[iu, 0, 7]), 0.5)
        self.assertGreater(abs(direct[iu, 1, 1]), 0.5)
        values = np.abs(self.deref(f, rebuilt, "ONDE_DATASET:DATA")[()][:, :, 0])
        cx = surface["ONDE_ACQUISITION_GRID:U_GRID_DATA"][()] + ORIGIN[0]
        cy = surface["ONDE_ACQUISITION_GRID:V_GRID_DATA"][()] + ORIGIN[1]
        i, j = np.argmin(abs(cx - x)), np.argmin(abs(cy - y))
        self.assertGreater(np.nanmax(values[i - 2:i + 3, j - 1:j + 2]), 0.5)


if __name__ == "__main__":
    w.write_examples(EXAMPLES, sys.argv[1] if len(sys.argv) > 1 else None)
