#!/usr/bin/env bash
# Run from a clean release checkout on Linux. Only committed files enter the tarball.
set -euo pipefail
version=$(git show HEAD:VERSION)
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && $1 == "v$version" ]] || { echo "Tag and VERSION differ" >&2; exit 1; }
input=$2
out=$3
base="PCB-Assist-$version"
sha=$(git rev-parse HEAD)
zip="$input/PCB-Assist-Portable-x64.zip"
unzip -tq "$zip"
[[ $(unzip -p "$zip" revision.txt | tr -d '\r') == "$sha" ]]
[[ $(unzip -p "$zip" VERSION | tr -d '\r') == "$version" ]]
mkdir "$out"
cp "$zip" "$out/$base-Windows-x64-Portable.zip"
cp "$input/PCB-Assist-Setup-x64.exe" "$out/$base-Windows-x64-Setup.exe"
git archive --format=tar --prefix="$base/" --add-virtual-file="$base/revision.txt:$sha" HEAD |
    gzip -n > "$out/$base-Linux.tar.gz"
cd "$out"
[[ $(tar xOf "$base-Linux.tar.gz" "$base/revision.txt") == "$sha" ]]
sha256sum "$base"-* > SHA256SUMS.txt
sha256sum -c SHA256SUMS.txt
