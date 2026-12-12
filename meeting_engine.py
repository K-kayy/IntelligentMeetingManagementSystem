import csv
from datetime import datetime
import json
from pathlib import Path
import threading
import time
import cv2
from deepface import DeepFace
from docx import Document
import numpy as np
import pandas as pd
import tf_keras as keras

BASE_DIR = Path(__file__).resolve().parent
WEIGHTS_PATH = BASE_DIR / "face_classifier.weights.h5"
LABELS_PATH = BASE_DIR / "class_names.json"
MEMBERS_EXCEL_PATH = BASE_DIR / "parliament_members.xlsx"
OUTPUT_DIR = BASE_DIR / "outputs"
RUNTIME_DIR = BASE_DIR / "runtime"
STATE_FILE_PATH = RUNTIME_DIR / "meeting_state.json"
LIVE_FRAME_PATH = RUNTIME_DIR / "live_frame.jpg"

LOGO_CANDIDATES = [
    BASE_DIR / "stitch_ui_for_mps" / "pyidaungsu_logo_b70124.png" / "screen.png",
    BASE_DIR / "pyidaungsu_logo_b70124.png",
    BASE_DIR / "screen.png",
]
EMBLEM_CANDIDATES = [
    BASE_DIR / "stitch_ui_for_mps" / "img_5479_6a7e9b.jpg" / "screen.jpeg",
    BASE_DIR / "img_5479_6a7e9b.jpg",
    BASE_DIR / "screen.jpeg",
]

CAMERA_INDEX = 1
MODEL_NAME = "Facenet512"
DETECTOR_BACKEND = "yunet"
CONFIDENCE_THRESHOLD = 0.60
PROCESS_EVERY_N_FRAMES = 3


def resolve_asset_path(candidates: list[Path]) -> Path | None:
    for p in candidates:
        if p.exists() and p.is_file():
            return p
    return None


def build_classifier(input_dim: int, num_classes: int) -> keras.Model:
    return keras.Sequential([
        keras.layers.Input(shape=(input_dim,)),
        keras.layers.Dense(128, activation="relu"),
        keras.layers.Dropout(0.3),
        keras.layers.Dense(num_classes, activation="softmax"),
    ])


def style_seating_dataframe(df: pd.DataFrame):
    def _style_cell(val):
        text = str(val)
        if text == "PRESENT":
            return "background-color: #16a34a; color: #ffffff; font-weight: bold;"
        if text == "ABSENT":
            return "background-color: #dc2626; color: #ffffff; font-weight: bold;"
        return ""

    return df.style.map(_style_cell, subset=["Attendance"])


