#!/usr/bin/env python3
# facematch.py --- Faces in candidate photos compared with master photos' face.
# Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.

"""Faces in candidate photos compared with master photos' face.

Finds the faces in one or more master photos of one person and in each
candidate photo, and says for each candidate how probable it is that it
shows the same person: the probability, its words on the ODNI's scale
(Almost certain ... Almost no chance) and the cosine similarity behind it,
the candidates ranked most probable first.

Faces are found with YuNet (OpenCV Zoo, MIT), aligned on their five
landmarks as InsightFace aligns them, and made 512 numbers by AuraFace-v1
(fal, Apache 2.0) run by ONNX Runtime. Several masters are averaged into one
template. A similarity becomes a probability by the
logistic curves in calibration.json, fitted on LFW at even odds
(calibrate.py): one for one face against one, others for templates of 2 to
5 masters, the likeliest of several faces in a photo weighed against the
best of as many strangers.
"""

import argparse
import json
import math
import os
import re
import sys

# ONNX Runtime otherwise keeps an identifier of this machine in the home directory
# and sends Microsoft what it runs on; it looks for this when it is loaded
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

import cv2
import numpy as np
import onnxruntime

# Decoding and finding faces are not quicker with more threads than this. The
# recogniser, where the time goes, is left at ONNX Runtime's one for each core.
cv2.setNumThreads(4)

VERSION = "1.3.2"

DETECTOR = "face_detection_yunet_2023mar.onnx"
RECOGNISER = "glintr100.onnx"

# The ODNI's words of estimative probability (ICD 203), each with the least
# probability, in percent, it is said for.
LABELS = [(95, "Almost certain"), (80, "Very likely"), (55, "Likely"), (45, "Even chance"),
          (20, "Unlikely"), (5, "Very unlikely"), (0, "Almost no chance")]


def label(percent):
    """The ODNI's words for a probability of PERCENT."""
    for least, words in LABELS:
        if percent >= least:
            return words


def models_directory(given):
    """The directory of the models: GIVEN, else inside this program's AppImage
    ($APPDIR/usr/share/facematch/models, when there is one: APPDIR may be
    another AppImage's that started this program), else models/ beside this
    file."""
    if given:
        return given
    inside = os.path.join(os.environ.get("APPDIR", ""), "usr/share/facematch/models")
    if os.environ.get("APPDIR") and os.path.isdir(inside):
        return inside
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")


# Where the recogniser was trained to find a face's landmarks in its square of
# FACE_SIDE pixels: the eyes, the nose, the corners of the mouth (ArcFace's
# template, as InsightFace gives it).
FACE_SIDE = 112
LANDMARKS = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                      [41.5493, 92.3655], [70.7299, 92.2041]])


def aligned_face(image, landmarks):
    """The face in IMAGE whose five landmarks are LANDMARKS, rows of x and y,
    as the recogniser takes it: turned, scaled and moved so that they come
    nearest to the template's in least squares, never mirrored; None when no
    turning and scaling does, as when they all fall on one point."""
    # as complex numbers, turning and scaling is one multiplication
    here = landmarks[:, 0].astype(float) + 1j * landmarks[:, 1]
    there = LANDMARKS[:, 0] + 1j * LANDMARKS[:, 1]
    spread = np.vdot(here - here.mean(), here - here.mean()).real
    if not (np.isfinite(spread) and spread > 0):
        return None
    turn = np.vdot(here - here.mean(), there - there.mean()) / spread
    move = there.mean() - turn * here.mean()
    matrix = np.array([[turn.real, -turn.imag, move.real], [turn.imag, turn.real, move.imag]])
    return cv2.warpAffine(image, matrix, (FACE_SIDE, FACE_SIDE), borderValue=0.0)


