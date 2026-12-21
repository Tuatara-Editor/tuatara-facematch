#!/usr/bin/env bash
# engine/packaging/distro-packages.sh --- Make facematch into Fedora, Ubuntu and Arch packages.
# Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.
# Make build/packages/ at the top of this repository: a Fedora package (.rpm),
# an Ubuntu package (.deb) and an Arch package (.pkg.tar.zst) of facematch, as
# Tuatara's tools/distro-packages.sh makes Tuatara's. Each holds what the
# AppImage does: its Python with ONNX Runtime and OpenCV in
# /usr/lib/facematch/, facematch.py with the models in /usr/share/facematch/,
# the manual page, the licences in /usr/share/licenses/facematch/, and the
# command facematch in /usr/bin. Of the system they need only the C and C++
# runtimes and zlib. Each is made by its system's own tool (rpmbuild,
# dpkg-deb, makepkg) in a container of the image Tuatara pins in its
# tools/containers.sh, read from the Tuatara source tree
# tools/tuatara-source.sh finds; the containers are kept between runs.
# They are for this machine's processor (x86_64 or aarch64). Arch has no
# aarch64 system of its own (Arch Linux ARM is another project), so on
# aarch64 there is no Arch package, and Fedora and Ubuntu are made when none
# is named.
#
# --appimage FILE packages the contents of that AppImage, so that a release's
# packages hold the very files of the AppImage beside them; without it one is
# built (engine/build-appimage.sh). The version is the one the program
# reports. The packager is TUATARA_PACKAGER ("Name <address>"), else the
# project's name with a no-reply address.
#
# --check installs each package made in a new container of its system's image
# with nothing else installed but man. There it runs facematch --version,
# checks that the manual page is clean roff and that man shows it, and
# compares a photo without a face, which loads both models, reads the photo
# and looks for faces; the container is removed after.
# Usage: engine/packaging/distro-packages.sh [--check] [--appimage FILE] [fedora] [ubuntu] [arch]
# (all three when none is named, Fedora and Ubuntu on aarch64)
# shellcheck disable=SC2154  # fedora_image, ubuntu_image, arch_image: Tuatara's tools/containers.sh
set -euo pipefail
engine="$(cd "$(dirname "$0")/.." && pwd)"
root="$(dirname "$engine")"
usage="Usage: engine/packaging/distro-packages.sh [--check] [--appimage FILE] [fedora] [ubuntu] [arch]"

check=""
appimage=""
systems=()
while [ $# -gt 0 ]; do
  case "$1" in
    --check) check=t ;;
    --appimage) appimage="$(realpath "${2:?$usage}")"; shift ;;
    fedora|ubuntu|arch) systems+=("$1") ;;
    *) echo "$usage" >&2; exit 1 ;;
  esac
  shift
done
processor="$(uname -m)"
case "$processor" in
  x86_64) deb_processor=amd64 ;;
  aarch64) deb_processor=arm64 ;;
  *) echo "distro-packages.sh: no packages are made for $processor" >&2; exit 1 ;;
esac
if [ ${#systems[@]} -eq 0 ]; then
  systems=(fedora ubuntu)
  [ "$processor" = aarch64 ] || systems+=(arch)
elif [ "$processor" = aarch64 ] && [[ " ${systems[*]} " = *" arch "* ]]; then
  echo "distro-packages.sh: Arch has no aarch64 system to make a package for" >&2
  exit 1
fi

. "$root/tools/tuatara-source.sh"
tuatara_source "$root"
# shellcheck source=/dev/null
. "$TUATARA_SOURCE/tools/containers.sh"
# every podman command below comes after this: with another HOME or data
# directory podman would lose the containers running on this account
own_environment_p

if [ -z "$appimage" ]; then
  "$engine/build-appimage.sh" >/dev/null
  appimage="$engine/build/facematch-$processor.AppImage"
fi
out="$root/build/packages"
stage="$out/root"
rm -rf "$stage" "$out/squashfs-root"
mkdir -p "$stage/usr/bin" "$stage/usr/lib/facematch" "$stage/usr/share/licenses"
chmod +x "$appimage"
(cd "$out" && "$appimage" --appimage-extract >/dev/null)
unpacked="$out/squashfs-root/usr"
mv "$unpacked/python" "$stage/usr/lib/facematch/python"
mv "$unpacked/share/facematch/licenses" "$stage/usr/share/licenses/facematch"
mv "$unpacked/share/facematch" "$unpacked/share/man" "$stage/usr/share/"
# the AppImage's runtime is not in a package, nor are its licences
rm -rf "$out/squashfs-root" "$stage/usr/share/licenses/facematch/appimage-runtime"
cat > "$stage/usr/bin/facematch" <<'EOF'
#!/bin/sh
# an AppImage that started this one would be looked in for the models
unset APPDIR
export OMP_NUM_THREADS=4 MALLOC_ARENA_MAX=2
exec /usr/lib/facematch/python/bin/python3 -I /usr/share/facematch/facematch.py "$@"
EOF
cat > "$stage/usr/share/licenses/facematch/README" <<'EOF'
LICENSE-facematch is facematch's own licence, the other files here those of
the models and of flatbuffers. The libraries' are beside them, under
/usr/lib/facematch/python/lib/python3.14/: LICENSE.txt (Python), and in
site-packages/ each NAME.dist-info/ and onnxruntime/. The sources of those
under the LGPL are facematch-library-sources.tar.zst, a file of each release.
EOF
chmod -R u=rwX,go=rX "$stage"
chmod 0755 "$stage/usr/bin/facematch"

version="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$stage/usr/share/facematch/facematch.py")"
release=1
packager="${TUATARA_PACKAGER:-Tuatara Editor <tuatara-editor@users.noreply.github.com>}"
url=https://github.com/Tuatara-Editor/tuatara-facematch
rpm_file="facematch-$version-$release.$processor.rpm"
deb_file="facematch_$version-${release}_$deb_processor.deb"
arch_file="facematch-$version-$release-$processor.pkg.tar.zst"
package_file() { case "$1" in fedora) echo "$rpm_file" ;; ubuntu) echo "$deb_file" ;; arch) echo "$arch_file" ;; esac; }
summary="Say how probable it is that photos show the same person"
description="facematch finds the faces in master photos of one person and in candidate
photos, and ranks the candidates by how probable it is that they show the
same person, with the words the Office of the Director of National
Intelligence uses for each probability. It runs on this machine alone and
is the engine of the facematch package for the Tuatara editor."
# facematch's, then those of what it carries: the models, Python, and the
# libraries in its packages, as their own licence files give them
licences=(GPL-3.0-or-later Apache-2.0 MIT MIT-CMU BSD-2-Clause BSD-3-Clause PSF-2.0 LGPL-2.1-or-later
          "GPL-3.0-or-later WITH GCC-exception-3.1" OpenSSL)
