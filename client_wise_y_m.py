import os
import csv
import logging
from datetime import datetime
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import shutil
from dotenv import load_dotenv
from tqdm import tqdm
import random
import string
# --- Load .env ---
load_dotenv()

input_file = os.getenv("INPUT_FILE")
output_base_dir = os.getenv("OUTPUT_BASE_DIR")
MAX_WORKERS = int(os.getenv("MAX_PROCESSES", 4))  # use processes
LOG_DIR = os.getenv("LOG_DIR")

os.makedirs(output_base_dir, exist_ok=True)

# --- Logger setup (file only) ---
log_file = os.path.join(LOG_DIR, "client_wise_csv_filter.log")
logger = logging.getLogger("csv_filter")
logger.setLevel(logging.INFO)

if not logger.handlers:
    fh = logging.FileHandler(log_file)
    fh.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    fh.setFormatter(formatter)
    logger.addHandler(fh)

logger.info(f"Starting filtering of {input_file}")

# --- Helper: robust datetime parser ---
def parse_date(date_str: str):
    date_str = date_str.split(".")[0]  # remove fractional seconds if any
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    return None

# --- Step 2: Function to write one CSV ---
def write_csv(client, year, month, rows):
    try:
        client_upper = client.upper()  # directory in uppercase
        month_dir = os.path.join(output_base_dir, client_upper, str(year), f"{month:02d}")
        os.makedirs(month_dir, exist_ok=True)

        # --- Generate unique filename ---
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S%f")  # up to microseconds
        rand_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=6))
        output_file = os.path.join(
            month_dir,
            f"{client.lower()}_{year}_{month:02d}_{timestamp}.csv"
        )

        # Sort rows by parsed date
        rows.sort(key=lambda x: parse_date(x[2]) or datetime.min)

        with open(output_file, "w", newline="", encoding="utf-8") as f_out:
            writer = csv.writer(f_out)
            writer.writerow(["bucket_name", "key", "date_time"])
            writer.writerows(rows)

        return len(rows)
    except Exception as e:
        logger.error(f"Error writing {client} {year}-{month}: {e}")
        return 0

def main():
    rows_processed = 0
    rows_written = 0

    # Data structure: client -> year -> month -> list of rows
    data_map = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))

    # --- Step 1: Read CSV and populate data_map ---
    try:
        with open(input_file, "r", encoding="utf-8", errors="ignore") as infile:
            reader = csv.reader((line.replace("\x00", "") for line in infile))
            header = next(reader, None)

            for row in reader:
                rows_processed += 1
                if len(row) < 3:
                    logger.warning(f"Skipping incomplete row: {row}")
                    continue


                client_name = row[1].split('/')[0].lower()
                date_val = parse_date(row[2])
                if not date_val:
                    logger.warning(f"Skipping row with invalid date: {row}")
                    continue

                data_map[client_name][date_val.year][date_val.month].append(
                    [row[0], row[1], row[2]]
                )
                rows_written += 1

    except Exception as e:
        logger.error(f"Error reading {input_file}: {e}")
        raise

    # --- Step 3: Write CSVs in parallel (multiprocessing) ---
    total_rows_written = 0
    tasks = []

    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as executor:
        for client, years in data_map.items():
            for year, months in years.items():
                for month, rows in months.items():
                    tasks.append(executor.submit(write_csv, client, year, month, rows))

        for future in tqdm(as_completed(tasks), total=len(tasks), desc="Writing CSVs"):
            total_rows_written += future.result()

    logger.info(
        f"Filtering complete | Rows processed: {rows_processed}, "
        f"Rows written: {total_rows_written}"
    )


if __name__ == "__main__":
    for d in [output_base_dir]:
        if os.path.exists(d):
            shutil.rmtree(d)
        os.makedirs(d, exist_ok=True)
    main()
