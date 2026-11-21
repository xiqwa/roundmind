#!/usr/bin/env bash
# Frames (Blender) + overlay (titles, kill feed) + audio -> RoundMind-promo.mp4 (1080p, 24 fps).
set -euo pipefail
cd "$(dirname "$0")"
FRAMES=${FRAMES:-frames}
OUT=${OUT:-RoundMind-promo.mp4}
ffmpeg -y -hide_banner -loglevel warning \
  -framerate 24 -start_number 0 -i "$FRAMES/%04d.png" \
  -i overlay/overlay.mov \
  -i audio.wav \
  -filter_complex "\
    [0:v]scale=1920:1080:flags=lanczos,\
      eq=contrast=1.06:saturation=1.08:gamma=0.98,\
      vignette=angle=PI/5:mode=forward,\
      noise=alls=4:allf=t,format=yuv444p[base];\
    [1:v]format=yuva444p[ov];\
    [base][ov]overlay=0:0:format=auto,format=yuv420p[v]" \
  -map "[v]" -map 2:a \
  -c:v libx264 -preset slow -crf 17 -profile:v high -tune film -movflags +faststart \
  -c:a aac -b:a 256k -ar 48000 \
  -t 42 "$OUT"
ffprobe -v error -show_entries format=duration,size -of default=nw=1 "$OUT"
