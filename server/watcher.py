import argparse
import mimetypes
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

load_dotenv()

WATCH_DIR = Path(__file__).resolve().parent / "incoming_sar"
WATCH_DIR.mkdir(parents=True, exist_ok=True)

VALID_EXTENSIONS = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp"}


class SARImageDropHandler(FileSystemEventHandler):
    def __init__(self, api_url: str):
        super().__init__()
        self.api_url = api_url
        self.processed_files = set()

    def on_created(self, event):
        if event.is_directory:
            return
        self.process_file(Path(event.src_path))

    def on_moved(self, event):
        if event.is_directory:
            return
        self.process_file(Path(event.dest_path))

    def process_file(self, file_path: Path):
        ext = file_path.suffix.lower()
        if ext not in VALID_EXTENSIONS:
            return

        if file_path.name.startswith((".", "_temp", "DEMO_", "demo_")):
            return

        # Give file write stream time to finish
        time.sleep(0.5)

        file_stat_key = f"{file_path.name}_{file_path.stat().st_size if file_path.exists() else 0}"
        if file_stat_key in self.processed_files:
            return
        self.processed_files.add(file_stat_key)

        print(f"\n[Watcher] 🛰️ New SAR/Satellite image detected: {file_path.name}")
        print(f"[Watcher] Dispatching zero-click POST to {self.api_url}...")

        try:
            content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            with open(file_path, "rb") as f:
                file_bytes = f.read()

            files = {"file": (file_path.name, file_bytes, content_type)}
            with httpx.Client(timeout=30.0) as client:
                res = client.post(f"{self.api_url}?coverage_area_km2=100", files=files)

            if res.status_code == 200:
                data = res.json()
                print(f"[Watcher] ✅ Inference complete for {file_path.name}!")
                print(f"          - Spill Detected : {data.get('spillDetected')}")
                print(f"          - Confidence     : {data.get('confidence')}%")
                print(f"          - Area (km²)     : {data.get('areaKm2')} km²")
                print(f"          - Auto Reported  : {data.get('auto_reported')}")
                if data.get("auto_reported"):
                    print(f"          - Incident ID    : {data.get('incident_id')}")
                    print(f"          - Report PDF URL : {data.get('report_download_url')}")
            else:
                print(f"[Watcher] ❌ Detection request failed ({res.status_code}): {res.text}")
        except Exception as exc:
            print(f"[Watcher] ❌ Error processing {file_path.name}: {exc}")


def main():
    parser = argparse.ArgumentParser(description="AeroMarine Zero-Click SAR Folder Ingestion Watcher")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000/api/detect-spill", help="API Endpoint for spill detection")
    args = parser.parse_args()

    print("=" * 65)
    print(" 🛰️  AEROMARINE AI ZERO-CLICK SAR FOLDER WATCHER")
    print(f" Monitoring folder : {WATCH_DIR}")
    print(f" Target endpoint   : {args.api_url}")
    print(" Drop any .tif, .tiff, .png, or .jpg into incoming_sar/ to trigger!")
    print("=" * 65)

    event_handler = SARImageDropHandler(args.api_url)
    observer = Observer()
    observer.schedule(event_handler, str(WATCH_DIR), recursive=False)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


if __name__ == "__main__":
    main()
