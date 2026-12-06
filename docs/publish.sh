#!/usr/bin/bash
set -euxo pipefail

scp -r _build/html/* intermod.pro@ssh.intermod.pro:/webroots/www/manuals/metronomo/