class Faces:
    """The detector and the recogniser, loaded once."""

    def __init__(self, directory, confidence):
        """Load the models from DIRECTORY; a face counts when the detector is
        at least CONFIDENCE (above 0, at most 1) sure of it."""
        # top_k is not the most faces found: it cuts the boxes before those of one face, several each, are merged
        self.detector = cv2.FaceDetectorYN.create(os.path.join(directory, DETECTOR), "", (320, 320),
                                                  score_threshold=confidence, nms_threshold=0.3, top_k=5000)
        self.recogniser = onnxruntime.InferenceSession(os.path.join(directory, RECOGNISER),
                                                       providers=["CPUExecutionProvider"])

    def embeddings(self, path):
        """The faces in the photo at PATH and what is doubtful about it: a list
        of each face as (embedding, area), the embedding of unit length, the
        area of the face's box in pixels, and a list of sentences, as READ_PHOTO
        gives them; an error when it cannot be read."""
        image, doubts = read_photo(path)
        faces = []
        for row in self.detect(image):
            landmarks = row[4:14].reshape(5, 2).astype(np.float32)
            face = aligned_face(image, landmarks)
            # one that cannot be aligned is told of as one that cannot be measured
            vector = np.full(512, np.nan) if face is None else self.measure(face)
            faces.append((vector / np.linalg.norm(vector), float(row[2] * row[3])))
        return faces, doubts

    def measure(self, face):
        """The 512 numbers the recogniser makes of FACE, as ALIGNED_FACE gives
        it: its colours in the order red, green, blue, from -1 to 1."""
        blob = cv2.dnn.blobFromImage(face, 1 / 127.5, (FACE_SIDE, FACE_SIDE), (127.5, 127.5, 127.5), swapRB=True)
        return self.recogniser.run(None, {self.recogniser.get_inputs()[0].name: blob})[0].flatten()

    def detect(self, image):
        """The faces YuNet finds in IMAGE, each a row of its box, landmarks
        and score in IMAGE's own pixels. It finds faces of moderate size, so a
        photo is looked at with its longest side made 640 pixels, 1280 (small
        faces far off) and 320 (a face that fills the photo); a photo smaller
        than one of these is looked at as it is in its place. A face found at
        more than one size is taken as it was first found, by SAME_FACE. The faces are then
        aligned on the photo itself, nothing of it lost."""
        height, width = image.shape[:2]
        longest = max(height, width)
        faces = []
        for side in dict.fromkeys(min(side, longest) for side in (640, 1280, 320)):
            scale = side / longest
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            small = image if scale == 1.0 else cv2.resize(image, size, interpolation=cv2.INTER_AREA)
            self.detector.setInputSize((small.shape[1], small.shape[0]))
            _, found = self.detector.detect(small)
            if found is not None and len(found):
                found = found.copy()
                found[:, :14] /= scale
                # the detector has merged the boxes of one look; those of a look before are asked here
                earlier = list(faces)
                faces.extend(row for row in found if not any(same_face(row, kept) for kept in earlier))
        return np.array(faces) if faces else []


def same_face(one, other):
    """Whether the boxes of the rows ONE and OTHER, as the detector gives them
    (left, top, width, height first), are of one face: they overlap by more
    than 0.3 of the two together, as the detector's own merging counts it, or
    by more than half of the smaller."""
    left, top = max(one[0], other[0]), max(one[1], other[1])
    right, bottom = min(one[0] + one[2], other[0] + other[2]), min(one[1] + one[3], other[1] + other[3])
    shared = max(0.0, right - left) * max(0.0, bottom - top)
    areas = one[2] * one[3], other[2] * other[3]
    return shared > 0.3 * (sum(areas) - shared) or shared > 0.5 * min(areas)


# The longest side a photo is made smaller to as it is decoded: a face is
# compared at 112 pixels, so more only costs work.
LONGEST_DECODED = 4000

# The kinds of photo read, as Pillow names them: OpenCV and Pillow read many
# more, but each decoder is code that untrusted files reach. A JPEG with more
# images after the first (a camera's preview, a phone's depth map) is read as
# the JPEG it starts with, which Pillow calls MPO.
FORMATS = ("JPEG", "PNG", "WEBP", "BMP")
READ = "JPEG, PNG, WebP or BMP"
KIND = {"JPEG": "JPEG", "MPO": "JPEG", "PNG": "PNG", "WEBP": "WebP", "BMP": "BMP"}

