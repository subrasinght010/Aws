import os
import csv
import time
from datetime import datetime
from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv
from tqdm import tqdm

# --- Load environment variables ---
load_dotenv()
CSV_INPUT = os.getenv("CSV_FILTER_INPUT_FILE")
CSV_OUTPUT_DIR = os.getenv("CSV_FILTER_OUTPUT_DIR", "./output")
CSV_OUTPUT = os.path.join(CSV_OUTPUT_DIR, "filter_data_combined.csv")
os.makedirs(CSV_OUTPUT_DIR, exist_ok=True)

# --- Constants ---
EXCLUDED_PREFIXES = {"custom", "custom-estimate", "customer-comm-templates", "sales_demo"}
INCLUDE_PREFIX = {"opes_uat", "client_hiib", "client_hiib_uat"}
SIX_MONTHS_AGO = datetime.now() - relativedelta(months=6)
TWELVE_MONTHS_AGO = datetime.now() - relativedelta(months=12)


def parse_date_fast(date_str: str):
    """Fast ISO date parser, assumes format 2024-10-26T12:10:36.000Z"""
    try:
        return datetime(
            int(date_str[0:4]),
            int(date_str[5:7]),
            int(date_str[8:10]),
            int(date_str[11:13]),
            int(date_str[14:16]),
            int(date_str[17:19])
        )
    except Exception:
        return None


def filter_row_list_fast(row):
    if len(row) < 4:
        return None

    bucket_name, key, _, date_str = row[0], row[1], row[2], row[3]
    if key.count('/') < 4:
        return None

    parts = key.split('/')
    prefix = parts[0]
    folder_type = parts[4]
    last_part = parts[-1]

    if prefix in EXCLUDED_PREFIXES:
        return None
    if folder_type != 'original' and not (folder_type == 'json_data' and last_part == 'unified.json'):
        return None

    dt = parse_date_fast(date_str)
    if not dt:
        return None

    if (prefix in INCLUDE_PREFIX and dt <= TWELVE_MONTHS_AGO) or \
       (prefix not in INCLUDE_PREFIX and dt <= SIX_MONTHS_AGO):
        return [bucket_name, key, date_str]
    return None


def process_csv_low_memory(input_file, output_file):
    start_time = time.time()
    total_rows = 0

    if os.path.exists(output_file):
        os.remove(output_file)

    with open(input_file, newline='', encoding='utf-8') as f_in, \
         open(output_file, 'w', newline='', encoding='utf-8') as f_out:

        reader = csv.reader(f_in)
        writer = csv.writer(f_out)
        writer.writerow(['bucket_name', 'key', 'date_time'])  # output header

        for row in tqdm(reader, desc="Processing rows", ncols=100, mininterval=1):
            filtered = filter_row_list_fast(row)
            if filtered:
                writer.writerow(filtered)  # write immediately
                total_rows += 1

    elapsed = time.time() - start_time
    print(f"\nDone: {total_rows} rows written to {output_file} in {elapsed:.2f}s")


if __name__ == "__main__":
    process_csv_low_memory(CSV_INPUT, CSV_OUTPUT)
