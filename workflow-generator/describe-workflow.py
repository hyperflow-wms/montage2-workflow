#!/usr/bin/env python3
"""
Describes the workflow in data/ as a package, in the format RO-Crate 1.3 with the profile Workflow
RO-Crate 1.1. generate-workflow calls this script with its own arguments. It reads
data/workflow.json.part and data/rc.txt, and writes data/ro-crate-metadata.json.
"""

import argparse
import datetime
import json
import os
import shlex
import sys

PROFILE = "https://w3id.org/workflowhub/workflow-ro-crate/1.1"
DSS_LICENCE = {
    "@id": "https://creativecommons.org/licenses/by-nc-sa/4.0/", "@type": "CreativeWork", "name": "CC BY-NC-SA 4.0",
    "description": "No commercial use. The archive states this licence for the DSS images at "
                   "https://archive.stsci.edu/dss/copyright.html"}
# the licence and the credit of each survey
TERMS = {
    "dss": (
        {"@id": DSS_LICENCE["@id"]},
        "The Digitized Sky Survey was produced at the Space Telescope Science Institute under U.S. Government grant "
        "NAG W-2166. The images of these surveys are based on photographic data obtained using the Oschin Schmidt "
        "Telescope on Palomar Mountain and the UK Schmidt Telescope. The plates were processed into the present "
        "compressed digital form with the permission of these institutions. The copyright holders and the further "
        "texts to include depend on the plates that the images come from. The archive lists them at "
        "https://archive.stsci.edu/dss/copyright.html and https://archive.stsci.edu/publishing/mission-acknowledgements"),
    "2mass": (
        "The page of the 2MASS archive about credit, "
        "https://irsa.ipac.caltech.edu/data/2MASS/docs/releases/allsky/doc/sec1_8b.html, names no licence and no "
        "condition on redistribution. It asks: \"Please include the following standard acknowledgment in any published "
        "material that makes use of 2MASS data products\". The acknowledgment is in creditText.",
        "This publication makes use of data products from the Two Micron All Sky Survey, which is a joint project of "
        "the University of Massachusetts and the Infrared Processing and Analysis Center/California Institute of "
        "Technology, funded by the National Aeronautics and Space Administration and the National Science Foundation."),
}

parser = argparse.ArgumentParser()
parser.add_argument("--center")
parser.add_argument("--degrees")
parser.add_argument("--pixel", default="1")
parser.add_argument("--band", action="append", dest="bands")
args = parser.parse_known_args()[0]  # montage-workflow.py has checked the arguments

with open("data/workflow.json.part") as f:
    workflow = json.load(f)
with open("data/rc.txt") as f:  # its lines are: name "address"  pool="site"
    addresses = {name.strip(): address for name, address, *_ in (line.split('"') for line in f)}

files = []
for name in sorted({workflow["signals"][i]["name"] for i in workflow["ins"]}):
    if addresses[name].startswith("file://"):  # a table or header that the generator made
        files.append({"@id": name, "@type": "File"})
    else:
        files.append({"@id": addresses[name], "@type": "File", "localPath": name})

bands = [band.split(":") for band in args.bands]
surveys = list(dict.fromkeys(band[0].lower() for band in bands))
terms = [TERMS.get(survey, [f"The workflow generator does not know the terms of the survey {survey}."] * 2)
         for survey in surveys]
licences = [licence for licence, _ in terms]

name = f"Montage workflow: {', '.join(surveys).upper()}, {args.degrees} degrees around {args.center}"
version = os.environ.get("GENERATOR_VERSION")
description = (
    f"A Montage workflow of {len(workflow['processes']):,} tasks for HyperFlow. It makes a mosaic of the sky around "
    f"{args.center} (right ascension and declination in degrees, J2000) in the bands "
    f"{', '.join(' '.join(band[:2]) for band in bands)}, {args.degrees} degrees wide, {args.pixel} arcsec per pixel. "
    "To fetch its images with hflow fetch, you need a HyperFlow version newer than 1.13.0. "
    "Made with hyperflowwms/montage2-generator" + (f":{version}" if version else " (version not known)")
    + f" and the command: generate-workflow {shlex.join(sys.argv[1:])}")

graph = [
    {"@id": "ro-crate-metadata.json", "@type": "CreativeWork", "about": {"@id": "./"},
     "conformsTo": {"@id": "https://w3id.org/ro/crate/1.3"}},
    {"@id": "./", "@type": "Dataset", "name": name, "description": description,
     "datePublished": datetime.date.today().isoformat(),
     "license": licences if len(licences) > 1 else licences[0], "creditText": "\n".join(credit for _, credit in terms),
     "conformsTo": [{"@id": PROFILE}], "mainEntity": {"@id": "workflow.json"},
     "hasPart": [{"@id": "workflow.json"}] + [{"@id": file["@id"]} for file in files]},
    {"@id": "workflow.json", "@type": ["File", "SoftwareSourceCode", "ComputationalWorkflow"], "name": name,
     "encodingFormat": "application/json", "programmingLanguage": {"@id": "#hyperflow"},
     "runtimePlatform": "hyperflowwms/montage-worker:6.0-latest"},
    # RO-Crate requires a version; this one has run workflows of this generator
    {"@id": "#hyperflow", "@type": "ComputerLanguage", "name": "HyperFlow", "version": "1.12.0",
     "url": "https://github.com/hyperflow-wms/hyperflow"},
    {"@id": PROFILE, "@type": ["CreativeWork", "Profile"], "name": "Workflow RO-Crate", "version": "1.1"},
]
if "dss" in surveys:
    graph.append(DSS_LICENCE)

with open("data/ro-crate-metadata.json", "w") as f:
    json.dump({"@context": "https://w3id.org/ro/crate/1.3/context", "@graph": graph + files}, f, indent=2)
    f.write("\n")