# How the kinds read begin, for naming one whose header is damaged or cut short;
# a BMP's two letters begin too many other files to be told by.
SIGNATURES = [(re.compile(rb"\xff\xd8\xff"), "JPEG"), (re.compile(rb"\x89PNG\r\n\x1a\n"), "PNG"),
              (re.compile(rb"RIFF....WEBP", re.S), "WebP")]

# The mark a JPEG ends with. The decoder takes a file that stops before it as
# one that ends there, the rest of the picture grey; from memory it gives
# nothing, so it is added.
JPEG_END = b"\xff\xd9"
BROKEN = ("the JPEG's picture data ends before its end mark, as in a file cut short or carved from a disk: "
          "part of the picture may be missing")

# OpenCV's decoder takes at most this many bytes.
LARGEST_FILE = 2 ** 31 - 1

# In a JPEG's picture data, 0xff begins a marker unless 0x00 (a 0xff of the
# data), a restart (0xd0 to 0xd7) or another 0xff follows it.
MARKER_IN_DATA = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
# The markers that may follow picture data: the end, and those between the
# scans of a progressive JPEG (tables, restart interval, number of lines,
# comments, application data).
AFTER_DATA = {0xd9, 0xc4, 0xcc, 0xda, 0xdb, 0xdc, 0xdd, 0xfe, *range(0xe0, 0xf0)}


def jpeg_broken_at(data):
    """Where the JPEG DATA stops being one, before its end mark: the length of
    DATA when it ends early, as a file cut short does, or the place where
    other data follows, as in a file carved from a disk at a fixed length;
    None when its segments, followed from the start, lead to its end mark.
    Other data is told by a marker that cannot be where it is, or a segment
    that does not end where the next begins. What follows the end mark, such
    as a camera's preview, is not looked at."""
    at = 2
    scanned = False
    while True:
        while data[at:at + 2] == b"\xff\xff":
            at += 1
        if at + 2 > len(data):
            return len(data)
        marker = data[at + 1]
        if data[at] != 0xff or (scanned and marker not in AFTER_DATA):
            return at
        if marker == 0xd9:
            return None
        if marker == 0x01 or 0xd0 <= marker <= 0xd7:
            at += 2
            continue
        if at + 4 > len(data):
            return len(data)
        at += 2 + int.from_bytes(data[at + 2:at + 4], "big")
        if marker == 0xda:
            scanned = True
            found = MARKER_IN_DATA.search(data, at)
            if found is None:
                return len(data)
            at = found.start()


REDUCED = {1: cv2.IMREAD_COLOR, 2: cv2.IMREAD_REDUCED_COLOR_2, 4: cv2.IMREAD_REDUCED_COLOR_4,
           8: cv2.IMREAD_REDUCED_COLOR_8}


def read_photo(path):
    """The photo at PATH decoded, its orientation as it says, and a list of
    what is doubtful about it, one sentence each: a large one at a half, a
    quarter or an eighth of its size, so that its longest side is at most
    LONGEST_DECODED pixels where that can be done; an error when it is
    missing, of a kind not in FORMATS, over a gigapixel or cannot be decoded.

    A JPEG that ends early, as a file cut short does, or whose picture data
    stops and other data follows, as in a file carved from a disk at a fixed
    length (JPEG_BROKEN_AT), is decoded as far as it goes, the rest grey, and
    said to be so. Other damage inside one is decoded as well as the decoder
    can and is not said.

    A JPEG is made smaller while it is decoded, and takes little memory; the
    other kinds are decoded whole first, three to seven bytes a pixel, a WebP
    with transparency the most, and a progressive JPEG three to six."""
    if not os.path.isfile(path):
        raise ValueError("no such file")
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None  # only the header is read, its size checked here
    # the file is opened once, so that the one checked is the one decoded, and read here:
    # cv2.imread crashes on a name that is not UTF-8
    with open(path, "rb") as photo:
        try:
            with Image.open(photo, formats=FORMATS) as header:
                width, height = header.size
                kind = KIND[header.format]
        except Exception:
            photo.seek(0)
            start = photo.read(16)
            kind = next((kind for signature, kind in SIGNATURES if signature.match(start)), None)
            if kind:
                raise ValueError(f"a {kind} that cannot be decoded: damaged or cut short") from None
            raise ValueError(f"not a photo facematch reads ({READ})") from None
        if width * height > 1_000_000_000:
            raise ValueError(f"{width} x {height} pixels, over a gigapixel: not read")
        # read by its size, as a buffer of the most there could be is taken from memory at once
        if os.fstat(photo.fileno()).st_size > LARGEST_FILE:
            raise ValueError("a file over 2 GB: not read")
        photo.seek(0)
        data = photo.read(os.fstat(photo.fileno()).st_size + 1)
    if len(data) > LARGEST_FILE:
        raise ValueError("a file over 2 GB: not read")
    factor = next((f for f in (1, 2, 4, 8) if max(width, height) / f <= LONGEST_DECODED), 8)
    image = cv2.imdecode(np.frombuffer(data, np.uint8), REDUCED[factor])
    broken = jpeg_broken_at(data) if kind == "JPEG" else None
    if broken is None:
        if image is not None:
            return image, []
    else:
        if image is None:
            image = cv2.imdecode(np.frombuffer(data[:broken] + JPEG_END, np.uint8), REDUCED[factor])
        if image is not None:
            return image, [BROKEN]
    raise ValueError(f"a {kind} that cannot be decoded: damaged or cut short")


