"""Export saved, full replacement masks or image/mask training pairs."""
from pathlib import Path
import shutil
import tempfile
import numpy as np
import tifffile
from .common import atomic_json, now, sha256
from .project import Dataset
from .review import ReviewStore


def export_masks(project):
    """Export all frames and layers, including untouched and deleted masks."""
    dataset = Dataset(project)
    return ReviewStore(dataset, dataset.run / 'review').export('image')


def export_training(project, destination, *, mask_layer=0, frames=None):
    """Export one mapped image channel and mask layer as TIFF pairs.

    Files named frame_NNNNN.tif and frame_NNNNN_masks.tif can be used with
    training tools that accept integer instance masks. Unreviewed frames are
    included unless frames is specified; their status is recorded explicitly.
    This exports data only. It neither trains a model nor assigns track IDs.
    """
    dataset = Dataset(project)
    store = ReviewStore(dataset, dataset.run / 'review')
    frames = dataset.frames['image'] if frames is None else list(frames)
    if not frames or len(set(frames)) != len(frames):
        raise ValueError('Select distinct frames to export')
    for frame in frames:
        dataset.check('image', frame, mask_layer)
    destination = Path(destination).expanduser().absolute()
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.' + destination.name + '-', dir=destination.parent))
    import json
    try:
        records = []
        with store.connect() as db:
            db.execute('BEGIN')
            for frame in frames:
                row = store.latest(db, 'image', frame, mask_layer)
                masks = store.plane(dataset.predictions('image', frame)[mask_layer], row)
                image = dataset.arrays['images'][frame, dataset.metadata['image_channels'][mask_layer]]
                image_name, mask_name = f'frame_{frame:05d}.tif', f'frame_{frame:05d}_masks.tif'
                tifffile.imwrite(stage / image_name, image, photometric='minisblack', metadata={'axes': 'YX'})
                tifffile.imwrite(stage / mask_name, masks.astype(np.uint32), photometric='minisblack', metadata={'axes': 'YX'})
                records.append({'frame': frame, 'image': image_name, 'masks': mask_name,
                                'revision': row['id'] if row else 0,
                                'status': json.loads(row['details'])['status'] if row else 'unreviewed',
                                'image_sha256': sha256(stage / image_name), 'mask_sha256': sha256(stage / mask_name)})
        atomic_json(stage / 'manifest.json', {'dataset_id': dataset.identity, 'created_utc': now(),
                    'attribution': dataset.metadata['provenance'].get('attribution'),
                    'mask_layer': mask_layer, 'image_channel': dataset.metadata['image_channels'][mask_layer],
                    'mask_name': dataset.channels[mask_layer], 'frames': records,
                    'semantics': 'Instance labels are local to each frame. Unreviewed masks are not validated ground truth.'})
        if destination.exists():
            raise FileExistsError(destination)
        stage.rename(destination)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return destination
