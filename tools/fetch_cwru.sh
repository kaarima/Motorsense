#!/usr/bin/env bash
# Downloads the CWRU bearing recordings the firmware tests need into ml/data and
# verifies their SHA-256 (Case Western Reserve University Bearing Data Center).
# Files already present are only verified. From the repository root:
#   tools/fetch_cwru.sh
set -euo pipefail

BASE_URL="https://engineering.case.edu/sites/default/files"
DEST="ml/data"
# 97/100: normal 0/3 HP; 105: inner race 0.007 in; 118: ball 0.007 in;
# 130: outer race 0.007 in; 209: inner race 0.021 in.
FILES=(
    "97.mat 16bf48babcf1c7ac224bc1a81cd9eafdb27e42d5cf559761907e067e8eeadf3c"
    "100.mat 88a5990cb541320e91505a1d72139e1993500ffe6e292a451011667f4138ca78"
    "105.mat f80b0ea04fd06b372a0eaec7c056543ea37e4bb4727a5b173d2a5bacd2aa9cab"
    "118.mat b00628f8dd8d1d930af77fa465d1e5cdb385fe259489053f91f3680bda7f640e"
    "130.mat 35a095307d0971477049b343a1b5981dde465a58fb7f233ad89b035068c1717d"
    "209.mat 9f723d6d9d2eba714c6dc50f99321dffa73d8b1e4d3605675b2c2251511eff80"
)

mkdir -p "$DEST"
for entry in "${FILES[@]}"; do
    read -r name sha <<<"$entry"
    if [[ ! -f "$DEST/$name" ]]; then
        echo "downloading $name"
        curl -fsSL --retry 3 -o "$DEST/$name.part" "$BASE_URL/$name"
        mv "$DEST/$name.part" "$DEST/$name"
    fi
    echo "$sha  $DEST/$name" | sha256sum --check --quiet
done
echo "CWRU files present and verified in $DEST"
