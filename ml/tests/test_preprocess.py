import tempfile
import unittest
from pathlib import Path

import numpy as np

from preprocess import WindowDataset, find_boundary, parse_frame, preprocess


class PreprocessingTests(unittest.TestCase):
    def make_capture(self, root, tail_label="R"):
        path = root / "capture.csv"
        lines = [
            f"{index / 1000:.3f},{index:04x},2,80,01,{'T' if index == 7 else 'R'}"
            for index in range(10)
        ]
        lines.append(f"20.000,0010,0,{tail_label}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_windows_payload_labels_and_trim(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = self.make_capture(root)
            metadata = preprocess(path, root / "out")
            self.assertEqual(metadata["retained_frames"], 10)
            self.assertEqual(metadata["discarded_frames"], 1)
            data = WindowDataset(root / "out" / "capture")
            self.assertEqual(len(data), 4)
            np.testing.assert_array_equal(data.ids[0], np.arange(7))
            np.testing.assert_array_equal(data.ids[-1], np.arange(3, 10))
            (ids, payload), labels = data[:]
            self.assertEqual(ids.shape, (4, 7, 29, 1))
            self.assertEqual(payload.shape, (4, 8, 8, 1))
            np.testing.assert_array_equal(labels, [0, 1, 0, 0])
            np.testing.assert_array_equal(payload[0, 0, :, 0], [1, 0, 0, 0, 0, 0, 0, 0])
            np.testing.assert_array_equal(payload[0, 2:], 0)
            self.assertEqual(data[0][0][0].shape, (7, 29, 1))
            # Release Windows memory mappings before temporary-directory cleanup.
            del data
            with self.assertRaises(FileExistsError):
                preprocess(path, root / "out")

    def test_refuse_discarding_attack_frames(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.make_capture(Path(temp), tail_label="T")
            with self.assertRaisesRegex(ValueError, "attack frames"):
                find_boundary(path)

    def test_refuse_small_gap(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.make_capture(Path(temp))
            with self.assertRaisesRegex(ValueError, "below"):
                find_boundary(path, minimum_gap=30)

    def test_padded_payload_slots(self):
        can_id, payload, label = parse_frame(
            ["0", "0123", "2", "80", "01", "", "", "", "", "", "", "R"]
        )
        self.assertEqual(can_id, 0x123)
        self.assertEqual(payload, [128, 1, 0, 0, 0, 0, 0, 0])
        self.assertEqual(label, 0)
        with self.assertRaises(ValueError):
            parse_frame(["0", "0123", "1", "80", "01", "R"])


if __name__ == "__main__":
    unittest.main()
