"""Combined binary LC-IDS baseline, reproducible training, and held-out evaluation."""

import importlib.metadata
import json
import platform
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import tensorflow as tf

from preprocess import PREPROCESSED_DIRECTORY
from splits import BatchReader, load_captures, make_manifest


ML_DIRECTORY = Path(__file__).resolve().parent
ARCHITECTURE_NOTES = (
    "Figure 2 branch dimensions are reproduced. ReLU in convolution and Dense(10) "
    "layers, linear branch Dense(1) outputs, then concatenation and a learned "
    "Dense(1, sigmoid) fusion are explicit implementation assumptions. The latter "
    "adds 3 parameters, matching the paper's 4,045 total and 11,242 MAC-style FLOPs. "
    "Matching counts does not prove an exact reproduction of unspecified details."
)


def build_model(learning_rate=1e-3):
    ids = tf.keras.Input((7, 29, 1), name="ids")
    payload = tf.keras.Input((8, 8, 1), name="payload")

    def branch(inputs, filters, kernel, name):
        x = tf.keras.layers.Conv2D(
            filters, kernel, padding="valid", activation="relu", name=f"{name}_conv"
        )(inputs)
        x = tf.keras.layers.MaxPooling2D(2, name=f"{name}_pool")(x)
        x = tf.keras.layers.Flatten(name=f"{name}_flatten")(x)
        x = tf.keras.layers.Dense(10, activation="relu", name=f"{name}_dense")(x)
        return tf.keras.layers.Dense(1, name=f"{name}_feature")(x)

    combined = tf.keras.layers.Concatenate(name="feature_fusion")([
        branch(ids, 8, 2, "id"), branch(payload, 6, 3, "data")
    ])
    attack = tf.keras.layers.Dense(1, activation="sigmoid", name="attack")(combined)
    model = tf.keras.Model({"ids": ids, "payload": payload}, attack, name="lc_ids")
    if model.count_params() != 4045:
        raise ValueError("Architecture parameter count differs from the intended baseline")
    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate),
        loss="binary_crossentropy",
        metrics=[tf.keras.metrics.BinaryAccuracy(name="accuracy")],
    )
    return model


def tf_batches(reader):
    dataset = tf.data.Dataset.from_generator(
        lambda: iter(reader),
        output_signature=(
            {"ids": tf.TensorSpec((None, 7, 29, 1), tf.float32),
             "payload": tf.TensorSpec((None, 8, 8, 1), tf.float32)},
            tf.TensorSpec((None, 1), tf.float32),
        ),
    ).apply(tf.data.experimental.assert_cardinality(len(reader)))
    options = tf.data.Options()
    options.threading.private_threadpool_size = 1
    options.threading.max_intra_op_parallelism = 1
    return dataset.with_options(options).prefetch(1)


@dataclass(frozen=True)
class TrainingConfig:
    epochs: int = 10
    batch_size: int = 512
    learning_rate: float = 1e-3
    patience: int = 3
    seed: int = 42
    train_fraction: float = 0.70
    validation_fraction: float = 0.15
    threshold: float = 0.5


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def train(run_name, config=TrainingConfig(), data_root=PREPROCESSED_DIRECTORY,
          runs_root=ML_DIRECTORY / "runs"):
    """Train on all four captures; never evaluate the test partitions here."""
    if not run_name or Path(run_name).name != run_name or run_name in (".", ".."):
        raise ValueError("run_name must be a single directory name")
    if (config.epochs < 1 or config.batch_size < 1 or config.patience < 0
            or not np.isfinite(config.learning_rate) or config.learning_rate <= 0
            or not 0 < config.threshold < 1):
        raise ValueError("Invalid training configuration")
    captures = load_captures(data_root)
    manifest = make_manifest(
        captures, data_root, config.train_fraction, config.validation_fraction)
    run = Path(runs_root) / run_name
    run.mkdir(parents=True, exist_ok=False)
    record = {
        "state": "running",
        "config": asdict(config),
        "splits": manifest,
        "environment": {
            "python": platform.python_version(),
            "packages": {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()},
            "devices": [str(d) for d in tf.config.list_physical_devices()],
        },
        "architecture_notes": ARCHITECTURE_NOTES,
    }
    write_json(run / "run.json", record)
    try:
        tf.keras.utils.set_random_seed(config.seed)
        tf.config.experimental.enable_op_determinism()
        model = build_model(config.learning_rate)
        training = BatchReader(captures, manifest, "train", config.batch_size,
                               shuffle=True, seed=config.seed)
        validation = BatchReader(captures, manifest, "validation", config.batch_size)
        history = model.fit(
            tf_batches(training),
            validation_data=tf_batches(validation),
            epochs=config.epochs,
            shuffle=False,  # Training order is already shuffled by BatchReader.
            callbacks=[
                tf.keras.callbacks.ModelCheckpoint(
                    str(run / "best.keras"), monitor="val_loss", save_best_only=True),
                tf.keras.callbacks.EarlyStopping(
                    monitor="val_loss", patience=config.patience, restore_best_weights=True),
                tf.keras.callbacks.CSVLogger(str(run / "history.csv")),
                tf.keras.callbacks.TerminateOnNaN(),
            ],
        )
        record.update(state="complete", epochs=len(history.epoch))
        write_json(run / "run.json", record)
    except Exception as exc:
        record.update(state="failed", error=str(exc))
        write_json(run / "run.json", record)
        raise
    return run


