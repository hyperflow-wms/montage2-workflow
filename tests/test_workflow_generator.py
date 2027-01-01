"""Tests of the Montage workflow generator, without network.

Run from the repository's top: python3 -m unittest discover -s tests

EndToEndTest needs mProject, mDAGTbls, mOverlaps, hflow-convert-dax and
astropy, and is skipped without them. The other tests need only Python.
"""

import collections
import contextlib
import http.server
import importlib.util
import io
import itertools
import json
import os
import pathlib
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.parse
import xml.etree.ElementTree
from unittest import mock

GENERATOR = pathlib.Path(__file__).resolve().parent.parent / "workflow-generator"
sys.path.insert(0, str(GENERATOR))

import image_tables

# IRSA's list of 2MASS images at the edge of a region around 80.9 -69.0. The
# second image lies outside the region.
IRSA_HEADER = r"""\QUERY_STATUS = 'OK'
|in_row_id|             in_ra|in_dec|            fname|ordate|hemisphere|scanno|coaddno|  ns|  nl|  ctype1|  ctype2|    crpix1|    crpix2|   crval1|    crval2|   cdelt1|  cdelt2|   crota2|
|      int|            double|double|             char|  char|      char|   int|    int|long|long|    char|    char|    double|    double|   double|    double|   double|  double|   double|
|         |                  |      |                 |      |          |      |       |    |    |        |        |          |          |         |          |         |        |         |
|     null|              null|  null|             null|  null|      null|  null|   null|null|null|    null|    null|      null|      null|     null|      null|     null|    null|     null|
"""
IRSA_ROWS = """\
         1 80.900000000000006    -69 ji0870080.fits.gz 981208          s     87      80  512 1024 RA---SIN DEC--SIN 256.500000 512.500000 96.705556 -70.245724 -0.000278 0.000278 -0.043656
         1 80.900000000000006    -69 ji0880162.fits.gz 981208          s     88     162  512 1024 RA---SIN DEC--SIN 256.500000 512.500000 96.994894 -69.492765 -0.000278 0.000278 -0.048823
         1 80.900000000000006    -69 ji0870092.fits.gz 981208          s     87      92  512 1024 RA---SIN DEC--SIN 256.500000 512.500000 96.706155 -69.976280 -0.000278 0.000278 -0.043092
         1 80.900000000000006    -69 ji0880174.fits.gz 981208          s     88     174  512 1024 RA---SIN DEC--SIN 256.500000 512.500000 96.994230 -69.762210 -0.000278 0.000278 -0.049445
         1 80.900000000000006    -69 ji0880186.fits.gz 981208          s     88     186  512 1024 RA---SIN DEC--SIN 256.500000 512.500000 96.993549 -70.031654 -0.000278 0.000278 -0.050085
         1 80.900000000000006    -69 ji0800186.fits.gz 981208          s     80     186  512 1024 RA---SIN DEC--SIN 256.500000 512.500000 96.398707 -70.031651 -0.000278 0.000278 -0.044354
"""
IRSA_LIST = IRSA_HEADER + IRSA_ROWS

# raw.tbl as mDAGTbls makes it from that list. The fourth image is a sliver.
RAW_TABLE = r"""\datatype=fitshdr
| cntr|  ctype1|  ctype2|naxis1|naxis2|    crval1|    crval2|    crpix1|    crpix2|     cdelt1|     cdelt2|  crota2|equinox|                               file|
|  int|    char|    char|   int|   int|    double|    double|    double|    double|     double|     double|  double|    int|                               char|
     1 RA---TAN DEC--TAN     76    113  80.900000 -69.000000    1928.95     669.68 -0.00277778  0.00277778  0.00000    2000 2mass-atlas-981208s-j0800186.fits
     2 RA---TAN DEC--TAN     77    113  80.900000 -69.000000    1946.23     754.29 -0.00277778  0.00277778  0.00000    2000 2mass-atlas-981208s-j0870080.fits
     3 RA---TAN DEC--TAN     56    113  80.900000 -69.000000    1950.00     660.06 -0.00277778  0.00277778  0.00000    2000 2mass-atlas-981208s-j0870092.fits
     4 RA---TAN DEC--TAN      1      3  80.900000 -69.000000    1950.00     581.23 -0.00277778  0.00277778  0.00000    2000 2mass-atlas-981208s-j0880174.fits
     5 RA---TAN DEC--TAN     27    104  80.900000 -69.000000    1950.00     682.23 -0.00277778  0.00277778  0.00000    2000 2mass-atlas-981208s-j0880186.fits
"""

