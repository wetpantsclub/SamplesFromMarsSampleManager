from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from zipfile import ZipFile

import windows_metadata

MANAGED = "Samples From Mars - Managed"
MANIFEST = ".sfm-manifest.json"
FORMATS = {
    "Ableton Live": r"ableton(?: live)?(?: \d+(?:\.\d+)*)?",
    "FL Studio": r"fl studio",
    "Logic / EXS": r"logic(?: exs(?:24)?)?",
    "Kontakt": r"konta[ck]t(?: \d+(?:\.\d+)*)?",
    "Battery": r"battery",
    "Maschine": r"maschine",
    "MPC": r"mpc(?:1000 (?:&|and) mpc2500| live & mpc x)?",
    "Reason": r"reason(?: .*|-.*)?",
    "SFZ": r"sfz",
    "Structure": r"structure",
    "Apple Loops": r"apple loops(?: \d+ bpm)?",
    "REX2": r"rex2(?: \d+ bpm)?",
}
EXTENSIONS = {
    ".adg": "Ableton Live", ".adv": "Ableton Live", ".als": "Ableton Live",
    ".alc": "Ableton Live", ".agr": "Ableton Live",
    ".flp": "FL Studio", ".fst": "FL Studio", ".exs": "Logic / EXS",
    ".nki": "Kontakt", ".nkm": "Kontakt", ".nkb": "Kontakt",
    ".nbkt": "Battery", ".kit": "Battery", ".sfz": "SFZ",
    ".xpm": "MPC", ".pgm": "MPC", ".rx2": "REX2",
    ".sxt": "Reason", ".kong": "Reason", ".mxgrp": "Maschine",
}
DEVICE = re.compile(r"(?i)^(con|prn|aux|nul|conin\$|conout\$|com[1-9¹²³]|lpt[1-9¹²³])$")
BLOCK_SIZE = 1024 * 1024


def key(value):
    return unicodedata.normalize("NFC", value).casefold()


def parts(name):
    segments = name.replace("\\", "/").split("/")
    for segment in segments:
        if (not segment or segment.endswith((" ", ".")) or
                re.search(r'[<>:"|?*\x00-\x1f]', segment) or
                DEVICE.fullmatch(segment.split(".")[0].rstrip())):
            raise ValueError(f"Unsafe Windows path: {name!r}")
    return tuple(segments)


def metadata(segments):
    return any(key(p) in {"__macosx", ".ds_store", "thumbs.db", "desktop.ini",
                          "icon\r", "icon_"} or p.startswith("._") for p in segments)


def format_of(relative):
    in_docs = False
    for folder in relative[:-1]:
        name = key(folder.strip())
        if name in {"wav", "midi", "groove", "grooves"} and not in_docs:
            break
        if re.fullmatch(r"(?:\d+\.\s*)?(?:docs|documentation)", name):
            in_docs = True
            continue
        for label, pattern in FORMATS.items():
            if re.fullmatch(pattern, name):
                return label
        if in_docs and (label := guide_format(name)):
            return label
    if in_docs:
        return guide_format(relative[-1])
    if Path(relative[-1]).suffix.lower() in {".pdf", ".rtf", ".txt", ".doc", ".docx", ".html"}:
        return guide_format(relative[-1])
    return EXTENSIONS.get(Path(relative[-1]).suffix.lower())


def guide_format(name):
    name = key(name)
    if not re.search(r"\b(?:install(?:ation)?|instructions?|manual|guide)\b", name):
        return None
    for label, pattern in FORMATS.items():
        if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", name):
            return label
    return None


def plain(path):
    """Reject junctions, symlinks and other reparse points, including ancestors."""
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f"Reparse point is unsupported: {item}")
    return path


def signature(path):
    info = plain(path).stat()
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino


@dataclass(frozen=True)
class Entry:
    name: str
    path: str
    size: int
    crc: int
    format: str | None


