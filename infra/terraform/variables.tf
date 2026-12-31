variable "project_name" {
  description = "Project name used for resource naming and tags."
  type        = string
  default     = "commerce-hybrid-search"
}

variable "environment" {
  description = "Deployment environment."
  type        = string
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,15}$", var.environment))
    error_message = "environment must be 2-16 lowercase letters, numbers, or hyphens and start with a letter."
  }
}

variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "ap-south-1"
}

variable "vpc_cidr" {
  description = "IPv4 CIDR block for the VPC."
  type        = string
  default     = "10.20.0.0/16"

  validation {
    condition     = can(cidrnetmask(var.vpc_cidr))
    error_message = "vpc_cidr must be a valid IPv4 CIDR block."
  }
}

variable "db_instance_class" {
  description = "RDS PostgreSQL instance class."
  type        = string
  default     = "db.t4g.medium"
}

variable "db_deletion_protection" {
  description = "Protect the production database from accidental deletion."
  type        = bool
  default     = true
}

variable "redis_node_type" {
  description = "ElastiCache Redis node type."
  type        = string
  default     = "cache.t4g.micro"
}

variable "catalog_image_tag" {
  description = "Image tag for the catalog-java ECR repository."
  type        = string
  default     = "latest"
}

variable "ai_search_image_tag" {
  description = "Image tag for the ai-search-python ECR repository."
  type        = string
  default     = "latest"
}

variable "catalog_desired_count" {
  description = "Desired number of catalog-java tasks."
  type        = number
  default     = 2
}

variable "ai_search_desired_count" {
  description = "Desired number of ai-search-python tasks."
  type        = number
  default     = 2
}

variable "openai_compat_enabled" {
  description = "Inject OPENAI_COMPAT_API_KEY from the LLM secret when the provider is configured."
  type        = bool
  default     = false
}

locals {
  resource_prefix = "${var.project_name}-${var.environment}"
}
