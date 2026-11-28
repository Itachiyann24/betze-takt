#!/bin/sh
# Installs the pre-push hook. Run once per clone: sh scripts/install-hooks.sh
cp scripts/pre-push .git/hooks/pre-push && chmod +x .git/hooks/pre-push && echo "pre-push hook installed"
