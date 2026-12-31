resource "aws_ecr_repository" "catalog_java" {
  name                 = "catalog-java"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "catalog_java" {
  repository = aws_ecr_repository.catalog_java.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the most recent 10 images."
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = {
        type = "expire"
      }
    }]
  })
}

resource "aws_ecr_repository" "ai_search_python" {
  name                 = "ai-search-python"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "ai_search_python" {
  repository = aws_ecr_repository.ai_search_python.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the most recent 10 images."
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = {
        type = "expire"
      }
    }]
  })
}

resource "aws_secretsmanager_secret" "llm" {
  name                    = "${local.resource_prefix}/llm-api-keys"
  description             = "Out-of-band LLM API keys: GEMINI_API_KEY and optionally OPENAI_COMPAT_API_KEY."
  recovery_window_in_days = 7
}
