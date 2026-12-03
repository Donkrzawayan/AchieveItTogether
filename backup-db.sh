#!/usr/bin/env bash
set -euo pipefail

HOST_ALIAS="discord_vps"
REMOTE_DB="bot/achievebot.db"
REMOTE_BACKUP="bot/achievebot_backup.db"

DATE=$(date +"%Y-%m-%d")
BACKUP_DIR="$HOME/backup/achievebot"
LOCAL_FILE="$BACKUP_DIR/backup_$DATE.db"

mkdir -p "$BACKUP_DIR"

ssh "$HOST_ALIAS" "sqlite3 $REMOTE_DB '.backup $REMOTE_BACKUP'"
scp "${HOST_ALIAS}:${REMOTE_BACKUP}" "$LOCAL_FILE"
ssh "$HOST_ALIAS" "rm $REMOTE_BACKUP"
