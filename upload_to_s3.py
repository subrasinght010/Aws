import os
import json
import boto3
import logging
from tqdm import tqdm
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from boto3.s3.transfer import TransferConfig

# --- Load environment variables ---
load_dotenv()

AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
MAX_WORKERS = min(int(os.getenv("MAX_WORKERS", 8)), 4)  # limit for macOS

LOCAL_BASE_DIR = os.getenv("OUTPUT_BASE_DIR")
BUCKET_NAME = os.getenv("UPLOAD_BUCKET_NAME")
S3_BASE_PREFIX = os.getenv("UPLOAD_S3_BASE_PREFIX")
OUTPUT_JSON_DIR = os.getenv("JSON_FILE_PATH")
LOG_DIR = os.getenv("LOG_DIR")

os.makedirs(LOG_DIR, exist_ok=True)
log_file = os.path.join(LOG_DIR, "s3_upload.log")
os.makedirs(OUTPUT_JSON_DIR, exist_ok=True)
OUTPUT_JSON = os.path.join(OUTPUT_JSON_DIR, "uploaded_files.json")

# --- Logger setup ---
logging.basicConfig(
    filename=log_file,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# --- S3 client ---
s3_client = boto3.client(
    "s3",
    aws_access_key_id=AWS_ACCESS_KEY_ID,
    aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
    region_name=AWS_REGION,
)

transfer_config = TransferConfig(use_threads=False)  # disable internal boto3 threads

# --- Global uploaded map and lock ---
uploaded_map = {}
lock = threading.Lock()

def generate_s3_key(local_file, s3_prefix):
    filename = os.path.basename(local_file)
    return f"{s3_prefix}/{filename}"

def upload_file(local_file, s3_prefix):
    s3_key = generate_s3_key(local_file, s3_prefix)
    try:
        s3_client.upload_file(local_file, BUCKET_NAME, s3_key, Config=transfer_config)
        logger.info(f"Uploaded {local_file} → s3://{BUCKET_NAME}/{s3_key}")

        # safely extract client name
        rel_path = os.path.relpath(local_file, LOCAL_BASE_DIR)
        parts = rel_path.split(os.sep)
        client_name = parts[0].upper() if len(parts) >= 1 else "UNKNOWN"

        with lock:
            uploaded_map.setdefault(client_name, []).append(f"s3://{BUCKET_NAME}/{s3_key}")

    except Exception as e:
        logger.error(f"Failed to upload {local_file}: {e}")

def collect_files(base_dir):
    all_files = []
    for root, _, files in os.walk(base_dir):
        for f in files:
            local_file = os.path.join(root, f)
            rel_parts = os.path.relpath(local_file, base_dir).split(os.sep)
            if len(rel_parts) < 3:
                logger.warning(f"Skipping file with insufficient path depth: {local_file}")
                continue
            client, year, month = rel_parts[:3]
            s3_prefix = f"{S3_BASE_PREFIX}/{client.upper()}/{year.upper()}/{month.upper()}"
            all_files.append((local_file, s3_prefix))
    return all_files

def save_json():
    try:
        with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
            json.dump(uploaded_map, f, indent=4)
        logger.info(f"Saved uploaded file map to {OUTPUT_JSON}")
    except Exception as e:
        logger.error(f"Failed to save JSON mapping: {e}")

def main():
    if not os.path.exists(LOCAL_BASE_DIR):
        logger.error(f"Local base dir {LOCAL_BASE_DIR} does not exist")
        return

    all_files = collect_files(LOCAL_BASE_DIR)
    logger.info(f"Found {len(all_files)} files to upload")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(upload_file, local_file, s3_prefix) for local_file, s3_prefix in all_files]
        for _ in tqdm(as_completed(futures), total=len(futures), desc="Uploading files"):
            pass  # exceptions are logged inside upload_file

    save_json()
    logger.info("All uploads completed")

if __name__ == "__main__":
    main()



# import os
# import json
# import boto3
# import logging
# from tqdm import tqdm
# from dotenv import load_dotenv
# import platform

# from boto3.s3.transfer import TransferConfig

# # --- Load environment variables ---
# load_dotenv()

# AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
# AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
# AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
# MAX_WORKERS = int(os.getenv("MAX_WORKERS", 8))

# LOCAL_BASE_DIR = os.getenv("OUTPUT_BASE_DIR")
# BUCKET_NAME = os.getenv("UPLOAD_BUCKET_NAME")
# S3_BASE_PREFIX = os.getenv("UPLOAD_S3_BASE_PREFIX")
# OUTPUT_JSON_DIR = os.getenv("JSON_FILE_PATH")
# LOG_DIR = os.getenv("LOG_DIR")

