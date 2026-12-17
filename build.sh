#!/usr/bin/env bash
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --noinput --clear -v 2 || true
mkdir -p staticfiles/img
cp -f monitor/static/img/logo.jpeg staticfiles/img/logo.jpeg
python manage.py migrate --noinput
python manage.py popular_picos