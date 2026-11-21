#!/usr/bin/env bash
# Render one frame range of the RoundMind promo on a cloud machine and push it as a video segment.
#   bash RoundMind-Inferno/promo/worker.sh START END
set -euo pipefail
START=$1
END=$2
REPO=$(git rev-parse --show-toplevel)
PROMO="$REPO/RoundMind-Inferno/promo"
BRANCH="claude/promo-seg-$(printf %04d "$START")"

echo "== installing Blender (bpy) and software OpenGL"
apt-get install -y -q libegl1 libgl1-mesa-dri libegl-mesa0 libgles2 >/tmp/apt.log 2>&1 || {
  apt-get update -q >/dev/null 2>&1
  apt-get install -y -q libegl1 libgl1-mesa-dri libegl-mesa0 libgles2 >>/tmp/apt.log 2>&1
}
if [ ! -x /tmp/bl/bin/python ]; then
  python3 -m venv /tmp/bl
  /tmp/bl/bin/pip install -q bpy==5.3.0 numpy
fi

echo "== rendering frames $START..$((END - 1))"
cd "$PROMO"
mkdir -p frames
EGL_PLATFORM=surfaceless ROUNDMIND_REPO="$REPO" /tmp/bl/bin/python render.py --start "$START" --end "$END" \
  --out frames --skip-existing --samples "${SAMPLES:-5}" 2>&1 | grep -E "scene ready|^frame |Error|Traceback" || true
count=$(ls frames/*.png 2>/dev/null | wc -l)
expected=$((END - START))
if [ "$count" -lt "$expected" ]; then
  echo "only $count of $expected frames rendered" >&2
  exit 1
fi

echo "== encoding segment"
SEG="segments/seg-$(printf %04d "$START").mp4"
mkdir -p segments
ffmpeg -y -loglevel error -framerate 24 -start_number "$START" -i frames/%04d.png -frames:v "$expected" \
  -c:v libx264 -preset slow -crf 10 -pix_fmt yuv444p "$SEG"
ffprobe -v error -count_frames -show_entries stream=nb_read_frames -of csv=p=0 "$SEG"

echo "== pushing $SEG to $BRANCH"
cd "$REPO"
git checkout -q -B "$BRANCH"
git add -f "RoundMind-Inferno/promo/$SEG"
git -c user.name=Claude -c user.email=noreply@anthropic.com commit -q -m "Promo render segment frames $START-$((END - 1))"
for attempt in 1 2 3 4; do
  git push -q -u origin "$BRANCH" && break
  sleep $((attempt * 5))
done
echo "== done: $BRANCH"
