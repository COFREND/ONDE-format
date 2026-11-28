"""Tests of tools/validate_schema.py: one minimal valid model, then one defect per rule.

Run with: python -m unittest discover -s tools/tests
"""

import copy
import os
import sys
import tempfile
import unittest

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from validate_schema import validate  # noqa: E402

OVERVIEW = """
| **Variable**  | **Description** |
|---------------|-----------------|
| N_Elem\\<p\\>   | Number of elements of p-th probe |
| N_bytes       | Number of bytes |
"""


def field(full_name, **kw):
    f = {"full_name": full_name, "required": False, "storage": "attribute",
         "hdf5_type": "H5T_STRING", "description": "A field.", "dimensions": "1"}
    f.update(kw)
    return f


def base_model():
    """A valid model: a modality, a class, a subclass and an accessory class."""
    return {
        "onde_mymod.yaml": {
            "modality": "ONDE_MYMOD",
            "expected_classes": ["ONDE_A", "ONDE_B", "ONDE_Z"],
            "fields": {
                "FILETYPE": field("ONDE:FILETYPE", required=True, dimensions="[*]",
                                  required_values='["ONDE_DATASET", "ONDE_MYMOD"]'),
                "VERSION": field("ONDE:VERSION", required=True, allowed_values='["1.0.0"]'),
            },
        },
        "onde_a.yaml": {
            "onde_class": "ONDE_A",
            "accessories": {"ONDE_Z": {"required": False}},
            "fields": {
                "COUNT": field("ONDE_A:COUNT", hdf5_type="H5T_INTEGER", min_value="1"),
                "TABLE": field("ONDE_A:TABLE", storage="dataset", hdf5_type="H5T_FLOAT",
                               dimensions="[ONDE_A:COUNT,3] or [N_Elem<p>]"),
                "MODE": field("ONDE_A:MODE", allowed_values='["X", "Y"]'),
                "TYPE_TAGS": field("ONDE:TYPE_TAGS", required=True, dimensions="[*]",
                                   allowed_values='["ONDE_Z"]'),
            },
        },
        "onde_b.yaml": {
            "onde_class": "ONDE_B",
            "inherits": ["ONDE_A"],
            "fields": {
                "LINK": field("ONDE_B:LINK", hdf5_type="H5T_STD_REF_OBJ<ONDE_A>"),
                "TABLE": field("ONDE_A:TABLE", storage="A or D", hdf5_type="H5T_FLOAT", dimensions="[N_bytes]"),
            },
        },
        "onde_z.yaml": {
            "onde_class": "ONDE_Z",
            "fields": {"VALUE": field("ONDE_Z:VALUE", hdf5_type="H5T_FLOAT")},
        },
    }


