"""Local, non-destructive catalogues for microscopy acquisitions."""
from __future__ import annotations

import csv
import os
from pathlib import Path
import re
from uuid import uuid4

from .common import Conflict, atomic_json, digest, lock, now, read_json, sha256
from .readers import FORMATS, TIFF, inspect_image, read_image


def _files(root, workspace):
    def fail(error):
        raise error

    for folder, dirs, files in os.walk(root, onerror=fail):
        folder = Path(folder)
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != 'local-data'
                         and not (folder / d).is_symlink() and folder / d != workspace
                         and not (folder / d / 'experiment.json').is_file())
        for name in sorted(files):
            path = folder / name
            if (not name.startswith('.') and path.suffix.lower() in FORMATS
                    and not path.is_symlink() and path.is_file()):
                yield path


def _source(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in FORMATS:
        raise ValueError("Image path must refer to a supported file within the experiment.")
    return path


def _sequence_paths(root, workspace, sequences):
    grouped = {}
    for path in _files(root, workspace):
        relative = path.relative_to(root).as_posix()
        match = re.fullmatch(r'(.*?)(\d+)((?:\.ome)?\.tiff?)', relative, re.I) if sequences else None
        if match and path.suffix.lower() in TIFF:
            grouped.setdefault((match[1], match[3]), []).append((int(match[2]), relative))
        else:
            yield [relative]
    for entries in grouped.values():
        yield [name for _, name in sorted(entries)]


def _stat(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def _inspect(paths, root, axes):
    info, stats = None, []
    for name in paths:
        path = _source(root, name)
        stats.append(_stat(path))
        settings = axes.get(name) if isinstance(axes, dict) else axes
        images = inspect_image(path, settings)
        if not images:
            raise ValueError("No image series found.")
        if len(paths) == 1:
            return images, stats
        if len(images) != 1 or images[0]['shape'][0] != 1:
            raise ValueError("Sequences require exactly one series and time point per file.")
        if info and any(info[k] != images[0][k] for k in ('shape', 'dtype', 'source_axes', 'channels', 'pixel_size_um')):
            raise ValueError("All sequence members must share dimensions, dtype, axes, channels and calibration.")
        info = info or images[0]
    info.update(sequence=paths, timestamps_s=None)
    info['shape'][0] = len(paths)
    return [info], stats


def _groups(groups):
    if not isinstance(groups, dict) or any(
            not isinstance(k, str) or not k.strip() or k in ('id', 'path', 'series')
            or not isinstance(v, str) for k, v in groups.items()):
        raise ValueError("Supply named group labels as strings. id, path and series are reserved.")
    return groups


def _csv_text(value):
    return "'" + value if value.startswith(("'", "=", "+", "-", "@", "\t", "\r")) else value


def _csv_value(value):
    return value[1:] if value.startswith("'") and _csv_text(value[1:]) == value else value


class Experiment:
    """A catalogue of fields of view. Create with :func:`open_experiment`.

    Each entry in `records` has an id, root-relative path, series, experimental
    groups, TCZYX shape, channel names, calibration, metadata and any read error.
    Use :meth:`update_groups` to persist changes. Source files stay in place.
    """

    def __init__(self, workspace, data):
        self.workspace = workspace
        self._data = data
        self._by_id = {r['id']: r for r in data['records']}

    @property
    def records(self):
        """Catalogue rows, including any missing or unreadable acquisitions."""
        return self._data['records']

    @property
    def root(self):
        """Absolute path to the source image directory."""
        return Path(self._data['root'])

    @property
    def folder_levels(self):
        """Experimental variables mapped onto nested folders, outermost first."""
        return self._data['folder_levels']

    @property
    def import_settings(self):
        """Folder names, TIFF axes overrides and sequence grouping used on the last scan."""
        return dict(levels=self.folder_levels, axes=self._data.get("axes"), sequences=self._data.get("sequences", False))

    def _save(self, **changes):
        path = self.workspace / 'experiment.json'
        data = dict(self._data, **changes, updated_utc=now(), revision=uuid4().hex)
        with lock(self.workspace / 'catalogue.sqlite'):
            if path.exists() and read_json(path).get('revision') != self._data.get('revision'):
                raise Conflict("Catalogue changed in another session. Reopen before saving.")
            atomic_json(path, data)
        self._data = data
        self._by_id = {r['id']: r for r in self.records}

    def rescan(self, *, folder_levels=None, axes=None, sequences=None):
        """Refresh the catalogue, preserving explicit group edits and missing entries.

        Pass `axes` as a TIFF axis string (e.g. "TYX") or a path-to-axes
        dictionary. Pass an empty dict to return to file metadata. Opt into
        numbered single-frame TIFF sequences using `sequences=True`.
        """
        if not self.root.is_dir():
            raise FileNotFoundError(self.root)
        levels = self.folder_levels if folder_levels is None else folder_levels
        if not isinstance(levels, (tuple, list)) or len(set(levels)) != len(levels):
            raise ValueError("Supply a list of distinct folder level names.")
        _groups(dict.fromkeys(levels, ''))
        axes = self._data.get('axes') if axes is None else axes
        sequences = self._data.get('sequences', False) if sequences is None else sequences
        records, seen = [], set()
        for paths in _sequence_paths(self.root, self.workspace, sequences):
            name = paths[0]
            seen.update(paths)
            fields = Path(name).parts[:-1]
            groups = {levels[i] if i < len(levels) else f'folder_{i+1}': label
                      for i, label in enumerate(fields)}
            try:
                images, stats = _inspect(paths, self.root, axes)
            except Exception as exc:
                images = [dict(error=str(exc) or type(exc).__name__, series=0, shape=[0] * 5, channels=[],
                               timestamps_s=None, pixel_size_um=None, metadata={}, dtype=None, source_axes=None)]
                stats = []
            for image in images:
                key = digest([name, image['series'], len(paths) > 1])[:20]
                edits = self._data.get('edits', {}).get(key, {})
                records.append({'id': key, 'path': name, 'error': None, 'groups': {**groups, **edits},
                                'size_bytes': sum(s[0] for s in stats), 'stats': stats, **image})
        for old in self.records:
            if old['path'] not in seen:
                records.append(dict(old, error='Source missing. Reconnect the file and rescan.'))
        records.sort(key=lambda r: (r['path'], r['series']))
        self._save(records=records, folder_levels=list(levels), axes=axes, sequences=sequences)
        return self

    def record(self, id):
        """Return one catalogue entry by its stable identifier."""
        return self._by_id[id]

    def select(self, **filters):
        """Return rows matching every field or group, e.g. donor=['D1', 'D2']."""
        def matches(row):
            for name, value in filters.items():
                options = value if isinstance(value, (list, tuple, set)) else [value]
                if row['groups'].get(name, row.get(name)) not in options:
                    return False
            return True
        return [row for row in self.records if matches(row)]

    def summary(self):
        """Return counts and sorted experimental group values."""
        valid = [r for r in self.records if not r['error']]
        groups = {}
        for row in self.records:
            for name, value in row['groups'].items():
                groups.setdefault(name, set()).add(value)
        return dict(total=len(self.records), readable=len(valid), errors=len(self.records)-len(valid),
                    frames=sum(r['shape'][0] for r in valid), groups={k: sorted(v) for k, v in groups.items()})

    def _file(self, row, index=0):
        name = row['sequence'][index] if 'sequence' in row else row['path']
        path = _source(self.root, name)
        if _stat(path) != row['stats'][index]:
            raise Conflict(f"Source changed: {name}. Rescan before reading.")
        return path

    def checksum(self, id):
        """Compute SHA-256 on demand. For sequences, hash the ordered list of digests."""
        row = self.record(id)
        if row['error']:
            raise ValueError(row['error'])
        if 'sequence' in row:
            return digest([sha256(self._file(row, i)) for i in range(len(row['sequence']))])
        return sha256(self._file(row))

    def duplicates(self):
        """Find matching acquisitions by series and bytes, returning lists of ids.

        Only files with the same total byte count and series number are hashed.
        For numbered sequences the hashes must match in the same frame order.
        Files with catalogue errors are omitted. No files are removed.
        """
        candidates = {}
        for row in self.records:
            if not row['error']:
                candidates.setdefault((row['size_bytes'], row['series']), []).append(row['id'])
        result = []
        for ids in candidates.values():
            if len(ids) > 1:
                groups = {}
                for key in ids:
                    groups.setdefault(self.checksum(key), []).append(key)
                result.extend(matches for matches in groups.values() if len(matches) > 1)
        return result

    def read(self, id, frame=0, z=0):
        """Read a CYX array by zero-based time and plane or project Z with 'max' or 'mean'."""
        row = self.record(id)
        if row['error']:
            raise ValueError(row['error'])
        n, c, depth, y, x = row['shape']
        if type(frame) is not int or not 0 <= frame < n:
            raise IndexError(f"Frame must be in [0, {n}).")
        if z not in ('mean', 'max') and (type(z) is not int or not 0 <= z < depth):
            raise ValueError(f"Z must be in [0, {depth}), 'max' or 'mean'.")
        path = self._file(row, frame if 'sequence' in row else 0)
        result = read_image(path, row, 0 if 'sequence' in row else frame, z)
        if result.shape != (c, y, x) or result.dtype.kind not in 'buif':
            raise ValueError("Decoded plane is incompatible with the catalogue.")
        return result

    def _update(self, rows):
        edits = dict(self._data.get('edits', {}))
        for key, changes in rows.items():
            self.record(key)
            edits[key] = {**edits.get(key, {}), **_groups(changes)}
        self._save(edits=edits, records=[dict(r, groups={**r['groups'], **edits.get(r['id'], {})})
                                        for r in self.records])

    def update_groups(self, id, groups):
        """Assign experimental labels without renaming files or moving directories."""
        self._update({id: groups})
        return self.record(id)

    def export_csv(self, path):
        """Write a new UTF-8 CSV with id, path, series and editable group columns."""
        names = ['id', 'path', 'series', *self.summary()['groups']]
        with Path(path).open('x', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([_csv_text(name) for name in names])
            for r in self.records:
                writer.writerow([r['id'], _csv_text(r['path']), r['series'],
                                 *(_csv_text(r['groups'].get(name, '')) for name in names[3:])])
        return Path(path)

    def import_csv(self, path):
        """Update groups by id, rejecting duplicate ids or mismatched source paths."""
        changes = {}
        with Path(path).open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            reader.fieldnames = [_csv_value(k) for k in reader.fieldnames or []]
            if not reader.fieldnames or 'id' not in reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError("Provide unique headers including id.")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError("Every row must match the CSV header.")
                row = {k: _csv_value(v) for k, v in row.items()}
                key = row.pop('id')
                current = self.record(key)
                if key in changes or any(row.pop(k, str(current[k])) != str(current[k]) for k in ('path', 'series')):
                    raise ValueError("Duplicate id or modified source columns.")
                changes[key] = {k: v for k, v in row.items() if current['groups'].get(k, '') != v}
        self._update(changes)
        return len(changes)

    def relink(self, root):
        """Point to an existing copy with matching relative filenames and file sizes."""
        root = Path(root).expanduser().resolve(strict=True)
        records = []
        for row in self.records:
            files = row.get('sequence', [row['path']])
            stats = [_stat(_source(root, name)) for name in files]
            if row['stats'] and [s[0] for s in row['stats']] != [s[0] for s in stats]:
                raise Conflict(f"Different source size for {row['path']}.")
            records.append(dict(row, stats=stats))
        self._save(root=str(root), records=records)
        return self


def load_experiment(workspace):
    """Reopen an existing analysis directory or experiment.json without rescanning."""
    workspace = Path(workspace).expanduser().resolve()
    if workspace.name == 'experiment.json' and workspace.is_file():
        workspace = workspace.parent
    data = read_json(workspace / 'experiment.json')
    if data.get('schema') != 'cytotoxicvision.experiment/1':
        raise ValueError("Unrecognised experiment catalogue.")
    return Experiment(workspace, data)


def open_experiment(root, *, workspace=None, folder_levels=None, axes=None, sequences=False):
    """Index an image directory or reopen its saved catalogue.

    Parameters
    ----------
    root : path-like
        Source directory scanned recursively. Hidden directories and symlinks
        are skipped. Original files are opened for reading only.
    workspace : path-like, optional
        Analysis directory. Defaults to a CytotoxicVision subdirectory of root.
        Choose an external location for a read-only source.
    folder_levels : list of str, optional
        Folder labels starting at root. Defaults to donor and condition.
    axes : str or dict, optional
        TIFF axes override for all TIFF files or individual relative paths.
    sequences : bool, optional
        Group TIFFs by the numeric suffix preceding their extension.

    Returns
    -------
    Experiment
        Saved settings take precedence when reopening. Call rescan to refresh.
    """
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    workspace = Path(workspace).expanduser().resolve() if workspace else (root / 'CytotoxicVision').resolve()
    if workspace == root or root.is_relative_to(workspace):
        raise ValueError("Choose a separate analysis directory.")
    if (workspace / 'experiment.json').exists():
        experiment = load_experiment(workspace)
        if root != experiment.root:
            raise Conflict("This workspace belongs to another image folder. Use relink to reconnect it.")
        return experiment
    workspace.mkdir(parents=True, exist_ok=True)
    experiment = Experiment(workspace, dict(schema='cytotoxicvision.experiment/1', records=[], root=str(root),
                                           folder_levels=['donor', 'condition']))
    return experiment.rescan(folder_levels=folder_levels, axes=axes, sequences=sequences)
