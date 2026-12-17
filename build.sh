#!/usr/bin/env bash
set -o errexit

pip install -r requirements.txt
ls -la monitor/static/img || true
python manage.py collectstatic --noinput --clear -v 2
ls -la staticfiles staticfiles/img || true
python manage.py migrate --noinput
python manage.py popular_picos