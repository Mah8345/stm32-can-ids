import gc
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from preprocess import DEFAULT_FILES
from splits import BatchReader, chronological_ranges, load_captures, make_manifest


def synthetic_captures(root):
    """Structured overlapping windows, balanced labels, no real dataset access."""
    for name in DEFAULT_FILES:
        directory = root / Path(name).stem
        directory.mkdir()
        count = 140
        frames = np.arange(count + 6, dtype=np.uint32) % 2048
        np.save(directory / "ids.npy", np.lib.stride_tricks.sliding_window_view(frames, 7))
        payload = np.zeros((count, 8), dtype=np.uint8)
        payload[:, 0] = np.arange(count) % 2
        np.save(directory / "payload.npy", payload)
        np.save(directory / "labels.npy", (np.arange(count) % 2).astype(np.uint8))
        (directory / "metadata.json").write_text(
            json.dumps({"window_size": 7, "samples": count}), encoding="utf-8")


class SplitTests(unittest.TestCase):
    def test_purge(self):
        ranges = chronological_ranges(100)
        self.assertEqual(ranges, {"train": (0, 70), "validation": (76, 85), "test": (91, 100)})
        for left, right in zip(list(ranges.values())[:-1], list(ranges.values())[1:]):
            self.assertLess(left[1] - 1 + 6, right[0])
        with self.assertRaises(ValueError):
            chronological_ranges(10)

    def test_batches_cover_partitions_and_shuffle_reproducibly(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            synthetic_captures(root)
            captures = load_captures(root)
            manifest = make_manifest(captures, root)
            reader = BatchReader(captures, manifest, "validation", batch_size=7)
            batches = list(reader)
            expected = np.concatenate([
                d.labels[b["start"]:b["stop"]]
                for name, d in captures.items()
                for b in [manifest["captures"][name]["partitions"]["validation"]]
            ])
            np.testing.assert_array_equal(np.concatenate([y[:, 0] for _, y in batches]), expected)
            self.assertEqual(batches[0][0]["ids"].shape, (7, 7, 29, 1))
            first = BatchReader(captures, manifest, "train", shuffle=True, seed=9)
            second = BatchReader(captures, manifest, "train", shuffle=True, seed=9)
            np.testing.assert_array_equal(next(iter(first))[0]["ids"],
                                          next(iter(second))[0]["ids"])
            with self.assertRaises(ValueError):
                BatchReader(captures, manifest, "test", shuffle=True)
            del captures, reader, batches, first, second
            gc.collect()


class TensorFlowTests(unittest.TestCase):
    def test_synthetic_end_to_end_run(self):
        from baseline import TrainingConfig, evaluate, train

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data_root = root / "data"
            data_root.mkdir()
            synthetic_captures(data_root)
            run = train("smoke", TrainingConfig(epochs=1, batch_size=128),
                        data_root, root / "runs")
            report = evaluate(run)
            self.assertEqual(len(report["captures"]), 4)
            self.assertEqual(report["pooled"]["samples"], 60)
            self.assertTrue((run / "best.keras").is_file())
            with self.assertRaises(FileExistsError):
                evaluate(run)
            gc.collect()

    def test_model_training_save_reload_and_metrics(self):
        import tensorflow as tf
        from baseline import build_model, confusion_counts, summarize_counts

        model = build_model()
        self.assertEqual(model.count_params(), 4045)
        rng = np.random.default_rng(42)
        inputs = {
            "ids": rng.integers(0, 2, (8, 7, 29, 1)).astype(np.float32),
            "payload": rng.integers(0, 2, (8, 8, 8, 1)).astype(np.float32),
        }
        labels = (np.arange(8) % 2).astype(np.float32)[:, None]
        result = model.train_on_batch(inputs, labels)
        self.assertTrue(np.all(np.isfinite(result)))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "model.keras"
            model.save(path)
            restored = tf.keras.models.load_model(path, compile=False)
            np.testing.assert_allclose(model(inputs).numpy(), restored(inputs).numpy())
        counts = confusion_counts([0, 0, 1, 1], [0.1, 0.9, 0.2, 0.8])
        np.testing.assert_array_equal(counts, [1, 1, 1, 1])
        self.assertEqual(summarize_counts(counts)["f1"], 0.5)
        self.assertIsNone(summarize_counts([1, 0, 0, 0])["precision"])


if __name__ == "__main__":
    unittest.main()
