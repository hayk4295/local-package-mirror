"""A read-only-by-default store for explicitly imported local package artifacts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile


LABEL = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
CHUNK = 1024 * 1024


def label(value):
    if not LABEL.fullmatch(value):
        raise ValueError("name and version must use 1–64 lowercase letters, digits, dots, underscores or hyphens")
    return value


def directory(path, create=False):
    if create:
        path.mkdir(exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"not a plain directory: {path}")
    return path


def plain_file(path):
    # Refuse symlinks and special files, including pipes that can hang a reader.
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"not a regular file: {path}")
    return path


def checksum(path, destination=None):
    sha = hashlib.sha256()
    size = 0
    with plain_file(path).open("rb") as source:
        while chunk := source.read(CHUNK):
            sha.update(chunk)
            size += len(chunk)
            if destination is not None:
                destination.write(chunk)
    return sha.hexdigest(), size


def record_path(root, name, version, create=False):
    folder = directory(root / "index", create)
    return directory(folder / label(name), create) / (label(version) + ".json")


def blob_path(root, digest, create=False):
    if not DIGEST.fullmatch(digest):
        raise ValueError("SHA-256 must be 64 lowercase hexadecimal characters")
    return directory(root / "objects", create) / digest


def read_record(path, name, version):
    with plain_file(path).open("r", encoding="utf-8") as f:
        record = json.load(f)
    if (
        not isinstance(record, dict)
        or set(record) != {"schema", "name", "version", "sha256", "bytes"}
        or type(record["schema"]) is not int
        or record["schema"] != 1
        or record["name"] != name
        or record["version"] != version
        or not isinstance(record["sha256"], str)
        or not DIGEST.fullmatch(record["sha256"])
        or type(record["bytes"]) is not int
        or record["bytes"] < 0
    ):
        raise ValueError(f"invalid manifest: {path.name}")
    return record


def atomic_install(temp_path, target):
    """Publish completed data without overwriting an existing ref or object."""
    try:
        os.link(temp_path, target)
        return True
    except FileExistsError:
        return False


def import_artifact(root, name, version, source, expected=None):
    label(name)
    label(version)
    if expected is not None and not DIGEST.fullmatch(expected):
        raise ValueError("expected SHA-256 must be 64 lowercase hexadecimal characters")
    directory(root, create=True)
    ref = record_path(root, name, version, create=True)
    objects = directory(root / "objects", create=True)
    # A temporary object is private until its contents have been hashed.
    with NamedTemporaryFile(dir=objects) as temp:
        digest, size = checksum(source, temp)
        if expected is not None and digest != expected:
            raise ValueError("import refused: SHA-256 does not match the expected value")
        record = {"schema": 1, "name": name, "version": version, "sha256": digest, "bytes": size}
        if ref.exists() or ref.is_symlink():
            if read_record(ref, name, version) != record:
                raise ValueError(f"{name} {version} already points to different bytes")
            verify(root, record)
            return record
        temp.flush()
        obj = blob_path(root, digest)
        if not atomic_install(temp.name, obj):
            verify(root, record)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=ref.parent) as temp:
        json.dump(record, temp, sort_keys=True)
        temp.write("\n")
        temp.flush()
        if not atomic_install(temp.name, ref) and read_record(ref, name, version) != record:
            raise ValueError(f"{name} {version} already points to different bytes")
    return record


def verify(root, record):
    path = blob_path(root, record["sha256"])
    digest, size = checksum(path)
    if (digest, size) != (record["sha256"], record["bytes"]):
        raise ValueError(f"integrity check failed for {record['name']} {record['version']}")
    return path.resolve()


def all_records(root):
    for folder in sorted(directory(root / "index").iterdir()):
        directory(folder)
        name = label(folder.name)
        for path in sorted(folder.glob("*.json")):
            version = label(path.stem)
            yield read_record(path, name, version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True, help="dedicated local directory; its parent must exist")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("import", help="copy a local artifact into the repository")
    add.add_argument("name")
    add.add_argument("version")
    add.add_argument("file", type=Path)
    add.add_argument("--sha256", help="optional expected digest from a trusted source")
    sub.add_parser("list", help="print all manifests as JSON")
    sub.add_parser("verify", help="verify every indexed artifact")
    pick = sub.add_parser("path", help="verify and print the local path to one artifact")
    pick.add_argument("name")
    pick.add_argument("version")
    args = parser.parse_args()
    try:
        root = args.repo
        if args.command == "import":
            print(json.dumps(import_artifact(root, args.name, args.version, args.file, args.sha256), sort_keys=True))
        elif args.command == "path":
            directory(root)
            ref = record_path(root, args.name, args.version)
            print(verify(root, read_record(ref, args.name, args.version)))
        else:
            directory(root)
            records = list(all_records(root))
            if args.command == "verify":
                for record in records:
                    verify(root, record)
                print(f"Verified {len(records)} manifest(s).")
            else:
                print(json.dumps(records, indent=2, sort_keys=True))
        return 0
    except (OSError, ValueError) as exc:
        print(f"mirror: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