def master_face(found):
    """The embedding of the main face of a master photo's FOUND faces, the
    largest; None when it could not be measured, as another face would be
    taken for the person looked for."""
    # the person a photo is of stands nearest; the detector may be surer of a sharp face behind
    largest = max(found, key=lambda f: f[1])[0]
    return largest if np.all(np.isfinite(largest)) else None


def load_calibration(directory):
    """How a similarity becomes a probability, from calibration.json in
    DIRECTORY: a dict with the slope and intercept of the curve for one master
    and, where they were calibrated, the spreads "same" and "different"
    (quantiles of the similarities of one person's photos and of strangers')
    and "templates", such a dict for each number of "masters". An error when a
    curve has no slope or intercept, a template no number of masters, or a
    spread is not rising numbers, at least two."""
    with open(os.path.join(directory, "calibration.json"), encoding="utf-8") as f:
        calibration = json.load(f)

    def number(value):
        """Whether VALUE is a finite number of JSON's."""
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

    templates = calibration.get("templates", []) if isinstance(calibration, dict) else None
    if not isinstance(templates, list) or not all(isinstance(t, dict) for t in templates):
        raise ValueError("calibration.json is not a curve and its templates")
    for entry in [calibration, *templates]:
        if not (number(entry.get("slope")) and number(entry.get("intercept"))):
            raise ValueError("calibration.json has a curve without a slope and an intercept")
        for spread in ("same", "different"):
            values = entry.get(spread, [0, 1])
            if not (isinstance(values, list) and len(values) > 1 and all(map(number, values))
                    and values == sorted(values)):
                raise ValueError(f"calibration.json has a spread \"{spread}\" that is not rising numbers")
        if ("same" in entry) != ("different" in entry):
            raise ValueError("calibration.json has a curve with one spread of the two")
    for entry in templates:
        if not (isinstance(entry.get("masters"), int) and entry["masters"] >= 1):
            raise ValueError("calibration.json has a template without its number of masters")
    return calibration


def curve(calibration, masters):
    """The entry of CALIBRATION for a template of MASTERS photos: the one in
    its "templates" for the most masters not above MASTERS, else its own."""
    fitting = [t for t in calibration.get("templates", []) if t["masters"] <= masters]
    return max(fitting, key=lambda t: t["masters"]) if fitting else calibration


def share_below(similarity, quantiles):
    """The share of the similarities whose evenly spaced QUANTILES are given
    that lie below SIMILARITY, between the quantiles by straight lines."""
    return float(np.interp(similarity, quantiles, np.linspace(0.0, 1.0, len(quantiles))))


