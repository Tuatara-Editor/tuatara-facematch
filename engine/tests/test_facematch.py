# test_facematch.py --- Tests of facematch.py.
# Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.

"""Tests of facematch.py: its parts, its reports and its command line.

Run in the build container by ./build-appimage.sh --test. The tests that run
the models need FACEMATCH_MODELS, a directory of the two models and
calibration.json; those that look at real faces also need FACEMATCH_LFW, the
pinned lfw.tgz. Without them those tests are skipped. Besides that archive,
every file a test reads it makes itself, in a temporary directory.
"""

import contextlib
import io
import json
import math
import os
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zlib
from unittest import mock

import cv2
import numpy as np

import facematch

CALIBRATION = {"slope": 30.0, "intercept": -7.0, "source": "test curve"}


def unit(*numbers):
    """The vector NUMBERS made of unit length."""
    vector = np.array(numbers, dtype=float)
    return vector / np.linalg.norm(vector)


class StandInFaces:
    """Faces found without the models: each photo's (embedding, area) pairs
    given in advance; a photo named in UNREADABLE raises as a bad file does,
    one in DOUBTS has those sentences said of it."""

    def __init__(self, photos, unreadable=(), doubts=None):
        """Faces given by PHOTOS, a dict of path to faces; paths in UNREADABLE
        fail; DOUBTS, a dict of path to sentences, what is doubtful."""
        self.photos = photos
        self.unreadable = unreadable
        self.doubts = doubts or {}

    def embeddings(self, path):
        """The faces given for PATH and its doubts, or an error when it is unreadable."""
        if path in self.unreadable:
            raise ValueError("not a picture OpenCV reads")
        return self.photos[path], self.doubts.get(path, [])


def png_header(width, height):
    """The bytes of a PNG that says it is WIDTH x HEIGHT pixels, with no
    picture behind it."""
    def chunk(kind, data):
        """A PNG chunk of KIND holding DATA, with its length and checksum."""
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b""))


class TestLabel(unittest.TestCase):
    """The ODNI's words for a probability."""

    def test_each_band(self):
        for percent, words in [(99, "Almost certain"), (95, "Almost certain"), (94.9, "Very likely"),
                               (80, "Very likely"), (55, "Likely"), (50, "Even chance"), (45, "Even chance"),
                               (44.9, "Unlikely"), (20, "Unlikely"), (5, "Very unlikely"),
                               (4.9, "Almost no chance"), (1, "Almost no chance")]:
            self.assertEqual(facematch.label(percent), words, percent)


class TestProbability(unittest.TestCase):
    """A similarity made a probability by the curve."""

    def test_even_chance_where_the_curve_crosses_zero(self):
        self.assertAlmostEqual(facematch.probability(7.0 / 30.0, CALIBRATION), 0.5)

    def test_held_within_the_scale(self):
        self.assertEqual(facematch.probability(1.0, CALIBRATION), 0.99)
        self.assertEqual(facematch.probability(-1.0, CALIBRATION), 0.01)

    def test_steep_curve_does_not_overflow(self):
        steep = {"slope": 1000.0, "intercept": 0.0}
        self.assertEqual(facematch.probability(-1.0, steep), 0.01)
        self.assertEqual(facematch.probability(1.0, steep), 0.99)


# spreads where, at a similarity of 0.3, 80% of strangers and 30% of the person's own faces lie below
SPREAD = dict(CALIBRATION, different=list(np.linspace(-0.5, 0.5, 201)), same=list(np.linspace(0.0, 1.0, 201)))


class TestCrowdsAndTemplates(unittest.TestCase):
    """The probability for the best of several faces, and for a template of
    several masters."""

    def test_one_face_is_the_curve(self):
        for similarity in (-0.2, 0.2, 0.25, 0.3):
            self.assertAlmostEqual(facematch.probability(similarity, SPREAD, faces=1),
                                   facematch.probability(similarity, CALIBRATION))

    def test_best_of_several_faces(self):
        # z = 30 * 0.3 - 7 = 2; odds (e^2 * 0.8 + 4 * 0.3) / (5 * 0.8)
        odds = (math.exp(2) * 0.8 + 4 * 0.3) / (5 * 0.8)
        self.assertAlmostEqual(facematch.probability(0.3, SPREAD, faces=5), odds / (1 + odds))

    def test_more_faces_less_probable(self):
        found = [facematch.probability(0.28, SPREAD, faces=n) for n in (1, 2, 5, 30)]
        self.assertEqual(found, sorted(found, reverse=True))
        self.assertLess(found[-1], found[0])

    def test_below_every_stranger(self):
        # no stranger and none of the person's faces this low: the curve's odds (here 1) shared among N
        level = dict(SPREAD, intercept=18.0)
        self.assertAlmostEqual(facematch.probability(-0.6, level, faces=4), 0.25 / 1.25)

    def test_without_spreads_faces_change_nothing(self):
        self.assertEqual(facematch.probability(0.28, CALIBRATION, faces=30),
                         facematch.probability(0.28, CALIBRATION))

    def test_template_curve_chosen(self):
        templates = dict(CALIBRATION, templates=[{"masters": 2, "slope": 30.0, "intercept": -8.0},
                                                 {"masters": 3, "slope": 30.0, "intercept": -9.0}])
        def expected(intercept):
            return facematch.probability(0.3, dict(CALIBRATION, intercept=intercept))
        self.assertEqual(facematch.probability(0.3, templates, masters=1), expected(-7.0))
        self.assertEqual(facematch.probability(0.3, templates, masters=2), expected(-8.0))
        self.assertEqual(facematch.probability(0.3, templates, masters=7), expected(-9.0))

    def test_compare_counts_faces_and_masters(self):
        calibration = dict(SPREAD, templates=[{"masters": 2, "slope": 30.0, "intercept": -8.0}])
        near = unit(0.28, math.sqrt(1 - 0.28 ** 2))
        faces = StandInFaces({"m": [(unit(1, 0), 1.0)], "n": [(unit(1, 0), 1.0)],
                              "alone": [(near, 1.0)], "crowd": [(near, 1.0)] + [(unit(0, 1), 1.0)] * 9})
        one = {r["photo"]: r for r in facematch.compare(["m"], ["alone", "crowd"], faces, calibration)["results"]}
        self.assertEqual(one["alone"]["probability"], round(100 * facematch.probability(0.28, calibration), 1))
        self.assertEqual(one["crowd"]["probability"],
                         round(100 * facematch.probability(0.28, calibration, faces=10), 1))
        two = facematch.compare(["m", "n"], ["alone"], faces, calibration)
        self.assertEqual(two["results"][0]["probability"],
                         round(100 * facematch.probability(0.28, calibration, masters=2), 1))
        self.assertEqual(two["agreement_probability"], round(100 * facematch.probability(1.0, calibration), 1))


