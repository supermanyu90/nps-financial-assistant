#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="hackathonapac"
REGION="us-central1"
SERVICE="nps-financial-assistant"
IMAGE="gcr.io/${PROJECT_ID}/${SERVICE}"

echo "══════════════════════════════════════════════════"
echo "  Deploying NPS Financial Assistant"
echo "  Project: ${PROJECT_ID}"
echo "══════════════════════════════════════════════════"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  containerregistry.googleapis.com aiplatform.googleapis.com \
  generativelanguage.googleapis.com \
  --project="${PROJECT_ID}" --quiet

echo "→ Building container image..."
gcloud builds submit --tag "${IMAGE}:latest" --project="${PROJECT_ID}" --quiet

echo "→ Deploying to Cloud Run..."
gcloud run deploy "${SERVICE}" \
  --image "${IMAGE}:latest" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --set-env-vars "GEMINI_API_KEY=${GEMINI_API_KEY:-},GCP_PROJECT_ID=${PROJECT_ID}" \
  --memory 512Mi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 5 \
  --port 8080 \
  --project="${PROJECT_ID}" \
  --quiet

URL=$(gcloud run services describe "${SERVICE}" \
  --region="${REGION}" --project="${PROJECT_ID}" --format='value(status.url)')

echo ""
echo "══════════════════════════════════════════════════"
echo "  ✅ Deployed!"
echo "  Dashboard: ${URL}/"
echo "  API docs:  ${URL}/docs"
echo "  Health:    ${URL}/health"
echo "══════════════════════════════════════════════════"
