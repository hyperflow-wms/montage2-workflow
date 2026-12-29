"""Tests of scripts/download_fits_files.sh against a local HTTP server.

Run from the repository's top: python3 -m unittest discover -s tests
"""

import gzip
import http.server
import os
import pathlib
import random
import shutil
import signal
import subprocess
import tempfile
import threading
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "download_fits_files.sh"

HTML = b"<html><body>No plate found</body></html>\n"


def fits(seed):
    """A FITS header and random data, so that the gzip file stays large."""
    header = b"SIMPLE  =                    T".ljust(80) + b"END".ljust(2800)
    return header + random.Random(seed).randbytes(2880 * 40)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(self.path)
        if self.path == "/slow.fits":
            self.server.slow_request.set()
            self.server.stopped.wait(30)
            return
        status, body = self.server.answers.get(self.path, (404, HTML))
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class DownloadFitsFilesTest(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.answers = {}
        self.server.requests = []
        self.server.slow_request = threading.Event()
        self.server.stopped = threading.Event()
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.stopped.set)

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def image(self, name, path=None):
        """A line of the list for an image on the local server."""
        port = self.server.server_address[1]
        return f'{name} "http://127.0.0.1:{port}{path or "/" + name}"  pool="ipac"\n'

    def run_script(self, *args, **variables):
        env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
        env.update(variables)
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            cwd=self.folder, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60,
        )

    def files(self):
        return sorted(p.name for p in self.folder.iterdir())

    def content(self, name):
        return (self.folder / name).read_bytes()

    def assert_failed(self, result, *names):
        """The script exits non-zero and ends stderr with the failed names."""
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stderr.splitlines()[-len(names):], list(names))

    def test_saves_plain_and_gzip_fits_as_sent(self):
        plain, packed = fits(1), gzip.compress(fits(2))
        dss_path = "/cgi-bin/dss_search?v=poss2ukstu_ir&r=54.8&d=25.6&f=fits&c=gz"
        self.server.answers = {"/plain.fits": (200, plain), dss_path: (200, packed)}
        (self.folder / "rc.txt").write_text(
            self.image("plain.fits") + self.image("packed.fits", dss_path))

        result = self.run_script()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.files(), ["packed.fits", "plain.fits", "rc.txt"])
        self.assertEqual(self.content("plain.fits"), plain)
        self.assertEqual(self.content("packed.fits"), packed)

    def test_reports_every_failed_file_and_downloads_the_others(self):
        good = gzip.compress(fits(1))
        self.server.answers = {
            "/html.fits": (200, HTML),
            "/busy.fits": (503, HTML),
            "/empty.fits": (200, b""),
            "/truncated.fits": (200, good[:len(good) // 2]),
            "/packed-html.fits": (200, gzip.compress(HTML)),
            "/good.fits": (200, good),
        }
        bad = ["missing.fits", "html.fits", "busy.fits", "empty.fits",
               "truncated.fits", "packed-html.fits"]
        (self.folder / "rc.txt").write_text(
            "".join(self.image(name) for name in bad + ["good.fits"]))

        result = self.run_script()

        self.assert_failed(result, *bad)
        self.assertEqual(self.files(), ["good.fits", "rc.txt"])
        self.assertEqual(self.content("good.fits"), good)

    def test_each_kind_of_failure_alone_fails_the_script(self):
        answers = {
            "missing": (404, HTML),
            "html": (200, HTML),
            "truncated": (200, gzip.compress(fits(1))[:-1]),
            "cut plain image": (200, fits(1)[:-1]),
            "cut image in an intact gzip file": (200, gzip.compress(fits(1)[:5000])),
            "start of a header": (200, b"SIMPLE  ="),
        }
        for kind, answer in answers.items():
            with self.subTest(kind):
                self.server.answers = {"/a.fits": answer}
                (self.folder / "rc.txt").write_text(self.image("a.fits"))

                self.assert_failed(self.run_script(), "a.fits")
                self.assertEqual(self.files(), ["rc.txt"])

    def test_second_run_downloads_only_missing_and_invalid_files(self):
        kept_plain, kept_packed, new = fits(1), gzip.compress(fits(2)), fits(3)
        old = {
            "plain.fits": kept_plain,
            "packed.fits": kept_packed,
            "empty.fits": b"",
            "html.fits": HTML,
            "truncated.fits": kept_packed[:-1],
            "cut.fits": kept_plain[:5000],
        }
        for name, body in old.items():
            (self.folder / name).write_bytes(body)
        names = [*old, "missing.fits"]
        self.server.answers = {f"/{name}": (200, new) for name in names}
        (self.folder / "rc.txt").write_text("".join(map(self.image, names)))

        result = self.run_script()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.server.requests,
                         ["/empty.fits", "/html.fits", "/truncated.fits", "/cut.fits", "/missing.fits"])
        self.assertEqual(self.content("plain.fits"), kept_plain)
        self.assertEqual(self.content("packed.fits"), kept_packed)
        for name in ["empty.fits", "html.fits", "truncated.fits", "cut.fits", "missing.fits"]:
            self.assertEqual(self.content(name), new, name)

    def test_keeps_an_existing_file_when_its_download_fails(self):
        (self.folder / "a.fits").write_bytes(HTML)
        (self.folder / "rc.txt").write_text(self.image("a.fits"))

        for answer in [(404, HTML), (200, b"")]:
            with self.subTest(answer):
                self.server.answers = {"/a.fits": answer}

                self.assert_failed(self.run_script(), "a.fits")
                self.assertEqual(self.files(), ["a.fits", "rc.txt"])
                self.assertEqual(self.content("a.fits"), HTML)

    def test_keeps_a_valid_file_that_cannot_be_checked(self):
        tools = tempfile.TemporaryDirectory()
        self.addCleanup(tools.cleanup)
        for tool in ["awk", "bash", "grep", "head", "mktemp", "mv", "rm", "wc", "wget"]:
            os.symlink(shutil.which(tool), os.path.join(tools.name, tool))
        valid = gzip.compress(fits(1))
        (self.folder / "a.fits").write_bytes(valid)
        (self.folder / "rc.txt").write_text(self.image("a.fits"))

        result = self.run_script(PATH=tools.name)  # without gzip

        self.assert_failed(result, "a.fits")
        self.assertEqual(self.files(), ["a.fits", "rc.txt"])
        self.assertEqual(self.content("a.fits"), valid)

    def test_accepts_valid_files_under_an_inherited_pipefail(self):
        self.server.answers = {"/a.fits": (200, fits(1)), "/b.fits": (200, gzip.compress(fits(2)))}
        (self.folder / "rc.txt").write_text(self.image("a.fits") + self.image("b.fits"))

        result = self.run_script(SHELLOPTS="pipefail")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.files(), ["a.fits", "b.fits", "rc.txt"])

    def test_does_not_write_to_an_existing_part_file(self):
        valid = fits(1)
        (self.folder / "a.fits").write_bytes(valid)
        (self.folder / "b.fits.part").symlink_to("a.fits")
        (self.folder / "rc.txt").write_text(self.image("b.fits"))

        self.assert_failed(self.run_script(), "b.fits")

        self.assertEqual(self.files(), ["a.fits", "b.fits.part", "rc.txt"])
        self.assertEqual(self.content("a.fits"), valid)

    def test_ctrl_c_stops_the_script_and_the_one_that_calls_it(self):
        (self.folder / "rc.txt").write_text(self.image("slow.fits"))
        # a test run in the background ignores the signal, and so would the script
        old = signal.signal(signal.SIGINT, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGINT, old)
        caller = subprocess.Popen(
            ["bash", "-c", 'bash "$1"; echo went on', "caller", str(SCRIPT)],
            cwd=self.folder, stdin=subprocess.DEVNULL, start_new_session=True,
            env={**os.environ, "no_proxy": "127.0.0.1"},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertTrue(self.server.slow_request.wait(30))

        os.killpg(caller.pid, signal.SIGINT)
        output = caller.communicate(timeout=30)[0]

        self.assertEqual(caller.returncode, -signal.SIGINT, output)
        self.assertNotIn("went on", output)
        self.assertEqual(self.files(), ["rc.txt"])

    def test_skips_the_generator_s_own_files(self):
        self.server.answers = {"/a.fits": (200, fits(1))}
        (self.folder / "1-images.tbl").write_text("a table")
        (self.folder / "rc.txt").write_text(
            f'region.hdr "file://{self.folder}/data/region.hdr"  pool="local"\n'
            f'1-images.tbl "file://{self.folder}/data/1-images.tbl"  pool="local"\n'
            + self.image("a.fits"))

        result = self.run_script()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.files(), ["1-images.tbl", "a.fits", "rc.txt"])
        self.assertEqual(self.content("1-images.tbl"), b"a table")

    def test_reads_the_list_named_by_the_argument_to_its_last_line(self):
        self.server.answers = {"/a.fits": (200, fits(1)), "/b.fits": (200, fits(2))}
        (self.folder / "data").mkdir()
        (self.folder / "data" / "list.txt").write_text(
            self.image("a.fits") + "\n" + self.image("b.fits").rstrip("\n"))

        result = self.run_script("data/list.txt")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.files(), ["a.fits", "b.fits", "data"])

    def test_reports_an_entry_without_a_url(self):
        (self.folder / "rc.txt").write_text("a.fits\n")

        self.assert_failed(self.run_script(), "a.fits")
        self.assertEqual(self.files(), ["rc.txt"])

    def test_missing_or_unreadable_list_is_an_error(self):
        (self.folder / "folder").mkdir()
        for name in ["absent.txt", "folder"]:
            with self.subTest(name):
                result = self.run_script(name)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn(name, result.stderr)


if __name__ == "__main__":
    unittest.main()