class TestModelsDirectory(unittest.TestCase):
    """Where the models are looked for."""

    def test_given_directory_first(self):
        with mock.patch.dict(os.environ, {"APPDIR": "/app"}):
            self.assertEqual(facematch.models_directory("/given"), "/given")

    def test_inside_the_appimage(self):
        with tempfile.TemporaryDirectory() as app:
            os.makedirs(os.path.join(app, "usr/share/facematch/models"))
            with mock.patch.dict(os.environ, {"APPDIR": app}):
                self.assertEqual(facematch.models_directory(None), os.path.join(app, "usr/share/facematch/models"))

    def test_another_appimage_ignored(self):
        with tempfile.TemporaryDirectory() as app, mock.patch.dict(os.environ, {"APPDIR": app}):
            directory = facematch.models_directory(None)
        self.assertEqual(directory, os.path.join(os.path.dirname(os.path.abspath(facematch.__file__)), "models"))

    def test_beside_the_program(self):
        with mock.patch.dict(os.environ, clear=True):
            directory = facematch.models_directory(None)
        self.assertEqual(directory, os.path.join(os.path.dirname(os.path.abspath(facematch.__file__)), "models"))


class TestMasterFace(unittest.TestCase):
    """A master photo's face is its largest."""

    def test_largest_taken(self):
        small, large = unit(1, 0), unit(0, 1)
        self.assertIs(facematch.master_face([(small, 100.0), (large, 900.0), (small, 400.0)]), large)

    def test_none_when_the_largest_cannot_be_measured(self):
        blur = np.array([math.nan, math.nan])
        self.assertIsNone(facematch.master_face([(unit(1, 0), 1.0), (blur, 900.0)]))


class TestCompare(unittest.TestCase):
    """The report of candidates compared with the masters' template."""

    def test_ranked_most_probable_first(self):
        faces = StandInFaces({"m": [(unit(1, 0, 0), 1.0)], "near": [(unit(1, 0.1, 0), 1.0)],
                              "far": [(unit(0, 1, 0), 1.0)]})
        report = facematch.compare(["m"], ["far", "near"], faces, CALIBRATION)
        self.assertEqual([r["photo"] for r in report["results"]], ["near", "far"])
        self.assertEqual(report["results"][0]["label"], "Almost certain")
        self.assertEqual(report["results"][1]["probability"], 1.0)
        self.assertEqual(report["errors"], [])

    def test_likeliest_face_of_a_candidate(self):
        faces = StandInFaces({"m": [(unit(1, 0), 1.0)], "group": [(unit(0, 1), 900.0), (unit(1, 0), 10.0)]})
        result = facematch.compare(["m"], ["group"], faces, CALIBRATION)["results"][0]
        self.assertEqual(result["faces"], 2)
        self.assertEqual(result["similarity"], 1.0)

    def test_masters_averaged_and_their_agreement(self):
        faces = StandInFaces({"a": [(unit(1, 0), 1.0)], "b": [(unit(0, 1), 1.0)], "c": [(unit(1, 1), 1.0)]})
        report = facematch.compare(["a", "b"], ["c"], faces, CALIBRATION)
        self.assertEqual(report["agreement"], 0.0)
        self.assertEqual(report["agreement_probability"], 1.0)
        self.assertEqual(report["results"][0]["similarity"], 1.0)

    def test_photos_without_faces_or_unreadable(self):
        faces = StandInFaces({"m": [(unit(1, 0), 1.0)], "none": [], "empty master": []}, unreadable={"bad"})
        report = facematch.compare(["empty master", "m"], ["none", "bad"], faces, CALIBRATION)
        self.assertEqual(report["results"], [])
        self.assertEqual(report["errors"], ["empty master: no face found in this master photo",
                                            "none: no face found", "bad: not a picture OpenCV reads"])

    def test_several_faces_in_a_master(self):
        faces = StandInFaces({"m": [(unit(1, 0), 100.0), (unit(0, 1), 50.0)], "c": [(unit(1, 0), 1.0)]})
        report = facematch.compare(["m"], ["c"], faces, CALIBRATION)
        self.assertEqual(report["errors"], ["m: 2 faces in this master photo; the largest taken"])
        self.assertEqual(report["results"][0]["similarity"], 1.0)

    def test_label_agrees_with_the_percentage_shown(self):
        # a similarity whose probability is 94.96%, shown as 95.0%
        similarity = (math.log(0.9496 / 0.0504) + 7.0) / 30.0
        faces = StandInFaces({"m": [(unit(1, 0), 1.0)], "c": [(unit(similarity, math.sqrt(1 - similarity ** 2)), 1.0)]})
        result = facematch.compare(["m"], ["c"], faces, CALIBRATION)["results"][0]
        self.assertEqual(result["probability"], 95.0)
        self.assertEqual(result["label"], "Almost certain")

    def test_ranked_by_similarity_where_probabilities_are_held(self):
        faces = StandInFaces({"m": [(unit(1, 0), 1.0)], "fair": [(unit(0.5, math.sqrt(0.75)), 1.0)],
                              "close": [(unit(0.9, math.sqrt(0.19)), 1.0)]})
        report = facematch.compare(["m"], ["fair", "close"], faces, CALIBRATION)
        self.assertEqual([r["probability"] for r in report["results"]], [99.0, 99.0])
        self.assertEqual([r["photo"] for r in report["results"]], ["close", "fair"])

    def test_face_that_cannot_be_measured(self):
        faces = StandInFaces({"m": [(unit(1, 0), 1.0)], "c": [(np.array([math.nan, math.nan]), 1.0)]})
        report = facematch.compare(["m"], ["c"], faces, CALIBRATION)
        self.assertEqual(report["results"], [])
        self.assertEqual(report["errors"], ["c: no face found that could be measured"])
        json.loads(json.dumps(report, allow_nan=False))

    def test_faces_that_cannot_be_measured_said(self):
        blur = np.array([math.nan, math.nan])
        faces = StandInFaces({"m": [(unit(1, 0), 900.0), (blur, 1.0)], "c": [(unit(1, 0), 1.0), (blur, 1.0)]})
        report = facematch.compare(["m"], ["c"], faces, CALIBRATION)
        self.assertEqual(report["errors"], ["m: 1 of 2 faces could not be measured",
                                            "m: 2 faces in this master photo; the largest taken",
                                            "c: 1 of 2 faces could not be measured; the rest compared"])
        self.assertEqual(len(report["results"]), 1)

    def test_bystander_never_taken_for_the_master(self):
        blur = np.array([math.nan, math.nan])
        faces = StandInFaces({"m": [(blur, 900.0), (unit(1, 0), 1.0)], "c": [(unit(1, 0), 1.0)]})
        report = facematch.compare(["m"], ["c"], faces, CALIBRATION)
        self.assertEqual(report["results"], [])
        self.assertEqual(report["errors"][0],
                         "m: the largest face in this master photo could not be measured: not used")

    def test_doubts_of_a_photo_said_and_it_compared(self):
        faces = StandInFaces({"m": [(unit(1, 0), 1.0)], "c": [(unit(1, 0), 1.0)]}, doubts={"c": ["cut short"]})
        report = facematch.compare(["m"], ["c"], faces, CALIBRATION)
        self.assertEqual(report["errors"], ["c: cut short"])
        self.assertEqual(len(report["results"]), 1)

    def test_masters_that_cancel_out(self):
        faces = StandInFaces({"a": [(unit(1, 0), 1.0)], "b": [(unit(-1, 0), 1.0)], "c": [(unit(1, 0), 1.0)]})
        report = facematch.compare(["a", "b"], ["c"], faces, CALIBRATION)
        self.assertEqual(report["results"], [])
        self.assertEqual(report["errors"][-1], "the master photos' faces cancel out: nothing compared")
        json.loads(json.dumps(report, allow_nan=False))

    def test_repeated_photos_compared_once(self):
        faces = StandInFaces({"a": [(unit(1, 0), 1.0)], "c": [(unit(1, 0), 1.0)]})
        report = facematch.compare(["a", "a"], ["c", "c"], faces, CALIBRATION)
        self.assertEqual(report["masters"], ["a"])
        self.assertNotIn("agreement", report)
        self.assertEqual([r["photo"] for r in report["results"]], ["c"])

    def test_one_photo_under_two_names_compared_once(self):
        faces = StandInFaces({"a": [(unit(1, 0), 1.0)], "c": [(unit(1, 0), 1.0)]})
        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            report = facematch.compare(["a", "./a", os.path.join(directory, "a")], ["c"], faces, CALIBRATION)
        self.assertEqual(report["masters"], ["a"])
        self.assertNotIn("agreement", report)

    def test_no_master_with_a_face(self):
        report = facematch.compare(["m"], ["c"], StandInFaces({"m": []}), CALIBRATION)
        self.assertEqual(report, {"masters": ["m"], "results": [],
                                  "errors": ["m: no face found in this master photo",
                                             "no master photo with a face: nothing compared"]})


