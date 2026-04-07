#!/usr/bin/env bash
# ====================================================================
# SETUP.sh — Complete setup for NPS Financial Assistant
# Project: hackathonapac (373237280613)
#
# Run this FIRST in Google Cloud Shell:
#   chmod +x SETUP.sh && ./SETUP.sh
# ====================================================================
set -euo pipefail

PROJECT_ID="hackathonapac"

echo "════════════════════════════════════════════════════════"
echo "  NPS Financial Assistant — Cloud Shell Setup"
echo "  Project: ${PROJECT_ID} (373237280613)"
echo "════════════════════════════════════════════════════════"

# Step 1: Set project
echo ""
echo "→ Step 1: Setting project..."
gcloud config set project ${PROJECT_ID}

# Step 2: Enable APIs
echo ""
echo "→ Step 2: Enabling APIs..."
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  containerregistry.googleapis.com \
  aiplatform.googleapis.com \
  generativelanguage.googleapis.com \
  --project="${PROJECT_ID}" --quiet

echo "  ✅ APIs enabled"

# Step 3: Check for Gemini API key
echo ""
echo "→ Step 3: Checking Gemini API key..."
if [ -z "${GEMINI_API_KEY:-}" ]; then
  echo ""
  echo "  ⚠️  GEMINI_API_KEY is not set!"
  echo "  Get your key from: https://aistudio.google.com/app/apikey"
  echo ""
  echo "  Then run:"
  echo "    export GEMINI_API_KEY=\"your-key-here\""
  echo "    bash deploy.sh"
  echo ""
  echo "  Setup complete (APIs enabled). Set the key and deploy."
  exit 0
else
  echo "  ✅ GEMINI_API_KEY is set: ${GEMINI_API_KEY:0:8}..."
fi

# Step 4: Install Python dependencies
echo ""
echo "→ Step 4: Installing Python dependencies..."
pip install -q -r requirements.txt

# Step 5: Run tests
echo ""
echo "→ Step 5: Running test suite..."
python tests/test_nps.py 2>&1 | tail -5

echo ""
echo "════════════════════════════════════════════════════════"
echo "  ✅ Setup complete! Next steps:"
echo ""
echo "  Test locally:  python main.py"
echo "  Deploy:        bash deploy.sh"
echo "════════════════════════════════════════════════════════"
