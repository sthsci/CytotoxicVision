"""Local microscopy experiments, segmentation, review and model evaluation."""
from .project import create_project
from .launch import launch, launch_desktop, open_napari
from .ctc import create_ctc_demo
from .demo import create_demo, create_demo_experiment
from .exports import export_masks, export_training
from .experiment import Experiment, open_experiment, load_experiment
from .preprocessing import Pipeline, illumination_correction, normalize, unmix_channels
from .segmentation import segment, backend_info, quality, objects, clear_model_cache
from .workflow import run_batch, preview
from .training import training_dataset, train_cellpose
from .evaluation import evaluate, instance_metrics
from .studio import launch_studio

__version__ = "2.1.0.dev0"
__all__ = [
    "Experiment", "open_experiment", "load_experiment", "launch_studio", "create_demo_experiment", "create_ctc_demo",
    "Pipeline", "normalize", "illumination_correction", "unmix_channels", "segment", "backend_info", "quality", "objects",
    "clear_model_cache", "run_batch", "preview", "training_dataset", "train_cellpose", "evaluate",
    "instance_metrics", "create_project", "create_demo", "launch", "launch_desktop", "open_napari",
    "export_masks", "export_training",
]
