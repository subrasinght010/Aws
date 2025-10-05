#!/bin/bash

# Activate your conda environment if needed
# source ~/miniconda3/bin/activate agent

FILES_DIR="/Users/subrat/Desktop/aws/files"
LOGS_DIR="/Users/subrat/Desktop/aws/logs"

echo "Cleaning up old files and logs..."
rm -rf "$FILES_DIR"/*
rm -rf "$LOGS_DIR"/*

echo "Starting sequential execution of scripts..."

scripts=(
    "download_files.py"
    "process_files.py"
    "client_wise_y_m.py"
    "upload_to_s3.py"
    "invoke_step_function.py"
    create_json_for_deletion.py
)

for script in "${scripts[@]}"; do
    echo "----------------------------------------"
    echo "$(date '+%Y-%m-%d %H:%M:%S') - Running $script..."
    python "$script"
    if [ $? -ne 0 ]; then
        echo "$(date '+%Y-%m-%d %H:%M:%S') - Error occurred in $script. Stopping execution."
        exit 1
    fi
    echo "$(date '+%Y-%m-%d %H:%M:%S') - Completed $script."
done

echo "----------------------------------------"
echo "$(date '+%Y-%m-%d %H:%M:%S') - All scripts executed successfully."
