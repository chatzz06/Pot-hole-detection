import os
import sqlite3
from datetime import datetime

from flask import Flask, render_template, request
from ultralytics import YOLO
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
RESULT_FOLDER = os.path.join(BASE_DIR, "static", "results")
DATABASE_FOLDER = os.path.join(BASE_DIR, "database")
DATABASE = os.path.join(DATABASE_FOLDER, "potholes.db")

app = Flask(
    __name__,
    static_folder=os.path.join(BASE_DIR, "static"),
    template_folder=os.path.join(BASE_DIR, "templates"),
)

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULT_FOLDER, exist_ok=True)
os.makedirs(DATABASE_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["RESULT_FOLDER"] = RESULT_FOLDER


def init_db():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS detections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_name TEXT,
            potholes INTEGER,
            confidence REAL,
            date_time TEXT
        )
    """)

    conn.commit()
    conn.close()


init_db()

MODEL_PATHS = [
    os.path.join(BASE_DIR, "best.pt"),
    os.path.join(BASE_DIR, "runs", "detect", "train", "weights", "best.pt"),
    os.path.join(BASE_DIR, "yolo11n.pt"),
]

model = None
for candidate in MODEL_PATHS:
    if os.path.exists(candidate):
        model = YOLO(candidate)
        break

if model is None:
    raise FileNotFoundError("No trained YOLO model file found in the project. Place best.pt in the project root.")

print("Model loaded successfully!")


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/detect", methods=["POST"])
def detect():
    print("\n========== DETECTION STARTED ==========")

    if "image" not in request.files:
        print("ERROR: No image field")
        return "No image uploaded", 400

    image = request.files["image"]

    if image.filename == "":
        print("ERROR: No filename")
        return "No image selected", 400

    filename = secure_filename(image.filename)
    if not filename or os.path.splitext(filename)[1].lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
        return "Unsupported file type", 400

    print("Image:", filename)

    upload_path = os.path.join(UPLOAD_FOLDER, filename)
    image.save(upload_path)
    print("Uploaded image saved:", upload_path)

    print("Running YOLO...")
    results = model.predict(source=upload_path, conf=0.25, save=False, verbose=False)

    if not results:
        return "Detection failed: model returned no results", 500

    result_data = results[0]
    pothole_count = len(result_data.boxes)
    print("Potholes detected:", pothole_count)

    if pothole_count > 0:
        confidence_values = result_data.boxes.conf.cpu().tolist()
        average_confidence = round(sum(confidence_values) / len(confidence_values) * 100, 2)
    else:
        average_confidence = 0.0

    print("Average confidence:", average_confidence)

    result_file_name = filename
    result_data.save(save_dir=RESULT_FOLDER, filename=result_file_name)
    print("Result saved:", os.path.join(RESULT_FOLDER, result_file_name))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO detections (image_name, potholes, confidence, date_time)
        VALUES (?, ?, ?, ?)
        """,
        (
            filename,
            pothole_count,
            average_confidence,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    conn.commit()
    conn.close()

    print("Database updated")
    print("========== DETECTION FINISHED ==========\n")

    return render_template(
        "result.html",
        image_path=result_file_name,
        potholes=pothole_count,
        confidence=average_confidence,
    )


@app.route("/history")
def history():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, image_name, potholes, confidence, date_time
        FROM detections
        ORDER BY id DESC
        """
    )
    records = cursor.fetchall()
    conn.close()

    return render_template("history.html", records=records)


if __name__ == "__main__":
    app.run(debug=True)