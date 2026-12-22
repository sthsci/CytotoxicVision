"""Offline image build check. No pretrained weights or external data are used."""
from pathlib import Path
from tempfile import TemporaryDirectory

import nd2
import numpy as np
import tensorflow as tf
import torch
import torchvision
from cellpose import models, train
from pylibCZIrw import czi
from stardist.models import Config2D, StarDist2D

import cytotoxicvision as cv

assert torch.version.cuda is None and torch.ones(1).item() == 1
assert {'cpsam', 'cpsam_v2'} <= set(models.MODEL_NAMES) and callable(train.train_seg)
assert {'cpsam', 'cpsam_v2'} <= set(cv.backend_info()['cellpose']['models'])
assert callable(nd2.ND2File) and callable(czi.open_czi)
assert all(info['available'] for info in cv.backend_info().values())

with TemporaryDirectory() as tmp:
    directory = Path(tmp)
    source = cv.create_demo_experiment(directory / 'demo')
    experiment = cv.open_experiment(source, workspace=directory / 'analysis')
    assert experiment.summary()['readable'] == 6
    image = experiment.read(experiment.records[0]['id'])[0]
    labels = cv.segment(cv.normalize(image), method='watershed')
    assert labels.max() > 0 and labels.shape == image.shape
    labels = cv.segment(cv.Pipeline().normalize().gaussian().apply(image), method='threshold')
    assert labels.max() > 0 and labels.shape == image.shape
    network = StarDist2D(Config2D(n_rays=8, unet_n_depth=1, unet_n_filter_base=4), basedir=None)
    output = network.keras_model(tf.ones((1, 32, 32, 1)), training=False)
    assert output[1].shape[-1] == 8
    print('Verified synthetic import, processing, watershed and StarDist forward pass.')
