import os
import json
import time
import boto3
import logging
from dotenv import load_dotenv
from tqdm import tqdm

# --- Load .env ---
load_dotenv()

AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_DEFAULT_REGION = os.getenv("AWS_DEFAULT_REGION")
STATE_MACHINE_ARN = os.getenv(
    "STATE_MACHINE_ARN",
    "arn:aws:states:eu-central-1:416717187004:stateMachine:6_month_old_state_machine"
)
JSON_FILE_PATH = os.getenv(
    "JSON_FILE_PATH",
    )
LOG_DIR = os.getenv(
    "LOG_DIR")
log_file = os.path.join(LOG_DIR, "invoke_step_function.log")
JSON_FILE_PATH = os.path.join(JSON_FILE_PATH, "uploaded_files.json")
MAX_CLIENTS = None #os.getenv("MAX_CLIENTS", 5)  # <-- read from env


# --- Logger setup (file only) ---
logger = logging.getLogger("StepFunctionInvoker")
logger.setLevel(logging.INFO)
fh = logging.FileHandler(log_file)
formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
fh.setFormatter(formatter)
logger.addHandler(fh)

# --- AWS Step Functions client ---
sfn_client = boto3.client(
    "stepfunctions",
    aws_access_key_id=AWS_ACCESS_KEY_ID,
    aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
    region_name=AWS_DEFAULT_REGION
)

# --- Functions ---
def load_s3_params(file_path):
    """Load list of S3 bucket/key dictionaries from JSON."""
    try:
        with open(file_path, "r") as f:
            s3_list = json.load(f)
        logger.info(f"Loaded {len(s3_list)} clients from {file_path}")
        return s3_list
    except Exception as e:
        logger.error(f"Failed to load JSON file: {e}")
        return {}

def start_execution(bucket, key):
    """Start a Step Function execution with dynamic S3 bucket/key."""
    execution_input = {
        "s3_bucket": bucket,
        "s3_key": key
    }

    try:
        response = sfn_client.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            input=json.dumps(execution_input)
        )
        logger.info(f"Started execution: {bucket}/{key} → {response['executionArn']}")
        return True
    except Exception as e:
        logger.error(f"Failed to start execution: {bucket}/{key} → {e}")
        return False

# --- Main ---
def main(max_clients=None):
    """
    max_clients: int or None
        Maximum number of clients to process. If None, process all.
    """
    s3_list = load_s3_params(JSON_FILE_PATH)
    if not s3_list:
        logger.warning("No valid S3 entries found. Exiting.")
        return

    total_clients = len(s3_list)
    logger.info(f"Processing {total_clients} clients...")

    # Limit clients if max_clients is set
    clients_to_process = list(s3_list.items())
    if max_clients is not None:
        clients_to_process = clients_to_process[:max_clients]
        logger.info(f"Limiting processing to first {len(clients_to_process)} clients.")

    for client, s3_uris in tqdm(clients_to_process, desc="Clients", unit="client", leave=False):
        logger.info(f"Processing client: {client} ({len(s3_uris)} S3 URIs)")
        for idx, uri in enumerate(s3_uris, 1):
            try:
                if not isinstance(uri, str) or not uri.startswith("s3://"):
                    logger.warning(f"[{client}] Skipping invalid S3 URI: {uri}")
                    continue

                parts = uri[5:].split("/", 1)
                if len(parts) != 2:
                    logger.warning(f"[{client}] Invalid S3 URI format: {uri}")
                    continue

                bucket, key = parts
                logger.info(f"[{client}] ({idx}/{len(s3_uris)}) Starting execution for bucket : {bucket} and key :{key}")
                start_execution(bucket, key)
                time.sleep(1)

            except Exception as e:
                logger.error(f"[{client}] Error processing URI {uri} → {e}")

    logger.info("All clients processed successfully.")


# --- Entry point ---
if __name__ == "__main__":
    # Example: process only first 5 clients
    main(max_clients=MAX_CLIENTS)
    logger.info("=== Pipeline finished ===")
