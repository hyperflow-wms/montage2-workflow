"""
Image lists and tables of the Montage workflow generator: gets the list of a
band's images, and works on the tables that mDAGTbls makes from it.

All of them are IPAC tables. The first line that starts with "|" names the
columns, and its bars mark the place of each column in the rows below.

Needs only the standard library.
"""

import html
import http.client
import itertools
import re
import urllib.parse
import urllib.request

IRSA = "https://irsa.ipac.caltech.edu/ibe/%s/twomass/allsky/allsky"
ARCHIVE = "http://montage-web.ipac.caltech.edu/cgi-bin/ArchiveList/nph-archivelist"

# the columns of a list of images that mDAGTbls and the generator read
LIST_COLUMNS = ["cntr", "ctype1", "ctype2", "naxis1", "naxis2", "crval1", "crval2",
                "crpix1", "crpix2", "cdelt1", "cdelt2", "crota2", "URL", "file"]

# the columns of IRSA's list that describe an image as they are; ns and nl are its size
IRSA_IMAGE = ["ctype1", "ctype2", "ns", "nl", "crval1", "crval2",
              "crpix1", "crpix2", "cdelt1", "cdelt2", "crota2"]
IRSA_NAME = ["fname", "ordate", "hemisphere", "scanno", "coaddno"]


class ImageError(Exception):
    """There are no images to make a mosaic of."""


class Table:
    """An IPAC table: its header lines, its rows and the place of each column in them."""

    def __init__(self, text):
        lines = [line for line in text.splitlines() if line.strip()]
        self.header = [line for line in lines if line[0] in "\\|"]
        self.rows = [line for line in lines if line[0] not in "\\|"]
        names = next((line for line in self.header if line[0] == "|"), "")
        self.columns = {name[1].strip(): slice(*name.span(1))
                        for name in re.finditer(r"\|([^|]*)(?=\|)", names)}

    def __str__(self):
        return "\n".join(self.header + self.rows) + "\n"

    def records(self):
        """Return each row as a dictionary."""
        return [{name: row[place].strip() for name, place in self.columns.items()}
                for row in self.rows]

    def replace(self, name, values):
        """Give the rows new values in one column."""
        place = self.columns[name]
        width = place.stop - place.start
        self.rows = [row[:place.start] + str(value).rjust(width) + row[place.stop:]
                     for row, value in zip(self.rows, values)]


def read_table(path):
    with open(path) as f:
        return Table(f.read())


def base_name(file):
    return re.sub(r"\.fits.*", "", file)


def image_list(survey, band, center, size):
    """
    Return the table of the images of a band that lie in a square with a side
    of size degrees.
    """
    size = "%.4f" % size
    if survey.lower() == "2mass":
        ra, dec = center.split()
        band = band.lower()
        return convert_2mass(band, fetch(IRSA % "search", {
            "POS": ra + "," + dec, "SIZE": size, "where": "filter='%s'" % band,
            "columns": ",".join(IRSA_NAME + IRSA_IMAGE)}))

    table = check_list(LIST_COLUMNS, fetch(ARCHIVE, {
        "survey": survey + " " + band, "location": center, "size": size,
        "units": "deg", "mode": "TBL"}))
    if survey.lower() == "dss":
        correct_dss_positions(table)
    return table


def fetch(url, parameters):
    try:
        with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(parameters),
                                    timeout=300) as answer:
            return answer.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException) as error:
        raise ImageError("%s: %s" % (url, error))


def check_list(needed, answer):
    """
    Return the table that a list service sent. The services also report errors
    with the status 200, as XML, JSON or HTML.
    """
    table = Table(answer)
    if not table.columns:
        words = html.unescape(re.sub("<[^>]*>", " ", answer)).split()
        raise ImageError("the list service did not send a table: " + " ".join(words)[:300])
    # with OVERFLOW, IRSA sends only a part of the list
    status = re.search(r"^\\QUERY_STATUS *= *'?(\w+)", "\n".join(table.header), re.M)
    if status and status[1] != "OK":
        raise ImageError("the list service reports QUERY_STATUS = " + status[1])
    missing = [name for name in needed if name not in table.columns]
    if missing:
        raise ImageError("the list of images has no column " + ", ".join(missing))
    if not table.rows:
        raise ImageError("the list of images is empty")
    return table


def convert_2mass(band, answer):
    """Turn IRSA's list of 2MASS images into the columns and file names of the archive's lists."""
    images = {}
    for record in check_list(IRSA_NAME + IRSA_IMAGE, answer).records():
        night = record["ordate"] + record["hemisphere"]
        scan = int(record["scanno"])
        name = "2mass-atlas-%s-%s%03d%04d.fits" % (night, band, scan, int(record["coaddno"]))
        url = "%s/%s/s%03d/image/%s" % (IRSA % "data", night, scan, record["fname"])
        # by name, so that an image listed twice is used once
        images[name] = [record[column] for column in IRSA_IMAGE] + [url, name]

    lines = [LIST_COLUMNS]
    # by name, because the service sends the images in a different order each time
    lines += [[str(number)] + images[name] for number, name in enumerate(sorted(images), 1)]
    widths = [max(map(len, column)) for column in zip(*lines)]
    lines = [[value.rjust(width) for value, width in zip(line, widths)] for line in lines]
    return Table("\n".join(["|" + "|".join(lines[0]) + "|"]
                           + [" " + " ".join(line) for line in lines[1:]]))


def correct_dss_positions(table):
    """
    Give each DSS image its own position. The archive's list has the centre of
    the requested area in every row, but the image's own position in its URL.
    """
    queries = [urllib.parse.parse_qs(urllib.parse.urlsplit(record["URL"]).query)
               for record in table.records()]
    if not all("r" in query and "d" in query for query in queries):
        raise ImageError("a URL in the list of DSS images has no position (r= and d=)")
    table.replace("crval1", [query["r"][0] for query in queries])
    table.replace("crval2", [query["d"][0] for query in queries])


def drop_slivers(raw, projected, corrected):
    """
    Drop the images that mDAGTbls clipped to a single pixel row or column at
    the region's edge, because mOverlaps fails on them. The three tables list
    the same images. mBgModel takes an image's number for its place in the
    table, counted from 0, so the images that are left get these numbers.
    """
    paths = [raw, projected, corrected]
    tables = [read_table(path) for path in paths]
    keep = [int(record["naxis1"]) > 1 and int(record["naxis2"]) > 1
            for record in tables[0].records()]
    if not any(keep):
        raise ImageError("no image covers the region")
    for path, table in zip(paths, tables):
        table.rows = list(itertools.compress(table.rows, keep))
        table.replace("cntr", range(len(table.rows)))
        with open(path, "w") as f:
            f.write(str(table))


def used_images(images, raw):
    """Return the base name and the URL of the images that raw.tbl lists."""
    urls = {base_name(record["file"]): record["URL"] for record in read_table(images).records()}
    names = [base_name(record["file"]) for record in read_table(raw).records()]
    return [(name, urls[name]) for name in names]
