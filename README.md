# facematch

Read the manual:
[tuatara-editor.github.io/tuatara-facematch](https://tuatara-editor.github.io/tuatara-facematch/).

Candidate photos ranked by how probable it is that they show the person of one
or more master photos, each with its probability and the words the Office of
the Director of National Intelligence (ODNI) uses for it.

The photos are chosen in rimu, with its preview showing each: master photos
marked `M`, candidates marked `>`. The comparison runs in the background, shut
in Tuatara's sandbox, by the facematch engine: the AuraFace-v1 model run by ONNX
Runtime. One of the Tuatara project's packages, not part of the editor.

The manual says how to compare, what a probability means and where it should
not be trusted, how the photos are kept safe, and lists every command and
setting.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="media/facematch-light.gif">
  <img alt="Two reference photos of a woman marked as masters, nine photos marked as candidates, and the ranking, the most probable first, each photo in the preview" src="media/facematch.gif">
</picture>

## What it needs

- Tuatara 0.90.74 or later.
- The facematch engine, 1.2.0 or later, from this repository's
  [releases](https://github.com/Tuatara-Editor/tuatara-facematch/releases): a
  package for Fedora (40 or later), Ubuntu (22.04 or later), Debian (12 or
  later) or Arch, or an AppImage for other systems. Its source and its own
  README are in [engine/](engine/README.md).
- bubblewrap, which Tuatara shuts the engine in.
- curl, to fetch the engine when Tuatara is asked to.

Nothing is downloaded unasked, and an engine you installed is used first and
never replaced. The engine's README says how to build it yourself instead.

## Installing it, step by step

1. **Get the engine.** The short way is to leave it to Tuatara: with no engine
   on the PATH, `C-c f f` asks whether to fetch it, as `M-x package-fetch-program`
   does at any time. It is the AppImage (378 MB; 347 MB on aarch64), checked
   against the sum this package gives and kept in the package's own directory.
   Go on with step 2 then.

   Or install it yourself, checked against the release's list of sums. On
   Fedora:

   ```sh
   release=https://github.com/Tuatara-Editor/tuatara-facematch/releases/download/1.3.2
   curl -LO $release/facematch-1.3.2-1.x86_64.rpm
   curl -LO $release/SHA256SUMS
   sha256sum -c --ignore-missing SHA256SUMS
   sudo dnf install ./facematch-1.3.2-1.x86_64.rpm
   ```

   | System | File | Command |
   |---|---|---|
   | Fedora | `facematch-1.3.2-1.x86_64.rpm` | `sudo dnf install ./FILE` |
   | Fedora, aarch64 | `facematch-1.3.2-1.aarch64.rpm` | `sudo dnf install ./FILE` |
   | Ubuntu, Debian | `facematch_1.3.2-1_amd64.deb` | `sudo apt install ./FILE` |
   | Ubuntu, Debian, aarch64 | `facematch_1.3.2-1_arm64.deb` | `sudo apt install ./FILE` |
   | Arch, Omarchy | `facematch-1.3.2-1-x86_64.pkg.tar.zst` | `sudo pacman -U FILE` |

   The list of sums finds a damaged download, not a file swapped on the server.
   When Tuatara fetches the engine, the check that counts is the size and sum
   this package gives.

   Elsewhere, take `facematch-x86_64.AppImage` or `facematch-aarch64.AppImage`,
   check it the same way, make it executable with `chmod +x` and keep it where
   you like, such as `~/Applications/`.

2. **Trust the key that signs the package.** The package is signed, and Tuatara
   takes it only when the key is in your keyring. This is done once for all
   Tuatara-Editor packages. In a terminal, on the machine or in the container
   where Tuatara runs, fetch the key and look at it:

   ```sh
   curl -fsS https://github.com/YardQuit.gpg -o ~/yardquit.asc
   gpg --show-keys ~/yardquit.asc
   ```

   The fingerprint it shows must be this one, which gpg prints without the
   spaces:

   ```text
   9938 B239 826B 8623 8AF8 FCD8 174D 492D DF3F 6B9D
   ```

   If it is another, stop. If it is this one, import the key:

   ```sh
   gpg --import ~/yardquit.asc
   ```

   If Tuatara has already refused the package for want of the key, run
   `M-x package-update` after the import.
3. **Open your init file**: in Tuatara press `C-x C-f`, type
   `~/.config/tuatara/init.lisp` and press `RET`.
4. **Add this line** to it:

   ```lisp
   (load-package "facematch" :source "https://github.com/Tuatara-Editor/tuatara-facematch")
   ```

   For an AppImage, say where it is:

   ```lisp
   (load-package "facematch" :source "https://github.com/Tuatara-Editor/tuatara-facematch"
     :config
     (setf *facematch-program* "~/Applications/facematch-x86_64.AppImage"))
   ```

5. **Save** with `C-x C-s`, **quit** with `C-x C-c`, and **start Tuatara
   again**. Answer `y` when it asks whether to load facematch; it asks once.
6. **Check it**: `M-x self-check` says whether the engine is found.

## On a machine without internet

Tuatara compiles the package itself, so only fetching it and the engine need
the internet. On a machine with internet, fetch the engine as in step 1, and:

```sh
git clone https://github.com/Tuatara-Editor/tuatara-facematch
git -C tuatara-facematch verify-commit HEAD
```

The second command checks who signed the last commit. It needs the key from the
installing steps in the keyring of this machine too. Copy `~/yardquit.asc` along
with the directory, to check it on the other machine the same way.

Copy the directory and the checked engine to the other machine, the directory
for instance to `~/tuatara-packages/tuatara-facematch`. Install the engine
there, and name the directory in the init file:

```lisp
(load-package "facematch" :source "~/tuatara-packages/tuatara-facematch")
```

Carrying over the compiled files as well, so the other machine skips the
compiling, is in Tuatara's manual, under Packages, "On a machine without
internet".

## Credits

- InsightFace (MIT): how a face is aligned, and the template it is fitted to.
- AuraFace-v1, by fal (Apache 2.0): the face recognition model.
- YuNet, from OpenCV Zoo (MIT): the face detector.
- Labeled Faces in the Wild, University of Massachusetts, Amherst: the
  calibration's photos.
- The ODNI's Intelligence Community Directive (ICD) 203: the words of
  estimative probability.

## Licence

GPL-3.0-or-later; see `LICENSE` at the top of this repository. The models
and the libraries the engine carries keep their own licences, installed with it.

## Working on it

```sh
tools/test.sh
```

runs its tests against a Tuatara source tree: `../tuatara` beside this
repository, or `../../tuatara` beside the directory it is in, unless
`TUATARA_SOURCE` names another. The tests mark and compare in rimu, by keys,
with a stand-in engine run through the real sandbox. How a package is laid out
and which of Tuatara's names it may use are in Tuatara's
[HACKING.org](https://github.com/Tuatara-Editor/tuatara/blob/main/HACKING.org);
bug reports, ideas and how changes are made in
[CONTRIBUTING.md](CONTRIBUTING.md). The manual's source is in `doc/manual/`;
`tools/manual-html.sh` in a Tuatara tree, given this repository's directory,
makes its pages.
