# LC-IDS: machine learning

From `Code/ml/`, create the virtual environment once, then activate it in
each new PowerShell terminal before running the commands below.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

1. Put the four Car-Hacking capture CSVs in `../../Datasets/CarHacking/`. If the prepared arrays are missing, run `python preprocess.py`.
2. Open `notebooks/lcids.ipynb` in VS Code, select the `.venv` Python kernel, and run the notebook.
3. To train, choose an unused `run_name` and set `run_training = True`. To evaluate that checkpoint afterward, keep the name, turn training off, and set `run_evaluation = True`.

Runs are saved under `runs/<run_name>/`. To export a run’s `best.keras`,
set the hard-coded `run_name` in `converter.py`, then run `python converter.py`.
The TFLite file is saved under `models/<run_name>/`.

Run the tests without the real captures:

```powershell
python -m unittest discover -s tests
```
