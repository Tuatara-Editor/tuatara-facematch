# engine/download.sh --- Download a file and check it before it is used: sourced by the other scripts.
# Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.
# shellcheck shell=bash
#
# checked_download URL FILE SHA256  makes FILE the file at URL, taken over
# HTTPS only (a redirect too) and kept only when its SHA-256 is SHA256: when
# FILE is there with that sum nothing is downloaded, and a download that has
# another is removed and said so on the error output, returning 1. Tuatara's
# tools/fetch.sh has one that is called the same way.
checked_download() {
  if echo "$3  $2" | sha256sum -c --status 2>/dev/null; then return 0; fi
  if ! curl -sSfL --proto '=https' --proto-redir '=https' --retry 3 \
    --connect-timeout 30 --max-time 1200 -o "$2.part" "$1"; then
    rm -f "$2.part"
    echo "$1 could not be downloaded" >&2
    return 1
  fi
  if ! echo "$3  $2.part" | sha256sum -c --status; then
    rm -f "$2.part"
    echo "$1 is not the file expected: not used" >&2
    return 1
  fi
  mv "$2.part" "$2"
}