@dataclass(frozen=True)
class Pack:
    id: str
    root: str
    source: Path
    signature: tuple
    entries: tuple[Entry, ...]

    @cached_property
    def files_by_format(self):
        return Counter(entry.format for entry in self.entries)

    @cached_property
    def bytes_by_format(self):
        sizes = Counter()
        for entry in self.entries:
            sizes[entry.format] += entry.size
        return sizes

    @cached_property
    def available_size(self):
        return sum(self.bytes_by_format.values())

    @property
    def formats(self):
        return self.files_by_format.keys() - {None}

    def selected_totals(self, formats):
        included = formats | {None}
        return (sum(self.files_by_format[label] for label in included),
                sum(self.bytes_by_format[label] for label in included))


def inspect(source):
    stamp = signature(source)
    entries = []
    directories = {}
    files = set()
    with ZipFile(source) as archive:
        for info in archive.infolist():
            raw = info.orig_filename.replace("\\", "/")
            is_dir = info.is_dir() or raw.endswith("/")
            raw = raw[:-1] if is_dir else raw
            if metadata(raw.split("/")):
                continue
            # Vendor folders with Windows-incompatible trailing spaces.
            segments = raw.split("/")
            raw = "/".join(
                p.rstrip(" ") if p in {"Structure ", "01. Whole Beats ", "02. Clap and Rimshot "}
                and (is_dir or index < len(segments) - 1) else p
                for index, p in enumerate(segments))
            path = parts(raw)
            mode = stat.S_IFMT(info.external_attr >> 16)
            if mode not in {0, stat.S_IFDIR if is_dir else stat.S_IFREG}:
                raise ValueError(f"Unsupported ZIP member type: {info.orig_filename}")
            if info.flag_bits & 1:
                raise ValueError(f"Encrypted ZIP member: {info.orig_filename}")
            for depth in range(1, len(path) + int(is_dir)):
                directory = "/".join(path[:depth])
                folded = key(directory)
                if folded in files or directories.setdefault(folded, directory) != directory:
                    raise ValueError(f"Conflicting ZIP path: {directory}")
            if is_dir:
                continue
            relative = "/".join(path)
            folded = key(relative)
            if folded in files or folded in directories:
                raise ValueError(f"Conflicting ZIP path: {relative}")
            files.add(folded)
            entries.append(Entry(info.filename, relative, info.file_size, info.CRC, None))
    if signature(source) != stamp:
        raise ValueError("ZIP changed during inspection")
    if not entries:
        raise ValueError("ZIP contains no sample files")
    roots = {e.path.split("/")[0] for e in entries if "/" in e.path}
    known_roots = {"wav", "midi", "docs", "documentation", "presets", "samples", "grooves"}
    if (len(roots) == 1 and all("/" in e.path for e in entries)
            and all(key(name) not in known_roots and format_of((name, "_")) is None
                    for name in roots)):
        root = roots.pop()
        entries = [Entry(e.name, e.path.split("/", 1)[1], e.size, e.crc,
                         format_of(e.path.split("/")[1:])) for e in entries]
    else:
        root = parts(source.stem)[0]
        entries = [Entry(e.name, e.path, e.size, e.crc, format_of(e.path.split("/")))
                   for e in entries]
    if root.startswith(".") or any(key(e.path.split("/")[0]) == key(MANIFEST) for e in entries):
        raise ValueError("ZIP uses a reserved manager path")
    return Pack(key(root), root, source, stamp, tuple(sorted(entries, key=lambda e: key(e.path))))


def scan(locations, report):
    catalog = {}
    blocked = set()
    seen = set()
    for location in locations:
        location = plain(location)
        if not location.is_dir():
            raise ValueError(f"Archive folder does not exist: {location}")
        for parent, dirs, names in os.walk(location, onerror=lambda error: report(str(error))):
            dirs[:] = sorted(d for d in dirs if d != MANAGED and not is_reparse(Path(parent) / d))
            for name in sorted(names):
                source = Path(parent) / name
                if source.suffix.lower() != ".zip" or source in seen:
                    continue
                seen.add(source)
                try:
                    pack = inspect(source)
                    if pack.id in blocked or pack.id in catalog:
                        other = catalog.pop(pack.id, None)
                        blocked.add(pack.id)
                        if other:
                            report(f"Duplicate pack excluded: {other.source}")
                        report(f"Duplicate pack excluded: {source}")
                    else:
                        catalog[pack.id] = pack
                except Exception as error:
                    report(f"Skipped {source}: {error}")
    return catalog


