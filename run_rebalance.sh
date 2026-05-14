#!/bin/bash
# Auto-rebalance — runs at market close (4 PM ET / 1 PM PT) Mon–Fri
# Trims any income ETF or individual stock position that gained 5%+
# and rotates the excess into QQQ + SPY

SCRIPT_DIR="/Users/thecrabshack/Library/CloudStorage/GoogleDrive-report.tcrabshack@gmail.com/My Drive/BotTrading"
LOG_FILE="$SCRIPT_DIR/rebalance.log"

echo "----------------------------------------" >> "$LOG_FILE"
echo "$(date '+%Y-%m-%d %H:%M:%S') — rebalance started" >> "$LOG_FILE"

/usr/bin/python3 "$SCRIPT_DIR/strategy.py" --rebalance --live >> "$LOG_FILE" 2>&1

echo "$(date '+%Y-%m-%d %H:%M:%S') — rebalance finished" >> "$LOG_FILE"
