#!/bin/bash
set -euo pipefail
export PATH="/Users/kuoalan/.gemini/antigravity/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"

REPO_DIR="/Users/kuoalan/Downloads/總務主任/712-score-query"
PLIST_PATH="$HOME/Library/LaunchAgents/com.tnkidar.clear-712-scores.plist"
LOG_FILE="$REPO_DIR/clear_site.log"

exec >> "$LOG_FILE" 2>&1
echo "[$(date '+%Y-%m-%d %H:%M:%S')] 開始執行 712 成績網站清空作業..."

cd "$REPO_DIR"
cp closed.html index.html

# 建立無歷史的乾淨 main 分支並強制推送，徹底清除舊 commit 裡的加密資料
git checkout --orphan clean-main
git rm -rf --cached . >/dev/null 2>&1 || true
git add .gitignore README.md build.py server.py template.html closed.html index.html clear_site.sh
git commit -m "Clear: 12/5 00:00 查詢截止，清空成績資料與歷史紀錄"
git branch -M clean-main main
git push --force origin main

echo "[$(date '+%Y-%m-%d %H:%M:%S')] 已清空 GitHub 網站與歷史紀錄。"

# 自我解除 launchd 排程，避免隔年重複觸發
if [ -f "$PLIST_PATH" ]; then
  launchctl bootout "gui/$(id -u)" "$PLIST_PATH" >/dev/null 2>&1 || true
  rm -f "$PLIST_PATH"
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] 已移除本機定時排程。"
fi
