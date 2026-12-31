# Commerce Hybrid Search AWS Infrastructure

This configuration deploys the production AWS runtime in `ap-south-1`. It creates a two-AZ VPC with public ALB/NAT subnets and private ECS/data subnets. One NAT Gateway provides private-task egress while limiting fixed network cost; security groups constrain application-to-application and database traffic.

## Local-to-AWS component mapping

| Local component | AWS component |
| --- | --- |
| `catalog-java` | ECS Fargate service behind an internet-facing Application Load Balancer |
| `ai-search-python` | ECS Fargate service discoverable at `http://ai-search-python.commerce.internal:8000` |
| PostgreSQL (`pgvector/pgvector:pg17`) | Encrypted Amazon RDS for PostgreSQL 17 |
| Redis 7 | Encrypted-at-rest ElastiCache Redis 7.1 |
| LocalStack SQS `catalog-events` | Amazon SQS `product-events` with a 14-day DLQ |
| Local container images | Private ECR repositories with scan-on-push and last-10-image retention |
| Local environment credentials | AWS Secrets Manager managed RDS credentials and out-of-band LLM API keys |
| Local container logs | CloudWatch Logs with 14-day retention |

## Estimated monthly cost

Illustrative baseline in `ap-south-1`, running continuously with two Java tasks, two AI tasks, 20 GiB RDS storage, one small Redis node, one NAT Gateway, and a low/moderate ALB load. Prices vary by region, traffic, storage, and model/API usage; use the AWS Pricing Calculator for a deployment estimate. LLM provider charges and data transfer beyond the estimates are excluded.

| Component | Approximate monthly cost (USD) |
| --- | ---: |
| ECS Fargate (2 × 0.5 vCPU/1 GiB catalog; 2 × 2 vCPU/4 GiB AI) | $170–$230 |
| RDS PostgreSQL `db.t4g.medium` + 20 GiB gp3 | $55–$85 |
| ElastiCache `cache.t4g.micro` | $10–$20 |
| NAT Gateway (hourly charge plus modest processing) | $35–$55 |
| Application Load Balancer | $20–$40 |
| SQS, ECR, CloudWatch Logs/alarms, and Secrets Manager | $5–$25 |
| **Estimated total** | **$295–$455/month** |

## Deploy

Prerequisites: Terraform 1.9+, AWS CLI credentials with permission to create the resources in this configuration, Docker, and an AWS account/region quota allowing the selected Fargate capacity.

1. Copy `terraform.tfvars.example` to `terraform.tfvars` and set the desired project/environment/image tags. Keep the real tfvars file out of version control.
2. Initialize Terraform and create the ECR repositories and empty LLM secret shell first:

   ```powershell
   terraform init
   terraform apply -target=aws_ecr_repository.catalog_java -target=aws_ecr_repository.ai_search_python -target=aws_secretsmanager_secret.llm
   ```

3. Authenticate Docker to ECR using the repository URLs from Terraform outputs (or the ECR console), build and push the images. Example:

   ```powershell
   aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin <account-id>.dkr.ecr.ap-south-1.amazonaws.com
   docker build -t catalog-java:latest services/catalog-java
   docker tag catalog-java:latest <account-id>.dkr.ecr.ap-south-1.amazonaws.com/catalog-java:latest
   docker push <account-id>.dkr.ecr.ap-south-1.amazonaws.com/catalog-java:latest
   docker build -t ai-search-python:latest services/ai-search-python
   docker tag ai-search-python:latest <account-id>.dkr.ecr.ap-south-1.amazonaws.com/ai-search-python:latest
   docker push <account-id>.dkr.ecr.ap-south-1.amazonaws.com/ai-search-python:latest
   ```

4. Populate the LLM secret out-of-band before starting ECS tasks. The value must be JSON containing `GEMINI_API_KEY`. If using the optional OpenAI-compatible provider, set `openai_compat_enabled = true` in `terraform.tfvars` and include `OPENAI_COMPAT_API_KEY`. This command prompts without putting the key in shell history:

   ```powershell
   $secretId = "<project_name>/<environment>/llm-api-keys"
   $secretJson = Read-Host "Enter JSON containing GEMINI_API_KEY (and optional OPENAI_COMPAT_API_KEY)"
   aws secretsmanager put-secret-value --secret-id $secretId --secret-string $secretJson
   ```

   Replace the placeholder with the project/environment values in `terraform.tfvars`. Terraform creates only the secret metadata; it never manages or stores the secret value.
5. Run `terraform apply -var="ai_search_desired_count=0"` to provision the VPC, data stores, queue, IAM, task definitions, and load balancer without launching AI tasks before the secret is populated. Then run `terraform apply` with the default desired count to start both ECS services. RDS generates its master credentials and stores them in Secrets Manager.
6. Connect through an approved administrative path, obtain the RDS secret out-of-band, and initialize the vector extension in the `commerce` database:

   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```

   Flyway provisions the remaining application schema. Do not expose RDS publicly to run this statement.
7. Open `http://$(terraform output -raw alb_dns_name)` and confirm `/actuator/health` reports healthy.

For shared team state, create and secure a versioned S3 state bucket, then uncomment and configure the `backend "s3"` block in `versions.tf`. The backend uses Terraform's native S3 lockfile (`use_lockfile = true`); re-run `terraform init` after enabling it.

## Teardown

Teardown permanently deletes application resources and data. Take and verify any required RDS snapshot first. RDS deletion protection is enabled by default; disable it through Terraform, then destroy:

```powershell
terraform apply -var="db_deletion_protection=false"
terraform destroy -var="db_deletion_protection=false"
```

Confirm the plan before approving destruction. Remove the S3 state bucket separately only after preserving any state/version history required by the team.
