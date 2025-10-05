import os
import gzip
import shutil
import logging
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
import boto3
import pandas as pd
from dotenv import load_dotenv

# -----------------------------
# --- Load .env and config ---
# -----------------------------
load_dotenv('/Users/subrat/Desktop/aws/.env')

AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_DEFAULT_REGION = os.getenv("AWS_DEFAULT_REGION")

bucket_name = os.getenv("BUCKET_NAME")
prefix = os.getenv("PREFIX")
download_dir = os.getenv("DOWNLOAD_DIR")
unzipped_dir = os.getenv("UNZIPPED_DIR")
combined_dir = os.getenv("COMBINED_DIR")
log_dir = os.getenv("LOG_DIR")

MAX_THREADS = int(os.getenv("MAX_THREADS", 10))  # I/O-bound
MAX_PROCESSES = int(os.getenv("MAX_PROCESSES", 5))  # CPU-bound

combined_file_path = os.path.join(combined_dir, "combined.csv")

specific_dates = ["2025-09-21", "2025-09-22"]
specific_dates_dt = [datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc) for d in specific_dates]

# -----------------------------
# --- Setup log directory first ---
# -----------------------------
if os.path.exists(log_dir):
    shutil.rmtree(log_dir)
os.makedirs(log_dir, exist_ok=True)

# -----------------------------
# --- Logger setup ---
# -----------------------------
log_file = os.path.join(log_dir, "s3_to_csv.log")
logger = logging.getLogger("s3_to_csv")
logger.setLevel(logging.INFO)
formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")

fh = logging.FileHandler(log_file)
fh.setLevel(logging.INFO)
fh.setFormatter(formatter)
logger.addHandler(fh)

ch = logging.StreamHandler()
ch.setLevel(logging.INFO)
ch.setFormatter(formatter)
logger.addHandler(ch)

# -----------------------------
# --- Counters ---
# -----------------------------
counters = {"downloaded": 0, "skipped": 0, "errors": 0}
lock = Lock()

# -----------------------------
# --- S3 client ---
# -----------------------------
s3 = boto3.client(
    "s3",
    aws_access_key_id=AWS_ACCESS_KEY_ID,
    aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
    region_name=AWS_DEFAULT_REGION
)

# -----------------------------
# --- Download function ---
# -----------------------------
def download_file_only(obj):
    key = obj["Key"]
    last_modified = obj["LastModified"]

    # Filter by specific_dates
    obj_date = last_modified
    if not any((obj_date.month == d.month and obj_date.day == d.day) for d in specific_dates_dt):
        with lock:
            counters["skipped"] += 1
        return

    relative_path = key[len(prefix):]
    local_gz_path = os.path.join(download_dir, relative_path)
    os.makedirs(os.path.dirname(local_gz_path), exist_ok=True)

    if os.path.exists(local_gz_path):
        with lock:
            counters["skipped"] += 1
        return

    try:
        s3.download_file(bucket_name, key, local_gz_path)
        if os.path.getsize(local_gz_path) == 0:
            os.remove(local_gz_path)
            with lock:
                counters["skipped"] += 1
            return
        with lock:
            counters["downloaded"] += 1
        logger.info(f"Downloaded: {local_gz_path} LastModified {last_modified}")
    except Exception as e:
        logger.error(f"Error downloading {key}: {e}")
        with lock:
            counters["errors"] += 1

# -----------------------------
# --- Unzip function ---
# -----------------------------
def unzip_single_file(gz_file):
    if not os.path.exists(gz_file) or os.path.getsize(gz_file) == 0:
        logger.warning(f"Skipping empty/missing .gz {gz_file}")
        return None, 0

    relative_path = os.path.relpath(gz_file, download_dir)
    local_csv_path = os.path.join(unzipped_dir, relative_path.replace(".gz", ""))
    os.makedirs(os.path.dirname(local_csv_path), exist_ok=True)

    if os.path.exists(local_csv_path):
        logger.info(f"Skipping unzip {local_csv_path}: already exists")
        try:
            rows = sum(1 for _ in pd.read_csv(local_csv_path, chunksize=100_000))
        except:
            rows = 0
        return local_csv_path, rows

    try:
        with gzip.open(gz_file, "rb") as f_in:
            with open(local_csv_path, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
        if os.path.getsize(local_csv_path) == 0:
            os.remove(local_csv_path)
            return None, 0
        # Count rows
        row_count = sum(len(chunk) for chunk in pd.read_csv(local_csv_path, chunksize=100_000))
        logger.info(f"Unzipped {local_csv_path} with {row_count} rows")
        return local_csv_path, row_count
    except Exception as e:
        logger.error(f"Error unzipping {gz_file}: {e}")
        return None, 0

# -----------------------------
# --- Download all files ---
# -----------------------------
def download_all():
    paginator = s3.get_paginator("list_objects_v2")
    objects_to_process = []
    for page in paginator.paginate(Bucket=bucket_name, Prefix=prefix):
        objects_to_process.extend(page.get("Contents", []))
    with ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
        list(executor.map(download_file_only, objects_to_process))
    logger.info(f"Downloaded={counters['downloaded']}, Skipped={counters['skipped']}, Errors={counters['errors']}")

# -----------------------------
# --- Unzip all files ---
# -----------------------------
def unzip_all():
    gz_files = [os.path.join(root, f)
                for root, _, files in os.walk(download_dir)
                for f in files if f.endswith(".gz")]
    total_rows = 0
    file_rows = {}
    for gz in gz_files:
        csv_file, rows = unzip_single_file(gz)
        if csv_file:
            file_rows[csv_file] = rows
            total_rows += rows
    logger.info(f"Total unzipped files: {len(file_rows)}, Total rows: {total_rows}")
    print("Unzip summary:")
    for f, r in file_rows.items():
        print(f"{os.path.basename(f)}: {r} rows")
    print(f"Total rows across all CSVs: {total_rows}")
    return file_rows, total_rows

# -----------------------------
# --- Combine all CSVs ---
# -----------------------------
def combine_csvs(file_rows):
    csv_files = list(file_rows.keys())
    if not csv_files:
        logger.warning("No CSVs to combine")
        return 0

    combined_rows = 0
    with open(combined_file_path, "w") as out_f:
        for idx, f in enumerate(csv_files):
            for chunk in pd.read_csv(f, chunksize=100_000):
                chunk.to_csv(out_f, index=False, header=(idx==0 and out_f.tell()==0), mode='a')
                combined_rows += len(chunk)
    logger.info(f"Combined CSV saved: {combined_file_path} with {combined_rows} rows")
    print(f"Combined CSV total rows: {combined_rows}")
    return combined_rows

# -----------------------------
# --- Main ---
# -----------------------------
if __name__ == "__main__":
    # Create/reset dirs
    for d in [download_dir, unzipped_dir, combined_dir]:
        if os.path.exists(d):
            shutil.rmtree(d)
        os.makedirs(d, exist_ok=True)

    logger.info("=== Pipeline started ===")
    download_all()
    file_rows, total_rows = unzip_all()
    combine_csvs(file_rows)
    logger.info(f"Summary: Downloaded={counters['downloaded']}, Skipped={counters['skipped']}, Errors={counters['errors']}")
