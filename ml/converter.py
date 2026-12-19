import tensorflow as tf
from baseline import ML_DIRECTORY

run_name = "lcids_20261203_164354"

model = tf.keras.models.load_model(
    ML_DIRECTORY / "runs" / run_name / "best.keras",
    compile=False,
)

converter = tf.lite.TFLiteConverter.from_keras_model(model)
converter.optimizations = []  # No quantization
converter.target_spec.supported_ops = [
    tf.lite.OpsSet.TFLITE_BUILTINS
]

tflite_model = converter.convert()

output = ML_DIRECTORY / "models" / run_name / "lcids_float32.tflite"
output.parent.mkdir(parents=True, exist_ok=True)

with output.open("xb") as file:  # Refuse overwriting an existing export
    file.write(tflite_model)

print("Exported:", output)