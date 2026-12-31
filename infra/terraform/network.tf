data "aws_availability_zones" "available" {
  state = "available"
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${local.resource_prefix}-vpc"
  }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "${local.resource_prefix}-igw"
  }
}

resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = true

  tags = {
    Name = "${local.resource_prefix}-public-${count.index + 1}"
    Tier = "public"
  }
}

resource "aws_subnet" "private" {
  count                   = 2
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index + 10)
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = false

  tags = {
    Name = "${local.resource_prefix}-private-${count.index + 1}"
    Tier = "private"
  }
}

resource "aws_eip" "nat" {
  domain = "vpc"

  depends_on = [aws_internet_gateway.main]

  tags = {
    Name = "${local.resource_prefix}-nat-eip"
  }
}

resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id

  depends_on = [aws_internet_gateway.main]

  tags = {
    Name = "${local.resource_prefix}-nat"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = {
    Name = "${local.resource_prefix}-public"
  }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main.id
  }

  tags = {
    Name = "${local.resource_prefix}-private"
  }
}

resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

resource "aws_security_group" "alb" {
  name        = "${local.resource_prefix}-alb"
  description = "Public HTTP ingress to the catalog API."
  vpc_id      = aws_vpc.main.id
  egress      = []
}

resource "aws_vpc_security_group_ingress_rule" "alb_http" {
  security_group_id = aws_security_group.alb.id
  description       = "Public HTTP."
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 80
  ip_protocol       = "tcp"
  to_port           = 80
}

resource "aws_security_group" "catalog" {
  name        = "${local.resource_prefix}-catalog"
  description = "Catalog service network access."
  vpc_id      = aws_vpc.main.id
  egress      = []
}

resource "aws_vpc_security_group_ingress_rule" "catalog_from_alb" {
  security_group_id            = aws_security_group.catalog.id
  description                  = "Catalog traffic from the application load balancer."
  referenced_security_group_id = aws_security_group.alb.id
  from_port                    = 8080
  ip_protocol                  = "tcp"
  to_port                      = 8080
}

resource "aws_security_group" "ai_search" {
  name        = "${local.resource_prefix}-ai-search"
  description = "AI search service network access."
  vpc_id      = aws_vpc.main.id
  egress      = []
}

resource "aws_vpc_security_group_ingress_rule" "ai_search_from_catalog" {
  security_group_id            = aws_security_group.ai_search.id
  description                  = "Internal AI search calls from catalog."
  referenced_security_group_id = aws_security_group.catalog.id
  from_port                    = 8000
  ip_protocol                  = "tcp"
  to_port                      = 8000
}

resource "aws_security_group" "postgres" {
  name        = "${local.resource_prefix}-postgres"
  description = "PostgreSQL access from application tasks only."
  vpc_id      = aws_vpc.main.id
  egress      = []
}

resource "aws_vpc_security_group_ingress_rule" "postgres_from_catalog" {
  security_group_id            = aws_security_group.postgres.id
  description                  = "PostgreSQL from catalog."
  referenced_security_group_id = aws_security_group.catalog.id
  from_port                    = 5432
  ip_protocol                  = "tcp"
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "postgres_from_ai_search" {
  security_group_id            = aws_security_group.postgres.id
  description                  = "PostgreSQL from AI search."
  referenced_security_group_id = aws_security_group.ai_search.id
  from_port                    = 5432
  ip_protocol                  = "tcp"
  to_port                      = 5432
}

resource "aws_security_group" "redis" {
  name        = "${local.resource_prefix}-redis"
  description = "Redis access from catalog tasks only."
  vpc_id      = aws_vpc.main.id
  egress      = []
}

resource "aws_vpc_security_group_ingress_rule" "redis_from_catalog" {
  security_group_id            = aws_security_group.redis.id
  description                  = "Redis from catalog."
  referenced_security_group_id = aws_security_group.catalog.id
  from_port                    = 6379
  ip_protocol                  = "tcp"
  to_port                      = 6379
}

resource "aws_vpc_security_group_egress_rule" "alb_to_catalog" {
  security_group_id            = aws_security_group.alb.id
  description                  = "Forward HTTP traffic and health checks to catalog."
  referenced_security_group_id = aws_security_group.catalog.id
  from_port                    = 8080
  ip_protocol                  = "tcp"
  to_port                      = 8080
}

resource "aws_vpc_security_group_egress_rule" "catalog_to_ai_search" {
  security_group_id            = aws_security_group.catalog.id
  description                  = "Internal AI search calls."
  referenced_security_group_id = aws_security_group.ai_search.id
  from_port                    = 8000
  ip_protocol                  = "tcp"
  to_port                      = 8000
}

resource "aws_vpc_security_group_egress_rule" "catalog_to_postgres" {
  security_group_id            = aws_security_group.catalog.id
  description                  = "Catalog database access."
  referenced_security_group_id = aws_security_group.postgres.id
  from_port                    = 5432
  ip_protocol                  = "tcp"
  to_port                      = 5432
}

resource "aws_vpc_security_group_egress_rule" "catalog_to_redis" {
  security_group_id            = aws_security_group.catalog.id
  description                  = "Catalog cache access."
  referenced_security_group_id = aws_security_group.redis.id
  from_port                    = 6379
  ip_protocol                  = "tcp"
  to_port                      = 6379
}

resource "aws_vpc_security_group_egress_rule" "catalog_to_https" {
  security_group_id = aws_security_group.catalog.id
  description       = "Outbound AWS API calls, including SQS."
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  ip_protocol       = "tcp"
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "ai_search_to_postgres" {
  security_group_id            = aws_security_group.ai_search.id
  description                  = "AI search database access."
  referenced_security_group_id = aws_security_group.postgres.id
  from_port                    = 5432
  ip_protocol                  = "tcp"
  to_port                      = 5432
}

resource "aws_vpc_security_group_egress_rule" "ai_search_to_https" {
  security_group_id = aws_security_group.ai_search.id
  description       = "Outbound AWS API and configured LLM provider calls."
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  ip_protocol       = "tcp"
  to_port           = 443
}
