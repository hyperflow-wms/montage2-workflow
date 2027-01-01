"""Tests of the description of a workflow package: of describe-workflow.py, which
writes it, and of scripts/add-image-copy.py, without network and without Montage.

Run from the repository's top: python3 -m unittest discover -s tests
"""

import datetime
import hashlib
import json
import os
import pathlib
import resource
import subprocess
import sys
import tempfile
import unittest

REPOSITORY = pathlib.Path(__file__).resolve().parent.parent

# images of three surveys, with their addresses
IMAGES = {
    "2mass-atlas-000316s-j1130221.fits":
        "https://irsa.ipac.caltech.edu/ibe/data/twomass/allsky/allsky/000316s/s113/image/ji1130221.fits.gz",
    "2mass-atlas-000316s-j1130233.fits":
        "https://irsa.ipac.caltech.edu/ibe/data/twomass/allsky/allsky/000316s/s113/image/ji1130233.fits.gz",
    "poss2ukstu_blue_001_001.fits":
        "http://archive.stsci.edu/cgi-bin/dss_search?v=poss2ukstu_blue&r=57.582691&d=23.186065&e=J2000"
        "&w=42.60&h=42.60&f=fits&c=gz",
    "frame-r-000752-1-0373.fits": "https://data.sdss.org/sas/dr12/frame-r-000752-1-0373.fits.bz2",
}
TABLES = ["1-projected.tbl", "1-stat.tbl", "region.hdr"]
DSS_LICENCE = "https://creativecommons.org/licenses/by-nc-sa/4.0/"


class PackageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name).resolve()
        self.data = self.folder / "data"
        self.data.mkdir()

    def describe(self, *bands, version=None):
        """Describe a workflow of 1200 tasks that reads TABLES and IMAGES, and return the entries of the description."""
        names = [*TABLES, *IMAGES]
        signals = [{"name": name} for name in ["p1.fits", *names, "1-mosaic.fits"]]
        workflow = {
            "processes": [{}] * 1200,
            "signals": signals,
            # the last table twice
            "ins": [*range(1, len(names) + 1), len(TABLES)],
            "outs": [len(names) + 1],
        }
        (self.data / "workflow.json.part").write_text(json.dumps(workflow))
        # rc.txt also lists tables that the workflow does not read
        addresses = {name: f"file://{self.data}/{name}" for name in ["1-images.tbl", *TABLES]}
        (self.data / "rc.txt").write_text("".join(
            f'{name} "{address}"  pool="site"\n' for name, address in {**addresses, **IMAGES}.items()))
        env = {name: value for name, value in os.environ.items() if name != "GENERATOR_VERSION"}
        if version is not None:
            env["GENERATOR_VERSION"] = version

        options = ["--center", "246.8 -24.5", "--degrees", "0.1", "--tc-target", "regular"]
        for band in bands or ["2mass:j:red"]:
            options += ["--band", band]
        self.run_script("workflow-generator/describe-workflow.py", *options, env=env)
        return self.entries()

    def run_script(self, script, *arguments, status=0, **options):
        result = subprocess.run([sys.executable, str(REPOSITORY / script), *map(str, arguments)], cwd=self.folder,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60, **options)
        self.assertEqual(result.returncode, status, result.stdout)
        return result.stdout

    def entries(self):
        """Return the entries of the description by their @id, which must be unique."""
        graph = json.loads((self.data / "ro-crate-metadata.json").read_text())["@graph"]
        entries = {entry["@id"]: entry for entry in graph}
        self.assertEqual(len(entries), len(graph))
        return entries