def is_reparse(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


@dataclass(frozen=True)
class Installed:
    root: str
    data: dict
    fingerprint: str

    @cached_property
    def size(self):
        return sum(record["size"] for record in self.data["files"].values())


def installed(base):
    directory = plain(base / MANAGED)
    if not directory.exists():
        return {}
    result = {}
    for child in directory.iterdir():
        if child.name == ".operation.lock":
            continue
        if child.name.startswith(".sfm-txn-"):
            raise ValueError(f"Interrupted operation needs recovery: {child}")
        if is_reparse(child) or not child.is_dir():
            continue
        manifest = plain(child / MANIFEST)
        if not manifest.is_file():
            continue
        raw = manifest.read_bytes()
        data = json.loads(raw)
        if (data["version"] != 1 or data["id"] != key(child.name) or
                data["root"] != child.name or not isinstance(data["files"], dict) or
                not data["files"]):
            raise ValueError(f"Invalid manifest: {manifest}")
        for name in data["files"]:
            if "/".join(parts(name)) != name or key(name.split("/")[0]) == key(MANIFEST):
                raise ValueError(f"Invalid manifest path: {name}")
        result[data["id"]] = Installed(child.name, data, hashlib.sha256(raw).hexdigest())
    return result


def destination(base, locations):
    if not plain(base).is_dir():
        raise ValueError("Choose an existing destination folder.")
    managed = base / MANAGED
    for source in locations:
        if managed == source or managed in source.parents:
            raise ValueError("An archive folder is inside the manager's output folder.")
    return managed


@dataclass(frozen=True)
class Change:
    id: str
    root: str
    old: Installed | None
    pack: Pack | None
    entries: tuple[Entry, ...]
    formats: tuple[str, ...]

    @property
    def operation(self):
        return "Update" if self.old and self.pack else "Install" if self.pack else "Remove"

    @cached_property
    def unchanged(self):
        old_files = self.old.data["files"] if self.old else {}
        return {entry.path: old_files[entry.path] for entry in self.entries
                if entry.path in old_files and
                (entry.size, entry.crc) == (old_files[entry.path]["size"], old_files[entry.path]["crc"])}

    @cached_property
    def to_write(self):
        return tuple(entry for entry in self.entries if entry.path not in self.unchanged)

    @cached_property
    def to_remove(self):
        return tuple(sorted(self.old.data["files"].keys() -
                            {entry.path for entry in self.entries})) if self.old else ()

    @cached_property
    def to_update(self):
        old_files = self.old.data["files"] if self.old else {}
        return tuple(entry.path for entry in self.to_write if entry.path in old_files)

    @property
    def size(self):
        return sum(entry.size for entry in self.to_write)


def plan(base, locations, catalog, desired, formats):
    managed = destination(base, locations)
    current = installed(base)
    changes = []
    for pack_id in sorted(set(current) | desired):
        old = current.get(pack_id)
        pack = catalog.get(pack_id)
        if pack_id not in desired:
            changes.append(Change(pack_id, old.root, old, None, (), ()))
            continue
        if pack is None:
            if old is None:
                raise ValueError("A selected archive is no longer available. Scan again.")
            continue
        if signature(pack.source) != pack.signature:
            raise ValueError(f"Archive changed. Scan again: {pack.source}")
        entries = tuple(e for e in pack.entries if e.format is None or e.format in formats)
        if not entries:
            raise ValueError(f"{pack.root} has no files for the selected formats.")
        if not any(e.format is None and Path(e.path).suffix.lower() in
                   {".wav", ".aif", ".aiff", ".flac", ".ogg", ".mp3", ".m4a",
                    ".mid", ".midi"} for e in entries) and not any(e.format for e in entries):
            raise ValueError(f"{pack.root} has no selected preset, sample, or MIDI files.")
        chosen = tuple(sorted(pack.formats & formats))
        if old and old.data["formats"] == list(chosen) and {
            name: (info["size"], info["crc"]) for name, info in old.data["files"].items()
        } == {entry.path: (entry.size, entry.crc) for entry in entries}:
            continue
        root = old.root if old else pack.root
        target = plain(managed / root)
        if old is None and target.exists():
            raise ValueError(f"Existing folder has no ownership manifest: {target}")
        changes.append(Change(pack_id, root, old, pack, entries, chosen))
    return tuple(changes)


def digest_stream(reader, writer=None):
    digest = hashlib.sha256()
    size = 0
    while block := reader.read(BLOCK_SIZE):
        size += len(block)
        digest.update(block)
        if writer is not None:
            writer.write(block)
    return size, digest.hexdigest()


def parent_folders(names):
    return {parent.as_posix() for name in names for parent in Path(name).parents
            if parent != Path(".")}


def verify(root, old, report, *, hash_files=True, progress=None):
    expected = old.data["files"]
    folders = parent_folders(expected)
    seen = set()
    verified_tokens = {}
    use_cache = hash_files and windows_metadata.supports_cache(root)
    cache_hits = 0
    if hash_files:
        report(f"Verifying {len(expected):,} files for {old.root}")
    else:
        report(f"Checking file inventory for {old.root}")
    if progress is not None:
        progress(0, len(expected))
    pending = [plain(root)]
    while pending:
        directory = pending.pop()
        for child in directory.iterdir():
            relative = child.relative_to(root).as_posix()
            info = child.lstat()
            if (stat.S_ISLNK(info.st_mode) or
                    getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError(f"Linked item protects pack from removal: {child}")
            if stat.S_ISDIR(info.st_mode) and relative in folders:
                pending.append(child)
            elif stat.S_ISREG(info.st_mode) and relative == MANIFEST:
                if hashlib.sha256(child.read_bytes()).hexdigest() != old.fingerprint:
                    raise ValueError(f"Manifest changed: {child}")
            elif stat.S_ISREG(info.st_mode) and relative in expected:
                record = expected[relative]
                if info.st_size != record["size"]:
                    raise ValueError(f"Modified file protects pack from removal: {child}")
                if hash_files:
                    with child.open("rb") as stream:
                        cached = record.get("ntfs_token")
                        token = windows_metadata.file_token(stream) if use_cache else None
                        if token and token == cached:
                            cache_hits += 1
                        elif digest_stream(stream) != (record["size"], record["sha256"]):
                            raise ValueError(f"Modified file protects pack from removal: {child}")
                        if token is not None:
                            verified_tokens[relative] = token
                seen.add(relative)
                if progress is not None and (len(seen) % 25 == 0 or len(seen) == len(expected)):
                    progress(len(seen), len(expected))
            else:
                raise ValueError(f"Unmanaged item protects pack from removal: {child}")
    if seen != expected.keys() or not (root / MANIFEST).is_file():
        raise ValueError(f"Pack files are missing: {root}")
    if hash_files:
        report(f"{old.root}: {cache_hits:,} cached, {len(seen) - cache_hits:,} hashed")
    return verified_tokens


def stage(change, root, report, progress):
    root.mkdir()
    records = {}
    pack = change.pack
    use_cache = change.old is None and windows_metadata.supports_cache(root)
    if signature(pack.source) != pack.signature:
        raise ValueError(f"Archive changed: {pack.source}")
    if not change.to_write:
        return records
    with ZipFile(pack.source) as archive:
        for index, entry in enumerate(change.to_write, 1):
            target = root.joinpath(*entry.path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry.name) as reader, target.open("xb") as writer:
                size, digest = digest_stream(reader, writer)
            if size != entry.size:
                raise ValueError(f"Unexpected extracted size: {entry.name}")
            records[entry.path] = {"size": size, "crc": entry.crc, "sha256": digest}
            if use_cache:
                with target.open("rb") as stream:
                    token = windows_metadata.file_token(stream)
                if token is not None:
                    records[entry.path]["ntfs_token"] = token
            if index % 25 == 0 or index == len(change.to_write):
                progress(index, len(change.to_write))
    if signature(pack.source) != pack.signature:
        raise ValueError(f"Archive changed during extraction: {pack.source}")
    report(f"Staged {len(records):,} files for {change.root}")
    return records


def write_manifest(change, root, records):
    data = {"version": 1, "id": change.id, "root": change.root,
            "archive": str(change.pack.source), "formats": change.formats, "files": records}
    with (root / MANIFEST).open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())


def apply(base, locations, catalog, desired, formats, approved, report, progress):
    import msvcrt

    managed = destination(base, locations)
    if not approved:
        return
    if plan(base, locations, catalog, desired, formats) != approved:
        raise ValueError("The plan changed. Generate a fresh preview.")
    managed.mkdir(exist_ok=True)
    lock_path = plain(managed / ".operation.lock")
    with lock_path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ValueError("Another library operation is running.") from error
        try:
            if plan(base, locations, catalog, desired, formats) != approved:
                raise ValueError("The plan changed. Generate a fresh preview.")
            # Catch inventory problems across a batch before changing any pack.
            if len(approved) > 1:
                for change in approved:
                    if change.old:
                        verify(managed / change.root, change.old, report, hash_files=False)
            for index, change in enumerate(approved, 1):
                report(f"[{index}/{len(approved)}] {change.operation} {change.root}")
                progress(0, max(1, len(change.to_write)))
                if change.size > shutil.disk_usage(managed).free:
                    raise ValueError(f"Insufficient space to stage {change.root}")
                commit(managed, change, report, progress)
                progress(1, 1)
                report(f"Completed: {change.root}")
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


class RecoveryRequired(Exception):
    pass


def commit(managed, change, report, progress):
    target = plain(managed / change.root)
    txn = Path(tempfile.mkdtemp(prefix=".sfm-txn-", dir=managed))
    new, backup = txn / "new", txn / "previous"
    try:
        operation = {"pack": change.root, "operation": change.operation}
        if change.operation == "Update":
            operation.update(previous_manifest_sha256=change.old.fingerprint,
                             write=[entry.path for entry in change.to_write],
                             remove=change.to_remove, replace=change.to_update)
        (txn / "operation.json").write_text(json.dumps(operation), encoding="utf-8")
        records = stage(change, new, report, progress) if change.pack else {}
        tokens = verify(target, change.old, report, progress=progress) if change.old else {}
        if change.operation == "Update":
            publish_update(change, target, new, backup, records, tokens)
        elif change.pack:
            write_manifest(change, new, records)
            new.rename(target)
        else:
            target.rename(backup)
    except RecoveryRequired:
        raise
    except BaseException:
        shutil.rmtree(txn)
        raise
    if backup.exists():
        report(f"Deleting verified previous files for {change.root}")
    shutil.rmtree(txn)


def publish_update(change, target, new, backup, records, tokens):
    for name, record in change.unchanged.items():
        records[name] = dict(record)
        if name in tokens:
            records[name]["ntfs_token"] = tokens[name]

    old_folders = parent_folders(change.old.data["files"])
    new_folders = parent_folders(records)
    moved, published, removed_dirs, created_dirs = [], [], [], []
    use_cache = windows_metadata.supports_cache(target)
    try:
        for name in (*change.to_remove, *change.to_update):
            saved = backup / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            plain(target / name).rename(saved)
            moved.append(name)
        for name in sorted(old_folders - new_folders, key=lambda p: (-p.count("/"), p)):
            plain(target / name).rmdir()
            removed_dirs.append(name)
        for name in sorted(new_folders - old_folders, key=lambda p: (p.count("/"), p)):
            plain(target / name).mkdir()
            created_dirs.append(name)
        for entry in change.to_write:
            path = plain(target / entry.path)
            (new / entry.path).rename(path)
            published.append(entry.path)
            if use_cache:
                with path.open("rb") as stream:
                    token = windows_metadata.file_token(stream)
                if token is not None:
                    records[entry.path]["ntfs_token"] = token
        write_manifest(change, new, records)
        (new / MANIFEST).replace(plain(target / MANIFEST))
    except BaseException:
        try:
            for name in reversed(published):
                plain(target / name).rename(new / name)
            for name in reversed(created_dirs):
                plain(target / name).rmdir()
            for name in reversed(removed_dirs):
                plain(target / name).mkdir()
            for name in reversed(moved):
                (backup / name).rename(plain(target / name))
        except Exception as rollback_error:
            raise RecoveryRequired(f"Could not restore {change.root}. Preserve {backup.parent} "
                                   f"for recovery: {rollback_error}") from rollback_error
        raise