class MeetingEngine:
    def __init__(self, enable_camera: bool = True):
        self.lock = threading.Lock()
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

        self.class_names: list[str] = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
        self.seat_records: list[dict] = []
        self.all_members: list[str] = list(self.class_names)
        self.load_seating_plan()

        self.present_members: set[str] = set()
        self.mic_requests: list[dict] = []
        self.discussion_log: list[dict] = []

        self.question: str = ""
        self.voting_open: bool = False
        self.votes: dict[str, str] = {}

        self.latest_frame_bgr: np.ndarray | None = None
        self.camera_error: str | None = None
        self.running: bool = True

        self._load_persisted_state()
        self._persist_state()

        self._thread = None
        if enable_camera:
            self._thread = threading.Thread(target=self._camera_loop, daemon=True)
            self._thread.start()

    def _default_state_dict(self) -> dict:
        return {
            "present_members": [],
            "mic_requests": [],
            "discussion_log": [],
            "question": "",
            "voting_open": False,
            "votes": {},
        }

    def _persist_state(self):
        payload = {
            "present_members": sorted(self.present_members),
            "mic_requests": self.mic_requests,
            "discussion_log": self.discussion_log,
            "question": self.question,
            "voting_open": self.voting_open,
            "votes": self.votes,
        }
        tmp_path = STATE_FILE_PATH.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(STATE_FILE_PATH)

    def _load_persisted_state(self):
        if not STATE_FILE_PATH.exists():
            return
        try:
            data = json.loads(STATE_FILE_PATH.read_text(encoding="utf-8"))
            self.present_members = set(data.get("present_members", []))
            self.mic_requests = list(data.get("mic_requests", []))
            self.discussion_log = list(data.get("discussion_log", []))
            self.question = str(data.get("question", ""))
            self.voting_open = bool(data.get("voting_open", False))
            self.votes = dict(data.get("votes", {}))
        except Exception:
            pass

    def _sync_from_disk_unlocked(self):
        if not STATE_FILE_PATH.exists():
            return
        try:
            data = json.loads(STATE_FILE_PATH.read_text(encoding="utf-8"))
            self.present_members = set(data.get("present_members", []))
            self.mic_requests = list(data.get("mic_requests", []))
            self.discussion_log = list(data.get("discussion_log", []))
            self.question = str(data.get("question", ""))
            self.voting_open = bool(data.get("voting_open", False))
            self.votes = dict(data.get("votes", {}))
        except Exception:
            pass

    def _seat_for_member(self, name: str) -> str:
        for rec in self.seat_records:
            if rec["Name"].lower() == name.strip().lower():
                return rec["Seat"] or "-"
        return "-"

    def get_members_info(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.seat_records]

    def load_seating_plan(self, excel_path: Path = MEMBERS_EXCEL_PATH):
        with self.lock:
            self.seat_records = []
            if not excel_path.exists():
                self.all_members = list(self.class_names)
                return

            xls = pd.ExcelFile(excel_path)
            sheet_name = "Members" if "Members" in xls.sheet_names else xls.sheet_names[0]
            df = pd.read_excel(excel_path, sheet_name=sheet_name)

            records = []
            for _, row in df.iterrows():
                name = str(row.get("Name", "")).strip()
                if not name or name.lower() == "nan":
                    continue
                member_id = str(row.get("Member_ID", "")).strip()
                seat = str(row.get("Seat", "")).strip()
                constituency = str(row.get("Constituency", "")).strip()
                raw_admin = row.get("is_admin", 0)
                try:
                    is_admin = int(raw_admin) if pd.notna(raw_admin) else 0
                except (ValueError, TypeError):
                    is_admin = 0

                records.append({
                    "Member_ID": member_id,
                    "Name": name,
                    "Seat": seat,
                    "Constituency": constituency,
                    "is_admin": is_admin,
                })

            self.seat_records = records
            if records:
                self.all_members = list(dict.fromkeys(r["Name"] for r in records))
            else:
                self.all_members = list(self.class_names)

    def get_seating_dataframe(self) -> pd.DataFrame:
        snap = self.get_summary()
        present_set = set(snap["present_members"])

        with self.lock:
            records = list(self.seat_records)

        if records:
            rows = []
            for r in records:
                is_present = r["Name"] in present_set
                rows.append({
                    "Seat": r["Seat"],
                    "Member_ID": r["Member_ID"],
                    "Name": r["Name"],
                    "Constituency": r["Constituency"],
                    "Role": "Admin" if r["is_admin"] == 1 else "Member",
                    "Attendance": "PRESENT" if is_present else "ABSENT",
                })
            return pd.DataFrame(rows)

        rows = []
        for idx, member in enumerate(self.all_members, start=1):
            is_present = member in present_set
            rows.append({
                "Seat": f"Seat-{idx}",
                "Member_ID": f"M-{idx:02d}",
                "Name": member,
                "Constituency": "N/A",
                "Role": "Member",
                "Attendance": "PRESENT" if is_present else "ABSENT",
            })
        return pd.DataFrame(rows)

    def _camera_loop(self):
        model = build_classifier(input_dim=512, num_classes=len(self.class_names))
        model.load_weights(str(WEIGHTS_PATH))

        cap = cv2.VideoCapture(CAMERA_INDEX)
        if not cap.isOpened():
            with self.lock:
                self.camera_error = f"Could not open camera index {CAMERA_INDEX}."
            return

        frame_count = 0
        last_boxes = []

        try:
            while self.running:
                ret, frame = cap.read()
                if not ret:
                    time.sleep(0.05)
                    continue

                frame = cv2.flip(frame, 1)
                frame_count += 1

                if frame_count % PROCESS_EVERY_N_FRAMES == 0:
                    last_boxes = []
                    small = cv2.resize(frame, (0, 0), fx=0.5, fy=0.5)
                    try:
                        objs = DeepFace.represent(
                            img_path=small,
                            model_name=MODEL_NAME,
                            detector_backend=DETECTOR_BACKEND,
                            align=True,
                            enforce_detection=False,
                        )

                        valid_objs = []
                        embs = []
                        for obj in objs:
                            if obj.get("face_confidence", 1.0) < 0.5:
                                continue
                            emb = np.array(obj["embedding"], dtype=np.float32)
                            norm = np.linalg.norm(emb)
                            if norm > 0:
                                emb = emb / norm
                            valid_objs.append(obj)
                            embs.append(emb)

                        if embs:
                            probs_batch = model.predict(np.array(embs, dtype=np.float32), verbose=0)
                            for obj, probs in zip(valid_objs, probs_batch):
                                best_idx = int(np.argmax(probs))
                                best_prob = float(probs[best_idx])
                                area = obj["facial_area"]
                                x, y, w, h = (
                                    area["x"] * 2,
                                    area["y"] * 2,
                                    area["w"] * 2,
                                    area["h"] * 2,
                                )

                                if best_prob >= CONFIDENCE_THRESHOLD:
                                    person = self.class_names[best_idx]
                                    self.mark_present(person)
                                    label = f"{person} ({best_prob:.2f})"
                                    color = (0, 255, 0)
                                else:
                                    label = f"Unknown ({best_prob:.2f})"
                                    color = (0, 0, 255)

                                last_boxes.append((x, y, w, h, label, color))
                    except Exception as exc:
                        print(f"Inference warning: {exc}")

                for (x, y, w, h, label, color) in last_boxes:
                    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
                    cv2.putText(
                        frame,
                        label,
                        (x, max(y - 10, 20)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        color,
                        2,
                    )

                with self.lock:
                    self.latest_frame_bgr = frame.copy()

                ok, jpg = cv2.imencode(".jpg", frame)
                if ok:
                    tmp_jpg = LIVE_FRAME_PATH.with_suffix(".tmp.jpg")
                    tmp_jpg.write_bytes(jpg.tobytes())
                    tmp_jpg.replace(LIVE_FRAME_PATH)

                time.sleep(0.03)
        finally:
            cap.release()

    def mark_present(self, name: str):
        with self.lock:
            self._sync_from_disk_unlocked()
            if name in self.all_members and name not in self.present_members:
                self.present_members.add(name)
                self._persist_state()

    def request_mic(self, speaker_name: str, topic: str = ""):
        clean_name = speaker_name.strip() or "Member"
        clean_topic = topic.strip() or "General Floor Discussion"
        now_str = datetime.now().strftime("%H:%M:%S")
        with self.lock:
            self._sync_from_disk_unlocked()
            seat = self._seat_for_member(clean_name)
            for item in self.mic_requests:
                if item["name"].lower() == clean_name.lower():
                    item["topic"] = clean_topic
                    item["time"] = now_str
                    self._persist_state()
                    return
            self.mic_requests.append({
                "name": clean_name,
                "topic": clean_topic,
                "seat": seat,
                "time": now_str,
            })
            self._persist_state()

    def add_discussion_note(self, speaker_name: str, note: str):
        clean_speaker = speaker_name.strip() or "Chair / Member"
        clean_note = note.strip()
        if not clean_note:
            return
        with self.lock:
            self._sync_from_disk_unlocked()
            self.discussion_log.append({
                "speaker": clean_speaker,
                "note": clean_note,
                "time": datetime.now().strftime("%H:%M:%S"),
            })
            self._persist_state()

    def upload_question(self, text: str):
        with self.lock:
            self._sync_from_disk_unlocked()
            self.question = text.strip()
            self.voting_open = True
            self.votes = {}
            self._persist_state()

    def close_voting(self):
        with self.lock:
            self._sync_from_disk_unlocked()
            self.voting_open = False
            self._persist_state()

    def reset_voting_round(self, clear_mic_requests: bool = False, clear_discussion: bool = False):
        with self.lock:
            self._sync_from_disk_unlocked()
            self.question = ""
            self.voting_open = False
            self.votes = {}
            if clear_mic_requests:
                self.mic_requests = []
            if clear_discussion:
                self.discussion_log = []
            self._persist_state()

    def cast_vote(self, voter_id: str, choice: str) -> tuple[bool, str]:
        if choice not in {"Yes", "No", "Abstain"}:
            return False, "Invalid choice."
        with self.lock:
            self._sync_from_disk_unlocked()
            if not self.voting_open or not self.question:
                return False, "Voting is currently closed."
            self.votes[voter_id] = choice
            self._persist_state()
            return True, f"Recorded vote: {choice}"

    def get_frame_copy(self) -> tuple[np.ndarray | None, str | None]:
        with self.lock:
            if self.latest_frame_bgr is not None:
                return self.latest_frame_bgr.copy(), self.camera_error
            if LIVE_FRAME_PATH.exists():
                data = np.fromfile(str(LIVE_FRAME_PATH), dtype=np.uint8)
                decoded = cv2.imdecode(data, cv2.IMREAD_COLOR)
                if decoded is not None:
                    return decoded, None
            return None, self.camera_error

    def get_summary(self) -> dict:
        with self.lock:
            self._sync_from_disk_unlocked()
            present = [m for m in self.all_members if m in self.present_members]
            absent = [m for m in self.all_members if m not in self.present_members]
            total_members = len(self.all_members)
            present_count = len(present)
            quorum_ok = total_members > 0 and (present_count * 3 >= total_members * 2)

            yes_count = sum(1 for v in self.votes.values() if v == "Yes")
            no_count = sum(1 for v in self.votes.values() if v == "No")
            abstain_count = sum(1 for v in self.votes.values() if v == "Abstain")

            return {
                "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "question": self.question,
                "voting_open": self.voting_open,
                "total_members": total_members,
                "present_count": present_count,
                "absent_count": len(absent),
                "present_members": present,
                "absent_members": absent,
                "quorum_ok": quorum_ok,
                "meeting_status": "MEETING OK" if quorum_ok else "MEETING NOT OK",
                "mic_requests": [dict(x) for x in self.mic_requests],
                "discussion_log": [dict(x) for x in self.discussion_log],
                "total_votes": len(self.votes),
                "yes_count": yes_count,
                "no_count": no_count,
                "abstain_count": abstain_count,
            }

    def export_summary_files(self) -> tuple[Path, Path]:
        snap = self.get_summary()
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        docx_path = OUTPUT_DIR / f"meeting_summary_{stamp}.docx"
        csv_path = OUTPUT_DIR / f"meeting_summary_{stamp}.csv"

        discussion_summary = (
            " | ".join(
                f"[{d['time']}] {d['speaker']}: {d['note']}" for d in snap["discussion_log"]
            )
            or "No discussion notes recorded"
        )

        rows = [
            ("Date", snap["date"]),
            ("Question", snap["question"] or "No question uploaded"),
            ("Total Members", str(snap["total_members"])),
            ("Present Members", ", ".join(snap["present_members"]) or "None"),
            ("Absent Members", ", ".join(snap["absent_members"]) or "None"),
            ("Discussion Question", snap["question"] or "No discussion question uploaded"),
            ("Floor Discussion Log", discussion_summary),
            ("Total No. of Voting", str(snap["total_votes"])),
            ("Total Yes", str(snap["yes_count"])),
            ("Total No", str(snap["no_count"])),
            ("Total Abstain", str(snap["abstain_count"])),
            ("Meeting Status (2/3 Rule)", snap["meeting_status"]),
        ]

        doc = Document()
        doc.add_heading("Pyidaungsu Hluttaw Meeting Summary Report", level=1)
        table = doc.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        table.rows[0].cells[0].text = "Field"
        table.rows[0].cells[1].text = "Value"
        for field, val in rows:
            cells = table.add_row().cells
            cells[0].text = field
            cells[1].text = val
        doc.save(str(docx_path))

        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Field", "Value"])
            for field, val in rows:
                writer.writerow([field, val])

        return docx_path, csv_path

    def get_latest_summary_files(self, create_if_missing: bool = True) -> tuple[Path | None, Path | None]:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        docx_files = sorted(
            OUTPUT_DIR.glob("meeting_summary_*.docx"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        csv_files = sorted(
            OUTPUT_DIR.glob("meeting_summary_*.csv"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

        if docx_files and csv_files:
            return docx_files[0], csv_files[0]

        if create_if_missing:
            return self.export_summary_files()

        return None, None