def probability(similarity, calibration, faces=1, masters=1):
    """The probability, 0.01 to 0.99, that the likeliest of FACES faces in a
    photo, SIMILARITY alike to a template of MASTERS photos, is the person's,
    held within the ODNI's scale.

    The curve gives the odds for one face. Of several faces at most one is
    the person, and the best of many strangers is more alike than one: with
    F0 and F1 the shares of strangers' and of the person's own faces below
    SIMILARITY, the odds are (odds1 * F0 + (FACES - 1) * F1) / (FACES * F0).
    Without those shares in CALIBRATION, FACES changes nothing."""
    entry = curve(calibration, masters)
    # z is held to +-50, past which exp overflows and the answer is the same
    odds = math.exp(max(-50.0, min(50.0, entry["slope"] * similarity + entry["intercept"])))
    if faces > 1 and "different" in entry:
        # below every stranger seen, F0 is taken as half a step of its quantiles
        f0 = max(share_below(similarity, entry["different"]), 0.5 / (len(entry["different"]) - 1))
        odds = (odds * f0 + (faces - 1) * share_below(similarity, entry["same"])) / (faces * f0)
    # no calibration on a few thousand pairs supports a certainty beyond the scale
    return min(0.99, max(0.01, odds / (1.0 + odds)))


def once(paths):
    """PATHS in order, each file only under the first of its names."""
    return list({os.path.realpath(p): p for p in reversed(paths)}.values())[::-1]


def average(embeddings):
    """The template of several EMBEDDINGS of one person: their mean, made of
    unit length; None when they cancel out."""
    mean = np.mean(embeddings, axis=0)
    norm = np.linalg.norm(mean)
    return mean / norm if norm >= 1e-6 else None


def measured(found):
    """The faces of FOUND whose embeddings are finite numbers: a degenerate
    face can come out of the recogniser as NaN."""
    return [f for f in found if np.all(np.isfinite(f[0]))]


def compare(masters, candidates, faces, calibration):
    """The report comparing the photos CANDIDATES with the template of the
    photos MASTERS (paths, each photo taken once under the first name given
    for it), as a dict ready for JSON."""
    masters, candidates = once(masters), once(candidates)
    errors = []
    template = []
    for path in masters:
        try:
            found, doubts = faces.embeddings(path)
        except Exception as e:  # a photo OpenCV cannot read
            errors.append(f"{path}: {e}")
            continue
        errors += [f"{path}: {doubt}" for doubt in doubts]
        if not found:
            errors.append(f"{path}: no face found in this master photo")
            continue
        face = master_face(found)
        if face is None:
            errors.append(f"{path}: the largest face in this master photo could not be measured: not used")
            continue
        unmeasured = len(found) - len(measured(found))
        if unmeasured:
            errors.append(f"{path}: {unmeasured} of {len(found)} faces could not be measured")
        if len(found) > 1:
            errors.append(f"{path}: {len(found)} faces in this master photo; the largest taken")
        template.append(face)
    if not template:
        return {"masters": masters, "results": [], "errors": errors + ["no master photo with a face: nothing compared"]}
    agreement = None
    if len(template) > 1:
        agreement = min(float(np.dot(a, b)) for i, a in enumerate(template) for b in template[i + 1:])
    mean = average(template)
    if mean is None:
        return {"masters": masters, "results": [],
                "errors": errors + ["the master photos' faces cancel out: nothing compared"]}
    results = []
    for path in candidates:
        try:
            found, doubts = faces.embeddings(path)
        except Exception as e:
            errors.append(f"{path}: {e}")
            continue
        errors += [f"{path}: {doubt}" for doubt in doubts]
        if not found:
            errors.append(f"{path}: no face found")
            continue
        count, found = len(found), measured(found)
        if not found:
            errors.append(f"{path}: no face found that could be measured")
            continue
        if len(found) < count:
            errors.append(f"{path}: {count - len(found)} of {count} faces could not be measured; the rest compared")
        similarity = max(float(np.dot(mean, f[0])) for f in found)
        # the words are those of the percentage shown
        percent = round(100.0 * probability(similarity, calibration, len(found), len(template)), 1)
        results.append({"photo": path, "faces": count, "similarity": round(similarity, 4),
                        "probability": percent, "label": label(percent)})
    # held at 99% and 1%, many are ranked by their similarity
    results.sort(key=lambda r: (r["probability"], r["similarity"]), reverse=True)
    report = {"masters": masters, "model": "AuraFace-v1", "detector": "YuNet 2023mar",
              "calibration": calibration.get("source", ""), "results": results, "errors": errors}
    if agreement is not None:
        report["agreement"] = round(agreement, 4)
        report["agreement_probability"] = round(100.0 * probability(agreement, calibration), 1)
    return report


