# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "pydantic",
#   "pyyaml",
#   "jinja2",
#   "mkdocs-material",
# ]
# ///

"""
Generate Documentation for ONDE Format using YAML Single Source of Truth.
This script uses Pydantic for validation, Jinja2 for templating, and MkDocs for rendering.
"""
import os
import sys
import yaml
import glob
import shutil
import subprocess
import generate_csv

try:
    from pydantic import BaseModel, ValidationError
    from jinja2 import Template
except ImportError:
    print("Missing required packages. Please install them using your system's package manager or within a virtual environment.")
    print("Example: pip install pydantic jinja2 mkdocs mkdocs-material")
    sys.exit(1)

from typing import Dict, List, Optional, Any

# ==========================================
# PYDANTIC SCHEMA DEFINITIONS
# ==========================================

from schema_classes import OndeClass, OndeModality, OndeField
import re

def get_ref_targets(hdf5_type):
    if not hdf5_type: return []
    return re.findall(r'H5T_STD_REF_OBJ<([^>]+)>', hdf5_type)

# ==========================================
# JINJA2 TEMPLATES
# ==========================================

CLASS_TEMPLATE = """\
# {{ cls.onde_class }}

{% if mermaid_graph %}
```mermaid
classDiagram
{{ mermaid_graph }}
```
{% endif %}

{{ cls.description }}

{% if cls.fields or all_fields %}
## Fields

<div class="field-list" markdown="1">
{% for name, f in fields_meta %}
{% set summary_content %}
<div class="field-summary-header" markdown="span">
  <strong class="field-name" id="{{ cls.onde_class | lower }}-{{ name | lower | replace(' ', '-') }}"><code>{{ name }}</code></strong>
  <span class="field-type" markdown="span">{{ f.html_type }}</span>
  {% if f.req_str == 'Yes' %}<span class="req-badge req-yes">Required</span>{% elif f.req_str == 'With accessory' %}<span class="req-badge req-cond">Required with accessory</span>{% else %}<span class="req-badge req-no">Optional</span>{% endif %}
  {% if f.is_inherited %}
    <span class="inherited-badge" markdown="span">Inherited from [{{ f.source }}]({{ f.source | lower }}.md)</span>
  {% elif f.is_accessory %}
    <span class="accessory-badge" markdown="span">From {{ 'optional' if f.accessory_optional else 'required' }} accessory class [{{ f.source }}]({{ f.source | lower }}.md)</span>
  {% endif %}
</div>
{% if f.short_desc %}
<div class="field-summary-desc" markdown="span">{{ f.short_desc }}</div>
{% endif %}
<table class="field-meta-table">
  <tbody>
    <tr><td>Storage:</td><td><span markdown="span">{{ f.storage }}</span></td></tr>
    {% if f.dimensions %}<tr><td>Dimensions:</td><td><code>{{ f.dimensions | e }}</code></td></tr>{% endif %}
    {% if f.allowed %}<tr><td>Allowed:</td><td><code>{{ f.allowed | e }}</code></td></tr>{% endif %}
    {% if f.required_values %}<tr><td>Required values:</td><td><code>{{ f.required_values | e }}</code></td></tr>{% endif %}
    {% if f.min_value %}<tr><td>Min:</td><td><code>{{ f.min_value | e }}</code></td></tr>{% endif %}
    {% if f.max_value %}<tr><td>Max:</td><td><code>{{ f.max_value | e }}</code></td></tr>{% endif %}
  </tbody>
</table>
{% endset %}

{% if f.description %}
<details class="field-details{% if f.is_inherited %} inherited-field{% elif f.is_accessory %} accessory-field{% endif %}" markdown="1">
<summary markdown="1">
{{ summary_content }}
</summary>
<div class="field-content" markdown="1">
{{ f.description }}
</div>
</details>
{% else %}
<details class="field-details empty-details{% if f.is_inherited %} inherited-field{% elif f.is_accessory %} accessory-field{% endif %}" markdown="1">
<summary onclick="event.preventDefault();" style="cursor: default;" tabindex="-1" markdown="1">
{{ summary_content }}
</summary>
</details>
{% endif %}
{% endfor %}
</div>
{% endif %}
"""
MODALITY_TEMPLATE = """\
# {{ mod.modality }}

{{ mod.description }}

{% if fields_meta %}
## Top-Level Fields

<div class="field-list" markdown="1">
{% for name, f in fields_meta %}
{% set summary_content %}
<div class="field-summary-header" markdown="span">
  <strong class="field-name" id="{{ mod.modality | lower }}-{{ name | lower | replace(' ', '-') }}"><code>{{ name }}</code></strong>
  <span class="field-type" markdown="span">{{ f.html_type }}</span>
  {% if f.req_str == 'Yes' %}<span class="req-badge req-yes">Required</span>{% else %}<span class="req-badge req-no">Optional</span>{% endif %}
</div>
{% if f.short_desc %}
<div class="field-summary-desc" markdown="span">{{ f.short_desc }}</div>
{% endif %}
<table class="field-meta-table">
  <tbody>
    <tr><td>Storage:</td><td><span markdown="span">{{ f.storage }}</span></td></tr>
    {% if f.dimensions %}<tr><td>Dimensions:</td><td><code>{{ f.dimensions | e }}</code></td></tr>{% endif %}
    {% if f.allowed %}<tr><td>Allowed:</td><td><code>{{ f.allowed | e }}</code></td></tr>{% endif %}
    {% if f.required_values %}<tr><td>Required values:</td><td><code>{{ f.required_values | e }}</code></td></tr>{% endif %}
    {% if f.min_value %}<tr><td>Min:</td><td><code>{{ f.min_value | e }}</code></td></tr>{% endif %}
    {% if f.max_value %}<tr><td>Max:</td><td><code>{{ f.max_value | e }}</code></td></tr>{% endif %}
  </tbody>
</table>
{% endset %}

{% if f.description %}
<details class="field-details" markdown="1">
<summary markdown="1">
{{ summary_content }}
</summary>
<div class="field-content" markdown="1">
{{ f.description }}
</div>
</details>
{% else %}
<details class="field-details empty-details" markdown="1">
<summary onclick="event.preventDefault();" style="cursor: default;" tabindex="-1" markdown="1">
{{ summary_content }}
</summary>
</details>
{% endif %}
{% endfor %}
</div>
{% endif %}

{% if mod.expected_classes %}
## Classes of Relevance

The following classes are allowed in this modality in order:

{% for c_name, c_link in expected_classes_links -%}
{% if c_link %}- [{{ c_name }}]({{ c_link }}){% else %}- {{ c_name }}{% endif %}
{% endfor %}
{% endif %}
"""


