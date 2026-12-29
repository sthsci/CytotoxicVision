"""Reviewable microscopy segmentation, cell tracking and contact analysis."""
from .project import create_project
from .launch import launch, launch_desktop, open_napari
from .nk import create_nk_demo
from .demo import create_demo, create_demo_experiment
from .exports import export_masks, export_training
from .experiment import Experiment, open_experiment, load_experiment
from .preprocessing import Pipeline, illumination_correction, normalize, unmix_channels
from .segmentation import segment, backend_info, quality, objects, clear_model_cache
from .workflow import run_batch, preview
from .training import training_dataset, train_cellpose
from .evaluation import evaluate, instance_metrics
from .studio import launch_studio
from .analysis import AnalysisStore
from .tracking import track, edit_tracks, endpoint_suggestions
from .interactions import detect as detect_contacts, review as review_contacts, export_tables

__version__ = "3.0.0"
__all__ = [
    "Experiment", "open_experiment", "load_experiment", "launch_studio", "create_demo_experiment", "create_nk_demo",
    "Pipeline", "normalize", "illumination_correction", "unmix_channels", "segment", "backend_info", "quality", "objects",
    "clear_model_cache", "run_batch", "preview", "training_dataset", "train_cellpose", "evaluate",
    "instance_metrics", "create_project", "create_demo", "launch", "launch_desktop", "open_napari",
    "export_masks", "export_training", "AnalysisStore", "track", "edit_tracks", "endpoint_suggestions",
    "detect_contacts", "review_contacts", "export_tables", "prepare_task", "preview_job", "submit_job", "job_status",
]


def __getattr__(name):
    # Keep the executable worker module unloaded until a job API is requested.
    names = {"prepare_task": "prepare_task", "preview_job": "preview", "submit_job": "submit", "job_status": "status"}
    if name in names:
        from . import scheduler
        value = getattr(scheduler, names[name])
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
