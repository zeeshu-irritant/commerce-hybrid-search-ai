output "alb_dns_name" {
  description = "Public DNS name for the catalog application load balancer."
  value       = aws_lb.catalog.dns_name
}

output "catalog_ecr_repository_url" {
  description = "ECR repository URL for the catalog Java image."
  value       = aws_ecr_repository.catalog_java.repository_url
}

output "ai_search_ecr_repository_url" {
  description = "ECR repository URL for the AI search Python image."
  value       = aws_ecr_repository.ai_search_python.repository_url
}

output "sqs_queue_url" {
  description = "URL of the product events queue."
  value       = aws_sqs_queue.product_events.url
}

output "sqs_dlq_url" {
  description = "URL of the product events dead-letter queue."
  value       = aws_sqs_queue.dlq.url
}

output "rds_endpoint" {
  description = "RDS PostgreSQL endpoint hostname."
  value       = aws_db_instance.postgres.address
}

output "redis_endpoint" {
  description = "ElastiCache Redis primary endpoint hostname."
  value       = aws_elasticache_replication_group.redis.primary_endpoint_address
}

output "llm_secret_arn" {
  description = "Secrets Manager ARN for out-of-band LLM API credentials."
  value       = aws_secretsmanager_secret.llm.arn
}
