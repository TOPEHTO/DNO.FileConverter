#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
top="$PWD/build"
mkdir -p "$top/SOURCES"
pkg=dno-fileconverter-0.1.0
tar --exclude=__pycache__ --transform="s,^,$pkg/," -czf "$top/SOURCES/$pkg.tar.gz" README.md requirements*.txt dno tests packaging docs
rpmbuild --define "_topdir $top" -ba packaging/dno-fileconverter.spec