licence="$(printf ' AND %s' "${licences[@]}")"
licence="${licence# AND }"

# $1 a container, $2 a place in it: the staged files copied there
put_stage() {
  podman exec "$1" rm -rf "$2"
  podman exec "$1" mkdir -p "$2"
  podman cp "$stage/." "$1:$2/root"
}

fedora() {
  local container=facematch-package-fedora
  pinned_container "$container" "$fedora_image" 'dnf -y -q install rpm-build >/dev/null'
  refresh_container "$container" 'dnf -y -q upgrade --refresh >/dev/null'
  put_stage "$container" /tmp/package
  # the files are built already: no debug package, no stripping, nothing
  # rpmbuild would do to them after %install. What the libraries carried need
  # of each other is not the system's to give, so nothing is worked out from
  # them; what they need of the system is named.
  podman exec -i "$container" sh -c 'cat > /tmp/package/facematch.spec' <<EOF
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
Name: facematch
Version: $version
Release: $release
Summary: $summary
License: $licence
URL: $url
Packager: $packager
ExclusiveArch: $processor
AutoReqProv: no
Requires: glibc >= 2.28
Requires: libstdc++
Requires: libgcc
Requires: zlib-ng-compat

%description
$description

%install
cp -a /tmp/package/root/. %{buildroot}/

%files
/usr/bin/facematch
/usr/lib/facematch
/usr/share/facematch
/usr/share/man/man1/facematch.1*
%license /usr/share/licenses/facematch

%changelog
* $(LC_ALL=C date -u '+%a %b %d %Y') $packager - $version-$release
- facematch $version
EOF
  podman exec "$container" rpmbuild -bb --quiet --define "_topdir /tmp/package/rpm" /tmp/package/facematch.spec
  rm -f "$out"/facematch-*.rpm
  podman cp "$container:/tmp/package/rpm/RPMS/$processor/$rpm_file" "$out/"
  podman exec "$container" rm -rf /tmp/package
}

