#!/bin/bash
cd "$(dirname "$0")" || exit 1
exec "./程序/start-mac.command" "$@"
