import boto3
import logging
import os
from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta
from logging.handlers import TimedRotatingFileHandler
from dotenv import load_dotenv

load_dotenv('/Users/subrat/Desktop/aws/.env')

AWS_ACCESS_KEY_ID     = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_REGION            = os.getenv("AWS_REGION")

S3_BUCKET        = "scalabledata"
S3_VIDEOS_PREFIX = "videos/"
DRY_RUN          = True
DEBUG_MODE       = True
LOG_DIR          = "logs"

SPECIFIC_SUBDIRS = ["liberty_prodci"]
SPECIFIC_YEARS   = []#['2024'] 
SPECIFIC_MONTHS  = []#['12']


def setup_logger(log_dir, dry_run, debug_mode):
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "s3_cleanup.log")
    logger   = logging.getLogger("s3_cleanup")
    logger.setLevel(logging.DEBUG)

    handler = TimedRotatingFileHandler(
        filename    = log_path,
        when        = "midnight",
        interval    = 1,
        backupCount = 30,
        encoding    = "utf-8",
        utc         = True
    )
    handler.suffix = "%Y-%m-%d"
    handler.setLevel(logging.DEBUG if debug_mode else logging.INFO if dry_run else logging.DEBUG)
    handler.setFormatter(logging.Formatter(
        fmt     = "%(asctime)s  [%(levelname)-8s]  %(message)s",
        datefmt = "%Y-%m-%d %H:%M:%S"
    ))
    logger.addHandler(handler)
    return logger


logger = setup_logger(LOG_DIR, DRY_RUN, DEBUG_MODE)


def format_size(size_mb):
    if size_mb >= 1024:
        return f"{size_mb / 1024:.2f} GB"
    return f"{size_mb:.2f} MB"


def get_months_to_keep():
    today    = datetime.now(timezone.utc)
    current  = (str(today.year), f"{today.month:02d}")
    prev     = today.replace(day=1) - relativedelta(months=1)
    previous = (str(prev.year), f"{prev.month:02d}")
    return {current, previous}


def get_s3_client():
    return boto3.client(
        "s3",
        region_name           = AWS_REGION,
        aws_access_key_id     = AWS_ACCESS_KEY_ID,
        aws_secret_access_key = AWS_SECRET_ACCESS_KEY,
    )


def list_immediate_subdirs(s3, prefix):
    subdirs  = []
    response = s3.list_objects_v2(
        Bucket    = S3_BUCKET,
        Prefix    = prefix,
        Delimiter = "/"
    )
    for cp in response.get("CommonPrefixes", []):
        subdirs.append(cp["Prefix"])
    return subdirs


def discover_all_month_folders(s3):
    folders = []

    all_subdir_prefixes = list_immediate_subdirs(s3, S3_VIDEOS_PREFIX)
    logger.info(f"Found {len(all_subdir_prefixes)} subdir(s) under '{S3_VIDEOS_PREFIX}'")

    for subdir_prefix in all_subdir_prefixes:
        subdir_name = subdir_prefix.rstrip("/").split("/")[-1]

        if SPECIFIC_SUBDIRS and subdir_name not in SPECIFIC_SUBDIRS:
            logger.info(f"  SKIP → {subdir_prefix}")
            continue

        logger.info(f"  Subdir → {subdir_prefix}")

        for year_prefix in list_immediate_subdirs(s3, subdir_prefix):
            year = year_prefix.rstrip("/").split("/")[-1]

            if not year.isdigit():
                logger.warning(f"    Skipping non-year folder: {year_prefix}")
                continue

            if SPECIFIC_YEARS and year not in SPECIFIC_YEARS:
                logger.info(f"    SKIP year → {year_prefix}")
                continue

            for month_prefix in list_immediate_subdirs(s3, year_prefix):
                month = month_prefix.rstrip("/").split("/")[-1]

                if not month.isdigit():
                    logger.warning(f"      Skipping non-month folder: {month_prefix}")
                    continue

                if SPECIFIC_MONTHS and month not in SPECIFIC_MONTHS:
                    logger.info(f"      SKIP month → {month_prefix}")
                    continue

                folders.append({
                    "subdir": subdir_name,
                    "year":   year,
                    "month":  month,
                    "prefix": month_prefix
                })

    return folders


