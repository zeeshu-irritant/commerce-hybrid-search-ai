resource "aws_ecs_cluster" "main" {
  name = "${local.resource_prefix}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_service_discovery_private_dns_namespace" "main" {
  name        = "commerce.internal"
  description = "Private service discovery for commerce workloads."
  vpc         = aws_vpc.main.id
}

resource "aws_service_discovery_service" "ai_search" {
  name = "ai-search-python"

  dns_config {
    namespace_id   = aws_service_discovery_private_dns_namespace.main.id
    routing_policy = "MULTIVALUE"

    dns_records {
      ttl  = 10
      type = "A"
    }
  }

}

resource "aws_lb" "catalog" {
  name               = substr("${var.project_name}-${var.environment}-alb", 0, 32)
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id
}

resource "aws_lb_target_group" "catalog" {
  name        = substr("${var.project_name}-${var.environment}-catalog", 0, 32)
  port        = 8080
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main.id

  health_check {
    enabled             = true
    path                = "/actuator/health"
    matcher             = "200-399"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "catalog_http" {
  load_balancer_arn = aws_lb.catalog.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.catalog.arn
  }
}

data "aws_iam_policy_document" "ecs_task_assume_role" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ecs_execution" {
  name               = "${local.resource_prefix}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume_role.json
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "ecs_execution_secrets" {
  statement {
    sid       = "ReadApplicationSecrets"
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_db_instance.postgres.master_user_secret[0].secret_arn, aws_secretsmanager_secret.llm.arn]
  }
}

resource "aws_iam_role_policy" "ecs_execution_secrets" {
  name   = "${local.resource_prefix}-read-task-secrets"
  role   = aws_iam_role.ecs_execution.id
  policy = data.aws_iam_policy_document.ecs_execution_secrets.json
}

resource "aws_iam_role" "catalog_task" {
  name               = "${local.resource_prefix}-catalog-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume_role.json
}

data "aws_iam_policy_document" "catalog_sqs" {
  statement {
    sid       = "PublishProductEvents"
    effect    = "Allow"
    actions   = ["sqs:SendMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.product_events.arn]
  }
}

resource "aws_iam_role_policy" "catalog_sqs" {
  name   = "${local.resource_prefix}-catalog-sqs"
  role   = aws_iam_role.catalog_task.id
  policy = data.aws_iam_policy_document.catalog_sqs.json
}

resource "aws_iam_role" "ai_search_task" {
  name               = "${local.resource_prefix}-ai-search-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume_role.json
}

data "aws_iam_policy_document" "ai_search_sqs" {
  statement {
    sid    = "ConsumeProductEvents"
    effect = "Allow"
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:ChangeMessageVisibility",
      "sqs:GetQueueAttributes",
    ]
    resources = [aws_sqs_queue.product_events.arn]
  }
}

resource "aws_iam_role_policy" "ai_search_sqs" {
  name   = "${local.resource_prefix}-ai-search-sqs"
  role   = aws_iam_role.ai_search_task.id
  policy = data.aws_iam_policy_document.ai_search_sqs.json
}

resource "aws_cloudwatch_log_group" "catalog" {
  name              = "/ecs/${var.project_name}/catalog-java"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "ai_search" {
  name              = "/ecs/${var.project_name}/ai-search-python"
  retention_in_days = 14
}

resource "aws_ecs_task_definition" "catalog" {
  family                   = "${local.resource_prefix}-catalog-java"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.catalog_task.arn

  container_definitions = jsonencode([
    {
      name      = "catalog-java"
      image     = "${aws_ecr_repository.catalog_java.repository_url}:${var.catalog_image_tag}"
      essential = true
      portMappings = [{
        containerPort = 8080
        hostPort      = 8080
        protocol      = "tcp"
      }]
      environment = [
        { name = "DB_URL", value = "jdbc:postgresql://${aws_db_instance.postgres.address}:${aws_db_instance.postgres.port}/commerce" },
        { name = "REDIS_HOST", value = aws_elasticache_replication_group.redis.primary_endpoint_address },
        { name = "REDIS_PORT", value = "6379" },
        { name = "AWS_REGION", value = var.aws_region },
        { name = "AWS_SQS_ENDPOINT", value = "" },
        { name = "AWS_SQS_QUEUE_URL", value = aws_sqs_queue.product_events.url },
        { name = "AI_SEARCH_BASE_URL", value = "http://ai-search-python.commerce.internal:8000" },
      ]
      secrets = [
        {
          name      = "DB_USERNAME"
          valueFrom = "${aws_db_instance.postgres.master_user_secret[0].secret_arn}:username::"
        },
        {
          name      = "DB_PASSWORD"
          valueFrom = "${aws_db_instance.postgres.master_user_secret[0].secret_arn}:password::"
        },
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.catalog.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "catalog"
        }
      }
    },
  ])
}

resource "aws_ecs_task_definition" "ai_search" {
  family                   = "${local.resource_prefix}-ai-search-python"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 2048
  memory                   = 4096
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ai_search_task.arn

  container_definitions = jsonencode([
    {
      name      = "ai-search-python"
      image     = "${aws_ecr_repository.ai_search_python.repository_url}:${var.ai_search_image_tag}"
      essential = true
      portMappings = [{
        containerPort = 8000
        hostPort      = 8000
        protocol      = "tcp"
      }]
      environment = [
        { name = "AWS_REGION", value = var.aws_region },
        { name = "SQS_ENDPOINT_URL", value = "" },
        { name = "SQS_QUEUE_URL", value = aws_sqs_queue.product_events.url },
        { name = "DB_PORT", value = tostring(aws_db_instance.postgres.port) },
      ]
      secrets = concat(
        [
          {
            name      = "DB_HOST"
            valueFrom = "${aws_db_instance.postgres.master_user_secret[0].secret_arn}:host::"
          },
          {
            name      = "DB_NAME"
            valueFrom = "${aws_db_instance.postgres.master_user_secret[0].secret_arn}:dbname::"
          },
          {
            name      = "DB_USERNAME"
            valueFrom = "${aws_db_instance.postgres.master_user_secret[0].secret_arn}:username::"
          },
          {
            name      = "DB_PASSWORD"
            valueFrom = "${aws_db_instance.postgres.master_user_secret[0].secret_arn}:password::"
          },
          {
            name      = "GEMINI_API_KEY"
            valueFrom = "${aws_secretsmanager_secret.llm.arn}:GEMINI_API_KEY::"
          },
        ],
        var.openai_compat_enabled ? [
          {
            name      = "OPENAI_COMPAT_API_KEY"
            valueFrom = "${aws_secretsmanager_secret.llm.arn}:OPENAI_COMPAT_API_KEY::"
          },
        ] : []
      )
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ai_search.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ai-search"
        }
      }
    },
  ])
}

resource "aws_ecs_service" "ai_search" {
  name            = "ai-search-python"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.ai_search.arn
  desired_count   = var.ai_search_desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ai_search.id]
    assign_public_ip = false
  }

  service_registries {
    registry_arn = aws_service_discovery_service.ai_search.arn
  }

  depends_on = [
    aws_iam_role_policy_attachment.ecs_execution_managed,
    aws_iam_role_policy.ecs_execution_secrets,
    aws_iam_role_policy.ai_search_sqs,
  ]
}

resource "aws_ecs_service" "catalog" {
  name            = "catalog-java"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.catalog.arn
  desired_count   = var.catalog_desired_count
  launch_type     = "FARGATE"

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.catalog.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.catalog.arn
    container_name   = "catalog-java"
    container_port   = 8080
  }

  depends_on = [
    aws_lb_listener.catalog_http,
    aws_iam_role_policy_attachment.ecs_execution_managed,
    aws_iam_role_policy.ecs_execution_secrets,
    aws_iam_role_policy.catalog_sqs,
  ]
}