def confusion_counts(labels, probabilities, threshold=0.5):
    labels = np.asarray(labels).reshape(-1)
    probabilities = np.asarray(probabilities).reshape(-1)
    if (labels.shape != probabilities.shape or not np.all(np.isin(labels, [0, 1]))
            or not np.all(np.isfinite(probabilities))
            or np.any((probabilities < 0) | (probabilities > 1))):
        raise ValueError("Expected matching binary labels and finite probabilities")
    predicted = probabilities >= threshold
    return np.array([
        np.sum((labels == 0) & ~predicted), np.sum((labels == 0) & predicted),
        np.sum((labels == 1) & ~predicted), np.sum((labels == 1) & predicted),
    ], dtype=np.int64)


def summarize_counts(counts):
    tn, fp, fn, tp = map(int, counts)

    def ratio(a, b):
        return a / b if b else None

    return {
        "samples": tn + fp + fn + tp,
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "false_positive_rate": ratio(fp, fp + tn),
        "accuracy": ratio(tp + tn, tn + fp + fn + tp),
    }


def evaluate(run, data_root=None):
    """Evaluate the saved best model once; refuse overwriting an existing report."""
    run = Path(run)
    if (run / "evaluation.json").exists():
        raise FileExistsError("Evaluation already exists; read it instead of overwriting")
    record_path = run / "run.json"
    if record_path.exists():
        record = json.loads(record_path.read_text(encoding="utf-8"))
    else:
        # Support runs saved before settings and splits moved into one file.
        state = json.loads((run / "status.json").read_text(encoding="utf-8"))["state"]
        record = {"state": state}
        if state == "complete":
            record["config"] = json.loads((run / "config.json").read_text(encoding="utf-8"))
            record["splits"] = json.loads((run / "splits.json").read_text(encoding="utf-8"))
    if record["state"] != "complete":
        raise ValueError("Training run did not finish successfully")
    config = record["config"]
    manifest = record["splits"]
    root = Path(data_root or manifest["data_root"])
    captures = load_captures(root)
    current = make_manifest(captures, root, config["train_fraction"], config["validation_fraction"])
    if current["captures"] != manifest["captures"]:
        raise ValueError("Data metadata or partitions changed since training")
    model = tf.keras.models.load_model(run / "best.keras", compile=False)
    report = {
        "threshold": config["threshold"],
        "partition": "test",
        "confusion_layout": "rows=true normal/attack, columns=predicted normal/attack",
        "undefined_metrics": "null when the denominator is zero",
        "captures": {},
    }
    total = np.zeros(4, dtype=np.int64)
    for name, data in captures.items():
        counts = np.zeros(4, dtype=np.int64)
        reader = BatchReader({name: data}, manifest, "test", config["batch_size"])
        for inputs, labels in reader:
            probabilities = model(inputs, training=False).numpy()
            counts += confusion_counts(labels, probabilities, config["threshold"])
        report["captures"][name] = summarize_counts(counts)
        total += counts
    report["pooled"] = summarize_counts(total)
    write_json(run / "evaluation.json", report)
    return report
