#!/bin/bash
set -e
# Video editing tools for the Claude-Edits pipeline.
# Paste this whole file as the setup script of your cloud environment (see SETUP.md).
apt-get update -qq
apt-get install -y -qq fonts-noto-color-emoji tesseract-ocr >/dev/null
pip install -q faster-whisper opencv-python-headless pillow numpy scipy fonttools brotli pytesseract onnxruntime
# TikTok Sans variable font (caption/title font) from npm
mkdir -p /usr/local/share/fonts/edit && cd /tmp
npm pack @fontsource-variable/tiktok-sans --silent >/dev/null
tar xzf fontsource-variable-tiktok-sans-*.tgz
python3 -c "from fontTools.ttLib import TTFont; f=TTFont('package/files/tiktok-sans-latin-standard-normal.woff2'); f.flavor=None; f.save('/usr/local/share/fonts/edit/TikTokSans-standard.ttf')"
rm -rf package fontsource-variable-tiktok-sans-*.tgz
fc-cache -f >/dev/null
# Pre-download the Whisper speech model (retried; it also downloads on first use, so never fail setup)
for i in 1 2 3; do
  HF_HUB_DISABLE_XET=1 python3 -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')" && break
  sleep 10
done || true
