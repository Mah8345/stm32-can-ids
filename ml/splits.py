"""Purged per-capture splits and bounded-memory batches, independent of TensorFlow."""

import hashlib
import math
from pathlib import Path

import numpy as np

from preprocess import DEFAULT_FILES, PREPROCESSED_DIRECTORY, WINDOW, WindowDataset


def chronological_ranges(count, train_fraction=0.70, validation_fraction=0.15):
    if not (0 < train_fraction < 1 and 0 < validation_fraction < 1 - train_fraction):
        raise ValueError("Fractions must be positive and leave a nonempty test fraction")
    first = int(count * train_fraction)
    second = int(count * (train_fraction + validation_fraction))
    ranges = {
        "train": (0, first),
        "validation": (first + WINDOW - 1, second),
        "test": (second + WINDOW - 1, count),
    }
    previous_last_frame = -1
    for start, stop in ranges.values():
        if stop <= start or start <= previous_last_frame:
            raise ValueError("Too few samples for nonempty, non-overlapping partitions")
        previous_last_frame = stop + WINDOW - 2
    return ranges


def load_captures(root=PREPROCESSED_DIRECTORY):
    captures = {}
    for filename in DEFAULT_FILES:
        name = Path(filename).stem
        data = WindowDataset(Path(root) / name)
        if (data.metadata["window_size"] != WINDOW
                or data.metadata["samples"] != len(data)
                or data.ids.shape != (len(data), WINDOW)
                or data.payload.shape != (len(data), 8)
                or data.labels.shape != (len(data),)):
            raise ValueError(f"{name}: incompatible preprocessed arrays/metadata")
        captures[name] = data
    return captures


def make_manifest(captures, root, train_fraction=0.70, validation_fraction=0.15):
    """Bounds are zero-based window starts, with exclusive stops."""
    manifest = {
        "data_root": str(Path(root).resolve()),
        "window_size": WINDOW,
        "purged_starts_per_boundary": WINDOW - 1,
        "train_fraction": train_fraction,
        "validation_fraction": validation_fraction,
        "captures": {},
    }
    for name, data in captures.items():
        entry = {
            # A metadata fingerprint, not a full content hash of the arrays.
            "metadata_sha256": hashlib.sha256(
                (Path(root) / name / "metadata.json").read_bytes()
            ).hexdigest(),
            "samples": len(data),
            "partitions": {},
        }
        for partition, (start, stop) in chronological_ranges(
                len(data), train_fraction, validation_fraction).items():
            labels = data.labels[start:stop]
            counts = np.bincount(labels, minlength=2)
            if len(counts) != 2 or np.any(counts == 0):
                raise ValueError(f"{name}/{partition}: expected both binary classes")
            entry["partitions"][partition] = {
                "start": start, "stop": stop,
                "normal": int(counts[0]), "attack": int(counts[1]),
            }
        manifest["captures"][name] = entry
    return manifest


class BatchReader:
    """Combine capture partitions without crossing their window boundaries.

    Only compact integer sample indices are shuffled. Binary float32 images are
    expanded one batch at a time. Shuffling happens AFTER partition assignment,
    only in training. Each new iterator advances the deterministic shuffle seed.
    """

    def __init__(self, captures, manifest, partition, batch_size=512,
                 shuffle=False, seed=42):
        if batch_size <= 0 or (shuffle and partition != "train"):
            raise ValueError("Positive batch size required; only training may shuffle")
        self.names = list(captures)
        self.captures = captures
        self.bounds = [manifest["captures"][n]["partitions"][partition] for n in self.names]
        self.offsets = np.concatenate(([0], np.cumsum(
            [b["stop"] - b["start"] for b in self.bounds], dtype=np.int64)))
        self.batch_size = batch_size
        self.shuffle = shuffle
        self.seed = seed
        self.epoch = 0

    def __len__(self):
        return math.ceil(int(self.offsets[-1]) / self.batch_size)

    def __iter__(self):
        count = int(self.offsets[-1])
        order = np.arange(count, dtype=np.int64) if self.shuffle else None
        if self.shuffle:
            np.random.default_rng(self.seed + self.epoch).shuffle(order)
            self.epoch += 1
        for start in range(0, count, self.batch_size):
            indices = (order[start:start + self.batch_size] if self.shuffle
                       else np.arange(start, min(start + self.batch_size, count)))
            groups = np.searchsorted(self.offsets[1:], indices, side="right")
            x_ids = np.empty((len(indices), WINDOW, 29, 1), dtype=np.float32)
            x_payload = np.empty((len(indices), 8, 8, 1), dtype=np.float32)
            labels = np.empty((len(indices), 1), dtype=np.float32)
            for group in np.unique(groups):
                mask = groups == group
                local = indices[mask] - self.offsets[group] + self.bounds[group]["start"]
                (ids, payload), target = self.captures[self.names[group]][local]
                x_ids[mask], x_payload[mask], labels[mask, 0] = ids, payload, target
            yield {"ids": x_ids, "payload": x_payload}, labels
