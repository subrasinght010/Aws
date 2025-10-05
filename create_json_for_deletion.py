import csv
import json
import os
from typing import Dict, Set
from dotenv import load_dotenv

# --- Load .env ---
load_dotenv()
# Load from environment
JSON_FILE_PATH = os.getenv("JSON_FILE_PATH", ".")
CSV_FILE =  os.getenv("CSV_FILTER_OUTPUT_DIR", ".")
output_json_file = os.path.join(JSON_FILE_PATH, "all_unique_keys.json")
csv_file = os.path.join(CSV_FILE, "filter_data_combined.csv")


def extract_unique_keys(file_path: str, output_file: str) -> Dict[str, list]:
    """
    Extracts unique key prefixes from a CSV file and saves them as JSON.

    Args:
        file_path (str): Path to the CSV file.
        output_file (str): Path where the JSON file will be saved.

    Returns:
        Dict[str, list]: Dictionary with name as key and list of unique prefixes.
    """
    unique_keys: Dict[str, Set[str]] = {}

    with open(file_path, newline="", encoding="utf-8") as csvfile:
        reader = csv.DictReader(csvfile)
        for row in reader:
            if "key" not in row:
                continue  # skip rows without "key"

            list_keys = row["key"].split("/")
            if len(list_keys) < 4:
                continue  # skip malformed keys

            all_key = "/".join(list_keys[:4])
            name = list_keys[0].upper()

            if name not in unique_keys:
                unique_keys[name] = set()
            unique_keys[name].add(all_key)

    # Convert sets to sorted lists for JSON
    output = {name: sorted(paths) for name, paths in unique_keys.items()}

    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=4)

    print(f"✅ Saved unique keys to {output_file}")
    print(f"Found {len(output.keys())} top-level names: {list(output.keys())[:10]}...")

    return output


# Example usage:
if __name__ == "__main__":
    extract_unique_keys(csv_file, output_json_file)
