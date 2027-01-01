#!/usr/bin/env python3
"""Adds the copy of the images in S3 and the checksums of the files to the description of a package.

Usage: add-image-copy.py <package folder> <checksum file>

The checksum file is the output of "sha256sum *.fits" in the folder with the images.
"""
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.parse

COPIES = "https://s3p.cloud.cyfronet.pl/hyperflow-datasets/montage/"

if len(sys.argv) != 3:
    sys.exit("Usage: add-image-copy.py <package folder> <checksum file>")
folder = pathlib.Path(os.path.abspath(sys.argv[1]))  # also "." has a name then
description = folder / "ro-crate-metadata.json"
crate = json.loads(description.read_text())
lines = re.findall(r"^([0-9a-f]{64}) [ *](.+)$", pathlib.Path(sys.argv[2]).read_text(), re.MULTILINE)
checksums = {name: checksum for checksum, name in lines}

missing = []
for entry in crate["@graph"]:
    if "File" not in entry["@type"]:
        continue
    if "localPath" in entry:  # an image
        name = entry["localPath"]
        entry["contentUrl"] = [COPIES + urllib.parse.quote(f"{folder.name}/{name}"), entry["@id"]]
        if "/dss_search?" in entry["@id"]:
            pass  # no checksum: the DSS archive writes the date of the request into each file
        elif name in checksums:
            entry["sha256"] = checksums[name]
        else:
            missing.append(f"{sys.argv[2]} has no checksum of {name}")
    elif (folder / entry["@id"]).is_file():
        entry["sha256"] = hashlib.sha256((folder / entry["@id"]).read_bytes()).hexdigest()
    else:
        missing.append(f"{folder} has no file {entry['@id']}")
if missing:
    sys.exit("\n".join(missing))
new = folder / "ro-crate-metadata.json.part"  # a failed write leaves the description as it was
new.write_text(json.dumps(crate, indent=2) + "\n")
new.replace(description)