class DescribeWorkflowTest(PackageTest):
    def test_lists_workflow_json_and_each_input_once(self):
        entries = self.describe()

        files = {id: entry for id, entry in entries.items() if "File" in entry["@type"]}
        del files["workflow.json"]
        self.assertEqual(files, {
            **{name: {"@id": name, "@type": "File"} for name in TABLES},
            **{address: {"@id": address, "@type": "File", "localPath": name} for name, address in IMAGES.items()}})
        self.assertCountEqual(entries["./"]["hasPart"], [{"@id": id} for id in ["workflow.json", *files]])

    def test_names_no_path_of_this_machine(self):
        self.describe()

        text = (self.data / "ro-crate-metadata.json").read_text()
        self.assertNotIn("file:", text)
        self.assertNotIn(str(self.folder), text)

    def test_describes_the_workflow(self):
        before = datetime.date.today().isoformat()
        entries = self.describe("2mass:j:red", "2mass:h:green")
        after = datetime.date.today().isoformat()

        metadata, root = entries["ro-crate-metadata.json"], entries["./"]
        self.assertEqual(metadata["about"], {"@id": "./"})
        self.assertEqual(metadata["conformsTo"], {"@id": "https://w3id.org/ro/crate/1.3"})
        self.assertEqual(root["conformsTo"], [{"@id": "https://w3id.org/workflowhub/workflow-ro-crate/1.1"}])
        self.assertEqual(root["mainEntity"], {"@id": "workflow.json"})
        self.assertIn(root["datePublished"], [before, after])
        self.assertNotIn("identifier", root)
        for text in ("1,200 tasks", "around 246.8 -24.5 ", "bands 2mass j, 2mass h,", "0.1 degrees", "1 arcsec",
                     "a HyperFlow version newer than 1.13.0"):
            self.assertIn(text, root["description"])
        self.assertTrue(root["description"].endswith(
            " generate-workflow --center '246.8 -24.5' --degrees 0.1 --tc-target regular"
            " --band 2mass:j:red --band 2mass:h:green"), root["description"])
        workflow = entries["workflow.json"]
        self.assertEqual(workflow["@type"], ["File", "SoftwareSourceCode", "ComputationalWorkflow"])
        self.assertEqual(workflow["runtimePlatform"], "hyperflowwms/montage-worker:6.0-latest")
        engine = entries[workflow["programmingLanguage"]["@id"]]
        self.assertEqual((engine["name"], engine["version"]), ("HyperFlow", "1.12.0"))

    def test_names_the_version_of_the_generator_image(self):
        self.assertIn("hyperflowwms/montage2-generator:v1.3.0-18-gbb9c4c7 ",
                      self.describe(version="v1.3.0-18-gbb9c4c7")["./"]["description"])

        for version in None, "":
            with self.subTest(version=version):
                description = self.describe(version=version)["./"]["description"]
                self.assertIn("version not known", description)
                self.assertNotIn("montage2-generator:", description)

    def test_gives_the_terms_of_each_survey(self):
        cases = {
            ("2mass:j:red", "2mass:h:green"): (["sec1_8b.html"], ["Two Micron All Sky Survey"]),
            ("DSS:DSS2B:blue",): ([DSS_LICENCE], ["Digitized Sky Survey"]),
            ("sdss:r:red",): (["does not know the terms of the survey sdss"],) * 2,
            ("dss:DSS2B:blue", "2mass:j:red", "sdss:r:green"): (
                [DSS_LICENCE, "sec1_8b.html", "survey sdss"],
                ["Digitized Sky Survey", "Two Micron All Sky Survey", "survey sdss"]),
        }
        for bands, (licences, credits) in cases.items():
            with self.subTest(bands):
                entries = self.describe(*bands)

                licence = entries["./"]["license"]
                licence = licence if isinstance(licence, list) else [licence]
                self.assertEqual(len(licence), len(licences))
                for text, expected in zip(licence, licences):
                    self.assertIn(expected, text["@id"] if isinstance(text, dict) else text)
                # the licence of DSS has an entry of its own
                self.assertEqual(DSS_LICENCE in entries, DSS_LICENCE in licences)
                credit = entries["./"]["creditText"]
                for survey in "Digitized Sky Survey", "Two Micron All Sky Survey", "survey sdss":
                    self.assertEqual(credit.count(survey), sum(survey in text for text in credits), credit)
                for address in ("https://archive.stsci.edu/dss/copyright.html",
                                "https://archive.stsci.edu/publishing/mission-acknowledgements"):
                    self.assertEqual(address in credit, DSS_LICENCE in licences)


