# facematch

A small program that finds the faces in master photos and candidate photos
and says, for each candidate, how probable it is that it shows the same
person: the probability, the ODNI's words for it (ICD 203, *Almost certain*
to *Almost no chance*) and the similarity behind it, the candidates ranked
most probable first.

It runs on its own from a terminal, and it is the engine of the facematch
package for the Tuatara editor, kept in the directory above this one, which
chooses the photos in its file lists and shows the ranking beside them.

| Step | What does it | Licence |
|---|---|---|
| Find the faces and their five landmarks | YuNet 2023mar (OpenCV Zoo) | MIT |
| Align each face | five landmarks fitted to ArcFace's template, as InsightFace does | — |
| Make it 512 numbers | AuraFace-v1's `glintr100.onnx` (fal), run by ONNX Runtime | Apache 2.0 |
| Similarity to probability | a logistic curve fitted on LFW (`calibration.json`) | — |

Only AuraFace's own model file is taken from its repository: the other files
there carry the names of InsightFace's research-only models.

## Getting it

Each release has `facematch-x86_64.AppImage` and `facematch-aarch64.AppImage`,
each one file with everything in it, and their `SHA256SUMS`. They run on Linux
with glibc 2.39 or later on the processor they name, install nothing and never
go on the internet.

```sh
release=https://github.com/Tuatara-Editor/tuatara-facematch/releases/latest/download
curl -LO "$release/facematch-$(uname -m).AppImage"
curl -LO "$release/SHA256SUMS"
sha256sum -c --ignore-missing SHA256SUMS
chmod +x facematch-*.AppImage
mkdir -p ~/Applications && mv facematch-*.AppImage ~/Applications/
```

For Tuatara, name it in `~/.config/tuatara/init.lisp`; `M-x check-health`
says whether it is found:

```lisp
(load-package "facematch" :source "https://github.com/Tuatara-Editor/tuatara-facematch"
  :config
  (setf *facematch-program* "~/Applications/facematch-x86_64.AppImage"))
```

Tuatara never downloads it: what runs is the file you checked.

## Running it

```sh
facematch-x86_64.AppImage --master a.jpg --master b.jpg \
    --candidate c.jpg d.jpg [--json]
```

