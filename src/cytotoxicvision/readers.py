"""Read microscopy headers and individual CYX frames without rewriting sources."""
from __future__ import annotations

import math
from xml.etree import ElementTree

import numpy as np
import tifffile

TIFF = {'.tif', '.tiff'}
FORMATS = TIFF | {'.nd2', '.czi', '.png', '.jpg', '.jpeg'}


def _record(axes, sizes, dtype, *, series=0, names=(), spacing=(None,) * 3,
            times=None, metadata=None, **extra):
    if (len(axes) != len(sizes) or len(set(axes)) != len(axes)
            or set(axes) - set('TCZYX') or not set('YX') <= set(axes) or min(sizes) < 1):
        raise ValueError(f"Ambiguous dimensions {axes} {sizes}. Specify axes using T, C, Z, Y and X.")
    dims = dict(zip(axes, sizes))
    shape = [int(dims.get(a, 1)) for a in 'TCZYX']
    channels = []
    for i in range(shape[1]):
        name = str(names[i] or '').strip() if i < len(names) else ''
        name = name[:110] or f'Channel {i+1}'
        while name in channels:
            name += f' ({i+1})'
        channels.append(name)
    dx, dy, dz = [float(x) if x and math.isfinite(x) and x > 0 else None for x in spacing]
    square = dx and dy and math.isclose(dx, dy, rel_tol=1e-6)
    if times is None or len(times) != shape[0]:
        times = None
    else:
        times = [float(t) if t is not None and math.isfinite(t) else None for t in times]
        known = [t for t in times if t is not None]
        if not known or any(b < a for a, b in zip(known, known[1:])):
            times = None
    return dict(source_axes=axes, shape=shape, series=int(series), dtype=str(dtype),
                channels=channels, pixel_size_um=dx if square else None, timestamps_s=times,
                metadata={**(metadata or {}), 'spacing_um': {'X': dx, 'Y': dy, 'Z': dz}}, **extra)


def _quantity(node, key, units):
    if key not in node.attrib:
        return None
    unit = node.get(key + 'Unit', next(iter(units)))
    if unit in units:
        return float(node.get(key)) * units[unit]


def _ome(image):
    pixels = image.find('{*}Pixels')
    if pixels is None:
        return {}
    lengths = {'µm': 1, 'um': 1, 'nm': .001, 'mm': 1000, 'm': 1e6}
    seconds = {'s': 1, 'ms': .001, 'µs': 1e-6, 'min': 60, 'h': 3600}
    channels = pixels.findall('{*}Channel')
    n = int(pixels.get('SizeT', 1))
    dt = _quantity(pixels, 'TimeIncrement', seconds)
    times = [i * dt for i in range(n)] if dt is not None else [None] * n
    exposure = {}
    for plane in pixels.findall('{*}Plane'):
        t = int(plane.get('TheT', 0))
        c = int(plane.get('TheC', 0))
        if c == 0 and int(plane.get('TheZ', 0)) == 0:
            time = _quantity(plane, 'DeltaT', seconds)
            if time is not None:
                times[t] = time
        if 'ExposureTime' in plane.attrib:
            exposure.setdefault(str(c), _quantity(plane, 'ExposureTime', seconds))
    metadata = {'name': image.get('Name'), 'date': image.findtext('{*}AcquisitionDate'),
                'channel_info': [c.attrib for c in channels], 'first_exposure_s': exposure}
    description = image.findtext('{*}Description') or ''
    if description.startswith('CytotoxicVision tutorial. '):
        metadata['attribution'] = description
    return dict(names=[c.get('Name') or c.get('Fluor') for c in channels],
                spacing=[_quantity(pixels, 'PhysicalSize' + a, lengths) for a in 'XYZ'], times=times,
                metadata=metadata)