class TestPublicSurface(unittest.TestCase):
    """What other programs rely on: the options and the two reports. A change
    here is a new major version."""

    def test_options(self):
        options = {o for action in facematch.command_line()._actions for o in action.option_strings}
        self.assertEqual(options, {"-h", "--help", "--master", "--candidate", "--detection-confidence",
                                   "--models", "--json", "--version"})

    def test_json_report_keys(self):
        faces = StandInFaces({"a": [(unit(1, 0), 1.0)], "b": [(unit(1, 0.2), 1.0)], "c": [(unit(1, 0), 1.0)]})
        report = json.loads(json.dumps(facematch.compare(["a", "b"], ["c"], faces, CALIBRATION)))
        self.assertEqual(set(report), {"masters", "model", "detector", "calibration", "results", "errors",
                                       "agreement", "agreement_probability"})
        self.assertEqual(set(report["results"][0]), {"photo", "faces", "similarity", "probability", "label"})
        self.assertEqual(report["calibration"], "test curve")

    def test_text_report_lines(self):
        report = {"masters": ["a.jpg", "b.jpg"], "agreement": 0.61234, "agreement_probability": 99.0,
                  "errors": ["x.jpg: no face found"],
                  "results": [{"photo": "c.jpg", "faces": 1, "similarity": 0.5, "probability": 99.0,
                               "label": "Almost certain"},
                              {"photo": "d.jpg", "faces": 2, "similarity": 0.01, "probability": 1.0,
                               "label": "Almost no chance"}]}
        self.assertEqual(facematch.text_report(report).split("\n"), [
            "master: a.jpg",
            "master: b.jpg",
            "agreement: 0.6123 (99.0% one person)",
            "warning: x.jpg: no face found",
            " 99.0%  Almost certain    similarity 0.5000  c.jpg",
            "  1.0%  Almost no chance  similarity 0.0100  d.jpg"])

    def test_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            facematch.main(["--version"])
        self.assertEqual(stop.exception.code, 0)
        self.assertEqual(out.getvalue(), f"facematch {facematch.VERSION}\n")


