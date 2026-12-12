#!/usr/bin/env bash
# Webcam tracking for Stream mode: MediaPipe's runtime and its face, pose and
# hand models, into app/renderer/vendor/ (gitignored). Run from anywhere.
set -euo pipefail
cd "$(dirname "$0")/../app"
npx esbuild src/tracking-entry.js --bundle --format=esm \
  --outfile=renderer/vendor/tracking-bundle.js --log-level=warning
mkdir -p renderer/vendor/mediapipe
cp node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_internal.* renderer/vendor/mediapipe/
base=https://storage.googleapis.com/mediapipe-models
fetch() { [ -s "renderer/vendor/mediapipe/$2" ] || curl -fsSL "$base/$1" -o "renderer/vendor/mediapipe/$2"; }
fetch face_landmarker/face_landmarker/float16/1/face_landmarker.task face_landmarker.task
fetch pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task pose_landmarker_lite.task
fetch hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task hand_landmarker.task
echo "Tracking ready: $(du -sh renderer/vendor/mediapipe | cut -f1)"