# diffs.tbl as mOverlaps makes it without the sliver
DIFFS_TABLE = """\
| cntr1 | cntr2 |                             plus |                            minus |         diff             |
| int   | int   |                             char |                             char |         char             |
       0       1 2mass-atlas-981208s-j0800186.fits  2mass-atlas-981208s-j0870080.fits  diff.000000.000001.fits
       0       2 2mass-atlas-981208s-j0800186.fits  2mass-atlas-981208s-j0870092.fits  diff.000000.000002.fits
       0       3 2mass-atlas-981208s-j0800186.fits  2mass-atlas-981208s-j0880186.fits  diff.000000.000003.fits
       1       2 2mass-atlas-981208s-j0870080.fits  2mass-atlas-981208s-j0870092.fits  diff.000001.000002.fits
       1       3 2mass-atlas-981208s-j0870080.fits  2mass-atlas-981208s-j0880186.fits  diff.000001.000003.fits
       2       3 2mass-atlas-981208s-j0870092.fits  2mass-atlas-981208s-j0880186.fits  diff.000002.000003.fits
"""

# the images that the workflow uses, and their URLs
USED = {
    "2mass-atlas-981208s-j0800186.fits":
        "https://irsa.ipac.caltech.edu/ibe/data/twomass/allsky/allsky/981208s/s080/image/ji0800186.fits.gz",
    "2mass-atlas-981208s-j0870080.fits":
        "https://irsa.ipac.caltech.edu/ibe/data/twomass/allsky/allsky/981208s/s087/image/ji0870080.fits.gz",
    "2mass-atlas-981208s-j0870092.fits":
        "https://irsa.ipac.caltech.edu/ibe/data/twomass/allsky/allsky/981208s/s087/image/ji0870092.fits.gz",
    "2mass-atlas-981208s-j0880186.fits":
        "https://irsa.ipac.caltech.edu/ibe/data/twomass/allsky/allsky/981208s/s088/image/ji0880186.fits.gz",
}

# two rows of the archive's lists of DSS images, for different centres
DSS_HEADER = r"""\datatype=fitshdr
|   cntr|  ctype1|  ctype2|naxis1|naxis2|    crval1|    crval2|  crpix1|  crpix2|     cdelt1|     cdelt2|    crota2|       ra1|      dec1|       ra2|      dec2|       ra3|      dec3|       ra4|      dec4|                                                                                                                               URL|                               file|
|    int|    char|    char|   int|   int|    double|    double|  double|  double|     double|     double|    double|    double|    double|    double|    double|    double|    double|    double|    double|                                                                                                                              char|                               char|
"""
DSS_LIST = DSS_HEADER + """\
       1 RA---TAN DEC--TAN   2556   2556  56.700000  24.000000  1278.50  1278.50 -0.00027778  0.00027778    0.00000  57.965247  22.828637  57.195230  22.832868  57.197953  23.542689  58.244727  23.535856 http://archive.stsci.edu/cgi-bin/dss_search?v=poss2ukstu_blue&r=57.582691&d=23.186065&e=J2000&w=42.60&h=42.60&f=fits&c=gz              poss2ukstu_blue_001_001.fits.gz
       1 RA---TAN DEC--TAN   2556   2556 246.800000 -24.500000  1278.50  1278.50 -0.00027778  0.00027778    0.00000 248.093739 -25.660664 247.306386 -25.665493 247.303516 -24.955672 248.361976 -24.948374 http://archive.stsci.edu/cgi-bin/dss_search?v=poss2ukstu_red&r=247.697547&d=-25.308756&e=J2000&w=42.60&h=42.60&f=fits&c=gz               poss2ukstu_red_001_001.fits.gz
"""

WISE_LIST = """\
|      cntr|               ra1|              dec1|  band|                                                                                                                     url|                            file|
      58718   180.783190471071    -0.782437502732      1       http://irsa.ipac.caltech.edu/ibe/data/wise/allsky/4band_p3am_cdd/18/1800/1800p000_ab41/1800p000_ab41-w1-int-3.fits      1800p000_ab41-w1-int-3.fits
"""

