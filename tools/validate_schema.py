#!/usr/bin/env python3
#
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "pyyaml",
#   "pydantic",
# ]
# ///
"""Validate the YAML schemas of class_definitions/ against the grammar of specification/data_model.md.

Usage: python tools/validate_schema.py [--strict] [--verbose]

  --strict   warnings are treated as errors
  --verbose  list every warning (by default, repeated warnings are summarised)

The exit code is 1 if an error is found, 0 otherwise.
"""

import argparse
import glob
import os
import re
import sys
from collections import Counter, defaultdict

import yaml
from pydantic import ValidationError

# Ensure we can import from tools even if called from root
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schema_classes import (  # noqa: E402
    FIELD_REF_RE, GENERIC_REF_TARGET, SYMBOL_RE, OndeClass, OndeModality,
    parse_dimensions, parse_hdf5_type, parse_value_list,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Fields that are not prefixed with the name of their class (data_model.md, "Naming convention")
UNPREFIXED_CLASS_FIELDS = {"ONDE:TYPE", "ONDE:TYPE_TAGS"}
#: Fields known to break the naming convention, reported as warnings until they are decided upon
KNOWN_UNPREFIXED_FIELDS = {"ONDE:UUID"}
#: Prefix of the top-level fields of a modality
MODALITY_FIELD_PREFIX = "ONDE"
#: Tag that every ONDE:FILETYPE must contain
DATASET_TAG = "ONDE_DATASET"

MD_LINK_RE = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
LEGEND_ROW_RE = re.compile(r"^\|\s*(N_\w+?)(?:\\<(\w+)\\>)?\s*\|", re.M)


class Report:
    """Collects errors and warnings, each tied to a file and a rule."""

    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, where, rule, message):
        self.errors.append((where, rule, message))

    def warning(self, where, rule, message):
        self.warnings.append((where, rule, message))

    def print(self, verbose=False):
        for where, rule, message in self.errors:
            print(f"❌ [{rule}] {where}: {message}")
        by_rule = defaultdict(list)
        for w in self.warnings:
            by_rule[w[1]].append(w)
        for rule, items in sorted(by_rule.items()):
            shown = items if verbose or len(items) <= 5 else items[:5]
            for where, _, message in shown:
                print(f"⚠️  [{rule}] {where}: {message}")
            if len(shown) < len(items):
                print(f"⚠️  [{rule}] ... and {len(items) - len(shown)} more (use --verbose to list them)")


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys instead of silently keeping the last one."""


def _construct_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, f"duplicate key '{key}'", key_node.start_mark)
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def read_dimension_symbols(overview_path):
    """Return {symbol: index or None} from the variable tables of the overview."""
    if not os.path.isfile(overview_path):
        return {}
    with open(overview_path, encoding="utf-8") as f:
        text = f.read()
    return {m.group(1): m.group(2) for m in LEGEND_ROW_RE.finditer(text)}


# ---------------------------------------------------------------------------
# Pass 1: load each file and check its grammar (pydantic models)
# ---------------------------------------------------------------------------

def load_schemas(schema_dir, report):
    classes, modalities, files = {}, {}, {}
    for path in sorted(glob.glob(os.path.join(schema_dir, "*.yaml"))):
        fname = os.path.basename(path)
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.load(f, Loader=UniqueKeyLoader)
        except yaml.YAMLError as exc:
            report.error(fname, "YAML", str(exc).replace("\n", " "))
            continue
        if not isinstance(data, dict):
            report.error(fname, "YAML", "the file is not a YAML dictionary")
            continue
        try:
            if "modality" in data:
                obj = OndeModality(**data)
                name, target = obj.modality, modalities
            else:
                obj = OndeClass(**data)
                name, target = obj.onde_class, classes
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(x) for x in err["loc"])
                report.error(fname, "GRAMMAR", f"{loc}: {err['msg']}")
            continue
        if name in classes or name in modalities:
            report.error(fname, "R13", f"'{name}' is also defined in {files[name]}")
            continue
        target[name] = obj
        files[name] = fname
    return classes, modalities, files


# ---------------------------------------------------------------------------
# Pass 2: rules that need the whole model
# ---------------------------------------------------------------------------

def ancestors(name, classes, chain=()):
    """Return the ancestors of a class (closest first). Raises ValueError on a cycle."""
    result = []
    for parent in classes[name].inherits:
        if parent in chain or parent == name:
            raise ValueError(" -> ".join(chain + (name, parent)))
        if parent in classes:
            result.append(parent)
            result.extend(ancestors(parent, classes, chain + (name,)))
    return result


def check_model(classes, modalities, files, symbols, spec_dir, images_dir, report):
    accessory_names = {acc for c in classes.values() for acc in c.accessories}
    class_ancestors = {}

    # R6 - inheritance and accessories
    for name, cls in classes.items():
        where = files[name]
        for parent in cls.inherits:
            if parent not in classes:
                report.error(where, "R6", f"inherits from unknown class '{parent}'")
            elif parent in accessory_names:
                report.error(where, "R6", f"inherits from '{parent}', which is an accessory class")
        for acc in cls.accessories:
            if acc not in classes:
                report.error(where, "R6", f"accessory '{acc}' is unknown")
        try:
            class_ancestors[name] = ancestors(name, classes)
        except ValueError as exc:
            report.error(where, "R6", f"inheritance cycle: {exc}")
            class_ancestors[name] = []

    # R13 - file names
    for name, fname in files.items():
        if fname != name.lower() + ".yaml":
            report.error(fname, "R13", f"file name should be '{name.lower()}.yaml'")

    # Field rules
    def check_field(owner, key, field, where, is_modality):
        loc = f"{where} ({key})"
        prefix, _, suffix = field.full_name.partition(":")
        # R4 - key and full_name
        if suffix != key:
            report.error(loc, "R4", f"key '{key}' does not match full_name '{field.full_name}'")
        # R3 - prefix of the full_name
        if is_modality:
            if prefix != MODALITY_FIELD_PREFIX:
                report.error(loc, "R3", f"top-level field '{field.full_name}' should be prefixed with 'ONDE:'")
        elif prefix != owner and field.full_name not in UNPREFIXED_CLASS_FIELDS:
            redefined = [a for a in class_ancestors.get(owner, [])
                         if key in classes[a].fields and classes[a].fields[key].full_name == field.full_name]
            if field.full_name in KNOWN_UNPREFIXED_FIELDS:
                report.warning(loc, "R3", f"'{field.full_name}' is not prefixed with '{owner}:' "
                                          "(not listed as an exception in data_model.md)")
            elif not redefined:
                report.error(loc, "R3", f"full_name '{field.full_name}' should be prefixed with '{owner}:'")
        # R2 - references
        for base, target in parse_hdf5_type(field.hdf5_type):
            if target is not None and target != GENERIC_REF_TARGET and target not in classes:
                report.error(loc, "R2", f"reference to unknown class '{target}'")
        # R9 / R10 - dimensions
        if field.dimensions is None:
            report.warning(loc, "W3", "no dimensions")
        else:
            for alt in parse_dimensions(field.dimensions):
                if alt is None:
                    if field.storage == "dataset":
                        report.error(loc, "R10", "dimensions '1' (scalar) is incompatible with storage 'dataset'")
                    continue
                for tok in alt:
                    sym = SYMBOL_RE.match(tok)
                    ref = FIELD_REF_RE.match(tok)
                    if sym and not ref:
                        symbol, index = sym.group(1), sym.group(2)
                        if symbols and symbol not in symbols:
                            report.error(loc, "R9", f"dimension symbol '{symbol}' is not defined in overview.md")
                        elif symbols and symbols[symbol] != index:
                            expected = f"{symbol}<{symbols[symbol]}>" if symbols[symbol] else symbol
                            report.error(loc, "R9", f"dimension '{tok}' should be written '{expected}'")
                    elif ref:
                        rcls, rfield = ref.group(1), ref.group(2)
                        if rcls not in classes:
                            report.error(loc, "R9", f"dimension '{tok}' refers to unknown class '{rcls}'")
                        elif not any(rfield in classes[c].fields for c in [rcls] + class_ancestors.get(rcls, [])):
                            report.error(loc, "R9", f"dimension '{tok}' refers to unknown field '{rfield}'")
        # W1 - description
        if not (field.description or "").strip() and not (field.short_description or "").strip():
            report.warning(loc, "W1", "no description")
        check_links(field.description or "", loc)

    def check_links(text, loc):
        # W2 - links to generated pages, specification files and images
        for target in MD_LINK_RE.findall(text):
            if re.match(r"^(https?|mailto):", target) or target.startswith("#"):
                continue
            path = target.split("#", 1)[0]
            base = os.path.basename(path)
            if path.endswith(".md"):
                stem = base[:-3]
                known = (stem.upper() in classes or stem.upper() in modalities or stem == "index"
                         or os.path.isfile(os.path.join(spec_dir, base)))
                if not known:
                    report.warning(loc, "W2", f"link to unknown page '{target}'")
            elif "images/" in path:
                rel = path.split("images/", 1)[1]
                if not os.path.isfile(os.path.join(images_dir, rel)):
                    report.warning(loc, "W2", f"link to missing image '{target}'")

    for name, cls in classes.items():
        where = files[name]
        check_links(cls.description, where)
        full_names = Counter()
        for key, field in cls.fields.items():
            check_field(name, key, field, where, is_modality=False)
            full_names[field.full_name] += 1
            # R3 - a redefined field keeps the full_name of the parent field
            for a in class_ancestors[name]:
                parent_field = classes[a].fields.get(key)
                if parent_field is not None and parent_field.full_name != field.full_name:
                    report.error(f"{where} ({key})", "R3",
                                 f"redefines {a}.{key} with another full_name "
                                 f"('{field.full_name}' instead of '{parent_field.full_name}')")
        for fn, count in full_names.items():
            if count > 1:
                report.error(where, "R4", f"full_name '{fn}' is used by {count} fields")
        # R8 - TYPE_TAGS lists the accessory classes
        tags = cls.fields.get("TYPE_TAGS")
        if cls.accessories:
            if tags is None:
                report.error(where, "R8", "has accessory classes but no TYPE_TAGS field (ONDE:TYPE_TAGS)")
            else:
                if not tags.required:
                    report.error(where, "R8", "TYPE_TAGS must be required")
                listed = set(parse_value_list(tags.allowed_values)) if tags.allowed_values else set()
                if listed != set(cls.accessories):
                    report.error(where, "R8", f"TYPE_TAGS allowed_values {sorted(listed)} differ from "
                                              f"the accessories {sorted(cls.accessories)}")
        elif tags is not None and not any(classes[a].accessories for a in class_ancestors[name]):
            report.error(where, "R8", "has a TYPE_TAGS field but no accessory class")

    # R7 - modalities
    versions = {}
    in_modality = set()
    for name, mod in modalities.items():
        where = files[name]
        check_links(mod.description, where)
        for key, field in mod.fields.items():
            check_field(name, key, field, where, is_modality=True)
        for cname, count in Counter(mod.expected_classes).items():
            if cname not in classes:
                report.error(where, "R7", f"expected class '{cname}' is unknown")
            if count > 1:
                report.error(where, "R7", f"expected class '{cname}' is listed {count} times")
        in_modality.update(mod.expected_classes)
        filetype = mod.fields.get("FILETYPE")
        if filetype is None or filetype.full_name != "ONDE:FILETYPE":
            report.error(where, "R7", "no FILETYPE field (ONDE:FILETYPE)")
        else:
            if not filetype.required or filetype.storage != "attribute" or filetype.hdf5_type != "H5T_STRING":
                report.error(where, "R7", "FILETYPE must be a required H5T_STRING attribute")
            tags = parse_value_list(filetype.required_values) if filetype.required_values else []
            for tag in (DATASET_TAG, name):
                if tag not in tags:
                    report.error(where, "R7", f"FILETYPE required_values must contain '{tag}'")
            if filetype.allowed_values:
                report.error(where, "R7", "FILETYPE must use required_values, not allowed_values "
                                          "(a file may contain several modalities)")
        version = mod.fields.get("VERSION")
        if version is None or version.full_name != "ONDE:VERSION":
            report.error(where, "R7", "no VERSION field (ONDE:VERSION)")
        else:
            values = parse_value_list(version.allowed_values) if version.allowed_values else []
            if len(values) != 1:
                report.error(where, "R7", "VERSION allowed_values must contain exactly one version")
            else:
                versions[name] = values[0]
    if len(set(versions.values())) > 1:
        report.error("modalities", "R7", "the modalities do not have the same VERSION: "
                     + ", ".join(f"{m}={v}" for m, v in sorted(versions.items())))
    for name in classes:
        if name not in in_modality:
            report.error(files[name], "R7", f"'{name}' is not in the expected_classes of any modality")


def validate(schema_dir, overview_path, spec_dir=None, images_dir=None):
    """Validate a directory of YAML schemas and return the Report."""
    report = Report()
    classes, modalities, files = load_schemas(schema_dir, report)
    if report.errors:
        return report, len(files)
    symbols = read_dimension_symbols(overview_path)
    if not symbols:
        report.warning(overview_path, "R9", "no dimension symbols found: symbols are not checked")
    check_model(classes, modalities, files, symbols,
                spec_dir or os.path.dirname(overview_path),
                images_dir or os.path.join(ROOT_DIR, "images"), report)
    return report, len(files)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors")
    parser.add_argument("--verbose", action="store_true", help="list every warning")
    parser.add_argument("--schema-dir", default=os.path.join(ROOT_DIR, "class_definitions"))
    parser.add_argument("--overview", default=os.path.join(ROOT_DIR, "specification", "overview.md"))
    args = parser.parse_args(argv)

    if not os.path.isdir(args.schema_dir):
        print(f"Directory {args.schema_dir} not found.")
        return 1
    report, n_files = validate(args.schema_dir, args.overview)
    print(f"Validated {n_files} YAML files.")
    report.print(verbose=args.verbose)

    failed = bool(report.errors) or (args.strict and bool(report.warnings))
    print(f"\n{len(report.errors)} error(s), {len(report.warnings)} warning(s).")
    if failed:
        print("❌ Validation failed.")
        return 1
    print("🎉 All schema files validated successfully!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