def _imagej(series, info):
    unit = info.get('unit', '')
    factor = {'µm': 1, 'um': 1, 'micron': 1, 'nm': .001, 'mm': 1000}.get(unit)
    spacing = [None] * 3
    if factor:
        for i, axis in enumerate('XY'):
            tag = series.pages[0].tags.get(axis + 'Resolution')
            if tag and tag.value[0]:
                spacing[i] = factor * tag.value[1] / tag.value[0]
        if info.get('spacing'):
            spacing[2] = factor * float(info['spacing'])
    times = None
    if 'T' in series.axes and info.get('finterval') and info.get('tunit', 's') in ('s', 'sec', 'second'):
        times = [i * float(info['finterval']) for i in range(series.shape[series.axes.index('T')])]
    return dict(spacing=spacing, times=times)


def _tiff(path, axes):
    with tifffile.TiffFile(path, _multifile=False) as tif:
        images = ElementTree.fromstring(tif.ome_metadata).findall('{*}Image') if tif.ome_metadata else []
        for index, s in enumerate(tif.series):
            layout = axes or s.axes
            if not axes and 'S' in layout and 'C' not in layout and s.pages[0].photometric.name == 'RGB':
                layout = layout.replace('S', 'C')
            if index < len(images):
                meta = _ome(images[index])
            elif tif.imagej_metadata:
                meta = _imagej(s, tif.imagej_metadata)
            else:
                meta = {}
            yield _record(layout.upper(), s.shape, s.dtype, series=index, **meta)


def _tiff_plane(series, axes, t, z):
    page_shape = series.pages[0].shape
    outer = series.shape[:-len(page_shape)]
    if series.shape[len(outer):] != page_shape or math.prod(outer) != len(series.pages):
        raise ValueError("Unsupported TIFF page layout. Convert this series to a single OME-TIFF.")
    dims = dict(zip(axes, series.shape))
    channels = []
    page = array = None
    for c in range(dims.get('C', 1)):
        coord = {'T': t, 'Z': z, 'C': c, 'Y': slice(None), 'X': slice(None)}
        key = tuple(coord[a] for a in axes[:len(outer)])
        if any(isinstance(i, slice) for i in key):
            raise ValueError("TIFF pages must each contain both spatial axes.")
        number = int(np.ravel_multi_index(key, outer)) if key else 0
        if number != page:
            array = series.pages[number].asarray()
            page = number
        plane = array[tuple(coord[a] for a in axes[len(outer):])]
        channels.append(plane if axes.index('Y') < axes.index('X') else plane.T)
    return np.stack(channels)


def _nd_index(sizes, p, t, z):
    coord = {'P': p, 'T': t, 'Z': z}
    idx = 0
    for axis, size in sizes.items():
        if axis in coord:
            idx = idx * size + coord[axis]
    return idx


def _nd2(path):
    import nd2

    with nd2.ND2File(path) as f:
        sizes = f.sizes
        channels = getattr(f.metadata, 'channels', None) or []
        spacing = [None] * 3
        info = {}
        if channels:
            first = channels[0]
            spacing = [d if valid else None for d, valid in zip(f.voxel_size(), first.volume.axesCalibrated)]
            info['objective'] = first.microscope.objectiveName
            info['emission_nm'] = [c.channel.emissionLambdaNm for c in channels]
            info['excitation_nm'] = [c.channel.excitationLambdaNm for c in channels]
        axes = ''.join(a for a in sizes if a != 'P')
        for p in range(sizes.get('P', 1)):
            try:
                times = [float(f.frame_metadata(_nd_index(sizes, p, t, 0)).channels[0].time.relativeTimeMs) / 1000
                         for t in range(sizes.get('T', 1))]
            except (AttributeError, LookupError, TypeError, ValueError, NotImplementedError):
                times = None
            yield _record(axes, [sizes[a] for a in axes], f.dtype, series=p,
                          names=[c.channel.name for c in channels], spacing=spacing, times=times, metadata=info)