ubuntu() {
  local container=facematch-package-ubuntu deb=/tmp/package/root
  pinned_container "$container" "$ubuntu_image" 'true'
  refresh_container "$container" \
    'apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -qq >/dev/null'
  put_stage "$container" /tmp/package
  podman exec "$container" sh -c "mkdir -p $deb/DEBIAN $deb/usr/share/doc/facematch &&
    { cat $deb/usr/share/licenses/facematch/README; echo; cat $deb/usr/share/licenses/facematch/LICENSE-facematch; } \
      > $deb/usr/share/doc/facematch/copyright"
  podman exec -i "$container" sh -c "cat > $deb/DEBIAN/control" <<EOF
Package: facematch
Version: $version-$release
Architecture: $deb_processor
Maintainer: $packager
Installed-Size: $(du -sk --apparent-size "$stage" | cut -f1)
Depends: libc6 (>= 2.28), libstdc++6, libgcc-s1, zlib1g
Section: graphics
Priority: optional
Homepage: $url
Description: $summary
 ${description//$'\n'/$'\n' }
EOF
  podman exec "$container" dpkg-deb --root-owner-group -Zzstd --build "$deb" "/tmp/package/$deb_file" >/dev/null
  rm -f "$out"/facematch_*.deb
  podman cp "$container:/tmp/package/$deb_file" "$out/"
  podman exec "$container" rm -rf /tmp/package
}

arch() {
  local container=facematch-package-arch
  pinned_container "$container" "$arch_image" 'pacman -Syu --noconfirm --needed -q fakeroot >/dev/null &&
    useradd --create-home packager'
  refresh_container "$container" 'pacman -Syu --noconfirm -q >/dev/null'
  put_stage "$container" /tmp/package
  podman exec -i "$container" sh -c 'cat > /tmp/package/PKGBUILD' <<EOF
pkgname=facematch
pkgver=$version
pkgrel=$release
pkgdesc="$summary"
arch=($processor)
url="$url"
license=($(printf "'%s' " "${licences[@]}"))
depends=(glibc gcc-libs zlib)
options=('!strip' '!debug' 'staticlibs' 'libtool')

package() {
  cp -a "\$startdir/root/." "\$pkgdir/"
}
EOF
  podman exec "$container" chown -R packager /tmp/package
  podman exec --user packager --workdir /tmp/package --env PACKAGER="$packager" "$container" \
    makepkg --nodeps --noconfirm >/dev/null
  rm -f "$out"/facematch-*.pkg.tar.zst
  podman cp "$container:/tmp/package/$arch_file" "$out/"
  podman exec "$container" rm -rf /tmp/package
}

# $1 a system, $2 its image, $3 the command that installs its package
# /tmp/package/FILE there: installed in a new container of this processor's
# image, then run; the container is removed whether it passes or not. The image
# is named with its processor because a pinned digest names every processor's
# image, and the store may hold another's.
check_package() {
  local container="facematch-check-$1" file status=0
  file=$(package_file "$1")
  podman rm -f -t 0 "$container" >/dev/null 2>&1 || true
  podman run -d --name "$container" --arch "$deb_processor" "$2" sleep infinity >/dev/null
  podman exec "$container" mkdir -p /tmp/package &&
  podman cp "$out/$file" "$container:/tmp/package/$file" &&
  podman exec "$container" sh -c "$3" >/dev/null &&
  podman exec --user nobody --workdir /tmp --env version="$version" "$container" sh -c '
    set -e
    [ "$(facematch --version)" = "facematch $version" ]
    page=/usr/share/man/man1/facematch.1.gz
    [ -s $page ] || { echo "the manual page is not installed" >&2; exit 1; }
    # groff warns rather than fails on most of what it cannot read
    said=$(zcat $page | groff -t -ww -man -Tutf8 -z 2>&1)
    [ -z "$said" ] || { echo "the manual page is not clean roff: $said" >&2; exit 1; }
    MAN_KEEP_FORMATTING=1 man -P cat facematch > /tmp/page.txt
    grep -q "how probable it is that photos show" /tmp/page.txt ||
      { echo "man facematch does not show the page" >&2; exit 1; }
    /usr/lib/facematch/python/bin/python3 -I -c "
import numpy, cv2
cv2.imwrite(\"/tmp/grey.png\", numpy.full((480, 640, 3), 128, numpy.uint8))"
    said=$(facematch --master grey.png --candidate grey.png --json)
    # both warnings: the second alone is also what a photo that cannot be read gives
    none="grey.png: no face found in this master photo"
    case "$said" in
      *"\"errors\": [\"$none\", \"no master photo with a face: nothing compared\"]}"*) ;;
      *) echo "facematch said: $said" >&2; exit 1 ;;
    esac' || status=$?
  podman rm -f -t 0 "$container" >/dev/null
  if [ "$status" -ne 0 ]; then
    echo "$1: $file failed its check" >&2
    exit 1
  fi
  echo "$1: $file installs and runs"
}

for system in "${systems[@]}"; do
  "$system"
done
rm -rf "$stage"
if [ -n "$check" ]; then
  for system in "${systems[@]}"; do
    case "$system" in
      # nodocs, set in the Fedora image, would leave the manual page out; so
      # would the rules the Ubuntu and Arch images have for it
      fedora) check_package fedora "$fedora_image" \
        "dnf -y -q --setopt=tsflags= --setopt=install_weak_deps=False install /tmp/package/$rpm_file man-db" ;;
      ubuntu) check_package ubuntu "$ubuntu_image" \
        "sed -i '\\|^path-exclude=/usr/share/man/|d' /etc/dpkg/dpkg.cfg.d/excludes &&
         rm -f /usr/bin/man && dpkg-divert --quiet --local --rename --remove /usr/bin/man && apt-get update -qq &&
         DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends /tmp/package/$deb_file man-db" ;;
      arch) check_package arch "$arch_image" "sed -i '\\|^NoExtract *= *usr/share/man/|d' /etc/pacman.conf &&
              pacman -Sy --noconfirm -q && pacman -U --noconfirm /tmp/package/$arch_file &&
              pacman -S --noconfirm --needed -q man-db" ;;
    esac
  done
fi
for system in "${systems[@]}"; do
  echo "$out/$(package_file "$system")"
done