IRSA_ERROR = """<?xml version="1.0" encoding="utf-8"?>
<VOTABLE version="1.3" xmlns="http://www.ivoa.net/xml/VOTable/v1.3">
  <DESCRIPTION>Caltech/IPAC-IRSA Image Backend Service</DESCRIPTION>
  <RESOURCE type="results">
    <INFO name="QUERY_STATUS" value="ERROR">UsageFault: BAD_REQUEST: The value of parameter &apos;POS&apos; must be two numbers separated by a comma, but POS value has no comma: abc.</INFO>
  </RESOURCE>
</VOTABLE>
"""


def service_sends(text):
    """Replace the network by a list service that always sends the same text."""
    return mock.patch("urllib.request.urlopen", side_effect=lambda *args, **options: io.BytesIO(text.encode()))


def bad_gateway(*args, **options):
    raise urllib.error.HTTPError("http://list.example/", 502, "Bad Gateway", {}, io.BytesIO(b"Bad Gateway"))


class ImageListTest(unittest.TestCase):
    def test_converts_the_2mass_list(self):
        with service_sends(IRSA_LIST) as service:
            table = image_tables.image_list("2mass", "J", "80.9 -69.0", 10.83333)

        url = urllib.parse.urlsplit(service.call_args[0][0])
        self.assertEqual(url.netloc + url.path, "irsa.ipac.caltech.edu/ibe/search/twomass/allsky/allsky")
        query = dict(urllib.parse.parse_qsl(url.query))
        self.assertEqual((query["POS"], query["SIZE"], query["where"]), ("80.9,-69.0", "10.8333", "filter='j'"))

        # the table is read back from its text, as Montage reads it
        images = image_tables.Table(str(table)).records()
        self.assertEqual([image["cntr"] for image in images], ["1", "2", "3", "4", "5", "6"])
        self.assertEqual([image["file"] for image in images], sorted(image["file"] for image in images))
        self.assertEqual(images[3], {
            "cntr": "4", "ctype1": "RA---SIN", "ctype2": "DEC--SIN", "naxis1": "512", "naxis2": "1024",
            "crval1": "96.994894", "crval2": "-69.492765", "crpix1": "256.500000", "crpix2": "512.500000",
            "cdelt1": "-0.000278", "cdelt2": "0.000278", "crota2": "-0.048823",
            "URL": "https://irsa.ipac.caltech.edu/ibe/data/twomass/allsky/allsky/981208s/s088/image/ji0880162.fits.gz",
            "file": "2mass-atlas-981208s-j0880162.fits"})
        urls = {image["file"]: image["URL"] for image in images}
        self.assertEqual({name: urls.get(name) for name in USED}, USED)

    def test_lists_a_2mass_image_once(self):
        rows = IRSA_ROWS.splitlines(keepends=True)
        with service_sends(IRSA_LIST + rows[2] + rows[0]):
            images = image_tables.image_list("2mass", "j", "80.9 -69.0", 10).records()

        self.assertEqual([image["cntr"] for image in images], ["1", "2", "3", "4", "5", "6"])
        self.assertEqual(len({image["file"] for image in images}), 6)

    def test_an_incomplete_2mass_list_is_an_error(self):
        with service_sends(IRSA_LIST.replace("'OK'", "'OVERFLOW'")):
            with self.assertRaisesRegex(image_tables.ImageError, "QUERY_STATUS = OVERFLOW"):
                image_tables.image_list("2mass", "j", "80.9 -69.0", 10)

    def test_gives_each_dss_image_its_own_position(self):
        with service_sends(DSS_LIST) as service:
            table = image_tables.image_list("dss", "DSS2B", "56.7 24.0", 3.83333)

        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(service.call_args[0][0]).query))
        self.assertEqual(query, {"survey": "dss DSS2B", "location": "56.7 24.0", "size": "3.8333",
                                 "units": "deg", "mode": "TBL"})
        images = table.records()
        self.assertEqual([(image["crval1"], image["crval2"]) for image in images],
                         [("57.582691", "23.186065"), ("247.697547", "-25.308756")])
        listed = image_tables.Table(DSS_LIST).records()
        for image in images + listed:
            del image["crval1"], image["crval2"]
        self.assertEqual(images, listed)

    def test_dss_url_without_a_position_is_an_error(self):
        with service_sends(DSS_LIST.replace("&d=", "&x=")):
            with self.assertRaisesRegex(image_tables.ImageError, "no position"):
                image_tables.image_list("dss", "DSS2B", "56.7 24.0", 3)

    def test_reports_what_the_service_sent_instead_of_a_list(self):
        page = "<html><head><title>IRSA</title></head>\n<body>Down for\nmaintenance</body></html>"
        answers = {
            "XML": (IRSA_ERROR, "POS value has no comma: abc"),
            "JSON": ('{"error":"Illegal dataset designation (see MAST DSS documentation)"}\n',
                     "Illegal dataset designation"),
            "HTML": (page, "IRSA Down for maintenance"),
            "nothing": ("", "did not send a table"),
            "other columns": (WISE_LIST, "no column .*crval1"),
        }
        for survey, band, header in ("2mass", "j", IRSA_HEADER), ("dss", "DSS2B", DSS_HEADER):
            answers["no images"] = (header, "empty")
            for kind, (answer, message) in answers.items():
                with self.subTest(kind, survey=survey), service_sends(answer):
                    if kind == "other columns" and survey == "2mass":
                        message = "no column fname"
                    with self.assertRaisesRegex(image_tables.ImageError, message):
                        image_tables.image_list(survey, band, "56.7 24.0", 3)
            with self.subTest("HTTP error", survey=survey), mock.patch("urllib.request.urlopen", bad_gateway):
                with self.assertRaisesRegex(image_tables.ImageError, "502.*Bad Gateway"):
                    image_tables.image_list(survey, band, "56.7 24.0", 3)

    def test_names_the_columns_that_another_survey_lacks(self):
        with service_sends(WISE_LIST):
            with self.assertRaisesRegex(image_tables.ImageError, "no column ctype1, .*crval1, .*URL"):
                image_tables.image_list("wise", "1", "180.0 1.0", 3)


class FilterTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def table(self, name, text):
        (self.folder / name).write_text(text)
        return str(self.folder / name)

    def test_drops_slivers_from_all_three_tables(self):
        paths = [self.table(name, RAW_TABLE.replace(" 2mass", f" {letter}2mass"))
                 for name, letter in [("raw.tbl", ""), ("projected.tbl", "p"), ("corrected.tbl", "c")]]

        image_tables.drop_slivers(*paths)

        # the fourth image is gone, and the others have the numbers 0 to 3
        lines = RAW_TABLE.splitlines()
        expected = lines[:3] + [f"     {number}" + lines[row][6:] for number, row in enumerate([3, 4, 5, 7])]
        for path, letter in zip(paths, ["", "p", "c"]):
            self.assertEqual(pathlib.Path(path).read_text().splitlines(),
                             [line.replace(" 2mass", f" {letter}2mass") for line in expected])

    def test_a_region_without_images_is_an_error(self):
        lines = RAW_TABLE.splitlines(keepends=True)
        for kind, text in ("slivers only", "".join(lines[:3] + lines[6:7])), ("no rows", "".join(lines[:3])):
            with self.subTest(kind):
                path = self.table("raw.tbl", text)
                with self.assertRaisesRegex(image_tables.ImageError, "no image covers the region"):
                    image_tables.drop_slivers(path, path, path)

    def test_uses_only_the_images_in_raw_tbl(self):
        images = self.table("images.tbl", DSS_LIST)
        raw = self.table("raw.tbl", RAW_TABLE.splitlines()[1] + "\n"
                         + RAW_TABLE.splitlines()[3].replace("2mass-atlas-981208s-j0800186", "poss2ukstu_red_001_001"))

        self.assertEqual(image_tables.used_images(images, raw), [
            ("poss2ukstu_red_001_001", "http://archive.stsci.edu/cgi-bin/dss_search?v=poss2ukstu_red"
             "&r=247.697547&d=-25.308756&e=J2000&w=42.60&h=42.60&f=fits&c=gz")])


class AstropyTable(list):
    """Stands in for astropy's table, as far as the generator uses it."""

    def __setitem__(self, column, value):
        for row in self:
            row[column] = value


ASTROPY = types.SimpleNamespace(ascii=types.SimpleNamespace(
    read=lambda path: AstropyTable(image_tables.read_table(path).records()),
    write=lambda table, path, format: None))


def montage_tool(command, shell):
    """Write in data/ what mDAGTbls and mOverlaps write there for IRSA_LIST and the bands j, h and k, in this order."""
    number = command.split()[4][0]  # the first argument is a table of the band, such as 1-images.tbl
    band = "jhk"[int(number) - 1]
    if "mDAGTbls" in command:
        for table, letter in ("raw", ""), ("projected", "p"), ("corrected", "c"):
            pathlib.Path(f"data/{number}-{table}.tbl").write_text(
                RAW_TABLE.replace(" 2mass", f" {letter}2mass").replace("s-j", "s-" + band))
    else:
        pathlib.Path(f"data/{number}-diffs.tbl").write_text(DIFFS_TABLE.replace("s-j", "s-" + band))
    return 0