def _czi(path):
    from pylibCZIrw import czi

    with czi.open_czi(str(path)) as f:
        box = f.total_bounding_box
        if any(b - a > 1 for k, (a, b) in box.items() if k not in 'TCZYX'):
            raise ValueError("Select additional CZI dimensions before import.")
        offsets = {a: int(box[a][0]) for a in 'TCZ'}
        dims = [box[a][1] - box[a][0] for a in 'TCZ']
        types = {'gray8': 'uint8', 'gray16': 'uint16', 'gray32float': 'float32'}
        dtypes = [types.get(s.lower()) for s in f.pixel_types.values()]
        if not dtypes or None in dtypes:
            raise ValueError("Only greyscale CZI channels are supported.")
        xml = ElementTree.fromstring(f.raw_metadata or '<Metadata/>')
        channels = xml.findall('.//{*}Dimensions/{*}Channels/{*}Channel')
        scale = {d.get('Id'): float(d.findtext('{*}Value')) * 1e6
                 for d in xml.findall('.//{*}Scaling/{*}Items/{*}Distance') if d.findtext('{*}Value')}
        dt = xml.findtext('.//{*}Dimensions/{*}T/{*}Positions/{*}Interval/{*}Increment')
        times = [i * float(dt) for i in range(dims[0])] if dt else None
        scenes = f.scenes_bounding_rectangle or {None: f.total_bounding_rectangle}
        for scene, rect in scenes.items():
            x, y, w, h = (int(i) for i in rect)
            yield _record('TCZYX', [*dims, h, w], np.result_type(*dtypes), series=scene or 0,
                          scene=scene, roi=[x, y, w, h], offsets=offsets,
                          names=[c.get('Name') for c in channels], spacing=[scale.get(a) for a in 'XYZ'],
                          times=times, metadata={'channel_info': [c.attrib for c in channels],
                                                 'date': xml.findtext('.//{*}AcquisitionDateAndTime')})


def _picture(path):
    from PIL import Image

    with Image.open(path) as f:
        if f.mode == 'P':
            f = f.convert('RGB')
        array = np.array(f)
        return array[None] if array.ndim == 2 else np.moveaxis(array, -1, 0)


def inspect_image(path, axes=None):
    """Return one metadata dictionary per TIFF series, Nikon position or Zeiss scene."""
    ext = path.suffix.lower()
    try:
        if ext in TIFF:
            return list(_tiff(path, axes))
        if ext == '.nd2':
            return list(_nd2(path))
        if ext == '.czi':
            return list(_czi(path))
        if ext in FORMATS:
            arr = _picture(path)
            return [_record('CYX', arr.shape, arr.dtype)]
        raise ValueError(f"Unsupported file type: {ext}")
    except ImportError as exc:
        raise ImportError(f"Install cytotoxicvision[io] to read {ext} images ({exc}).") from exc


def _project(plane, depth, z):
    if isinstance(z, int):
        return plane(z)
    result = plane(0).astype(np.float64) if z == 'mean' else plane(0).copy()
    for i in range(1, depth):
        if z == 'mean':
            result += plane(i)
        else:
            np.maximum(result, plane(i), out=result)
    return result / depth if z == 'mean' else result


def read_image(path, record, t, z):
    """Decode one time point, with optional streaming projection over Z."""
    _, channels, depth, height, width = record['shape']
    ext = path.suffix.lower()
    index = record['series']
    if ext in TIFF:
        with tifffile.TiffFile(path, _multifile=False) as tif:
            series = tif.series[index]
            return _project(lambda k: _tiff_plane(series, record['source_axes'], t, k), depth, z)
    if ext == '.nd2':
        import nd2

        with nd2.ND2File(path) as f:
            def plane(k):
                return f.read_frame(_nd_index(f.sizes, index, t, k)).reshape(channels, height, width).copy()
            return _project(plane, depth, z)
    if ext == '.czi':
        from pylibCZIrw import czi

        offsets = record['offsets']
        scene = {} if record['scene'] is None else {'scene': record['scene']}
        with czi.open_czi(str(path)) as f:
            def plane(k):
                return np.stack([f.read(plane={'C': c + offsets['C'], 'T': t + offsets['T'], 'Z': k + offsets['Z']},
                                        roi=tuple(record['roi']), **scene).reshape(height, width) for c in range(channels)])
            return _project(plane, depth, z)
    return _picture(path)
