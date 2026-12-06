#!/usr/bin/env bash
set -euo pipefail

chmod +x .githooks/pre-commit .githooks/commit-msg .githooks/pre-push
git config core.hooksPath .githooks
echo "Git collaboration hooks enabled (core.hooksPath = .githooks)."