class GeneratorTest(unittest.TestCase):
    """montage-workflow.py with recorded tables in place of the network and Montage."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        os.mkdir("bin")
        pathlib.Path("bin/mProject").touch()  # the generator looks for Montage's folder
        patches = [
            mock.patch.dict(os.environ, PATH=os.path.abspath("bin")),
            mock.patch.object(sys, "path", list(sys.path)),
            service_sends(IRSA_LIST),
        ]
        if not importlib.util.find_spec("astropy"):
            patches.append(mock.patch.dict(sys.modules, {"astropy": ASTROPY, "astropy.io": ASTROPY}))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        tools = mock.patch("subprocess.call", side_effect=montage_tool)
        self.tools = tools.start()
        self.addCleanup(tools.stop)

    def generate(self, *options, center="80.9 -69.0", degrees="10"):
        """Run the generator, and return its exit code and its output."""
        argv = ["montage-workflow.py", "--center", center, "--degrees", degrees, "--band", "2mass:j:red", *options]
        output = io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                runpy.run_path(str(GENERATOR / "montage-workflow.py"), run_name="__main__")
                return 0, output.getvalue()
            except SystemExit as stop:
                return stop.code, output.getvalue()

    def tasks(self, name):
        """The tasks of one kind, each as its arguments and its input files."""
        dax = "{http://pegasus.isi.edu/schema/DAX}"
        jobs = xml.etree.ElementTree.parse("data/montage.dax").iter(dax + "job")
        return [("".join((part.get("name") or part.text or "") + (part.tail or "")
                         for part in job.find(dax + "argument").iter()).split(),
                 {use.get("name") for use in job.iter(dax + "uses") if use.get("link") == "input"})
                for job in jobs if job.get("name") == name]

    def final_outputs(self):
        """The files that the workflow delivers, which its tasks mark with transfer."""
        uses = xml.etree.ElementTree.parse("data/montage.dax").iter("{http://pegasus.isi.edu/schema/DAX}uses")
        return {use.get("name") for use in uses if use.get("link") == "output" and use.get("transfer") == "true"}

    def test_asks_for_the_images_of_the_oversized_region(self):
        with service_sends(IRSA_LIST) as service:
            self.assertEqual(self.generate(degrees="10")[0], 0)

        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(service.call_args[0][0]).query))
        self.assertEqual(query["SIZE"], "10.8333")  # 10 degrees and 1500 arcsec on each side

    def test_mBgModel_gets_the_projected_table(self):
        self.assertEqual(self.generate()[0], 0)

        self.assertEqual(self.tasks("mBgModel"), [
            (["-i", "100000", "1-projected.tbl", "1-fits.tbl", "1-corrections.tbl"],
             {"1-projected.tbl", "1-fits.tbl"})])

    def test_mProject_keeps_to_the_pixel_grid_of_the_mosaic(self):
        self.assertEqual(self.generate()[0], 0)

        # with -X, mProject would shift the grid by a fraction of a pixel
        header = "region-projection.hdr"
        self.assertEqual(self.tasks("mProject"), [([name, "p" + name, header], {name, header}) for name in USED])
        self.assertIn(header + ' "file://', pathlib.Path("data/rc.txt").read_text())
        self.assertIn(" region-oversized.hdr ", self.tools.call_args_list[0][0][0])  # mDAGTbls
        for arguments, inputs in self.tasks("mDiffFit"):
            self.assertEqual(arguments[-1], "region-oversized.hdr")
            self.assertEqual([name for name in inputs if name.endswith(".hdr")], ["region-oversized.hdr"])

    def test_mDiffFit_leaves_out_the_area_weights(self):
        expected = [
            ["-d", "-n", "-s", f"1-fit.{first:06}.{second:06}.txt", "p" + plus, "p" + minus,
             f"1-diff.{first:06}.{second:06}.fits", "region-oversized.hdr"]
            for (first, plus), (second, minus) in itertools.combinations(enumerate(USED), 2)]
        for options in (), ("--pixel", "6"):
            with self.subTest(options):
                self.assertEqual(self.generate(*options)[0], 0)
                tasks = self.tasks("mDiffFit")
                shutil.rmtree("data")
                self.assertEqual([arguments for arguments, _ in tasks], expected)

    def test_mViewer_makes_jpeg_pictures(self):
        self.assertEqual(self.generate("--band", "2mass:h:green", "--band", "2mass:k:blue")[0], 0)

        self.assertEqual([arguments[-2:] for arguments, _ in self.tasks("mViewer")], [
            ["-jpeg", "1-mosaic.jpg"], ["-jpeg", "2-mosaic.jpg"], ["-jpeg", "3-mosaic.jpg"],
            ["-jpeg", "mosaic-color.jpg"]])

    def test_leaves_out_the_pictures_of_a_mosaic_too_large_for_mViewer(self):
        for degrees, side, pictures in ("12.8725", 46341, 4), ("12.8727", 46342, 0):
            with self.subTest(side):
                code, output = self.generate("--band", "2mass:h:green", "--band", "2mass:k:blue", degrees=degrees)
                header = pathlib.Path("data/region.hdr").read_text()
                counts = [len(self.tasks(name)) for name in ("mAdd", "mViewer")]
                final = self.final_outputs()
                shutil.rmtree("data")

                self.assertEqual(code, 0, output)
                self.assertIn(f"NAXIS1  = {side}\n", header)
                self.assertEqual(counts, [3, pictures])
                self.assertEqual([line for line in output.splitlines() if "JPEG" in line], [] if pictures else [
                    "The workflow makes FITS mosaics but no JPEG pictures: the mosaics have 46342 pixels per side, and "
                    "mViewer makes correct pictures only up to 46341"])
                mosaics = {f"{band}-mosaic{kind}.fits" for band in (1, 2, 3) for kind in ("", "_area")}
                images = {"1-mosaic.jpg", "2-mosaic.jpg", "3-mosaic.jpg", "mosaic-color.jpg"}
                self.assertEqual(final, mosaics | images if pictures else mosaics)

    def test_uses_and_numbers_the_images_left_without_the_sliver(self):
        self.assertEqual(self.generate()[0], 0)

        for table, letter in ("raw", ""), ("projected", "p"), ("corrected", "c"):
            images = image_tables.read_table(f"data/1-{table}.tbl").records()
            self.assertEqual([image["cntr"] for image in images], ["0", "1", "2", "3"], table)
            self.assertEqual([image["file"] for image in images], [letter + name for name in USED], table)
        self.assertEqual([arguments[0] for arguments, _ in self.tasks("mProject")], list(USED))
        entries = [line.split() for line in pathlib.Path("data/rc.txt").read_text().splitlines()]
        self.assertEqual({name: url.strip('"') for name, url, pool in entries if pool == 'pool="ipac"'}, USED)
        self.assertEqual([len(self.tasks(name)) for name in ("mDiffFit", "mBackground")], [6, 4])

    def test_writes_the_region_headers(self):
        header = """\