# What a name may hold that a terminal acts on: control characters, and the
# marks that change the order text is drawn in. The surrogates are the bytes of
# a name that is not UTF-8, as Python keeps them.
UNSHOWN = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


def shown(text):
    """TEXT, a file's name or a message holding one, as it is written to a
    terminal: on one line, with nothing the terminal would act on. A line
    end, a return and a tab are shown as \\n, \\r and \\t, another character
    of UNSHOWN by its code point, as \\u{1b}, and a byte that is not UTF-8 as
    \\xe5."""
    def escape(found):
        """The characters that stand for the one FOUND."""
        code = ord(found[0])
        if 0xdc80 <= code <= 0xdcff:
            return f"\\x{code - 0xdc00:02x}"
        return {"\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(found[0], f"\\u{{{code:x}}}")
    return UNSHOWN.sub(escape, text)


def text_report(report):
    """REPORT as lines of text, for a terminal."""
    lines = [f"master: {shown(m)}" for m in report["masters"]]
    if "agreement" in report:
        lines.append(f"agreement: {report['agreement']:.4f} ({report['agreement_probability']:.1f}% one person)")
    for e in report["errors"]:
        lines.append(f"warning: {shown(e)}")
    for r in report["results"]:
        lines.append(f"{r['probability']:5.1f}%  {r['label']:<17} similarity {r['similarity']:.4f}  "
                     f"{shown(r['photo'])}")
    return "\n".join(lines)


# What --help says before the options and after them.
ABOUT = """Find the faces in master photos of one person and in candidate photos, and
say for each candidate how probable it is that it shows the same person, the
most probable first. The photos may be JPEG, PNG, WebP or BMP."""
MORE = """examples:
  facematch --master a.jpg --candidate b.jpg c.jpg
  facematch --master a.jpg --master b.jpg --candidate photos/*.jpg --json

The exit status is 0 when the comparison ran, also when no photo had a face
(the report says so), and 2 for a wrong option or models that cannot be
loaded. man facematch says more."""


class Parser(argparse.ArgumentParser):
    """A parser of the command line whose messages show what they quote as
    SHOWN does: an unknown argument may be a file's name."""

    def error(self, message):
        """Print the usage and MESSAGE, shown, and end with status 2."""
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {shown(message)}\n")


def command_line():
    """The parser of facematch's command line, its options the public surface."""
    # a shortened name taken now would break when an option is added that begins the same way
    parser = Parser(prog="facematch", description=ABOUT, epilog=MORE, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--master", action="append", required=True, metavar="PHOTO",
                        help="a photo of the person looked for; given once for each, several are averaged")
    parser.add_argument("--candidate", nargs="+", action="extend", required=True, metavar="PHOTO",
                        help="the photos compared; may be given more than once")
    parser.add_argument("--detection-confidence", type=float, default=0.7,
                        help="how sure the detector must be for a face to count, above 0 and at most 1 (0.7)")
    parser.add_argument("--models", metavar="DIR", help="another directory of the models and calibration.json")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--version", action="version", version=f"facematch {VERSION}")
    return parser


def main(argv=None):
    """Compare the photos named on the command line ARGV (sys.argv's when None)
    and print the report; the exit status."""
    parser = command_line()
    args = parser.parse_args(argv)
    if not 0 < args.detection_confidence <= 1:
        parser.error("--detection-confidence must be above 0 and at most 1")
    directory = models_directory(args.models)
    try:
        faces = Faces(directory, args.detection_confidence)
        calibration = load_calibration(directory)
    except Exception as e:
        print(f"facematch: the models could not be loaded from {shown(directory)}: {shown(str(e))}", file=sys.stderr)
        return 2
    report = compare(args.master, args.candidate, faces, calibration)
    print(json.dumps(report) if args.json else text_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
