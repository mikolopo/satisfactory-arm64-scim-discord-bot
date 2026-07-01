#!/bin/bash

SAVES_DIR="$HOME/satisfactory/config/FactoryGame/Saved/SaveGames"
PUBLIC_DIR="$HOME/satisfactory/public"
CURRENT_SAV="$PUBLIC_DIR/current.sav"
SYNC_DELAY=3

log_message() {
    logger -t satisfactory-save-watcher "$1"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$HOME/.satisfactory-watcher.log"
}

error_exit() {
    log_message "ERROR: $1"
    exit 1
}

if [ ! -d "$SAVES_DIR" ]; then
    error_exit "Saves directory does not exist: $SAVES_DIR"
fi

if [ ! -d "$PUBLIC_DIR" ]; then
    mkdir -p "$PUBLIC_DIR" || error_exit "Cannot create public directory: $PUBLIC_DIR"
fi

log_message "Starting Satisfactory save watcher. Monitoring: $SAVES_DIR"

copy_latest_save() {
    local latest_sav=$(find "$SAVES_DIR" -name "*.sav" ! -name "ServerSettings*" -type f -printf '%T@ %p\n' | \
                        sort -rn | head -1 | cut -d' ' -f2-)

    if [ -z "$latest_sav" ]; then
        log_message "No game .sav files found in $SAVES_DIR"
        return 1
    fi

    local filename=$(basename "$latest_sav")
    local temp_file="${CURRENT_SAV}.tmp"

    if cp "$latest_sav" "$temp_file" 2>/dev/null; then
        if mv "$temp_file" "$CURRENT_SAV" 2>/dev/null; then
            chmod 644 "$CURRENT_SAV" 2>/dev/null || true
            chown nobody:nogroup "$CURRENT_SAV" 2>/dev/null || true
            log_message "Successfully copied: $filename -> current.sav"
            return 0
        else
            log_message "Failed to move temp file to $CURRENT_SAV"
            rm -f "$temp_file"
            return 1
        fi
    else
        log_message "Failed to copy $filename"
        return 1
    fi
}

if ! command -v inotifywait &> /dev/null; then
    error_exit "inotify-tools not installed. Run: sudo apt install -y inotify-tools"
fi

copy_latest_save

inotifywait -m -r \
    -e create,modify,moved_to \
    --format '%:e %f' \
    "$SAVES_DIR" 2>/dev/null | while read -r event filename; do

    if [[ "$filename" == *.sav && "$filename" != ServerSettings* ]]; then
        log_message "Detected change: $event on $filename"
        sleep "$SYNC_DELAY"

        if copy_latest_save; then
            :
        fi
    fi
done &

WATCHER_PID=$!
log_message "Watcher process started with PID: $WATCHER_PID"

trap "kill $WATCHER_PID 2>/dev/null; log_message 'Save watcher stopped'; exit 0" SIGTERM SIGINT

wait $WATCHER_PID