MKDOCS_YML = """\
site_name: ONDE Format Specification
use_directory_urls: false
theme:
  name: material
  features:
    - navigation.indexes
markdown_extensions:
  - attr_list
  - md_in_html
  - pymdownx.arithmatex:
      generic: true
  - pymdownx.superfences:
      custom_fences:
        - name: mermaid
          class: mermaid
          format: !!python/name:pymdownx.superfences.fence_code_format
  - footnotes
extra_javascript:
  - javascripts/mathjax.js
  - https://unpkg.com/mathjax@3/es5/tex-mml-chtml.js
extra_css:
  - stylesheets/extra.css
nav:
  - Overview: index.md
  - Data Model: data_model.md
{{ nav_yaml }}
"""

def main():
    input_dir = 'class_definitions'
    output_dir = 'build/docs'
    
    docs_dir = os.path.join(output_dir, 'docs')
    os.makedirs(docs_dir, exist_ok=True)
    
    # Generate CSV to the root of the site
    csv_output = os.path.join(docs_dir, 'ONDE_fields.csv')
    generate_csv.generate_csv(csv_output)
    
    # Enable Math rendering via MathJax
    js_dir = os.path.join(docs_dir, 'javascripts')
    os.makedirs(js_dir, exist_ok=True)
    with open(os.path.join(js_dir, 'mathjax.js'), 'w') as f:
        f.write('''window.MathJax = {
  tex: {
    inlineMath: [["\\\\(", "\\\\)"]],
    displayMath: [["\\\\[", "\\\\]"]],
    processEscapes: true,
    processEnvironments: true
  },
  options: {
    ignoreHtmlClass: ".*|",
    processHtmlClass: "arithmatex"
  }
};''')

    # Add robots.txt to prevent indexing of PR previews
    with open(os.path.join(docs_dir, 'robots.txt'), 'w') as f:
        f.write("User-agent: *\nDisallow: /pr-preview/\n")

    # Custom CSS for tighter tables
    css_dir = os.path.join(docs_dir, 'stylesheets')
    os.makedirs(css_dir, exist_ok=True)
    with open(os.path.join(css_dir, 'extra.css'), 'w') as f:
        f.write('''
@media screen and (min-width: 76.25em) {
    :root {
        --md-sidebar-width: 24rem;
    }
}

.md-sidebar--primary .md-nav__link,
.md-sidebar--primary .md-nav__title {
    white-space: normal;
    word-break: break-word;
    text-overflow: clip;
    line-height: 1.3;
}

.inherited-field > summary, .inherited-field > .field-summary-empty {
    background-color: var(--md-default-bg-color--light);
    opacity: 0.85;
}
.inherited-badge {
    font-size: 0.7em;
    padding: 0.2em 0.6em;
    background-color: var(--md-typeset-a-color);
    color: var(--md-default-bg-color);
    border-radius: 1em;
    margin-left: 0.5em;
    font-weight: normal;
}
.inherited-badge a {
    color: inherit;
    text-decoration: underline;
}

.accessory-field > summary, .accessory-field > .field-summary-empty {
    background-color: var(--md-code-bg-color);
    opacity: 0.95;
}
.accessory-badge {
    font-size: 0.7em;
    padding: 0.2em 0.6em;
    background-color: var(--md-accent-fg-color, #ff9800);
    color: var(--md-default-bg-color);
    border-radius: 1em;
    margin-left: 0.5em;
    font-weight: normal;
}
.accessory-badge a {
    color: inherit;
    text-decoration: underline;
}

details.field-details {
    display: block;
    border: 1px solid var(--md-default-fg-color--lightest, rgba(0,0,0,0.12));
    border-radius: 0.2rem;
    margin-top: 0.5rem;
    margin-bottom: 0.5rem;
    background-color: var(--md-default-bg-color);
    box-shadow: 0 2px 2px rgba(0,0,0,0.05);
}
details.field-details > summary {
    display: block !important;
    padding: 0.8rem 1rem;
    cursor: pointer;
    list-style: none;
    position: relative;
    padding-left: 2.5rem;
    background-color: var(--md-code-bg-color);
}
details.field-details > summary::-webkit-details-marker,
details.field-details > summary::marker {
    display: none;
}
details.field-details > summary::before {
    content: "";
    position: absolute;
    left: 1rem;
    top: 1.2rem;
    width: 6px;
    height: 6px;
    border-right: 2px solid var(--md-default-fg-color--light);
    border-bottom: 2px solid var(--md-default-fg-color--light);
    transform: rotate(-45deg);
    transition: transform 0.2s ease-in-out;
}
details.field-details[open] > summary::before {
    transform: rotate(45deg);
    top: 1rem;
}
details.empty-details > summary::after {
    display: none !important;
}
details.field-details > summary:hover {
    background-color: rgba(128, 128, 128, 0.05);
}
details.field-details > summary .field-summary-header {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.75rem;
    margin-bottom: 0.3rem;
}
details.field-details > summary .field-summary-header .field-name code {
    font-size: 1.05em;
    color: var(--md-default-fg-color);
    font-family: var(--md-text-font-family, inherit);
    background: transparent;
    padding: 0;
    font-weight: 700;
}
details.field-details > summary .field-summary-header .field-type {
    font-family: var(--md-code-font-family);
    font-size: 0.7em;
    font-weight: 600;
    background-color: var(--md-primary-fg-color--lightest, rgba(64, 81, 181, 0.1));
    color: var(--md-primary-fg-color);
    padding: 0.15rem 0.5rem;
    border-radius: 12px;
    border: 1px solid var(--md-primary-fg-color--light, rgba(64, 81, 181, 0.2));
}
details.field-details > summary .field-summary-header .field-type a {
    color: inherit;
    text-decoration: underline;
}
details.field-details > summary .field-summary-header .field-type code {
    background: transparent;
    padding: 0;
    color: inherit;
    box-shadow: none;
}
details.field-details > summary .field-summary-header .req-badge {
    font-size: 0.7em;
    font-weight: 700;
    padding: 0.15rem 0.5rem;
    border-radius: 12px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}
details.field-details > summary .field-summary-header .req-yes {
    background-color: rgba(220, 53, 69, 0.1);
    color: #d32f2f;
    border: 1px solid rgba(220, 53, 69, 0.2);
}
details.field-details > summary .field-summary-header .req-cond {
    background-color: rgba(255, 152, 0, 0.1);
    color: #bf360c;
    border: 1px solid rgba(255, 152, 0, 0.3);
}
details.field-details > summary .field-summary-header .req-no {
    background-color: rgba(108, 117, 125, 0.1);
    color: #6c757d;
    border: 1px solid rgba(108, 117, 125, 0.2);
}
details.field-details > summary .field-summary-desc {
    font-size: 0.95em;
    color: var(--md-default-fg-color);
    margin-bottom: 0.4rem;
    line-height: 1.4;
    font-weight: normal;
}
details.field-details > summary .field-meta-table {
    display: table !important;
    table-layout: auto !important;
    font-size: 0.85em;
    color: var(--md-default-fg-color--light);
    margin-top: 0.4rem;
    border-collapse: collapse;
    width: 100%;
    background: transparent;
    box-shadow: none;
    font-weight: normal;
}
details.field-details > summary .field-meta-table td {
    display: table-cell !important;
    padding: 0 0.75rem 0 0 !important;
    line-height: 1.2;
    border: none;
    vertical-align: top;
    background: transparent;
}
details.field-details > summary .field-meta-table td:nth-child(2) {
    width: 99%;
}
details.field-details > summary .field-meta-table tr:hover td {
    background: transparent;
}
details.field-details > summary .field-meta-table td:first-child {
    font-weight: 600;
    white-space: nowrap;
    width: 1%;
    color: var(--md-default-fg-color);
}
details.field-details > summary .field-meta-table code {
    font-size: 0.9em;
}
details.field-details[open] > summary {
    border-bottom: 1px solid var(--md-default-fg-color--lightest, rgba(0,0,0,0.12));
}
.field-details .field-content {
    padding: 1rem;
}
.field-details .field-content hr {
    margin: 1rem 0;
}
''')
    # Fix the src_images path since it's one level up (ONDE-format/images)
    src_images = os.path.normpath(os.path.join(input_dir, '..', 'images'))
    dest_images = os.path.join(docs_dir, 'images')
    if os.path.exists(src_images):
        if os.path.exists(dest_images):
            shutil.rmtree(dest_images)
        shutil.copytree(src_images, dest_images)
    
    files = sorted(glob.glob(os.path.join(input_dir, '*.yaml')))
    
    parsed_classes = {}
    parsed_modalities = {}
    children_map = {}
    
    print("Parsing and validating YAML files with Pydantic...")
    for filepath in files:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)
            
        try:
            if 'modality' in data:
                validated_data = OndeModality(**data)
                parsed_modalities[validated_data.modality] = validated_data
            else:
                validated_data = OndeClass(**data)
                cls_name = validated_data.onde_class
                parsed_classes[cls_name] = validated_data
                
                for parent in validated_data.inherits:
                    children_map.setdefault(parent, []).append(cls_name)
        except ValidationError as e:
            print(f"Validation error in {filepath}:\n{e}")
            sys.exit(1)
            
    # Inject TYPE fields dynamically
    def get_inheritance_chain(c_name, visited=None):
        if visited is None: visited = set()
        if c_name in visited or c_name not in parsed_classes: return [c_name]
        visited.add(c_name)
        chain = []
        parents = parsed_classes[c_name].inherits
        if parents:
            chain.extend(get_inheritance_chain(parents[0], visited))
        chain.append(c_name)
        return chain
        
    def get_relative_md_link(from_cls, to_cls):
        from_chain = get_inheritance_chain(from_cls) if from_cls else []
        to_chain = get_inheritance_chain(to_cls) if to_cls else []
        ups = "../" * len(from_chain)
        down = "/".join(c.lower() for c in to_chain) + "/index.md" if to_chain else "index.md"
        return ups + down

    def get_relative_html_link(from_cls, to_cls):
        from_chain = get_inheritance_chain(from_cls) if from_cls else []
        to_chain = get_inheritance_chain(to_cls) if to_cls else []
        ups = "../" * len(from_chain)
        down = "/".join(c.lower() for c in to_chain) + "/index.html" if to_chain else "index.html"
        return ups + down

    for cls_name, cls_obj in sorted(parsed_classes.items()):
        if cls_name == 'ONDE_UT': continue
        chain = get_inheritance_chain(cls_name)
        allowed_str = '["' + '", "'.join(chain) + '"]'
        dim_str = f'[{len(chain)}]' if len(chain) > 1 else '1'
        
        type_field = OndeField(
            full_name="ONDE:TYPE",
            required=True,
            storage="attribute",
            hdf5_type="H5T_STRING",
            short_description="Specifies the ONDE class and its inheritance hierarchy.",
            description="The `ONDE:TYPE` attribute dictates the semantic meaning of the HDF5 group. It contains a 1D array of strings that traces the class inheritance from the root class down to this specific class.",
            dimensions=dim_str,
            allowed_values=allowed_str
        )
        # Prepend TYPE field
        new_fields = {'TYPE': type_field}
        new_fields.update(cls_obj.fields)
        cls_obj.fields = new_fields
            
    print("Building relationships and generating Markdown...")
    class_names = list(parsed_classes.keys())
    class_names.sort()
    
    template = Template(CLASS_TEMPLATE)
    
    for cls_name, cls_obj in sorted(parsed_classes.items()):
        parents = cls_obj.inherits
        children = children_map.get(cls_name, [])
        
        # Build local mermaid graph
        mermaid_lines = []
        unique_classes = set([cls_name])
        
        for parent in parents:
            mermaid_lines.append(f"  {parent} <|-- {cls_name}")
            unique_classes.add(parent)
            
        for child in children:
            mermaid_lines.append(f"  {cls_name} <|-- {child}")
            unique_classes.add(child)
            
        for fname, field in cls_obj.fields.items():
            refs = get_ref_targets(field.hdf5_type)
            for ref in refs:
                if ref in parsed_classes:
                    mermaid_lines.append(f"  {cls_name} o-- {ref} : {fname}")
                    unique_classes.add(ref)
                
        # Add outgoing accessories
        for acc in cls_obj.accessories:
            mermaid_lines.append(f"  {cls_name} ..|> {acc} : accessory")
            unique_classes.add(acc)
                
        # Find incoming references
        for other_name, other_obj in sorted(parsed_classes.items()):
            if other_name == cls_name: continue
            for fname, field in other_obj.fields.items():
                if cls_name in get_ref_targets(field.hdf5_type):
                    mermaid_lines.append(f"  {other_name} o-- {cls_name} : {fname}")
                    unique_classes.add(other_name)
            
            # Find incoming accessories
            if cls_name in other_obj.accessories:
                mermaid_lines.append(f"  {other_name} ..|> {cls_name} : accessory")
                unique_classes.add(other_name)
                    
        if not mermaid_lines:
            mermaid_lines.append(f"  {cls_name}")
                
        for c in sorted(unique_classes):
            mermaid_lines.append(f'  click {c} href "{get_relative_html_link(cls_name, c)}"')
            
        mermaid_lines.append(f'  style {cls_name} stroke:#3f51b5,stroke-width:3px')
            
        mermaid_graph = "\n".join(mermaid_lines)
        
        # Prepare template variables
        def get_all_fields(c_name, visited=None, branch_type=None, acc_required=None):
            if visited is None: visited = set()
            if c_name in visited or c_name not in parsed_classes: return {}
            visited.add(c_name)
            
            c_obj = parsed_classes[c_name]
            all_f = {}
            
            for parent in getattr(c_obj, 'inherits', []):
                for k, v in get_all_fields(parent, visited, branch_type or 'inherited', acc_required).items():
                    all_f[k] = v
                    
            for acc, acc_obj in getattr(c_obj, 'accessories', {}).items():
                # An accessory of an optional accessory class is itself optional
                required = acc_obj.required and acc_required is not False
                for k, v in get_all_fields(acc, visited, 'accessory', required).items():
                    all_f[k] = v
                    
            for k, v in c_obj.fields.items():
                all_f[k] = {'field': v, 'source': c_name, 'branch_type': branch_type, 'acc_required': acc_required}
                
            return all_f

        all_fields = get_all_fields(cls_name)
        fields_meta = []
        for fname, f_data in sorted(all_fields.items()):
            f = f_data['field']
            source = f_data['source']
            b_type = f_data['branch_type']
            
            is_inherited = (source != cls_name and b_type == 'inherited')
            is_accessory = (source != cls_name and b_type == 'accessory')
            accessory_optional = is_accessory and not f_data['acc_required']

            # A required field of an optional accessory class is only required when that class is used
            if f.required and accessory_optional:
                req_str = 'With accessory'
            else:
                req_str = 'Yes' if f.required else 'No'

            # Build short desc
            short_desc = f.short_description or ""
            if not short_desc:
                full_desc = f.description or ""
                short_desc = full_desc.split('.')[0] + '.' if '.' in full_desc else full_desc
                if short_desc == '.': short_desc = ''
            short_desc = short_desc.replace('|', '\\|').replace('\n', '<br>')
            
            # HTML type with hyperlink if ref target exists
            html_type = f.hdf5_type.replace('<', '&lt;').replace('>', '&gt;')
            ref_targets = get_ref_targets(f.hdf5_type)
            for ref_target in ref_targets:
                if ref_target in parsed_classes:
                    target_md = get_relative_md_link(cls_name, ref_target)
                    html_type = html_type.replace(f"&lt;{ref_target}&gt;", f"&lt;[{ref_target}]({target_md})&gt;")
                    
            allowed = (f.allowed_values or '')
            
            dims = (f.dimensions or '')
            
            min_val = f.min_value or ''
            max_val = f.max_value or ''
            
            meta = {
                'full_name': f.full_name,
                'req_str': req_str,
                'storage': f.storage or '',
                'html_type': html_type,
                'dimensions': dims,
                'allowed': allowed,
                'required_values': f.required_values or '',
                'min_value': min_val,
                'max_value': max_val,
                'short_desc': short_desc,
                'description': f.description,
                'is_inherited': is_inherited,
                'is_accessory': is_accessory,
                'accessory_optional': accessory_optional,
                'source': source
            }
            fields_meta.append((fname, meta))
            
        md_content = template.render(
            cls=cls_obj,
            mermaid_graph=mermaid_graph,
            fields_meta=fields_meta,
            all_fields=all_fields
        )
        
        # Rewrite hardcoded markdown links
        import re
        def link_replacer(m):
            link_text = m.group(1)
            target = m.group(2)
            target_file = target.split('#')[0]
            anchor = '#' + target.split('#')[1] if '#' in target else ''
            
            if target_file == 'index.md':
                return f"[{link_text}]({get_relative_md_link(cls_name, None)}{anchor})"
                
            target_class = target_file.replace('.md', '').upper()
            if target_class in parsed_classes:
                return f"[{link_text}]({get_relative_md_link(cls_name, target_class)}{anchor})"
            return m.group(0)
            
        md_content = re.sub(r'\[(.*?)\]\(([a-zA-Z0-9_]+\.md(?:#[a-zA-Z0-9_-]+)?)\)', link_replacer, md_content)
        
        # Images need to go up to the root docs dir first
        ups = "../" * len(get_inheritance_chain(cls_name))
        md_content = md_content.replace('../images/', f'{ups}images/')
        
        out_rel_filepath = get_relative_md_link(None, cls_name)
        out_filepath = os.path.join(docs_dir, out_rel_filepath)
        os.makedirs(os.path.dirname(out_filepath), exist_ok=True)
        with open(out_filepath, 'w', encoding='utf-8') as f:
            f.write(md_content)
            
    # Copy overview.md to docs/index.md
    overview_src = 'specification/overview.md'
    if os.path.isfile(overview_src):
        # Generate master diagram, restricted to the classes of a modality when one is given
        def build_master_mermaid(allowed=None):
            master_lines = []
            unique_classes = set()
            for cls_name, cls_obj in sorted(parsed_classes.items()):
                if allowed is not None and cls_name not in allowed: continue
                unique_classes.add(cls_name)
                for parent in cls_obj.inherits:
                    if allowed is not None and parent not in allowed: continue
                    master_lines.append(f"  {parent} <|-- {cls_name}")
                    unique_classes.add(parent)
                for fname, field in cls_obj.fields.items():
                    refs = get_ref_targets(field.hdf5_type)
                    for ref in refs:
                        if ref in parsed_classes and (allowed is None or ref in allowed):
                            master_lines.append(f"  {cls_name} o-- {ref} : {fname}")
                            unique_classes.add(ref)

            for c in sorted(unique_classes):
                master_lines.append(f'  click {c} href "{get_relative_html_link(None, c)}"')

            return "classDiagram\n" + "\n".join(master_lines)

        def replace_diagram_marker(match):
            mod_name = match.group(1)
            if mod_name is None:
                return f"```mermaid\n{build_master_mermaid()}\n```"
            if mod_name not in parsed_modalities:
                print(f"Warning: unknown modality '{mod_name}' in AUTO_GENERATED_DATA_MODEL marker")
                return match.group(0)
            # Accessory classes are not shown in the diagram
            accessory_names = {a for c in parsed_classes.values() for a in c.accessories}
            allowed = set(parsed_modalities[mod_name].expected_classes) - accessory_names
            return f"```mermaid\n{build_master_mermaid(allowed)}\n```"

        with open(overview_src, 'r', encoding='utf-8') as f:
            overview_content = f.read()

        overview_content = overview_content.replace('../images/', 'images/')
        overview_content = overview_content.replace('\\<p\\>', '(p)').replace('\\<m\\>', '(m)').replace('\\<k\\>', '(k)').replace('\\<g\\>', '(g)')

        # <!-- AUTO_GENERATED_DATA_MODEL --> : all classes ; <!-- AUTO_GENERATED_DATA_MODEL:ONDE_XX --> : classes of modality ONDE_XX
        overview_content = re.sub(r'<!-- AUTO_GENERATED_DATA_MODEL(?::(\w+))? -->', replace_diagram_marker, overview_content)
        
        with open(os.path.join(docs_dir, 'index.md'), 'w', encoding='utf-8') as f:
            f.write(overview_content)
            
    # Copy data_model.md
    data_model_src = 'specification/data_model.md'
    if os.path.isfile(data_model_src):
        with open(data_model_src, 'r', encoding='utf-8') as f:
            dm_content = f.read()
        # overview.md is published as the site index
        dm_content = dm_content.replace('(overview.md)', '(index.md)')
        with open(os.path.join(docs_dir, 'data_model.md'), 'w', encoding='utf-8') as f:
            f.write(dm_content)
            
    # Calculate all incoming relationships to find true roots
    has_incoming = {c: False for c in parsed_classes}
    for c in parsed_classes:
        for parent in parsed_classes[c].inherits:
            has_incoming[c] = True
            

    root_classes = [c for c in parsed_classes if not has_incoming[c]]
    root_classes.sort()

    def build_nav(class_name, indent=2, visited=None):
        if visited is None: visited = set()
        if class_name in visited: return []
        visited.add(class_name)
        
        lines = []
        children = sorted(list(set(children_map.get(class_name, []))))
        md_relpath = get_relative_md_link(None, class_name)
        
        if not children:
            lines.append(f"{' '*indent}- {class_name}: {md_relpath}")
        else:
            lines.append(f"{' '*indent}- {class_name}:")
            lines.append(f"{' '*(indent+4)}- {md_relpath}")
            for child in children:
                lines.extend(build_nav(child, indent+4, set(visited)))
        return lines

    nav_lines = []
    
    if parsed_modalities:
        impl_dir = os.path.join(docs_dir, 'implementations')
        os.makedirs(impl_dir, exist_ok=True)
        
        with open(os.path.join(impl_dir, 'index.md'), 'w', encoding='utf-8') as f:
            f.write("# Implementations\n\nThis section contains documentation for specific implementations or modalities of the ONDE format.\n")
            
        nav_lines.append("  - Implementations:")
        nav_lines.append("    - implementations/index.md")
        
        for mod_name, mod_obj in sorted(parsed_modalities.items()):
            mod_filename = f"{mod_name.lower()}.md"
            with open(os.path.join(impl_dir, mod_filename), 'w', encoding='utf-8') as f:
                fields_meta = []
                for fname, field in sorted(mod_obj.fields.items()):
                    html_type = field.hdf5_type.replace('<', '&lt;').replace('>', '&gt;')
                    ref_targets = get_ref_targets(field.hdf5_type)
                    for ref_target in ref_targets:
                        if ref_target in parsed_classes:
                            target_chain = get_inheritance_chain(ref_target)
                            target_md = "../" + "/".join(c.lower() for c in target_chain) + "/index.md" if target_chain else ""
                            if target_md:
                                html_type = html_type.replace(f"&lt;{ref_target}&gt;", f"&lt;[{ref_target}]({target_md})&gt;")
                                
                    short_desc = field.short_description or ""
                    if not short_desc:
                        full_desc = field.description or ""
                        short_desc = full_desc.split('.')[0] + '.' if '.' in full_desc else full_desc
                        if short_desc == '.': short_desc = ''
                    short_desc = short_desc.replace('|', '\\|').replace('\n', '<br>')
                    
                    meta = {
                        'full_name': field.full_name,
                        'req_str': 'Yes' if field.required else 'No',
                        'storage': field.storage or '',
                        'html_type': html_type,
                        'dimensions': field.dimensions or '',
                        'allowed': field.allowed_values or '',
                        'required_values': field.required_values or '',
                        'min_value': field.min_value or '',
                        'max_value': field.max_value or '',
                        'short_desc': short_desc,
                        'description': field.description,
                        'is_inherited': False,
                        'is_accessory': False,
                        'source': mod_name
                    }
                    fields_meta.append((fname, meta))
                    
                expected_classes_links = []
                for c_name in mod_obj.expected_classes:
                    to_chain = get_inheritance_chain(c_name)
                    link = "../" + "/".join(c.lower() for c in to_chain) + "/index.md" if to_chain else ""
                    expected_classes_links.append((c_name, link))
                    
                md_content = Template(MODALITY_TEMPLATE).render(
                    mod=mod_obj,
                    fields_meta=fields_meta,
                    expected_classes_links=expected_classes_links
                )
                f.write(md_content)
            nav_lines.append(f"    - {mod_name}: implementations/{mod_filename}")

    for rc in root_classes:
        nav_lines.extend(build_nav(rc, 2))
        
    nav_yaml_str = "\n".join(nav_lines)

    # Write mkdocs.yml
    mkdocs_yaml_path = os.path.join(output_dir, 'mkdocs.yml')
    with open(mkdocs_yaml_path, 'w', encoding='utf-8') as f:
        f.write(Template(MKDOCS_YML).render(nav_yaml=nav_yaml_str))
        
    print("Running mkdocs build...")
    # Need to run mkdocs inside the output directory
    subprocess.check_call([sys.executable, "-m", "mkdocs", "build"], cwd=output_dir)
    
    print(f"Documentation successfully generated using MkDocs at {os.path.join(output_dir, 'site', 'index.html')}")

if __name__ == '__main__':
    main()
