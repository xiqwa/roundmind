#!/usr/bin/env bash
# RoundMind server setup: HLTV pro demo downloader on Ubuntu ECS.
# Usage: bash install.sh
set -euo pipefail

echo "== 1/5 system packages =="
sudo apt-get update -y
sudo apt-get install -y python3 python3-pip p7zip-full git curl

echo "== 2/5 swap (2GB RAM machines need it for Chromium) =="
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== 3/5 python deps =="
pip3 install --break-system-packages playwright || pip3 install playwright
python3 -m playwright install --with-deps chromium || \
  python3 -m playwright install chromium

echo "== 4/5 directories =="
mkdir -p ~/roundmind/tools/hltv-demo-downloader ~/roundmind/demos

echo "== 5/5 done =="
cat <<'EOF'
Next steps:
  1. Put hltv_demo_downloader.py into ~/roundmind/tools/hltv-demo-downloader/
     (scp it up, or clone the private repo with your own GitHub token;
      never commit tokens back into the repo)
  2. Verify one match first:
       cd ~/roundmind/tools/hltv-demo-downloader
       python3 hltv_demo_downloader.py --recent 1
  3. If a .dem lands in ~/roundmind/demos/, add the cron line from README.md
EOF