# os.makedirs(LOG_DIR, exist_ok=True)
# log_file = os.path.join(LOG_DIR, "s3_upload.log")

# os.makedirs(OUTPUT_JSON_DIR, exist_ok=True)
# OUTPUT_JSON = os.path.join(OUTPUT_JSON_DIR, "uploaded_files.json")

# # --- Logger setup ---
# logging.basicConfig(
#     filename=log_file,
#     level=logging.INFO,
#     format="%(asctime)s [%(levelname)s] %(message)s",
# )
# logger = logging.getLogger(__name__)

# # --- S3 client ---
# s3_client = boto3.client(
#     "s3",
#     aws_access_key_id=AWS_ACCESS_KEY_ID,
#     aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
#     region_name=AWS_REGION,
# )

# # --- Transfer config: disable threads internally for boto3 (safer on macOS) ---
# transfer_config = TransferConfig(use_threads=False)

# # --- Global uploaded map ---
# uploaded_map = {}

# def generate_s3_key(local_file, s3_prefix):
#     """Generate S3 key using the original file name (no timestamp)."""
#     filename = os.path.basename(local_file)
#     return f"{s3_prefix}/{filename}"

# def upload_file(local_file, s3_prefix):
#     """Upload a single file to S3 and update the mapping."""
#     s3_key = generate_s3_key(local_file, s3_prefix)
#     try:
#         s3_client.upload_file(local_file, BUCKET_NAME, s3_key, Config=transfer_config)
#         logger.info(f"Uploaded {local_file} → s3://{BUCKET_NAME}/{s3_key}")

#         # Safely extract client name from relative path
#         rel_path = os.path.relpath(local_file, LOCAL_BASE_DIR)
#         parts = rel_path.split(os.sep)
#         client_name = parts[0].upper() if len(parts) >= 1 else "UNKNOWN"

#         uploaded_map.setdefault(client_name, []).append(f"s3://{BUCKET_NAME}/{s3_key}")

#     except Exception as e:
#         logger.error(f"Failed to upload {local_file}: {e}")

# def collect_files(base_dir):
#     """Collect all files with corresponding S3 prefixes."""
#     all_files = []
#     for root, _, files in os.walk(base_dir):
#         for f in files:
#             local_file = os.path.join(root, f)
#             rel_parts = os.path.relpath(local_file, base_dir).split(os.sep)
#             if len(rel_parts) < 3:
#                 logger.warning(f"Skipping file with insufficient path depth: {local_file}")
#                 continue
#             client, year, month = rel_parts[:3]
#             s3_prefix = f"{S3_BASE_PREFIX}/{client.upper()}/{year.upper()}/{month.upper()}"
#             all_files.append((local_file, s3_prefix))
#     return all_files

# def save_json():
#     """Save uploaded file mapping to JSON."""
#     try:
#         with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
#             json.dump(uploaded_map, f, indent=4)
#         logger.info(f"Saved uploaded file map to {OUTPUT_JSON}")
#     except Exception as e:
#         logger.error(f"Failed to save JSON mapping: {e}")

# def main():
#     if not os.path.exists(LOCAL_BASE_DIR):
#         logger.error(f"Local base dir {LOCAL_BASE_DIR} does not exist")
#         return

#     all_files = collect_files(LOCAL_BASE_DIR)
#     logger.info(f"Found {len(all_files)} files to upload")

#     # On macOS, disable ThreadPoolExecutor due to known segmentation faults
#     if platform.system() == "Darwin":
#         logger.info("macOS detected: uploading files sequentially for stability")
#         for local_file, s3_prefix in tqdm(all_files, desc="Uploading files"):
#             upload_file(local_file, s3_prefix)
#     else:
#         # Use threads on Linux/Windows if desired
#         from concurrent.futures import ThreadPoolExecutor, as_completed
#         import threading

#         lock = threading.Lock()
#         original_upload_file = upload_file

#         def thread_safe_upload(local_file, s3_prefix):
#             with lock:
#                 original_upload_file(local_file, s3_prefix)

#         with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
#             futures = [executor.submit(thread_safe_upload, local_file, s3_prefix) for local_file, s3_prefix in all_files]
#             for _ in tqdm(as_completed(futures), total=len(futures), desc="Uploading files"):
#                 pass  # Exceptions are logged inside upload_file

#     save_json()
#     logger.info("All uploads completed")

# if __name__ == "__main__":
#     main()

