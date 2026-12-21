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

Each [release](https://github.com/Tuatara-Editor/tuatara-facematch/releases) has, for
x86_64 and aarch64, packages for Fedora and Ubuntu, an AppImage for other
systems, and for x86_64 a package for Arch, with `SHA256SUMS` of them all. The
package's [README](../README.md#installing-it-step-by-step) has the commands.
The packages put `facematch` on the PATH, with a manual page (`man facematch`),
and need only the C and C++ runtimes and zlib; the AppImage is one file that
installs nothing and runs where glibc is 2.28 or later.

Tuatara fetches the AppImage only when you answer yes to its question, and
keeps it only when its SHA-256 is the one written in the package; one you
installed yourself is used first and never replaced.

facematch never goes on the internet. ONNX Runtime, as Microsoft publishes it,
tells Microsoft about the machine it runs on unless it is stopped; facematch
stops it before it is loaded, and a test checks that nothing is recorded.
Versions 1.1.0 to 1.2.1 did not (see `CHANGELOG.md`).

## Running it

```sh
facematch --master a.jpg --master b.jpg \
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
warning, as each decoder is code that an untrusted file reaches. A photo over
a gigapixel is refused too. A large JPEG is made smaller as it is decoded; the
other kinds are decoded whole, which takes three to seven bytes of memory a
pixel, a WebP with transparency the most, so a gigapixel PNG takes about 3 GB
however small its file is, and a progressive JPEG takes three to six bytes a
pixel.

A JPEG that ends early, as a file cut short does, or whose picture data stops
and other data follows, as in a file carved from a disk at a fixed length, is
compared as far as it goes, the rest of the picture grey, with a warning that
part of it may be missing. Of 1018 LFW photos cut at random and followed by
random bytes, zeros, another photo or text, 1016 were told; of 13,233 whole
LFW photos and JPEGs of other makes, none. Other damage inside a JPEG is
decoded as well as the decoder can, and only the decoder's own messages on
standard error tell of it.
A PNG, WebP or BMP that is damaged or cut short is not compared, and the
warning says so.

Photos' names are printed with whatever a terminal would act on written as its
code: `\u{1b}` for an escape, `\n` for a line end, `\xe5` for a byte that is not
UTF-8. The JSON report has them as JSON writes them.

The probability counts how many faces a candidate photo has and how many
masters made the template. The best of many strangers is more often a close
match than one stranger, so the same similarity is less probable in a crowd:
0.35 is 96.7% for a photo of one face and 50.4% for the likeliest of 30. A
template of several masters is more alike to the person than one photo, so
it has curves of its own (see Calibrating).

YuNet finds faces of moderate size, so a photo is looked at with its longest
side made 640 pixels, 1280 (small faces far off) and 320 (a face that fills
the photo), and a face found at more than one of them is taken once. A photo
is never made larger: one of 1000 pixels is looked at at 640, 1000 and 320.
Each face is then aligned and compared on the photo itself, at full detail.
LFW's photos are 250 pixels and looked at once, so the calibration is
untouched by it. Every face found is compared, however many there are.

Faces down to about a 45th of the photo's longest side are found (90 pixels in a
photo 4000 wide); smaller ones are found less and less often, as measured about
two in three of a 65th and from none to two in five of a 90th, and one missed is
missed without a word. A face that cannot be measured is said in the report;
when it is a master photo's largest, that photo is not used, as another face in
it would be taken for the person looked for.

`--detection-confidence` (0.7 unless given) is how sure the detector must be
for a face to count; `--models` names another directory of the models and
`calibration.json`; `--version` says which facematch it is.

## Building it

```sh
./build-appimage.sh
```

makes `build/facematch-x86_64.AppImage` (or `-aarch64`, on a machine of that
processor) in an Ubuntu 24.04 podman container:
a relocatable Python (python-build-standalone 3.14), numpy 2.5, ONNX Runtime
1.31, OpenCV 4.14 and Pillow 13.0, the two models with their licences,
`facematch.py` and `calibration.json`. Nothing is compiled. The program the
AppImage begins with, the AppImage project's runtime, has libraries linked into
it, libfuse (LGPL) among them; their licences go in too.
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

```sh
packaging/distro-packages.sh --check
```

makes the packages of the same files in `build/packages/` at the top of the
repository, installs each in a new container and runs it there. It needs a
Tuatara source tree beside this repository, for the images Tuatara pins.
`./library-sources.sh` gathers the sources of the LGPL libraries carried
(FFmpeg in OpenCV, GCC's runtime libraries in OpenCV and numpy, libfuse in the
AppImage's runtime, with all that runtime is made of), which each release has
as `facematch-library-sources.tar.zst`.

A release is made by pushing a version tag (`1.3.2`): the workflow tests and
builds it all from that tag, on a machine of each processor, and publishes it
with its `SHA256SUMS`.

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

The first run sets up the container as a build does, and every run needs the
models in `build/cache/` and `calibration.json`. The workflows run the tests
without `lfw.tgz`, so those comparing faces from it are run only here.

## Calibrating

A similarity is not a probability. `calibrate.py` runs the same pipeline over
LFW's standard protocol (`pairs.txt`: ten folds of 300 same-person and 300
different-person pairs), fits a logistic curve P(same | similarity) on nine
folds and scores it on the tenth, ten times, then writes the curve fitted on
all pairs to `calibration.json` with the held-out scores, how the held-out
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
into a temporary directory for the run. The pinned files have the MD5 sums
torchvision recorded from the original site.

The pairs are half the same person, so the probabilities are at **even prior
odds**: they say how the photos change the odds, starting from 50%. LFW is
news photography, mostly frontal and well lit; photos met in practice vary
more.

The calibration of 2026-10-11 on LFW: 98.8% of pairs right at 50% on folds the
curve never saw (±0.3%), Brier score 0.010. Engine 1.1.0 keeps that curve: on
the same photos its similarities are within 0.0005 of 1.0.0's (see
`CHANGELOG.md`). Run again on 2026-11-12 with the pinned LFW files, 1.0.0 gives
the curve and scores above to the last digit, and 1.1.0 the same held-out
scores and bands with a slope 0.0004 lower.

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

The `bands` of the `calibration.json` shipped were counted on the pairs its
curve was fitted on, not on held-out ones, and flatter it a little.
`calibrate.py` counts them on the held-out folds since 2026-12-20, when a run
with the pinned files gave the same held-out scores, curves within 0.002 of
the slopes shipped, and these bands, the figures to rely on:

| Probability given | Pairs | One person |
|---|---|---|
| 0% to 5% | 2781 | 0.9% |
| 5% to 20% | 202 | 8.4% |
| 20% to 45% | 51 | 21.6% |
| 45% to 55% | 13 | 38.5% |
| 55% to 80% | 24 | 70.8% |
| 80% to 95% | 54 | 96.3% |
| 95% to 100% | 2875 | 99.97% |

## Licence

GPL-3.0-or-later; see `LICENSE`. The models and libraries keep their own
licences: the packages have them in `/usr/share/licenses/facematch/`, where
`README` says where the libraries' are, and the AppImage in
`usr/share/facematch/licenses/`, those of its runtime in `appimage-runtime/`
there.