class AddImageCopyTest(PackageTest):
    def setUp(self):
        super().setUp()
        self.describe()
        for name in "workflow.json", *TABLES:
            (self.data / name).write_text("the file " + name)
        self.data = self.data.rename(self.folder / "my-package")
        self.sums = self.folder / "sums.txt"
        self.checksums = {name: hashlib.sha256(name.encode()).hexdigest() for name in IMAGES}
        self.write_sums(self.checksums)

    def write_sums(self, checksums):
        self.sums.write_text("".join(f"{checksum}  {name}\n" for name, checksum in checksums.items()))

    def test_adds_the_copies_and_the_checksums(self):
        expected = self.entries()
        for name, address in IMAGES.items():
            expected[address]["contentUrl"] = [
                "https://s3p.cloud.cyfronet.pl/hyperflow-datasets/montage/my-package/" + name, address]
            # the file of checksums has a line for the DSS image too
            if not name.startswith("poss2"):
                expected[address]["sha256"] = self.checksums[name]
        for name in "workflow.json", *TABLES:
            expected[name]["sha256"] = hashlib.sha256(("the file " + name).encode()).hexdigest()

        self.run_script("scripts/add-image-copy.py", self.data, self.sums)
        self.assertEqual(self.entries(), expected)

        # a second call, with the folder as the current one
        description = (self.data / "ro-crate-metadata.json").read_bytes()
        os.rename(self.sums, self.data / "sums.txt")
        self.folder = self.data
        self.run_script("scripts/add-image-copy.py", ".", "sums.txt")
        self.assertEqual((self.data / "ro-crate-metadata.json").read_bytes(), description)

    def test_reads_what_sha256sum_writes(self):
        expected = None
        for kind, change in {
                "text mode": lambda line: line,
                "binary mode": lambda line: line.replace("  ", " *"),
                "other files": lambda line: line + "0" * 64 + "  p2mass.fits\n"}.items():
            with self.subTest(kind):
                self.sums.write_text("".join(
                    change(f"{checksum}  {name}\n") for name, checksum in self.checksums.items()))
                self.run_script("scripts/add-image-copy.py", self.data, self.sums)
                expected = expected or self.entries()
                self.assertEqual(self.entries(), expected)

    def test_needs_no_checksum_of_a_dss_image(self):
        del self.checksums["poss2ukstu_blue_001_001.fits"]
        self.write_sums(self.checksums)

        self.run_script("scripts/add-image-copy.py", self.data, self.sums)
        self.assertNotIn("sha256", self.entries()[IMAGES["poss2ukstu_blue_001_001.fits"]])

    def test_stops_when_something_is_missing(self):
        description = (self.data / "ro-crate-metadata.json").read_bytes()
        image, table = "2mass-atlas-000316s-j1130233.fits", "1-stat.tbl"
        checksum = self.checksums.pop(image)
        sums = self.sums.read_text()
        for kind, text in ("no line", None), ("damaged line", f"{checksum[1:]}  {image}\n"):
            with self.subTest(kind):
                self.write_sums(self.checksums)
                with open(self.sums, "a") as f:
                    f.write(text or "")
                output = self.run_script("scripts/add-image-copy.py", self.data, self.sums, status=1)
                self.assertIn(image, output)
                self.assertNotIn("2mass-atlas-000316s-j1130221.fits", output)
                self.assertEqual((self.data / "ro-crate-metadata.json").read_bytes(), description)

        self.sums.write_text(sums)
        (self.data / table).unlink()
        output = self.run_script("scripts/add-image-copy.py", self.data, self.sums, status=1)
        self.assertIn(table, output)
        self.assertEqual((self.data / "ro-crate-metadata.json").read_bytes(), description)

    def test_keeps_the_description_when_the_write_fails(self):
        description = (self.data / "ro-crate-metadata.json").read_bytes()
        self.run_script("scripts/add-image-copy.py", self.data, self.sums, status=1,
                        preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (1000, 1000)))
        self.assertEqual((self.data / "ro-crate-metadata.json").read_bytes(), description)


if __name__ == "__main__":
    unittest.main()
