"""Trim Car-Hacking captures and prepare LC-IDS inputs (requires NumPy).

Run: python preprocess.py
Outputs: Code/ml/data/preprocessed/CarHacking/<capture>/{ids,payload,labels}.npy
and metadata.json (paths relative to the project root).
Original CSVs are never changed. Each output sample targets its latest frame.
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np


DEFAULT_FILES = (
    "DoS_dataset.csv", "Fuzzy_dataset.csv", "gear_dataset.csv", "RPM_dataset.csv"
)
WINDOW = 7
DATA_DIRECTORY = Path(__file__).resolve().parents[2] / "Datasets" / "CarHacking"
PREPROCESSED_DIRECTORY = Path(__file__).resolve().parent / "data" / "preprocessed" / "CarHacking"


def find_boundary(path, minimum_gap=1.0):
    """Scan timestamps in file order; return the number of frames to retain."""
    first = previous = None
    largest_gap = -1.0
    keep = rows = 0
    last_attack = -1
    boundary_time = resume_time = None
    with Path(path).open(encoding="utf-8", newline="") as stream:
        for index, line in enumerate(stream):
            try:
                timestamp = float(line.split(",", 1)[0])
                label = line.rstrip().rsplit(",", 1)[-1].strip()
                if not np.isfinite(timestamp) or label not in ("R", "T"):
                    raise ValueError("invalid timestamp or label")
                if previous is not None:
                    gap = timestamp - previous
                    if gap < 0:
                        raise ValueError("timestamps decrease")
                    if gap > largest_gap:
                        largest_gap = gap
                        keep = index
                        boundary_time = previous
                        resume_time = timestamp
                else:
                    first = timestamp
                if label == "T":
                    last_attack = index
                previous = timestamp
                rows += 1
            except ValueError as exc:
                raise ValueError(f"{path}, line {index + 1}: {exc}") from exc
    if rows < WINDOW:
        raise ValueError(f"{path}: fewer than {WINDOW} frames")
    if largest_gap < minimum_gap:
        raise ValueError(
            f"{path}: largest gap {largest_gap:.6f}s is below "
            f"{minimum_gap}s; refusing automatic trimming"
        )
    if last_attack >= keep:
        raise ValueError(f"{path}: attack frames occur after the largest gap; refusing trimming")
    if keep < WINDOW:
        raise ValueError(f"{path}: fewer than {WINDOW} frames before the gap")
    return {
        "source": str(Path(path).resolve()),
        "total_frames": rows,
        "retained_frames": keep,
        "discarded_frames": rows - keep,
        "largest_gap_seconds": largest_gap,
        "cutoff_elapsed_seconds": boundary_time - first,
        "resume_elapsed_seconds": resume_time - first,
        "last_retained_csv_line": keep,
        "first_timestamp": first,
        "window_size": WINDOW,
        "samples": keep - WINDOW + 1,
        "label_mapping": {"R": 0, "T": 1},
        "bit_order": "MSB first; IDs left zero-padded to 29 bits; payload bytes right zero-padded to 8 bytes",
    }


def parse_frame(row):
    """Support variable-DLC rows and rows with empty trailing byte slots."""
    can_id = int(row[1].strip(), 16)
    dlc = int(row[2])
    if not 0 <= can_id < 2**29 or not 0 <= dlc <= 8:
        raise ValueError("CAN ID or DLC out of range")
    label = row[-1].strip()
    if label not in ("R", "T"):
        raise ValueError(f"unknown label {label!r}")
    fields = [value.strip() for value in row[3:-1]]
    if len(fields) < dlc or any(fields[dlc:]):
        raise ValueError("payload fields disagree with DLC")
    data = [int(value, 16) for value in fields[:dlc]]
    if any(not 0 <= value <= 255 for value in data):
        raise ValueError("payload byte out of range")
    return can_id, data + [0] * (8 - dlc), int(label == "T")


def preprocess(path, output_root, minimum_gap=1.0):
    metadata = find_boundary(path, minimum_gap)
    destination = Path(output_root) / Path(path).stem
    # Refuse overwrites, including incomplete previous runs.
    destination.mkdir(parents=True, exist_ok=False)
    count = metadata["samples"]
    ids = np.lib.format.open_memmap(
        destination / "ids.npy", mode="w+", dtype=np.uint32, shape=(count, WINDOW)
    )
    payload = np.lib.format.open_memmap(
        destination / "payload.npy", mode="w+", dtype=np.uint8, shape=(count, 8)
    )
    labels = np.lib.format.open_memmap(
        destination / "labels.npy", mode="w+", dtype=np.uint8, shape=(count,)
    )
    history = np.zeros(WINDOW, dtype=np.uint32)
    attacks = 0
    with Path(path).open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        for index in range(metadata["retained_frames"]):
            try:
                can_id, data, label = parse_frame(next(reader))
            except (ValueError, IndexError, StopIteration) as exc:
                raise ValueError(f"{path}, line {index + 1}: invalid CAN frame: {exc}") from exc
            history[:-1] = history[1:]
            history[-1] = can_id
            if index >= WINDOW - 1:
                sample = index - WINDOW + 1
                ids[sample] = history
                payload[sample] = data
                labels[sample] = label
                attacks += label
    for array in (ids, payload, labels):
        array.flush()
    metadata["attack_samples"] = attacks
    metadata["normal_samples"] = count - attacks
    (destination / "metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )
    return metadata


class WindowDataset:
    """Memory-mapped compact samples; expand only requested samples to float32.

    Example:
        data = WindowDataset(PREPROCESSED_DIRECTORY / "RPM_dataset")
        (id_images, payload_images), labels = data[:256]

    Batch shapes: (B, 7, 29, 1), (B, 8, 8, 1), (B,).
    Integer indexing returns an unbatched sample. No ML framework is required.
    """

    def __init__(self, directory):
        directory = Path(directory)
        self.metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        self.ids = np.load(directory / "ids.npy", mmap_mode="r")
        self.payload = np.load(directory / "payload.npy", mmap_mode="r")
        self.labels = np.load(directory / "labels.npy", mmap_mode="r")

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, key):
        ids = self.ids[key]
        payload = self.payload[key]
        id_bits = ((ids[..., None] >> np.arange(28, -1, -1, dtype=np.uint32)) & 1)
        payload_bits = np.unpackbits(payload, axis=-1, bitorder="big")
        payload_shape = payload.shape[:-1] + (8, 8, 1)
        return (
            id_bits[..., None].astype(np.float32),
            payload_bits.reshape(payload_shape).astype(np.float32),
        ), self.labels[key].astype(np.float32)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*",
                        default=[DATA_DIRECTORY / f for f in DEFAULT_FILES], type=Path)
    parser.add_argument("--output", type=Path, default=PREPROCESSED_DIRECTORY)
    parser.add_argument("--minimum-gap", type=float, default=1.0,
                        help="Refuse trimming when the largest gap is smaller (seconds)")
    args = parser.parse_args()
    if not np.isfinite(args.minimum_gap) or args.minimum_gap <= 0:
        parser.error("--minimum-gap must be finite and positive")
    for path in args.files:
        result = preprocess(path, args.output, args.minimum_gap)
        print(
            f"{path.name}: gap={result['largest_gap_seconds']:.6f}s, "
            f"cutoff={result['cutoff_elapsed_seconds']:.6f}s, "
            f"samples={result['samples']:,}"
        )


if __name__ == "__main__":
    main()
