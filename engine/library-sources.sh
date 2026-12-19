#!/usr/bin/env bash
# Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.
# Make build/facematch-library-sources.tar.zst: the sources of the libraries
# that facematch's AppImages and packages carry under the GNU Lesser General
# Public License or the GPL with GCC's runtime exception, to be published
# beside them. They come inside the OpenCV and numpy files that
# requirements.txt pins: FFmpeg (libavcodec, libavformat, libavutil,
# libswresample, libswscale), and GCC's libquadmath and libgfortran.
# The versions are those the pinned files carry; look again when one of the
# two is moved (strings on libavutil gives FFmpeg's, OpenCV's
# sboms/auditwheel.cdx.json gives GCC's). Every download is pinned by its
# SHA-256.
# Usage: ./library-sources.sh
set -euo pipefail
build="$(cd "$(dirname "$0")" && pwd)/build"
cache="$build/cache"
stage="$build/library-sources"
out="$build/facematch-library-sources.tar.zst"
mkdir -p "$cache"

source_file() {  # download $1 to the cache unless it is there with SHA-256 $2; print its path
  local file="$cache/${1##*/}"
  if ! echo "$2  $file" | sha256sum -c --status 2>/dev/null; then
    curl -sSfL -o "$file.part" "$1"
    if ! echo "$2  $file.part" | sha256sum -c --status; then
      rm -f "$file.part"
      echo "$1 is not the file expected: not used" >&2
      exit 1
    fi
    mv "$file.part" "$file"
  fi
  echo "$file"
}
ffmpeg="$(source_file https://ffmpeg.org/releases/ffmpeg-8.1.2.tar.xz \
  464beb5e7bf0c311e68b45ae2f04e9cc2af88851abb4082231742a74d97b524c)"
gcc="$(source_file https://ftp.gnu.org/gnu/gcc/gcc-8.5.0/gcc-8.5.0.tar.xz \
  d308841a511bb830a6100397b0042db24ce11f642dab6ea6ee44842e5325ed50)"

rm -rf "$stage"
mkdir -p "$stage/facematch-library-sources"
cp "$ffmpeg" "$stage/facematch-library-sources/"
tar -xJf "$gcc" -C "$stage/facematch-library-sources" gcc-8.5.0/libquadmath gcc-8.5.0/libgfortran \
  gcc-8.5.0/COPYING gcc-8.5.0/COPYING.LIB gcc-8.5.0/COPYING3 gcc-8.5.0/COPYING3.LIB gcc-8.5.0/COPYING.RUNTIME
cat > "$stage/facematch-library-sources/README" <<'EOF'
The sources of the libraries under the LGPL, or the GPL with GCC's runtime
exception, that facematch carries inside OpenCV and numpy:

- FFmpeg 8.1.2, as released by ffmpeg.org. How opencv-python builds it is in
  github.com/opencv/opencv-python, docker/.
- libquadmath and libgfortran of GCC 8.5.0, whose complete source is
  gcc-8.5.0.tar.xz at ftp.gnu.org. The builds carried are AlmaLinux 8's
  package of that version (libgfortran-8.5.0-28.el8_10.alma.1).
EOF
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$stage" -cf - facematch-library-sources |
  zstd -T0 -19 -q -f -o "$out"
rm -rf "$stage"
echo "$out"