SIMPLE  = T
BITPIX  = -64
NAXIS   = 2
NAXIS1  = {0}
NAXIS2  = {0}
CTYPE1  = 'RA---TAN'
CTYPE2  = 'DEC--TAN'
CRVAL1  = 246.800000
CRVAL2  = -24.500000
CRPIX1  = {1}
CRPIX2  = {1}
CDELT1  = -{2}
CDELT2  = {2}
CROTA2  = 0.000000
EQUINOX = 2000
END
"""
        cases = {
            (): (("10800", "5400.500000", "0.000277778"), ("13800", "6900.500000", "0.000277778"),
                 ("16200", "8100.500000", "0.000277778")),
            ("--pixel", "6"): (("1800", "900.500000", "0.001666668"), ("2300", "1150.500000", "0.001666668"),
                               ("2700", "1350.500000", "0.001666668")),
            ("--pixel", "7"): (("1543", "772.000000", "0.001944446"), ("1971", "986.000000", "0.001944446"),
                               ("2315", "1158.000000", "0.001944446")),
        }
        for options, (region, oversized, projection) in cases.items():
            with self.subTest(options):
                self.assertEqual(self.generate(*options, center="246.8 -24.5", degrees="3")[0], 0)
                self.assertEqual(pathlib.Path("data/region.hdr").read_text(), header.format(*region))
                self.assertEqual(pathlib.Path("data/region-oversized.hdr").read_text(), header.format(*oversized))
                self.assertEqual(pathlib.Path("data/region-projection.hdr").read_text(), header.format(*projection))
                shutil.rmtree("data")

    def test_rejects_a_pixel_size_that_is_not_positive(self):
        for pixel in "0", "-1", "nan", "inf", "six":
            with self.subTest(pixel):
                status, output = self.generate("--pixel", pixel)
                self.assertEqual(status, 2)
                self.assertIn("--pixel", output.splitlines()[-1])
                self.assertFalse(os.path.exists("data"))

    def test_rejects_options_that_make_no_workflow(self):
        for options, degrees, message in [
                (("--pixel", "10"), "0.001", "no pixels"),
                (("--band", "2MASS:J:green"), "10", "the same band is given twice"),
                (("--work-dir", "."), "10", "unrecognized arguments: --work-dir")]:
            with self.subTest(options):
                status, output = self.generate(*options, degrees=degrees)
                self.assertEqual(status, 2)
                self.assertIn(message, output.splitlines()[-1])
                self.assertFalse(os.path.exists("data"))

    def test_stops_when_there_is_no_list(self):
        with mock.patch("urllib.request.urlopen", bad_gateway):
            status, output = self.generate()

        self.assertEqual(status, 1)
        self.assertRegex(output.splitlines()[-1], "^No images for band 2mass:j:red: .*502.*Bad Gateway")
        self.tools.assert_not_called()


class GenerateWorkflowTest(unittest.TestCase):
    def test_stops_at_the_step_that_fails(self):
        for failing in "montage-workflow.py", "hflow-convert-dax", "editWorkflow.py", "describe-workflow.py":
            with self.subTest(failing), tempfile.TemporaryDirectory() as folder:
                os.mkdir(folder + "/data")
                pathlib.Path(folder, "data", "montage.dax").touch()
                for step in "montage-workflow.py", "hflow-convert-dax", "editWorkflow.py", "describe-workflow.py":
                    script = pathlib.Path(folder, step)
                    script.write_text(f"#!/bin/sh\necho graph\necho {step} >&2\n" + "exit 3\n" * (step == failing))
                    script.chmod(0o755)

                result = subprocess.run(
                    ["bash", str(GENERATOR / "generate-workflow"), "--degrees", "1"], cwd=folder,
                    env={"PATH": folder + os.pathsep + os.environ["PATH"]},
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)

                self.assertEqual(result.returncode, 3)
                self.assertEqual(result.stdout.splitlines()[-1], failing)
                self.assertFalse(os.path.exists(folder + "/data/workflow.json"))


class ListService(http.server.BaseHTTPRequestHandler):
    """The archive's list service. It is asked as a proxy, with the whole URL."""

    # Around 57.0 24.0, the region of 0.3 degrees and its margin reach 0.5667 degrees
    # from the centre. The images reach 0.355 degrees from theirs. The third one
    # holds less than one pixel of 10 arcsec of the region, and the fourth nothing.
    positions = [(57.04, 24.04), (56.5, 24.04), (57.0, 24.9206), (59.0, 24.04), (57.04, 24.54), (56.5, 24.54)]
    plates = {"dss DSS2B": "poss2ukstu_blue", "dss DSS2R": "poss2ukstu_red", "dss DSS2IR": "poss2ukstu_ir"}

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        plate = self.plates.get(urllib.parse.parse_qs(url.query)["survey"][0])
        if url.netloc == "montage-web.ipac.caltech.edu" and plate:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.dss_list(plate).encode())
        else:
            self.send_error(502)

    def dss_list(self, plate):
        table = image_tables.Table(DSS_LIST)
        table.rows = [table.rows[0]] * len(self.positions)
        table.replace("cntr", range(1, len(table.rows) + 1))
        table.replace("URL", [f"http://archive.stsci.edu/cgi-bin/dss_search?v={plate}&r={ra:.6f}&d={dec:.6f}"
                              "&e=J2000&w=42.60&h=42.60&f=fits&c=gz" for ra, dec in self.positions])
        table.replace("file", [f"{plate}_001_{number:03}.fits.gz" for number in range(1, len(table.rows) + 1)])
        return str(table)

    def log_message(self, *args):
        pass


