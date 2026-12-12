import json
from pathlib import Path
import cv2
import numpy as np
import tf_keras as keras
from deepface import DeepFace

DATASET_DIR = Path(r"C:\Users\Lenovo\OneDrive\Desktop\Project\dataset")
WEIGHTS_PATH = Path("face_classifier.weights.h5")
LABELS_JSON_PATH = Path("class_names.json")

MODEL_NAME = "Facenet512"
DETECTOR_BACKEND = "yunet"


def load_image_bgr(img_path: Path):
    data = np.fromfile(str(img_path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def build_classifier(input_dim: int, num_classes: int) -> keras.Model:
    return keras.Sequential([
        keras.layers.Input(shape=(input_dim,)),
        keras.layers.Dense(128, activation="relu"),
        keras.layers.Dropout(0.3),
        keras.layers.Dense(num_classes, activation="softmax"),
    ])


def main():
    if not DATASET_DIR.exists() or not DATASET_DIR.is_dir():
        raise FileNotFoundError(f"Dataset folder not found: {DATASET_DIR}")

    class_names = sorted([d.name for d in DATASET_DIR.iterdir() if d.is_dir()])
    if len(class_names) < 2:
        raise ValueError(
            f"Found {len(class_names)} person folder(s) in '{DATASET_DIR}'. "
            "Need at least 2 person subfolders to train a Keras classifier."
        )

    label_to_idx = {name: idx for idx, name in enumerate(class_names)}
    X_list = []
    y_list = []

    for person_name in class_names:
        person_dir = DATASET_DIR / person_name
        for img_path in sorted(person_dir.iterdir()):
            if not img_path.is_file() or img_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue

            img = load_image_bgr(img_path)
            if img is None:
                print(f"Skipped (unreadable/empty file): {img_path}")
                continue

            try:
                objs = DeepFace.represent(
                    img_path=img,
                    model_name=MODEL_NAME,
                    detector_backend=DETECTOR_BACKEND,
                    align=True,
                    enforce_detection=True,
                )
                emb = np.array(objs[0]["embedding"], dtype=np.float32)
                X_list.append(emb)
                y_list.append(label_to_idx[person_name])
            except Exception as e:
                print(f"Skipped ({e}): {img_path}")

    if len(X_list) < 2:
        raise RuntimeError("Not enough valid face images extracted to train the model.")

    X = np.array(X_list, dtype=np.float32)
    y = np.array(y_list, dtype=np.int32)

    norms = np.linalg.norm(X, axis=1, keepdims=True)
    X_norm = X / np.maximum(norms, 1e-8)

    model = build_classifier(input_dim=X_norm.shape[1], num_classes=len(class_names))
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=1e-3),
        loss="sparse_categorical_crossentropy",
        metrics=["accuracy"],
    )

    model.fit(
        X_norm,
        y,
        epochs=30,
        batch_size=min(16, len(X)),
        shuffle=True,
        verbose=1,
    )

    model.save_weights(str(WEIGHTS_PATH))
    LABELS_JSON_PATH.write_text(json.dumps(class_names, indent=2), encoding="utf-8")
    print(f"Saved weights to {WEIGHTS_PATH.resolve()} and labels to {LABELS_JSON_PATH.resolve()}")


if __name__ == "__main__":
    main()