prints each candidate, the most probable first, with its probability (from
1% to 99%, the ends of the ODNI's scale), the words for it and its
similarity; candidates held at 99% or 1% are ranked by their similarity. A
master's face is the largest in its photo; a candidate's is whichever of its
faces is likeliest. Several master photos are averaged into one template,
and how alike they are is printed first. A photo named twice is compared
once.

The photos may be JPEG, PNG, WebP or BMP; any other kind is refused with a
warning, as each decoder is code that an untrusted file reaches.

The probability counts how many faces a candidate photo has and how many
masters made the template. The best of many strangers is more often a close
match than one stranger, so the same similarity is less probable in a crowd:
0.35 is 96.7% for a photo of one face and 50.4% for the likeliest of 30. A
template of several masters is more alike to the person than one photo, so
it has curves of its own (see Calibrating).

YuNet finds faces of moderate size, so a large photo (a camera's, a close-up
profile picture) is looked at made smaller, its longest side 640 pixels (then
1280 or 320 if that finds none); each face is then aligned and compared on the
photo itself, at full detail. LFW's photos are smaller than that, so the
calibration is untouched by it.

`--detection-confidence` (0.7 unless given) is how sure the detector must be
for a face to count; `--models` names another folder of the models and
`calibration.json`; `--version` says which facematch it is.

## Building it

```sh
./build-appimage.sh
```

makes `build/facematch-x86_64.AppImage` (or `-aarch64`, on a machine of that
processor) in an Ubuntu 24.04 podman container:
a relocatable Python (python-build-standalone 3.14), numpy 2.5, ONNX Runtime
1.31, OpenCV 4.14 and Pillow 13.0, the two models with their licences,
`facematch.py` and `calibration.json`. Nothing is compiled.
Every download is pinned: files by their SHA-256, the models by the commit of
their repository too, and the Python packages by the hashes in
`requirements.txt`. Downloads are kept in `build/cache/`.

`FACEMATCH_PROCESSOR=aarch64 ./build-appimage.sh` builds for the other
processor, where qemu is set up to run its programs; it is much slower.

`requirements.txt` holds one hash for each file pip chooses in the container:
one for a package that is the same everywhere, two for one built for each
processor, x86_64 first. To remake it, install the pins of the engine (numpy,
ONNX Runtime, OpenCV, Pillow) into the container's Python, take `pip freeze
--all` without pip, `pip download --no-deps` those versions and write each
with its file's SHA-256, checked against the digest PyPI shows for that file.

A release is made by pushing a version tag (`1.2.1`): the workflow runs the
tests, builds the AppImage from that tag and runs it, on a machine of each
processor, and publishes both with their `SHA256SUMS`.

## Testing

```sh
./build-appimage.sh --test
FACEMATCH_LFW=lfw.tgz ./build-appimage.sh --test
```

runs the tests in `tests/` with the container's Python and the models, the
same as the AppImage's. The second form also gives it the pinned `lfw.tgz`
(see Calibrating), from which a few photos are compared as faces; without it
those tests are skipped. Besides that archive, the tests read only files
they make themselves.

The first run sets up the container as a build does, and every run needs the models in
`build/cache/` and `calibration.json`. The workflows run the tests
without `lfw.tgz`, so those comparing faces from it are run only here.

## Calibrating

A similarity is not a probability. `calibrate.py` runs the same pipeline over
LFW's standard protocol (`pairs.txt`: ten folds of 300 same-person and 300
different-person pairs), fits a logistic curve P(same | similarity) on nine
folds and scores it on the tenth, ten times, then writes the curve fitted on
all pairs to `calibration.json` with the held-out scores, how the
probabilities hold in bands, and how the similarities of each kind of pair
are spread (201 quantiles).

Templates of 2 to 5 masters get curves of their own, fitted the same way on
LFW's people with enough photos: some of a person's photos averaged as
facematch averages masters, compared with another photo of theirs and with
a stranger's, up to five trials a person, the folds split by person. A
template of more than five masters takes the curve for five.

For the likeliest of N faces in a photo, at most one of them the person,
facematch takes the curve's odds for one face and the shares F0 and F1 of
strangers' and of the person's own similarities below s:

```
odds = (odds for one face × F0 + (N − 1) × F1) / (N × F0)
```

which for one face is the curve itself. `calibrate.py` checks this on
crowds made of LFW faces, on folds the curves never saw, half of them with
the person among strangers of their fold.

```sh
./build-appimage.sh --calibrate lfw.tgz pairs.txt
```

runs `calibrate.py` with the container's Python and the models, and writes
the curve to `build/calibration.json`, to be compared with
`calibration.json` before it takes its place. Similarities that separate the
pairs completely have no best curve; `calibrate.py` then says so and stops.

LFW's own site is gone; scikit-learn keeps copies on figshare
(`https://ndownloader.figshare.com/files/5976018` for `lfw.tgz`,
`.../5976006` for `pairs.txt`). `calibrate.py` checks both against the
SHA-256 sums it pins and stops on any other file; the archive is unpacked
into a temporary folder for the run. The pinned files have the MD5 sums
torchvision recorded from the original site.

The pairs are half the same person, so the probabilities are at **even prior
odds**: they say how the photos change the odds, starting from 50%. LFW is
news photography, mostly frontal and well lit; photos met in practice vary
more.

The calibration of 2026-10-11 on LFW: 98.8% of pairs right at 50% on folds
the curve never saw (±0.3%), Brier score 0.010; see `calibration.json` for the
bands. Engine 1.1.0 keeps that curve: on the same photos its similarities are
within 0.0005 of 1.0.0's (see `CHANGELOG.md`). Run again on 2026-11-12 with
the pinned LFW files, 1.0.0 gives the curve and scores above to the last
digit, and 1.1.0 the same held-out scores and bands with a slope 0.0004
lower.

The calibration of 2026-11-29 takes engine 1.1.0's curve for one face and
adds the rest. Templates of 2 to 5 masters are 99.5% to 99.7% right at 50%
on held-out folds. Each `crowds` entry of `calibration.json` scores the same
held-out trials three ways: as facematch 1.1.0 did (the curve for one face,
whatever the masters and faces), with the curve of the template size alone,
and counting the faces as well. Held-out log loss:

| Masters | Faces | 1.1.0 | Template curve | Counting faces |
|---|---|---|---|---|
| 1 | 1 | 0.052 | 0.052 | 0.052 |
| 1 | 30 | 0.212 | 0.193 | 0.098 |
| 3 | 1 | 0.040 | 0.029 | 0.029 |
| 3 | 30 | 0.268 | 0.085 | 0.049 |
| 5 | 1 | 0.034 | 0.016 | 0.016 |
| 5 | 30 | 0.305 | 0.054 | 0.024 |

Each step does better for every crowd and template size checked, and so
does the Brier score.

## Licence

GPL-3.0-or-later; see `LICENSE`. The models keep their own licences, which
the AppImage carries in `usr/share/facematch/licenses/`.
