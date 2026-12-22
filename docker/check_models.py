"""Exercise real CPU networks with synthetic weights in isolated CI containers."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from cytotoxicvision import segment
from cytotoxicvision.common import sha256


def check_stardist(create):
    from csbdeep.models.pretrained import register_model
    from stardist.models import Config2D, StarDist2D

    name = 'cv-offline-test'
    cache = Path(os.environ['KERAS_HOME']) / 'models' / 'StarDist2D' / name / (name + '.zip')
    with TemporaryDirectory() as tmp:
        archive = Path(tmp) / 'fixture.zip'
        if create:
            config = Config2D(n_rays=8, unet_n_depth=1, unet_n_filter_base=4)
            model = StarDist2D(config, basedir=tmp, name=name)
            weight = model.keras_model.weights[0]
            weight.assign(np.full(weight.shape, 0.125, dtype=np.float32))
            model.keras_model.save_weights(str(model.logdir / 'weights_best.h5'))
            with ZipFile(archive, 'w') as out:
                for file in model.logdir.iterdir():
                    out.write(file, file.name)
        checksum = sha256(archive if create else cache)
        register_model(StarDist2D, name, archive.as_uri(), checksum)
        restored = StarDist2D.from_pretrained(name)
        assert np.all(restored.keras_model.weights[0].numpy() == 0.125)
        assert sha256(cache) == checksum
        labels = segment(np.eye(64), method='stardist', model=restored.logdir)
        assert labels.shape == (64, 64)
        print('Verified StarDist', 'cache fill' if create else 'offline cache reuse')


def check_cellpose():
    import torch
    from cellpose import train
    from cellpose.vit import CPSAM

    torch.manual_seed(42)
    net = CPSAM()
    # Keep the real SAM forward pass but restrict the update to the output head.
    net.encoder.requires_grad_(False)
    initial = net.out.weight.detach().clone()
    y, x = np.ogrid[:128, :128]
    image = np.exp(-((y - 64)**2 + (x - 64)**2) / 250).astype(np.float32)
    labels = (image > 0.3).astype(np.uint32)
    with TemporaryDirectory() as tmp:
        path, training, validation = train.train_seg(
            net, train_data=[image], train_labels=[labels], test_data=[image.copy()],
            test_labels=[labels.copy()], n_epochs=2, min_train_masks=0, batch_size=1,
            save_path=tmp, model_name='fixture', normalize=True, save_each=True, save_every=10)
        assert len(training) == len(validation) == 2
        assert np.isfinite(training).all() and np.isfinite(validation[0])
        assert not torch.equal(net.out.weight, initial)
        del net
        predicted = segment(image, method='cellpose', model=path, device='cpu')
        assert predicted.shape == image.shape and predicted.dtype == np.uint32
        print('Verified Cellpose optimisation, validation, reload and inference')


if __name__ == '__main__':
    if sys.argv[1] == 'cellpose':
        check_cellpose()
    else:
        check_stardist(create=sys.argv[1] == 'fill')
