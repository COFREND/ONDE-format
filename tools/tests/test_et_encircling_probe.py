"""Example ONDE_ET files: encircling coil around a bar.

Same progression and same ONDE structure as the axial probe examples (test_et_axial_probe.py); the coils surround
the component (ONDE_ET_PROBE_TUBE whose DIAMETER is larger than the component, grid on the OUTER surface):

1. et_encircling_1_single.onde: one coil (one absolute sensor), one frequency, time trajectory.
2. et_encircling_2_abs_diff.onde: two coils in absolute and differential modes at two frequencies (4 acquisition
   groups), processing of the differential channel and two-frequency mix.
3. et_encircling_3_encoder.onde: example 2 with an axial encoder (1D acquisition grid on the outer surface).

Run `python tools/tests/test_et_encircling_probe.py [out_dir]` to write the files (default: build/examples).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import onde_writer as w  # noqa: E402
from test_et_axial_probe import CoilProbeAssertions, build_coil_probe  # noqa: E402


def build_encircling_1(path):
    build_coil_probe(path, 1, encircling=True)


def build_encircling_2(path):
    build_coil_probe(path, 2, encircling=True)


def build_encircling_3(path):
    build_coil_probe(path, 3, encircling=True)


EXAMPLES = [
    ("et_encircling_1_single.onde", build_encircling_1),
    ("et_encircling_2_abs_diff.onde", build_encircling_2),
    ("et_encircling_3_encoder.onde", build_encircling_3),
]


class EncirclingProbeTest(CoilProbeAssertions):
    EXAMPLES = EXAMPLES
    CYLINDER = "OUTER"

    def check_encircling(self, f):
        # The coil surrounds the component
        diameter = f["probe"].attrs["ONDE_ET_PROBE_TUBE:DIAMETER"]
        outer_diameter = f["component"].attrs["ONDE_CYLINDER:DIMENSIONS"][0]
        self.assertGreater(diameter, outer_diameter)

    def test_level_1_single_coil(self):
        f = self.build(*EXAMPLES[0])
        self.check_level_1(f)
        self.check_encircling(f)

    def test_level_2_absolute_and_differential(self):
        f = self.build(*EXAMPLES[1])
        self.check_level_2(f)
        self.check_encircling(f)

    def test_level_3_axial_encoder(self):
        f = self.build(*EXAMPLES[2])
        self.check_level_2(f)
        self.check_level_3(f)


if __name__ == "__main__":
    w.write_examples(EXAMPLES, sys.argv[1] if len(sys.argv) > 1 else None)
