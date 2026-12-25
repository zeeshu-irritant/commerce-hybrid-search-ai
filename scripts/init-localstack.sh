#!/usr/bin/env bash
set -euo pipefail

REGION="ap-south-1"

DLQ_URL=$(awslocal --region "${REGION}" sqs create-queue --queue-name catalog-events-dlq --query 'QueueUrl' --output text)
DLQ_ARN=$(awslocal --region "${REGION}" sqs get-queue-attributes \
  --queue-url "${DLQ_URL}" \
  --attribute-names QueueArn \
  --query 'Attributes.QueueArn' \
  --output text)

awslocal --region "${REGION}" sqs create-queue \
  --queue-name catalog-events \
  --attributes "{\"RedrivePolicy\":\"{\\\"deadLetterTargetArn\\\":\\\"${DLQ_ARN}\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\"}"

echo "LocalStack SQS queues initialized in ${REGION}: catalog-events + catalog-events-dlq"