class ValidateSchemaTest(unittest.TestCase):

    def run_model(self, model, raw=None):
        with tempfile.TemporaryDirectory() as tmp:
            schema_dir = os.path.join(tmp, "class_definitions")
            os.makedirs(schema_dir)
            for fname, content in model.items():
                with open(os.path.join(schema_dir, fname), "w", encoding="utf-8") as f:
                    yaml.safe_dump(content, f, sort_keys=False)
            for fname, text in (raw or {}).items():
                with open(os.path.join(schema_dir, fname), "w", encoding="utf-8") as f:
                    f.write(text)
            overview = os.path.join(tmp, "overview.md")
            with open(overview, "w", encoding="utf-8") as f:
                f.write(OVERVIEW)
            report, _ = validate(schema_dir, overview, images_dir=os.path.join(tmp, "images"))
        return report

    def assert_rule(self, model, rule, raw=None, warning=False):
        report = self.run_model(model, raw)
        found = report.warnings if warning else report.errors
        rules = [r for _, r, _ in found]
        self.assertIn(rule, rules, f"rule {rule} not reported; errors={report.errors} warnings={report.warnings}")

    def fields(self, model, fname):
        return model[fname]["fields"]

    # -- valid model -------------------------------------------------------------

    def test_valid_model(self):
        report = self.run_model(base_model())
        self.assertEqual(report.errors, [])
        self.assertEqual(report.warnings, [])

    # -- grammar (pydantic) --------------------------------------------------------

    def test_storage(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["storage"] = "attr"
        self.assert_rule(m, "GRAMMAR")

    def test_hdf5_type(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["hdf5_type"] = "STRING"
        self.assert_rule(m, "GRAMMAR")

    def test_dimensions_syntax(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["dimensions"] = "N_Elem<p>"
        self.assert_rule(m, "GRAMMAR")

    def test_dimensions_index(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["TABLE"]["dimensions"] = "[N_Elem<x>]"
        self.assert_rule(m, "GRAMMAR")

    def test_allowed_values_format(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["MODE"]["allowed_values"] = '"X"|"Y"'
        self.assert_rule(m, "GRAMMAR")

    def test_min_value(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["min_value"] = "one"
        self.assert_rule(m, "GRAMMAR")

    def test_full_name_syntax(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["full_name"] = "COUNT"
        self.assert_rule(m, "GRAMMAR")

    def test_class_name(self):
        m = base_model(); m["onde_z.yaml"]["onde_class"] = "MY_Z"
        self.assert_rule(m, "GRAMMAR")

    def test_unknown_key(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["allowed values"] = '["1"]'
        self.assert_rule(m, "GRAMMAR")

    def test_duplicate_yaml_key(self):
        m = base_model(); del m["onde_z.yaml"]
        raw = {"onde_z.yaml": "onde_class: ONDE_Z\nfields:\n  VALUE:\n    full_name: ONDE_Z:VALUE\n"
                              "    storage: attribute\n    hdf5_type: H5T_FLOAT\n    hdf5_type: H5T_INTEGER\n"}
        self.assert_rule(m, "YAML", raw=raw)

    # -- model rules -----------------------------------------------------------

    def test_r2_unknown_reference(self):
        m = base_model(); self.fields(m, "onde_b.yaml")["LINK"]["hdf5_type"] = "H5T_STD_REF_OBJ<ONDE_Q>"
        self.assert_rule(m, "R2")

    def test_r3_prefix(self):
        m = base_model(); self.fields(m, "onde_b.yaml")["LINK"]["full_name"] = "ONDE_A:LINK"
        self.assert_rule(m, "R3")

    def test_r3_redefinition(self):
        m = base_model(); self.fields(m, "onde_b.yaml")["TABLE"]["full_name"] = "ONDE_B:TABLE"
        self.assert_rule(m, "R3")

    def test_r4_key_and_full_name(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["full_name"] = "ONDE_A:NUMBER"
        self.assert_rule(m, "R4")

    def test_r6_unknown_parent(self):
        m = base_model(); m["onde_b.yaml"]["inherits"] = ["ONDE_Q"]
        self.assert_rule(m, "R6")

    def test_r6_cycle(self):
        m = base_model(); m["onde_a.yaml"]["inherits"] = ["ONDE_B"]
        self.assert_rule(m, "R6")

    def test_r6_accessory_as_parent(self):
        m = base_model(); m["onde_b.yaml"]["inherits"] = ["ONDE_Z"]
        self.assert_rule(m, "R6")

    def test_r7_unknown_expected_class(self):
        m = base_model(); m["onde_mymod.yaml"]["expected_classes"].append("ONDE_Q")
        self.assert_rule(m, "R7")

    def test_r7_class_outside_modalities(self):
        m = base_model(); m["onde_mymod.yaml"]["expected_classes"].remove("ONDE_B")
        self.assert_rule(m, "R7")

    def test_r7_filetype_tags(self):
        m = base_model()
        self.fields(m, "onde_mymod.yaml")["FILETYPE"]["required_values"] = '["ONDE_MYMOD"]'
        self.assert_rule(m, "R7")

    def test_r7_version_mismatch(self):
        m = base_model()
        other = copy.deepcopy(m["onde_mymod.yaml"])
        other["modality"] = "ONDE_OTHER"
        other["fields"]["FILETYPE"]["required_values"] = '["ONDE_DATASET", "ONDE_OTHER"]'
        other["fields"]["VERSION"]["allowed_values"] = '["2.0.0"]'
        m["onde_other.yaml"] = other
        self.assert_rule(m, "R7")

    def test_r8_type_tags_missing(self):
        m = base_model(); del self.fields(m, "onde_a.yaml")["TYPE_TAGS"]
        self.assert_rule(m, "R8")

    def test_r8_type_tags_values(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["TYPE_TAGS"]["allowed_values"] = '["ONDE_Y"]'
        self.assert_rule(m, "R8")

    def test_r9_unknown_symbol(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["TABLE"]["dimensions"] = "[N_Foo<m>]"
        self.assert_rule(m, "R9")

    def test_r9_wrong_index(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["TABLE"]["dimensions"] = "[N_Elem<m>]"
        self.assert_rule(m, "R9")

    def test_r9_unknown_field_reference(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["TABLE"]["dimensions"] = "[ONDE_A:SIZE,3]"
        self.assert_rule(m, "R9")

    def test_r10_scalar_dataset(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["COUNT"]["storage"] = "dataset"
        self.assert_rule(m, "R10")

    def test_r13_file_name(self):
        m = base_model(); m["onde_Z.yaml"] = m.pop("onde_z.yaml")
        self.assert_rule(m, "R13")

    # -- warnings --------------------------------------------------------------

    def test_w1_no_description(self):
        m = base_model(); self.fields(m, "onde_a.yaml")["MODE"]["description"] = ""
        self.assert_rule(m, "W1", warning=True)

    def test_w2_broken_link(self):
        m = base_model(); m["onde_z.yaml"]["description"] = "See [the page](onde_unknown.md)."
        self.assert_rule(m, "W2", warning=True)

    def test_w3_no_dimensions(self):
        m = base_model(); del self.fields(m, "onde_a.yaml")["MODE"]["dimensions"]
        self.assert_rule(m, "W3", warning=True)


if __name__ == "__main__":
    unittest.main()
