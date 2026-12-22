"""Opt-in CPU test using actual Cellpose-SAM weights and synthetic movies."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import uuid

import cytotoxicvision as cv
from cytotoxicvision.studio import _Studio


def check(root):
    exp = cv.open_experiment(cv.create_demo_experiment(root / "raw"), workspace=root / "analysis")
    studio = _Studio(exp)

    def job(action, **kwargs):
        studio.request(action, kwargs)
        while (status := studio.request("status", {}))["busy"]:
            time.sleep(.2)
        if "error" in status:
            raise RuntimeError(status["error"])
        print(action, "passed", flush=True)
        return status["result"]

    try:
        recipe = cv.Pipeline().illumination_correction().normalize()
        layer = dict(name="Cells", channel=0, channel_name="Blue", method="watershed", steps=recipe.steps)
        runs = job("run", ids=[r["id"] for r in exp.select(condition="Control")],
                   layers=[layer], z=0, frames=[0])
        for name in runs:
            url = studio.request("edit", dict(name=name))["url"]
            _, store = studio.editors[url.split("/")[2]].get()
            current = store.frame("image", 0)["channels"][0]
            store.save(dict(video="image", frame=0, channel=0, reviewer="Synthetic test",
                            request_id=str(uuid.uuid4()), original_hash=current["original_hash"],
                            base_revision=0, labels=current["labels"], status="correct", actions=[]))
        counts = job("curate", dataset="pairs", projects=runs, layer=0, group="donor", seed=42)
        assert counts == dict(train=1, validation=1, test=1)
        model = dict(dataset="pairs", model="test-cpsam")
        history = job("train", **model, options=dict(epochs=2, batch_size=1, device="cpu", save_every=2))
        assert len(history["history"]) == 2
        assert any(r["validation_loss"] is not None for r in history["history"])
        for ext in ["svg", "png"]:
            assert (exp.workspace / "training/pairs/models/test-cpsam" / f"loss.{ext}").stat().st_size
        report = job("evaluate", **model, base="cpsam", device="cpu", report="paired")
        assert {r["model"] for r in report} == {"original", "tuned"}
        restored = job("adopt", **model)
        settings = restored["inference"]
        assert settings["channel_name"] == "Blue" and settings["steps"] == recipe.steps
        layer.update(method="cellpose", params=dict(model=restored["weights"], device="cpu",
                                                    normalize=restored["normalize"]))
        ids = [r["id"] for r in exp.select(condition="Treated")]
        predictions = job("run", ids=ids, layers=[layer], z=settings["z"], frames=[0])
        assert len(predictions) == 3 and set(runs).isdisjoint(predictions)
        assert sum(r["approved"] for r in studio.catalogue()["runs"]) == 3
        print("Training and validation losses", history["history"])
        print("Paired evaluation of synthetic inputs", report)
    finally:
        studio.close()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="cv-learning-") as tmp:
        check(Path(tmp))
