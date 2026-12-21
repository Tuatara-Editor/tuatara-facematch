# Changelog

## 1.3.2

More faces are found. A limit of 50 was taken for the number of faces, but
the detector applies it to its first boxes, several for each face, so a photo
of more than about 20 faces lost some without a word: of 80 drawn faces, 37
were found, now 80. And a photo was looked at at 640 pixels, then 1280, then
320 only until one of them found a face, so one face near the camera hid the
small ones far off: of 40 drawn faces of 90 pixels beside one of 900 in a photo
4000 pixels wide, 1.3.1 found the large one alone. Every size is looked at now
and a face found at more than one is taken once. Faces down to about a 45th of
the photo's longest side are found; smaller ones can still be missed. A person
in such a photo could be missed, and the probability counted too few faces.
**Compare again photos of crowds, or with people far off, that were ranked
with an earlier version.** A photo with a face takes about twice as long to
look through: 165 ms where 1.3.1 took 80, for one drawn face in 12 megapixels. A
photo with none takes as long as before.

A face that cannot be measured is said in the report, and a master photo whose
largest face cannot be is not used: before, the next largest, perhaps a
bystander's, was taken for the person looked for.

A JPEG cut short is compared as far as it goes, as 1.3.1 did, now with a
warning that part of the picture may be missing, and so is one whose picture
data stops and other data follows, as in a file carved from a disk at a fixed
length. A PNG, WebP or BMP that is damaged or cut short is named as one, where
it was "not a photo facematch reads".

Close-ups are found at every size. A photo whose longest side is 321 to 1280
pixels was never looked at at 320 pixels, where a face that fills the photo is
found; from 1281 pixels it was.

A photo whose name is not UTF-8 is read. Before, it crashed the program and no
candidate was ranked.

In the report for a terminal, and when an argument is refused, a photo's name
can no longer send the terminal escape sequences or begin a line of its own:
such characters are written as their codes.

Only the decoders of the kinds of photo read are offered a file. A file of
another kind is "not a photo facematch reads (JPEG, PNG, WebP or BMP)",
without the name of its kind.

A `calibration.json` without its curve, or with a template or a spread that
cannot be used, is refused when it is loaded, with status 2. The names of
options must be given whole: `--cand` was taken for `--candidate`.

The AppImage carries the licences of the runtime it begins with, which has
libfuse (LGPL) linked into it, and the release's library sources have the
source of that runtime and all its parts. Both were missing.

`calibrate.py` counts its bands of probability on the folds the curve never
saw; the README has them. Those in `calibration.json` were counted on the
pairs the curve was fitted on. A photo whose largest face cannot be measured
is left out of a calibration and no longer spoils it. The curves are unchanged.

On LFW's 13,233 photos the same pixels are decoded and the same faces are
found at the same places, with the same scores, as by 1.3.1, so the
calibration and its probabilities are unchanged.

## 1.3.1

`--candidate` given more than once compares every photo named. Earlier
versions compared only those after the last one and said nothing of the rest.
Tuatara names all its candidates after one `--candidate`, so its rankings were
complete.

## 1.3.0

facematch no longer lets ONNX Runtime report to Microsoft. The Linux builds
of ONNX Runtime 1.31, which facematch 1.1.0 took up, do so unless they are
stopped, and that was missed: facematch 1.1.0, 1.2.0 and 1.2.1, run from a
terminal on a machine with internet, could send the system's name and
version, the processor, the program's path and an identifier made for the
machine, and kept them in `~/.cache/Microsoft/DeveloperTools/.onnxruntime/`,
which can be deleted. The events looked at named no photo and no result. Run
by Tuatara, facematch has no network and nothing was sent. A test now checks
that nothing is recorded.

facematch is kept with the Tuatara package it drives, in `engine/` of
github.com/Tuatara-Editor/tuatara-facematch, and released from there. Earlier
releases came from YardQuit/facematch.

Each release has an AppImage for aarch64 beside the one for x86_64, of the
same versions of everything in it, and packages for Fedora and Ubuntu on both
and for Arch on x86_64. A manual page is installed with them, and `--help` is
shorter and has examples.

InsightFace is no longer carried. facematch used two small parts of it, the
fit of a face's landmarks to ArcFace's template and the call of the model,
and has its own now, which agree with InsightFace's to within 0.0001 pixels
and 0.0005 in similarity. With it go 44 of 51 Python packages and the compiler
the build needed. Python comes without its debugging symbols, and the AppImage
is 378 MB in place of 541.

The licence of flatbuffers, which was missing, is carried, and the sources of
the libraries under the LGPL are a file of the release.

## 1.2.1

