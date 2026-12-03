#!/bin/bash
# Reference solution: apply the factory-generated patch to the repository.
set -euo pipefail
cd /app
git apply --whitespace=nowarn /solution/solution.patch
echo "reference solution applied"
