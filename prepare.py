#!/usr/bin/env python3
"""Reconstruct an editable build tree without touching the checkout's sources."""
import hashlib
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "bitcoin-classic-devnet.tar.gz"
CHECKSUM = "8548711d0499a170dadb3042a4bad038e2d011393e542992085478b544007f93"
TARGET = HERE / "build-source"
MARKER = ".classic-generated"
if not ARCHIVE.is_file() or hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() != CHECKSUM:
    sys.exit("Source archive failed its SHA-256 check. Restore the published archive.")
if TARGET.is_symlink() or TARGET.exists() and not (TARGET / MARKER).is_file():
    sys.exit("Refusing to replace a directory we did not create.")
with tempfile.TemporaryDirectory(dir=HERE, prefix="build-staging-") as tmp:
    root = Path(tmp) / "source"
    root.mkdir()
    with tarfile.open(ARCHIVE, "r:gz") as arc:
        for f in arc:
            if not (f.isdir() or f.isfile()) or Path(f.name).is_absolute() or ".." in Path(f.name).parts:
                sys.exit("Unexpected archive entry")
            if f.isfile():
                dest = root / f.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(arc.extractfile(f).read())
                dest.chmod(0o755 if f.mode & 0o111 else 0o644)
    for folder in ("src", "classic", "hosting", "explorer"):
        base = HERE / folder
        for f in base.rglob("*"):
            if not f.is_file() or f.is_symlink() or f.suffix in (".log", ".pyc") or "__pycache__" in f.parts:
                continue
            dest = root / f.relative_to(HERE)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
            if f.suffix == ".sh":
                dest.chmod(0o755)
    if (HERE / "CMakeLists.txt").is_file():
        shutil.copyfile(HERE / "CMakeLists.txt", root / "CMakeLists.txt")
    (root / MARKER).write_text("Generated build tree. Make changes in the repository root.\n")
    if TARGET.exists():
        TARGET.rename(Path(tmp) / "previous")
    root.rename(TARGET)
print("Verified and prepared build-source. Run cd build-source before the build.")
