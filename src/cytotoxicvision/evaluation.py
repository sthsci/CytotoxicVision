"""One-to-one instance matching and paired evaluation on reserved fields."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import numpy as np
import tifffile

from .common import atomic_json, digest, now, sha256
from .training import _manifest, _output, _pair, _write_csv


def _scores(tp, fp, fn):
    def ratio(a, b):
        return a / b if b else None

    return dict(tp=tp, fp=fp, fn=fn, ap=ratio(tp, tp + fp + fn),
                precision=ratio(tp, tp + fp), recall=ratio(tp, tp + fn),
                f1=ratio(2 * tp, 2 * tp + fp + fn))


def _overlaps(reference, prediction):
    def compact(labels):
        if labels.ndim != 2 or labels.dtype.kind not in 'uib' or not labels.size or labels.min() < 0:
            raise ValueError('Use a non-empty YX array of non-negative integer labels')
        ids, inverse = np.unique(labels, return_inverse=True)
        inverse = inverse.reshape(labels.shape) + int(ids[0] != 0)
        return inverse, np.bincount(inverse.ravel())

    truth, a = compact(np.asarray(reference))
    pred, b = compact(np.asarray(prediction))
    if truth.shape != pred.shape:
        raise ValueError('Reference and prediction dimensions must match')
    common = (truth > 0) & (pred > 0)
    keys, intersection = np.unique(truth[common] * len(b) + pred[common], return_counts=True)
    rows, cols = np.divmod(keys, len(b))
    iou = intersection / (a[rows] + b[cols] - intersection)
    return truth, pred, len(a), len(b), rows, cols, iou


def _match(overlaps, threshold, *, errors=False):
    if not 0 < threshold <= 1:
        raise ValueError('IoU thresholds must lie in (0, 1]')
    truth, pred, n, m, rows, cols, iou = overlaps
    eligible = iou >= threshold
    r, c = rows[eligible], cols[eligible]
    matches = np.zeros(n, dtype=np.intp)
    if threshold >= 0.5:
        # At 0.5 a tie is a perfect two-way partition. Either edge gives one match.
        _, first = np.unique(c, return_index=True)
        matches[r[first]] = c[first]
    elif len(r):
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import maximum_bipartite_matching
        graph = csr_matrix((np.ones(len(r)), (r, c)), shape=(n, m))
        matches = maximum_bipartite_matching(graph, perm_type='column')
        matches[matches < 0] = 0
    tp = int(np.count_nonzero(matches))
    scores = _scores(tp, m - 1 - tp, n - 1 - tp)
    if not errors:
        return scores, None
    hit = matches[truth]
    unmatched = np.ones(m, dtype=bool)
    unmatched[matches] = False
    error = np.zeros(truth.shape, dtype=np.uint8)
    error[(hit > 0) & (pred == hit)] = 1
    error[(truth > 0) & (hit == 0)] = 2
    error[unmatched[pred]] = 3
    error[((truth == 0) & (pred > 0) & ~unmatched[pred]) | ((hit > 0) & (hit != pred))] = 6
    error[np.bincount(cols, minlength=m)[pred] > 1] = 4
    error[np.bincount(rows, minlength=n)[truth] > 1] = 5
    return scores, error


def instance_metrics(reference, prediction, threshold=0.5):
    """Measure one-to-one instance agreement at a fixed overlap threshold.

    Parameters
    ----------
    reference, prediction : array-like
        Equal-size YX arrays. Zero denotes background. Each positive integer
        names one instance and IDs need not correspond between the arrays.
    threshold : float
        Minimum intersection over union for a match in (0, 1]. Thresholds below
        0.5 require SciPy for sparse maximum-cardinality bipartite matching.

    Returns
    -------
    dict
        Counts tp, fp and fn, plus precision, recall, f1 and Cellpose-style ap
        (tp divided by tp + fp + fn). Undefined ratios are None. Here ap is a
        score at one fixed threshold, not area under a precision–recall curve.
    """
    return _match(_overlaps(reference, prediction), threshold)[0]


def evaluate(dataset, models, destination, *, iou_thresholds=(0.5, 0.75), device='auto',
             progress=None, **params):
    """Compare Cellpose models against the same independent test set.

    Parameters
    ----------
    dataset : path-like
        Directory from training_dataset with a non-empty test split.
    models : mapping
        Display names mapped to Cellpose models or trusted local weights.
    destination : path-like
        New directory for comparison.json, CSV tables, predictions and error TIFFs.
    iou_thresholds : sequence of float
        Match thresholds. The first defines the error maps.
    device : str
        Device passed to segment for every model.
    progress : callable, optional
        Receives the model label, completed frame count and total predictions.
    **params
        Identical Cellpose inference parameters applied to all models, e.g.
        normalize=False for already normalized training and validation data.

    Returns
    -------
    dict
        Pooled scores, scores per group and experimental factor, per-frame
        metrics, and relative TIFF paths. Rates are recomputed from pooled counts.

    Notes
    -----
    Error pixels encode background (0), matched overlap (1), missed cell (2),
    extra detection (3), possible merge (4), possible split (5) or boundary
    disagreement (6). Multiple overlapping objects suggest a merge or split,
    even when overlap is small. Splits take display precedence over merges.
    Inspect the original labels to distinguish boundary contacts from errors.
    """
    from .segmentation import segment
    dataset = Path(dataset).expanduser().resolve()
    destination = Path(destination).expanduser().absolute()
    manifest = _manifest(dataset)
    test = [item for item in manifest['records'] if item['split'] == 'test']
    if not test:
        raise ValueError('Independent evaluation requires a test set. Approve at least three groups.')
    thresholds = [float(t) for t in iou_thresholds]
    if not thresholds or len(set(thresholds)) != len(thresholds) or not all(0 < t <= 1 for t in thresholds):
        raise ValueError('Choose distinct IoU thresholds in (0, 1]')
    if not isinstance(models, dict) or not models or any(not isinstance(k, str) or not k.strip() for k in models):
        raise ValueError('Specify named models to compare')
    totals = defaultdict(lambda: np.zeros(3, dtype=np.int64))
    frames, scores = [], []
    with _output(destination) as stage:
        for name, model in models.items():
            for item in test:
                image, reference = _pair(dataset, item)
                prediction = segment(image, method='cellpose', model=model, device=device, **params)
                overlaps = _overlaps(reference, prediction)
                stem = f'{len(frames):06d}'
                frame = {k: item[k] for k in ('source_id', 'frame', 'image', 'mask', 'group', 'split')}
                frame.update(model=name, prediction=stem + '_prediction.tif', errors=stem + '_errors.tif')
                frames.append(frame)
                tifffile.imwrite(stage / frame['prediction'], prediction, photometric='minisblack')
                for index, threshold in enumerate(thresholds):
                    metric, errors = _match(overlaps, threshold, errors=index == 0)
                    if errors is not None:
                        tifffile.imwrite(stage / frame['errors'], errors, photometric='minisblack')
                    scores.append(dict(model=name, source_id=item['source_id'], frame=item['frame'],
                                       group=item['group'], threshold=threshold, **metric))
                    strata = [('overall', ''), ('group', item['group']), ('fov', item['source_id'])]
                    strata.extend(('factor:' + key, str(value)) for key, value in item['groups'].items())
                    for variable, value in strata:
                        totals[name, threshold, variable, value] += [metric['tp'], metric['fp'], metric['fn']]
                if progress:
                    progress(dict(model=name, completed=len(frames), total=len(models) * len(test)))
        summary, groups, factors = [], [], []
        for (name, threshold, variable, value), counts in totals.items():
            row = dict(model=name, threshold=threshold, **_scores(*counts.tolist()))
            if variable == 'overall':
                summary.append(row)
            elif variable == 'group':
                groups.append(dict(group=value, **row))
            else:
                factors.append(dict(variable=variable, value=value, **row))
        report = dict(created_utc=now(), dataset_id=digest(manifest),
                      models={key: str(value) for key, value in models.items()},
                      weights_sha256={k: sha256(v) for k, v in models.items() if Path(v).is_file()},
                      device=device, params=params, iou_thresholds=thresholds, summary=summary,
                      groups=groups, factors=factors, frames=frames, scores=scores)
        for key in ('summary', 'groups', 'factors', 'scores'):
            _write_csv(stage / f'{key}.csv', report[key])
        atomic_json(stage / 'comparison.json', report)
    return report
