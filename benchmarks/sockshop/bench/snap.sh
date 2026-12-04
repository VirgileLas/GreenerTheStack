#!/bin/sh
# Instantanés des lectures (front-end, comme le navigateur) puis des écritures. Usage : ./snap.sh before|after
set -e
S="$(dirname "$0")/../../greenerthestack/skills/greenskill-analyser/scripts"
python3 -c "from common import seed_carts; seed_carts('$1')"
python3 "$S/snapshots.py" take http://localhost:8079 "snap-$1" '/catalogue?size=5' '/catalogue?page=40&size=6' \
  '/catalogue?page=2&size=6&tags=blue' '/catalogue?page=3&size=4&tags=blue,geek' '/catalogue?sort=id&size=3&tags=geek' \
  '/catalogue?page=999&size=6' '/catalogue/size' '/catalogue/size?tags=blue' '/catalogue/sock-0042' '/tags' '/cart?custId=c7'
python3 flows.py "snap-$1"