`calibrate.py` also scores its held-out crowds and templates as facematch
1.1.0 did, with the curve for one face whatever the masters and faces.
`calibration.json` carries those scores; its curves are unchanged. Against
1.1.0, templates of 2 to 5 masters bring the held-out log loss of a photo
of one face from 0.034-0.047 to 0.016-0.035, and of a photo of 30 faces
from 0.25-0.31 to 0.024-0.050.

## 1.2.0

The probability counts the faces in a candidate photo and the masters in
the template, so the numbers change for crowd photos and several masters
(hence 1.2.0). The curve was fitted for one face against one
face. The likeliest of many strangers is more alike than one stranger, so
crowd photos were given too high a probability: a similarity of 0.35 was
96.7% in a photo of 30 faces and is now 50.4%. A template averaged from
several masters is more alike to the person than one photo; templates of 2
to 5 masters now have curves of their own. calibration.json gains the
spreads of both kinds of similarity, the template curves and a held-out
check on crowds made of LFW faces; an older facematch reads it as before,
and facematch given an older one behaves as before. The curve for one face
is now engine 1.1.0's own, 0.0004 less steep.

`calibrate.py` pins LFW: it takes the archive `lfw.tgz` in place of an
unpacked directory, checks it and `pairs.txt` against SHA-256 sums before
reading anything, and unpacks the photos into a temporary directory. LFW's
site is gone; the README names the figshare copies.

Both engines were calibrated again on the pinned files. 1.0.0 gives the
shipped curve and scores to the last digit, so the files are the ones the
calibration of 2026-10-11 used. 1.1.0 is as accurate: 98.83% right at 50%
on held-out folds, log loss 0.0454, Brier score 0.0098, the same pairs in
each band, the curve's slope 0.0004 lower. `calibration.json` stays.

Tests, run in the build container by `./build-appimage.sh --test` and by the
release workflow before it builds. They pin the command-line options and the
text and JSON reports, which the Tuatara package relies on.

Photos are read only when they are JPEG, PNG, WebP or BMP; anything else
is refused with a warning. OpenCV carries decoders for many more formats
(TIFF, JPEG 2000, HDR and others), each of them code an untrusted photo
reaches. A missing file now says "no such file".

A label now always belongs to the percentage shown: 94.96% was printed as
"95.0% Very likely", where the scale says "Almost certain". Candidates held
at 99% or 1% are ranked by their similarity instead of the order given. A
photo named twice is compared once; one photo given twice as master no
longer reports that it agrees with itself. A face the recogniser cannot
measure is reported, not given "Almost no chance" and NaN in the JSON.
facematch.py turns off a library's update check itself, so a run from
source stays offline too. Inside another AppImage it no longer looks for
its models in that AppImage.

`calibrate.py` reads LFW's files from the same open file it checked, leaves
out a fold whose pairs were all skipped instead of crashing, and stops when
the similarities separate the pairs completely.

`build-appimage.sh` makes its container again when the one it finds was
made for the project in another directory, which could no longer start, or
for another Python or image; it mounts the download cache read-only, does
not keep a container whose setup failed, refuses an unknown option, and
has a `--calibrate` mode. The README's calibration steps did not work as
written; they now use that mode.

## 1.1.0

The stack under the engine moved to current versions: Python 3.12.7 to
3.14.10, numpy 1.26.4 (no longer supported) to 2.5.4, ONNX Runtime 1.19.2
to 1.31.1, OpenCV 4.10 to 4.14 and Pillow 12.3 to 13.0, with the packages
they need; coloredlogs, humanfriendly, sympy and mpmath are no longer in it.
Pillow 13.0 fixes 41 advisories, among them overflows in decoders of photo
formats that the engine opens. InsightFace stays 0.7.3.

The calibration of 2026-10-11 still holds. On 54 test photos the faces and
landmarks found are the same, every similarity is within 0.0005 of 1.0.0's
and every probability within 0.2 points; rankings change only between
photos less than 0.0003 apart. The small change comes from the face
alignment, where numpy 2 rounds in another order; ONNX Runtime gives the
same embeddings for the same aligned face.

## 1.0.0

First release as a project of its own; before, it was the engine in the
facematch package of tuatara-packages.

Faces found by YuNet 2023mar, aligned with InsightFace's `norm_crop` and
compared by AuraFace-v1, each candidate given the probability that it shows
the person of the master photos, from the logistic curve fitted on LFW on
2026-10-11, with the ODNI's words for it. One AppImage, built from pinned
downloads: files by SHA-256, the models by commit, the Python packages by the
hashes in `requirements.txt`. `--version` is new.
