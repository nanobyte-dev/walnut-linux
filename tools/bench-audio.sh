#!/bin/bash
# bench-audio.sh [SECONDS] [HOURS]: alongside tools/bench-cam.sh, records SECONDS (default 8) of the
# room through the webcam microphone after every new photo in build/bench-cam/, as
# <photo name>.wav, and appends webcam-audio.sh's analysis to build/bench-cam/audio.log. Only
# meaningful while the room is quiet (nobody home, no podcast): say so before starting it, see
# docs/STALLS.md. Game audio is judged by a person by ear; this only flags a silent or noisy run.
# Runs for HOURS (default 10).
# The maintainer's own tool, for the camera and microphone beside their TV: nothing here is needed to test or
# measure Walnut. What a game showed is checked from the harness's xwd screenshots (shots/ in each run
# directory, PNGs after make bench-pull); a person at the TV judges the sound.
set -u
cd "$(dirname "$0")/.."
secs=${1:-8} end=$(( $(date +%s) + ${2:-10} * 3600 ))
seen=$(mktemp); trap 'rm -f "$seen"' EXIT
ls build/bench-cam/*.jpg 2>/dev/null | sort > "$seen"
while [ "$(date +%s)" -lt "$end" ]; do
	ls build/bench-cam/*.jpg 2>/dev/null | sort | comm -13 "$seen" - | while read -r j; do
		w=${j%.jpg}.wav
		{ echo "== $(basename "$j") $(date +%H:%M:%S)"; tools/webcam-audio.sh "$secs" "$w" 2>&1 | tail -6; } >> build/bench-cam/audio.log
		echo "$j" >> "$seen"; sort -o "$seen" "$seen"
	done
	sleep 5
done