MISSING = [tool for tool in ("mProject", "mDAGTbls", "mOverlaps", "hflow-convert-dax") if not shutil.which(tool)]
if not importlib.util.find_spec("astropy"):
    MISSING.append("astropy")


@unittest.skipIf(MISSING, "missing: " + ", ".join(MISSING))
class EndToEndTest(unittest.TestCase):
    def generate(self, *bands):
        """Run generate-workflow in a new folder, and return the folder and the result."""
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ListService)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        env = {name: value for name, value in os.environ.items() if not name.lower().endswith("_proxy")}
        env["http_proxy"] = "http://127.0.0.1:%d" % server.server_address[1]
        env["PATH"] = os.pathsep.join([str(GENERATOR), os.path.dirname(sys.executable), env["PATH"]])
        options = ["--center", "57.0 24.0", "--degrees", "0.3", "--pixel", "10"]
        for band in bands:
            options += ["--band", band]
        result = subprocess.run(["generate-workflow", *options], cwd=folder.name, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
        return pathlib.Path(folder.name), result

    def test_generates_a_workflow(self):
        folder, result = self.generate("dss:DSS2B:blue", "dss:DSS2R:green", "dss:DSS2IR:red")

        self.assertEqual(result.returncode, 0, result.stdout)
        workflow = json.loads((folder / "data" / "workflow.json").read_text())
        self.assertEqual((workflow["name"], workflow["size"]), ("montage2", "0.3"))
        tasks = workflow["processes"]
        self.assertEqual(collections.Counter(task["name"] for task in tasks), {
            "mProject": 12, "mDiffFit": 18, "mBackground": 12, "mConcatFit": 3, "mBgModel": 3,
            "mImgtbl": 3, "mAdd": 3, "mViewer": 4})
        fits = [task["config"]["executor"]["args"] for task in tasks if task["name"] == "mDiffFit"]
        self.assertEqual([arguments[:3] for arguments in fits], [["-d", "-n", "-s"]] * 18)
        pictures = [task["config"]["executor"]["args"] for task in tasks if task["name"] == "mViewer"]
        self.assertEqual([arguments[-2:] for arguments in pictures], [
            ["-jpeg", "1-mosaic.jpg"], ["-jpeg", "2-mosaic.jpg"], ["-jpeg", "3-mosaic.jpg"],
            ["-jpeg", "mosaic-color.jpg"]])
        models = [task for task in tasks if task["name"] == "mBgModel"]
        for band, model in enumerate(models, 1):
            tables = [f"{band}-projected.tbl", f"{band}-fits.tbl"]
            self.assertEqual(model["config"]["executor"]["args"],
                             ["-i", "100000", *tables, f"{band}-corrections.tbl"])
            self.assertEqual({workflow["signals"][signal]["name"] for signal in model["ins"]}, set(tables))

    def test_describes_the_workflow_as_a_package(self):
        folder, result = self.generate("dss:DSS2B:blue", "dss:DSS2R:green", "dss:DSS2IR:red")

        self.assertEqual(result.returncode, 0, result.stdout)
        workflow = json.loads((folder / "data" / "workflow.json").read_text())
        read, written = ({workflow["signals"][signal]["name"] for task in workflow["processes"] for signal in task[key]}
                         for key in ("ins", "outs"))
        text = (folder / "data" / "ro-crate-metadata.json").read_text()
        entries = json.loads(text)["@graph"]
        files = [entry for entry in entries if "File" in entry["@type"]]
        self.assertCountEqual([entry.get("localPath", entry["@id"]) for entry in files],
                              ["workflow.json", *(read - written)])
        root = next(entry for entry in entries if entry["@id"] == "./")
        self.assertCountEqual([part["@id"] for part in root["hasPart"]], [entry["@id"] for entry in files])
        for words in "A Montage workflow of 58 tasks ", " around 57.0 24.0 ", " 10 arcsec per pixel":
            self.assertIn(words, root["description"])

        # the images have their original addresses, the others are in the folder
        images = [entry for entry in files if "localPath" in entry]
        self.assertEqual(len(images), 12)
        for entry in images:
            self.assertRegex(entry["@id"], r"^http://archive\.stsci\.edu/cgi-bin/dss_search\?v=poss2ukstu_\w+&r=")
            self.assertNotIn("sha256", entry)
        for entry in files:
            self.assertTrue("localPath" in entry or (folder / "data" / entry["@id"]).is_file(), entry)
        for path in "file:", str(folder), str(GENERATOR), os.path.dirname(shutil.which("mProject")):
            self.assertNotIn(path, text)

    def test_fails_when_the_list_service_fails(self):
        folder, result = self.generate("dss:DSS2B:blue", "dss:nosuchband:red")

        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stdout.splitlines()[-1], "^No images for band dss:nosuchband:red: .*502")
        self.assertNotIn("Traceback", result.stdout)
        self.assertFalse((folder / "data" / "workflow.json").exists())


if __name__ == "__main__":
    unittest.main()