def run():
    months_to_keep = get_months_to_keep()

    if SPECIFIC_MONTHS and not SPECIFIC_YEARS:
        logger.error("SPECIFIC_MONTHS requires SPECIFIC_YEARS to be set. Exiting.")
        return

    if SPECIFIC_YEARS and not SPECIFIC_SUBDIRS:
        logger.error("SPECIFIC_YEARS requires SPECIFIC_SUBDIRS to be set. Exiting.")
        return

    logger.info("=" * 65)
    logger.info(f"RUN START       :  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC")
    logger.info(f"Mode            :  {'DRY RUN' if DRY_RUN else 'LIVE DELETE'}")
    logger.info(f"Debug mode      :  {'ON' if DEBUG_MODE else 'OFF'}")
    logger.info(f"Bucket          :  {S3_BUCKET}")
    logger.info(f"Videos dir      :  {S3_VIDEOS_PREFIX}")
    logger.info(f"Keep months     :  {sorted(months_to_keep)}")
    logger.info(f"Specific subdirs:  {SPECIFIC_SUBDIRS if SPECIFIC_SUBDIRS else 'ALL'}")
    logger.info(f"Specific years  :  {SPECIFIC_YEARS   if SPECIFIC_YEARS   else 'ALL'}")
    logger.info(f"Specific months :  {SPECIFIC_MONTHS  if SPECIFIC_MONTHS  else 'ALL'}")
    logger.info("=" * 65)
    logger.info("Scanning S3 bucket for year/month folders...")

    try:
        s3 = get_s3_client()
        logger.info("S3 client connected")
    except Exception as e:
        logger.exception(f"Failed to connect to S3: {e}")
        return

    try:
        all_folders = discover_all_month_folders(s3)
    except Exception as e:
        logger.exception(f"Failed to discover folders: {e}")
        return

    if not all_folders:
        logger.warning("No year/month folders discovered. Exiting.")
        return

    to_keep   = [f for f in all_folders if (f["year"], f["month"]) in     months_to_keep]
    to_delete = [f for f in all_folders if (f["year"], f["month"]) not in months_to_keep]

    logger.info(f"--- KEEPING {len(to_keep)} folder(s) ---")
    for f in sorted(to_keep, key=lambda x: (x["subdir"], x["year"], x["month"])):
        logger.info(f"  KEEP   {f['prefix']}")

    logger.info(f"--- TO DELETE {len(to_delete)} folder(s) ---")
    logger.info(f"  Total folders to delete: {len(to_delete)}")

    if not to_delete:
        logger.info("Nothing to delete. Exiting.")
        return

    grand_total_files   = 0
    grand_total_size_mb = 0.0

    for folder in sorted(to_delete, key=lambda x: (x["subdir"], x["year"], x["month"])):
        if DRY_RUN:
            logger.info(f"--- Scanning  {folder['subdir']} / {folder['year']} / {folder['month']}  →  {folder['prefix']}")
        else:
            logger.info(f"--- Deleting  {folder['subdir']} / {folder['year']} / {folder['month']}  →  {folder['prefix']}")

        folder_total_files   = 0
        folder_total_size_mb = 0.0
        paginator            = s3.get_paginator("list_objects_v2")

        try:
            for page in paginator.paginate(Bucket=S3_BUCKET, Prefix=folder["prefix"]):
                objects = page.get("Contents", [])
                if not objects:
                    continue

                for obj in objects:
                    if DRY_RUN:
                        logger.debug(f"  [DRY RUN]  {obj['Key']}  |  {obj['Size'] / 1024:.1f} KB  |  {obj['LastModified'].strftime('%Y-%m-%d %H:%M:%S')}")
                    else:
                        logger.debug(f"    {obj['Key']}  |  {obj['Size'] / 1024:.1f} KB  |  {obj['LastModified'].strftime('%Y-%m-%d %H:%M:%S')}")

                if DRY_RUN:
                    folder_total_files   += len(objects)
                    folder_total_size_mb += sum(obj["Size"] for obj in objects) / (1024 * 1024)
                    continue

                for i in range(0, len(objects), 1000):
                    chunk    = objects[i: i + 1000]
                    response = s3.delete_objects(
                        Bucket = S3_BUCKET,
                        Delete = {
                            "Objects": [{"Key": obj["Key"]} for obj in chunk],
                            "Quiet":   True,
                        }
                    )
                    errors = response.get("Errors", [])
                    for err in errors:
                        logger.error(f"Failed to delete: {err['Key']} — {err['Message']}")

                    deleted              = len(chunk) - len(errors)
                    folder_total_files   += deleted
                    folder_total_size_mb += sum(obj["Size"] for obj in chunk) / (1024 * 1024)

        except Exception as e:
            logger.exception(f"Error processing {folder['prefix']}: {e}")
            continue

        if DRY_RUN:
            logger.info(f"  [DRY RUN] Would delete {folder_total_files} file(s)  |  {format_size(folder_total_size_mb)}")
        else:
            logger.info(f"  Folder done — {folder_total_files} file(s) deleted  |  {format_size(folder_total_size_mb)} freed")

        grand_total_files   += folder_total_files
        grand_total_size_mb += folder_total_size_mb

    logger.info("=" * 65)
    if DRY_RUN:
        logger.info(f"DRY RUN TOTAL — would delete {grand_total_files} file(s)  |  {format_size(grand_total_size_mb)}")
    else:
        logger.info(f"DONE — {grand_total_files} file(s) deleted  |  {format_size(grand_total_size_mb)} freed")
    logger.info(f"RUN END  :  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC")
    logger.info("=" * 65)


if __name__ == "__main__":
    run()