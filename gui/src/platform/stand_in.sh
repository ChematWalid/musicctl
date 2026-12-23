#!/bin/sh
cd "$(dirname "$0")" || exit
[ "$3" = path ] && exec cat paths.json
echo started >> starts
[ -f error ] && { cat error >&2; exit 1; }
cp new.json serve.json
cat > /dev/null
rm serve.json
