#!/usr/bin/env bash
# Smoke-test a deployed Resume API.  Usage: ./scripts/test_api.sh <stack-name> [region]
set -euo pipefail
STACK="${1:?stack name required}"; REGION="${2:-us-east-1}"
out() { aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
        --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BASE_URL=$(out ApiBaseUrl)
KEY=$(aws apigateway get-api-key --api-key "$(out ApiKeyId)" --include-value \
      --region "$REGION" --query value --output text)

echo "== Without API key (expect 403) =="
curl -s -o /dev/null -w "%{http_code}\n" "$BASE_URL"
for path in "" /personal /experience /education /skills; do
  echo "== GET ${BASE_URL}${path} (expect 200) =="
  curl -s -H "x-api-key: $KEY" "${BASE_URL}${path}"; echo
done
