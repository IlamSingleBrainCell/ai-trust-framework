#!/bin/sh
# Run from a clean checkout with GitHub CLI authenticated.
set -eu
cd "$(dirname "$0")/.."
git rev-parse --verify HEAD >/dev/null
test -z "$(git status --porcelain)" || { echo "Review changes and commit first."; exit 1; }
if git remote get-url origin >/dev/null 2>&1; then
  echo "This checkout already has an origin. Inspect git remote -v before publishing."
  exit 1
fi
gh auth status
owner=$(gh api user --jq .login)
gh repo create "$owner/ai-trust-framework" --private --source=. --remote=origin --push