class TestCommandLine(unittest.TestCase):
    """What the command line refuses."""

    def test_detection_confidence_out_of_range(self):
        for value in ("0", "1.5", "-0.1"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                facematch.main(["--master", "a", "--candidate", "b", "--detection-confidence", value])
            self.assertEqual(stop.exception.code, 2, value)

    def test_models_not_found(self):
        with tempfile.TemporaryDirectory() as empty:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                status = facematch.main(["--master", "a", "--candidate", "b", "--models", empty])
        self.assertEqual(status, 2)
        self.assertIn(f"the models could not be loaded from {empty}", err.getvalue())

    def test_unknown_argument_shown(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            facematch.command_line().parse_args(["--master", "a", "--candidate", "b", "--js\x1b[31mon.jpg"])
        self.assertEqual(stop.exception.code, 2)
        self.assertNotIn("\x1b", err.getvalue())
        self.assertIn("--js\\u{1b}[31mon.jpg", err.getvalue())

    def test_shortened_options_refused(self):
        for options in (["--mas", "a", "--candidate", "b"], ["--master", "a", "--cand", "b"],
                        ["--master", "a", "--candidate", "b", "--js"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                facematch.command_line().parse_args(options)
            self.assertEqual(stop.exception.code, 2, options)


class TestLoadCalibration(unittest.TestCase):
    """What calibration.json must hold."""

    def load(self, text):
        """The calibration loaded from a calibration.json holding TEXT."""
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, "calibration.json"), "w", encoding="utf-8") as f:
                f.write(text)
            return facematch.load_calibration(directory)

    def test_curves_loaded(self):
        calibration = dict(CALIBRATION, templates=[{"masters": 2, "slope": 30, "intercept": -8.0}])
        self.assertEqual(self.load(json.dumps(calibration)), calibration)

    def test_curve_without_its_numbers_refused(self):
        for text in ('{}', '{"slope": 30.0}', '{"slope": "30", "intercept": 1}', '{"slope": NaN, "intercept": 1}',
                     '{"slope": 30.0, "intercept": -7.0, "templates": [{"masters": 2}]}'):
            with self.assertRaisesRegex(ValueError, "without a slope and an intercept", msg=text):
                self.load(text)

    def test_other_damage_refused(self):
        curve = '"slope": 30.0, "intercept": -7.0'
        for text in ('[]', f'{{{curve}, "templates": [{{{curve}}}]}}', f'{{{curve}, "templates": 3}}',
                     f'{{{curve}, "same": [0, 1], "different": [0.5]}}',
                     f'{{{curve}, "same": [0, 1], "different": 0.5}}',
                     f'{{{curve}, "same": [1, 0], "different": [0, 1]}}',
                     f'{{{curve}, "same": [0, 1]}}',
                     f'{{{curve}, "templates": [{{"masters": 2, {curve}, "same": [0], "different": [0, 1]}}]}}'):
            with self.assertRaises(ValueError, msg=text):
                self.load(text)


class TestShown(unittest.TestCase):
    """A name from elsewhere written to a terminal."""

    def test_what_a_terminal_acts_on_escaped(self):
        for name, seen in [("q\x1b[31mred.png", "q\\u{1b}[31mred.png"), ("a\n 99.0%  b.jpg", "a\\n 99.0%  b.jpg"),
                           ("a\tb\r", "a\\tb\\r"), ("\x9b2J", "\\u{9b}2J"), ("gnp.\u202eexe", "gnp.\\u{202e}exe"),
                           (os.fsdecode(b"p\xe5.png"), "p\\xe5.png")]:
            self.assertEqual(facematch.shown(name), seen)

    def test_other_names_as_they_are(self):
        for name in ("a b.jpg", "Bj\u00f6rn.jpg", "\u5199\u771f.png", "C:\\x.jpg", "10.15\u202fPM.png"):
            self.assertEqual(facematch.shown(name), name)

    def test_every_name_in_the_text_report(self):
        name = os.fsdecode(b"\x1b]0;\xe5\n")
        report = {"masters": [name], "errors": [f"{name}: no face found"],
                  "results": [{"photo": name, "faces": 1, "similarity": 0.5, "probability": 99.0, "label": "x"}]}
        text = facematch.text_report(report)
        self.assertEqual(text.count("\\u{1b}]0;\\xe5\\n"), 3)
        self.assertEqual(len(text.split("\n")), 3)
        text.encode("utf-8")


class TestReadPhoto(unittest.TestCase):
    """How a photo is decoded."""

    def setUp(self):
        """A temporary directory of the test's own, gone when it ends."""
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def path(self, name):
        """NAME in the test's own directory."""
        return os.path.join(self.directory.name, name)

    def test_small_photo_whole(self):
        cv2.imwrite(self.path("small.png"), np.zeros((30, 40, 3), np.uint8))
        self.assertEqual(facematch.read_photo(self.path("small.png"))[0].shape, (30, 40, 3))

    def test_large_photo_reduced(self):
        cv2.imwrite(self.path("wide.jpg"), np.zeros((100, 9000, 3), np.uint8))
        self.assertEqual(facematch.read_photo(self.path("wide.jpg"))[0].shape, (25, 2250, 3))

    def test_over_a_gigapixel_refused(self):
        with open(self.path("huge.png"), "wb") as f:
            f.write(png_header(40000, 30000))
        with self.assertRaisesRegex(ValueError, "over a gigapixel"):
            facematch.read_photo(self.path("huge.png"))

    def test_not_a_picture(self):
        with open(self.path("notes.jpg"), "w") as f:
            f.write("no picture here")
        with self.assertRaisesRegex(ValueError, "not a photo facematch reads"):
            facematch.read_photo(self.path("notes.jpg"))

    def test_no_such_file(self):
        with self.assertRaisesRegex(ValueError, "no such file"):
            facematch.read_photo(self.path("gone.jpg"))

    def test_formats_read(self):
        for name in ("p.jpg", "p.png", "p.webp", "p.bmp"):
            cv2.imwrite(self.path(name), np.zeros((30, 40, 3), np.uint8))
            self.assertEqual(facematch.read_photo(self.path(name))[0].shape, (30, 40, 3), name)

    def test_camera_jpeg_with_a_preview_read(self):
        from PIL import Image
        photo, preview = Image.new("RGB", (40, 30)), Image.new("RGB", (20, 15))
        photo.save(self.path("camera.jpg"), format="MPO", save_all=True, append_images=[preview])
        with Image.open(self.path("camera.jpg")) as written:
            self.assertEqual(written.format, "MPO")
        self.assertEqual(facematch.read_photo(self.path("camera.jpg"))[0].shape, (30, 40, 3))

    def test_other_formats_refused(self):
        cv2.imwrite(self.path("p.tif"), np.zeros((30, 40, 3), np.uint8))
        with self.assertRaisesRegex(ValueError, "not a photo facematch reads"):
            facematch.read_photo(self.path("p.tif"))

    def test_other_formats_never_reach_their_decoder(self):
        from PIL import Image
        cv2.imwrite(self.path("p.tif"), np.zeros((30, 40, 3), np.uint8))
        Image.init()
        opened = mock.Mock(side_effect=SyntaxError)
        with mock.patch.dict(Image.OPEN, {"TIFF": (opened, None)}), self.assertRaises(ValueError):
            facematch.read_photo(self.path("p.tif"))
        opened.assert_not_called()

    def test_name_that_is_not_utf_8(self):
        # in a process of its own: cv2.imread ends it on such a name
        cv2.imwrite(self.path("p.png"), np.zeros((30, 40, 3), np.uint8))
        name = os.path.join(os.fsencode(self.directory.name), b"p\xe5.png")
        os.rename(self.path("p.png"), name)
        read = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                               "import facematch; print(facematch.read_photo(sys.argv[2])[0].shape)",
                               os.path.dirname(os.path.abspath(facematch.__file__)), name],
                              capture_output=True, text=True)
        self.assertEqual((read.returncode, read.stdout), (0, "(30, 40, 3)\n"), read.stderr)

    def test_file_over_what_the_decoder_takes(self):
        cv2.imwrite(self.path("p.bmp"), np.zeros((30, 40, 3), np.uint8))
        with mock.patch.object(facematch, "LARGEST_FILE", 100), self.assertRaisesRegex(ValueError, "over 2 GB"):
            facematch.read_photo(self.path("p.bmp"))

    def test_jpeg_cut_short_read_as_far_as_it_goes(self):
        picture = np.random.default_rng(1).integers(0, 255, (192, 256, 3), np.uint8)
        whole = cv2.imencode(".jpg", picture)[1].tobytes()
        for kept in (len(whole) - 2, len(whole) - 200, len(whole) // 2):
            with open(self.path("cut.jpg"), "wb") as f:
                f.write(whole[:kept])
            image, doubts = facematch.read_photo(self.path("cut.jpg"))
            # what the decoder makes of the file read from its name, the rest grey
            np.testing.assert_array_equal(image, cv2.imread(self.path("cut.jpg")))
            self.assertEqual(doubts, [facematch.BROKEN], kept)

    def test_jpeg_carved_at_a_fixed_length_said(self):
        picture = np.random.default_rng(2).integers(0, 255, (192, 256, 3), np.uint8)
        rng = np.random.default_rng(3)
        for options in ([], [cv2.IMWRITE_JPEG_PROGRESSIVE, 1], [cv2.IMWRITE_JPEG_RST_INTERVAL, 4]):
            whole = cv2.imencode(".jpg", picture, options)[1].tobytes()
            kept = whole[:len(whole) * 3 // 5]
            for after in (rng.integers(0, 256, 20000, np.uint8).tobytes(), bytes(20000),
                          cv2.imencode(".jpg", picture[::-1])[1].tobytes()):
                with open(self.path("carved.jpg"), "wb") as f:
                    f.write(kept + after)
                image, doubts = facematch.read_photo(self.path("carved.jpg"))
                self.assertEqual((image.shape, doubts), ((192, 256, 3), [facematch.BROKEN]), options)

    def test_whole_jpegs_of_every_make_without_doubts(self):
        from PIL import Image
        picture = np.random.default_rng(2).integers(0, 255, (192, 256, 3), np.uint8)
        made = [cv2.imencode(".jpg", picture, options)[1].tobytes()
                for options in ([], [cv2.IMWRITE_JPEG_PROGRESSIVE, 1], [cv2.IMWRITE_JPEG_RST_INTERVAL, 4],
                                [cv2.IMWRITE_JPEG_OPTIMIZE, 1], [cv2.IMWRITE_JPEG_QUALITY, 100])]
        for options in ({}, {"progressive": True}, {"subsampling": 0, "quality": 95}, {"exif": b"Exif\0\0MM"},
                        {"comment": b"a comment"}, {"icc_profile": b"\0" * 300}, {"restart_marker_rows": 1}):
            written = io.BytesIO()
            Image.fromarray(picture).save(written, "JPEG", **options)
            made.append(written.getvalue())
        made.append(made[0] + b"a trailer after the end mark")
        for number, data in enumerate(made):
            with open(self.path("whole.jpg"), "wb") as f:
                f.write(data)
            self.assertEqual(facematch.read_photo(self.path("whole.jpg"))[1], [], number)

    def test_whole_jpeg_without_doubts(self):
        cv2.imwrite(self.path("whole.jpg"), np.zeros((30, 40, 3), np.uint8))
        self.assertEqual(facematch.read_photo(self.path("whole.jpg"))[1], [])

    def test_other_kinds_cut_short_named(self):
        for name, kind in (("p.png", "PNG"), ("p.webp", "WebP"), ("p.bmp", "BMP")):
            picture = np.random.default_rng(1).integers(0, 255, (64, 48, 3), np.uint8)
            whole = cv2.imencode(name[1:], picture)[1].tobytes()
            with open(self.path(name), "wb") as f:
                f.write(whole[:len(whole) // 2])
            with self.assertRaisesRegex(ValueError, f"^a {kind} that cannot be decoded: damaged or cut short$"):
                facematch.read_photo(self.path(name))

    def test_header_only_jpeg_named(self):
        whole = cv2.imencode(".jpg", np.zeros((30, 40, 3), np.uint8))[1].tobytes()
        with open(self.path("head.jpg"), "wb") as f:
            f.write(whole[:whole.index(b"\xff\xda")])
        with self.assertRaisesRegex(ValueError, "a JPEG that cannot be decoded: damaged or cut short"):
            facematch.read_photo(self.path("head.jpg"))

    def test_empty_file_named(self):
        open(self.path("empty.jpg"), "wb").close()
        with self.assertRaisesRegex(ValueError, "not a photo facematch reads"):
            facematch.read_photo(self.path("empty.jpg"))

    def test_read_by_its_size(self):
        import tracemalloc
        cv2.imwrite(self.path("p.png"), np.zeros((30, 40, 3), np.uint8))
        tracemalloc.start()
        try:
            facematch.read_photo(self.path("p.png"))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 50_000_000)

    def test_grey_alpha_and_16_bit_made_colour(self):
        cv2.imwrite(self.path("grey.png"), np.zeros((30, 40), np.uint8))
        cv2.imwrite(self.path("alpha.png"), np.zeros((30, 40, 4), np.uint8))
        cv2.imwrite(self.path("deep.png"), np.zeros((30, 40, 3), np.uint16))
        for name in ("grey.png", "alpha.png", "deep.png"):
            image, _ = facematch.read_photo(self.path(name))
            self.assertEqual((image.shape, image.dtype), ((30, 40, 3), np.uint8), name)


class NoFaces:
    """A detector that finds nothing and keeps the sizes it was given."""

    def __init__(self):
        """Nothing looked at yet."""
        self.sizes = []

    def setInputSize(self, size):
        """Keep SIZE, the width and height looked at next."""
        self.sizes.append(size)

    def detect(self, image):
        """No faces in IMAGE, as OpenCV says it."""
        return 0, None


class EveryFace:
    """A detector that finds the same face, in the photo's own pixels, at
    every size it is given, and a face of its own at 320 pixels."""

    def __init__(self):
        """Nothing looked at yet."""
        self.sizes = []

    def setInputSize(self, size):
        """Keep SIZE, the width and height looked at next."""
        self.sizes.append(size)

    def detect(self, image):
        """The faces of IMAGE, scaled to its size, as OpenCV gives them."""
        scale = image.shape[1] / 2000
        rows = [[400, 400, 300, 300] + [0] * 10 + [0.9]]
        if image.shape[1] == 320:
            rows.append([1000, 200, 800, 800] + [0] * 10 + [0.8])
        return 0, np.array(rows, np.float32) * np.array([scale] * 14 + [1], np.float32)


class TestDetect(unittest.TestCase):
    """The sizes a photo is looked at in."""

    def test_every_size_looked_at_and_each_face_taken_once(self):
        faces = facematch.Faces.__new__(facematch.Faces)
        faces.detector = EveryFace()
        found = faces.detect(np.zeros((1000, 2000, 3), np.uint8))
        self.assertEqual(faces.detector.sizes, [(640, 320), (1280, 640), (320, 160)])
        np.testing.assert_allclose(found[:, :4], [[400, 400, 300, 300], [1000, 200, 800, 800]], rtol=1e-5)

    def test_same_face(self):
        def box(left, top, width, height):
            """A detector's row of this box."""
            return np.array([left, top, width, height] + [0] * 11, float)
        self.assertTrue(facematch.same_face(box(0, 0, 100, 100), box(10, 10, 100, 100)))
        self.assertTrue(facematch.same_face(box(0, 0, 400, 400), box(100, 100, 100, 100)))
        self.assertFalse(facematch.same_face(box(0, 0, 100, 100), box(80, 0, 100, 100)))
        self.assertFalse(facematch.same_face(box(0, 0, 100, 100), box(300, 300, 100, 100)))

    def test_each_size_once_and_never_made_larger(self):
        for longest, sides in [(2000, [640, 1280, 320]), (1280, [640, 1280, 320]), (1000, [640, 1000, 320]),
                               (640, [640, 320]), (500, [500, 320]), (320, [320]), (250, [250])]:
            faces = facematch.Faces.__new__(facematch.Faces)
            faces.detector = NoFaces()
            self.assertEqual(faces.detect(np.zeros((longest // 2, longest, 3), np.uint8)), [])
            self.assertEqual(faces.detector.sizes, [(side, side // 2) for side in sides])


def drawn_face(side):
    """A picture of SIDE by SIDE pixels of a drawn face the detector finds."""
    whole = 4 * side  # drawn large and made smaller, as a photo's edges are
    picture = np.full((whole, whole, 3), (120, 110, 100), np.uint8)
    skin, shade, hair = (150, 180, 225), (108, 130, 162), (35, 45, 60)

    def at(*shares):
        """SHARES of the side as pixels."""
        return tuple(int(share * whole) for share in shares)

    def oval(centre, axes, colour):
        """An oval of COLOUR at CENTRE, AXES its half width and height."""
        cv2.ellipse(picture, at(*centre), at(*axes), 0, 0, 360, colour, -1, cv2.LINE_AA)

    oval((.5, .42), (.31, .36), hair)
    oval((.5, .52), (.26, .36), skin)
    for x in (.39, .61):
        oval((x, .46), (.065, .045), shade)
        oval((x, .46), (.05, .025), (245, 245, 245))
        oval((x, .46), (.024, .024), hair)
        cv2.ellipse(picture, at(x, .39), at(.07, .03), 0, 200, 340, hair, *at(.015), cv2.LINE_AA)
    cv2.ellipse(picture, at(.5, .61), at(.045, .02), 0, 0, 180, shade, *at(.014), cv2.LINE_AA)
    oval((.5, .71), (.09, .03), (90, 90, 190))
    return cv2.resize(cv2.GaussianBlur(picture, (0, 0), .012 * whole), (side, side), interpolation=cv2.INTER_AREA)


class TestAlignment(unittest.TestCase):
    """A face put where the recogniser was trained to find it."""

    @staticmethod
    def matrix(landmarks):
        """The 2 by 3 matrix ALIGNED_FACE warps with for LANDMARKS."""
        with mock.patch.object(cv2, "warpAffine") as warp:
            facematch.aligned_face(None, np.asarray(landmarks, np.float32))
        return warp.call_args.args[1]

    def test_turned_scaled_and_moved_face_put_back(self):
        turn = 2.5 * np.array([[math.cos(0.7), -math.sin(0.7)], [math.sin(0.7), math.cos(0.7)]])
        matrix = self.matrix(facematch.LANDMARKS @ turn.T + [300, 120])
        np.testing.assert_allclose(matrix[:, :2], np.linalg.inv(turn), atol=1e-6)
        np.testing.assert_allclose(matrix @ [300, 120, 1], [0, 0], atol=1e-4)

    def test_as_insightface_aligns(self):
        # a face no turning fits exactly, and what InsightFace 0.7.3's estimate_norm says for it
        landmarks = [[103.2, 98.7], [146.9, 101.4], [127.3, 125.8], [105.1, 149.6], [141.2, 152.3]]
        expected = [[0.79844770, 0.04351742, -49.03625709], [-0.04351742, 0.79844770, -22.92396080]]
        np.testing.assert_allclose(self.matrix(landmarks), expected, atol=1e-4)

    def test_never_mirrored(self):
        matrix = self.matrix(facematch.LANDMARKS * [-1, 1])
        self.assertGreater(np.linalg.det(matrix[:, :2]), 0)

    def test_no_fit_for_landmarks_on_one_point(self):
        image = np.zeros((200, 200, 3), np.uint8)
        self.assertIsNone(facematch.aligned_face(image, np.full((5, 2), 60, np.float32)))
        self.assertIsNone(facematch.aligned_face(image, np.full((5, 2), np.nan, np.float32)))


class TestPhotosNamed(unittest.TestCase):
    """Every photo named on the command line is compared."""

    def test_candidate_given_more_than_once(self):
        named = facematch.command_line().parse_args(
            ["--master", "m.jpg", "--candidate", "a.jpg", "b.jpg", "--candidate", "c.jpg"])
        self.assertEqual(named.candidate, ["a.jpg", "b.jpg", "c.jpg"])


class TestManualPage(unittest.TestCase):
    """The manual page and --help tell of the same options."""

    def test_every_option_in_the_page(self):
        page = os.path.join(os.path.dirname(os.path.abspath(facematch.__file__)), "facematch.1.in")
        with open(page, encoding="utf-8") as f:
            text = f.read().replace("\\-", "-")
        options = text[text.index(".SH OPTIONS"):text.index(".SH THE PROBABILITY")]
        for action in facematch.command_line()._actions:
            for option in action.option_strings:
                self.assertRegex(options, rf"(?m)^\.[A-Z]+ (.*[ ,])?{option}( |$)")

    def test_default_confidence_in_the_page_and_the_help(self):
        default = facematch.command_line().get_default("detection_confidence")
        page = os.path.join(os.path.dirname(os.path.abspath(facematch.__file__)), "facematch.1.in")
        with open(page, encoding="utf-8") as f:
            self.assertIn(f"The default is {default};", f.read())
        self.assertIn(f"({default})", facematch.command_line().format_help())

    def test_words_of_each_probability(self):
        page = os.path.join(os.path.dirname(os.path.abspath(facematch.__file__)), "facematch.1.in")
        with open(page, encoding="utf-8") as f:
            text = f.read()
        for least, words in facematch.LABELS[:-1]:
            self.assertRegex(text, rf"(?m)^{least}% (and above|to \d+%)\t{words}$")
        self.assertRegex(text, rf"(?m)^below 5%\t{facematch.LABELS[-1][1]}$")


class TestNothingExtraLoaded(unittest.TestCase):
    """The engine loads nothing that speaks to the network."""

    def test_no_network_module_loaded(self):
        loaded = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                                 "import facematch; print(*sys.modules)",
                                 os.path.dirname(os.path.abspath(facematch.__file__))],
                                capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual({"requests", "urllib.request", "http.client", "ssl"} & set(loaded), set())


MODELS = os.environ.get("FACEMATCH_MODELS")
LFW = os.environ.get("FACEMATCH_LFW")


@unittest.skipUnless(MODELS, "FACEMATCH_MODELS names no directory of models")
class TestWithModels(unittest.TestCase):
    """The engine with its real models."""

    def setUp(self):
        """A temporary directory of the test's own, gone when it ends."""
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def run_json(self, *argv):
        """The JSON report of facematch run with ARGV and the models."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(facematch.main([*argv, "--models", MODELS, "--json"]), 0)
        return json.loads(out.getvalue())

    def test_no_face_in_a_blank_photo(self):
        blank = os.path.join(self.directory.name, "blank.png")
        cv2.imwrite(blank, np.full((480, 640, 3), 128, np.uint8))
        report = self.run_json("--master", blank, "--candidate", blank)
        self.assertEqual(report["errors"][-1], "no master photo with a face: nothing compared")

    def test_measures_as_insightface_does(self):
        # a made-up picture whose three colours differ, and the first of the 512 numbers
        # InsightFace 0.7.3 gives for it with this model, of unit length
        y, x = np.mgrid[0:112, 0:112]
        picture = np.stack([x * 2, y * 2, x + y], axis=-1).astype(np.uint8)
        vector = facematch.Faces(MODELS, 0.7).measure(picture)
        self.assertEqual(vector.shape, (512,))
        np.testing.assert_allclose((vector / np.linalg.norm(vector))[:12],
                                   [-0.0296, -0.0062, 0.0085, -0.0210, 0.0404, -0.0118,
                                    -0.0149, 0.0169, 0.0381, -0.0663, 0.0197, -0.0563], atol=0.001)

    def test_nothing_recorded_or_sent(self):
        # ONNX Runtime's telemetry writes its identifier and its events to the
        # home directory first; a setting of the caller's does not bring it back
        blank = os.path.join(self.directory.name, "blank.png")
        cv2.imwrite(blank, np.full((480, 640, 3), 128, np.uint8))
        home = os.path.join(self.directory.name, "home")
        os.mkdir(home)
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
        subprocess.run([sys.executable, "-I", facematch.__file__, "--master", blank, "--candidate", blank,
                        "--models", MODELS], env={**env, "HOME": home, "ORT_DISABLE_TELEMETRY": "0"},
                       capture_output=True, check=True)
        self.assertEqual([names for _, _, names in os.walk(home) if names], [])

    def test_every_face_of_a_crowd_found(self):
        crowd = np.tile(drawn_face(220), (8, 10, 1))
        self.assertEqual(len(facematch.Faces(MODELS, 0.7).detect(crowd)), 80)

    def test_close_up_found_at_every_size(self):
        close = drawn_face(1600)[400:1360, 352:1248]
        faces = facematch.Faces(MODELS, 0.7)
        for side in (320, 640, 700, 1000, 1280, 1300, 2000):
            photo = cv2.resize(close, (round(side * 896 / 960), side), interpolation=cv2.INTER_AREA)
            self.assertEqual(len(faces.detect(photo)), 1, side)

    def test_small_faces_beside_a_large_one_found(self):
        photo = np.full((3000, 4000, 3), (120, 110, 100), np.uint8)
        photo[100:1000, 100:1000] = drawn_face(900)
        for i in range(40):
            photo[1100 + i // 20 * 110:1190 + i // 20 * 110, 100 + i % 20 * 110:190 + i % 20 * 110] = drawn_face(90)
        self.assertEqual(len(facematch.Faces(MODELS, 0.7).detect(photo)), 41)

    def evidence(self, name, data):
        """The report of facematch on the photo NAME, holding DATA, against a
        master of a drawn face: the candidate's result or the warning naming it."""
        master, candidate = os.path.join(self.directory.name, "m.png"), os.path.join(self.directory.name, name)
        cv2.imwrite(master, drawn_face(300))
        with open(candidate, "wb") as f:
            f.write(data)
        report = self.run_json("--master", master, "--candidate", candidate)
        said = [e for e in report["errors"] if e.startswith(candidate + ":")]
        return [r for r in report["results"] if r["photo"] == candidate], said

    def test_what_evidence_holds_compared_or_named(self):
        scene = np.full((900, 1200, 3), (120, 110, 100), np.uint8)
        scene[100:400, 450:750] = drawn_face(300)
        jpeg = cv2.imencode(".jpg", scene)[1].tobytes()
        damaged = bytearray(jpeg)
        damaged[len(jpeg) * 3 // 4:len(jpeg) * 3 // 4 + 64] = bytes(range(1, 65))
        cut = facematch.BROKEN
        for name, data, compared, why in [
                ("cut.jpg", jpeg[:len(jpeg) * 3 // 5], True, cut),
                ("damaged.jpg", bytes(damaged), True, None),
                ("cut.png", cv2.imencode(".png", scene)[1].tobytes()[:5000], False, "a PNG that cannot be decoded"),
                ("cut.webp", cv2.imencode(".webp", scene)[1].tobytes()[:2000], False, "a WebP that cannot be"),
                ("cut.bmp", cv2.imencode(".bmp", scene)[1].tobytes()[:9000], False, "a BMP that cannot be"),
                ("tiny.png", cv2.imencode(".png", scene[:1, :1])[1].tobytes(), False, "no face found"),
                ("small.png", cv2.imencode(".png", scene[:12, :9])[1].tobytes(), False, "no face found"),
                ("empty.jpg", b"", False, "not a photo facematch reads"),
                ("notes.jpg", b"not a picture", False, "not a photo facematch reads")]:
            results, said = self.evidence(name, data)
            self.assertEqual(bool(results), compared, (name, said))
            if why:
                self.assertTrue(said and why in said[0], (name, said))
            elif not compared:
                self.assertTrue(said, name)

    def test_large_and_turned_photos_compared(self):
        from PIL import Image
        large = np.full((9000, 12000, 3), (120, 110, 100), np.uint8)
        large[3000:6000, 4500:7500] = drawn_face(3000)
        results, said = self.evidence("large.jpg", cv2.imencode(".jpg", large)[1].tobytes())
        self.assertEqual((len(results), said), (1, []))
        del large
        upright = np.full((600, 800, 3), (120, 110, 100), np.uint8)
        upright[150:450, 250:550] = drawn_face(300)
        turned = io.BytesIO()
        exif = Image.Exif()
        exif[0x0112] = 6  # shown turned a quarter clockwise
        Image.fromarray(np.ascontiguousarray(np.rot90(upright[:, :, ::-1]))).save(turned, "JPEG", exif=exif)
        results, said = self.evidence("turned.jpg", turned.getvalue())
        self.assertEqual((len(results), said), (1, []))
        self.assertGreater(results[0]["similarity"], 0.9)

    def test_calibration_without_its_curve_is_status_2(self):
        for name in (facematch.DETECTOR, facematch.RECOGNISER):
            os.symlink(os.path.join(os.path.realpath(MODELS), name), os.path.join(self.directory.name, name))
        with open(os.path.join(self.directory.name, "calibration.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(facematch.main(["--master", "a", "--candidate", "b",
                                             "--models", self.directory.name]), 2)

    def lfw_photo(self, name):
        """The LFW photo NAME, unpacked into the test's directory; its path."""
        with tarfile.open(LFW, "r:gz") as tar:
            tar.extract(name, self.directory.name, filter="data")
        return os.path.join(self.directory.name, name)

    @unittest.skipUnless(LFW, "FACEMATCH_LFW names no lfw.tgz")
    def test_large_photo_looked_at_smaller(self):
        original = self.lfw_photo("lfw/Tony_Blair/Tony_Blair_0001.jpg")
        canvas = np.full((1000, 1500, 3), 128, np.uint8)
        canvas[400:650, 700:950] = cv2.imread(original)
        large = os.path.join(self.directory.name, "large.png")
        cv2.imwrite(large, canvas)
        report = self.run_json("--master", original, "--candidate", large)
        # landmarks found at 0.43 of the size are a little coarser; a wrong scale would match far worse
        self.assertGreater(report["results"][0]["similarity"], 0.9)

    @unittest.skipUnless(LFW, "FACEMATCH_LFW names no lfw.tgz")
    def test_orientation_taken_from_exif(self):
        from PIL import Image
        original = self.lfw_photo("lfw/Tony_Blair/Tony_Blair_0001.jpg")
        sideways = os.path.join(self.directory.name, "sideways.jpg")
        with Image.open(original) as photo:
            exif = Image.Exif()
            exif[0x0112] = 6  # shown turned a quarter clockwise
            photo.transpose(Image.Transpose.ROTATE_90).save(sideways, exif=exif, quality=95)
        report = self.run_json("--master", original, "--candidate", sideways)
        self.assertGreater(report["results"][0]["similarity"], 0.9)

    @unittest.skipUnless(LFW, "FACEMATCH_LFW names no lfw.tgz")
    def test_same_person_ranked_above_another(self):
        names = ["lfw/George_W_Bush/George_W_Bush_0001.jpg", "lfw/George_W_Bush/George_W_Bush_0002.jpg",
                 "lfw/Tony_Blair/Tony_Blair_0001.jpg"]
        with tarfile.open(LFW, "r:gz") as tar:
            for name in names:
                tar.extract(name, self.directory.name, filter="data")
        master, same, other = (os.path.join(self.directory.name, n) for n in names)
        report = self.run_json("--master", master, "--candidate", other, same)
        self.assertEqual(report["errors"], [])
        self.assertEqual([r["photo"] for r in report["results"]], [same, other])
        self.assertGreater(report["results"][0]["probability"], 95)
        self.assertLess(report["results"][1]["probability"], 5)


if __name__ == "__main__":
    unittest.main()
