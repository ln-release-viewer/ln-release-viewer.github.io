#!/bin/bash
set -euo pipefail

CURRENT_GROUP=""

start_group() {
  end_group
  CURRENT_GROUP="$1"
  echo "::group::${CURRENT_GROUP}"
}

end_group() {
  if [ -n "$CURRENT_GROUP" ]; then
    echo "::endgroup::"
    CURRENT_GROUP=""
  fi
}

trap end_group EXIT

start_group "1. Parse README"
python3 -u scripts/parse_readme.py

start_group "2. Add ISBNs"
xvfb-run -a python3 -u scripts/add_isbns.py

start_group "3. Fetch covers"
xvfb-run -a python3 -u scripts/fetch_covers.py

start_group "4. Add vendor links"
python3 -u scripts/add_vendors.py

end_group
