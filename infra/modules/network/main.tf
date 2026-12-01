# The Environment's network (design: Network; requirements 3.5, 6.4, NFR 3.3).
#
# Two public subnets and no NAT gateway: tasks get public IPs to reach AWS APIs,
# Bedrock, Sentry and Google, while their security group accepts nothing from the
# internet. Two private subnets, with no route out, hold the internal load balancer
# and CloudFront's VPC origin (edge module), so the load balancer has no internet
# address. Only the load balancer and other tasks can reach a task, and only tasks
# can reach the database.

data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  name        = "hasoub-${var.environment}"
  azs         = slice(data.aws_availability_zones.available.names, 0, 2)
  subnet_bits = 20 - tonumber(split("/", var.cidr_block)[1])
}

resource "aws_vpc" "this" {
  cidr_block           = var.cidr_block
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = local.name
  }
}

# The default security group is left with no rules, so nothing can use it by accident.
resource "aws_default_security_group" "this" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${local.name}-default-unused"
  }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = local.name
  }
}

resource "aws_subnet" "public" {
  count = length(local.azs)

  vpc_id            = aws_vpc.this.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr_block, local.subnet_bits, count.index)

  # Tasks ask for a public IP themselves (assign_public_ip in the service module).
  map_public_ip_on_launch = false

  tags = {
    Name = "${local.name}-public-${local.azs[count.index]}"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${local.name}-public"
  }
}

resource "aws_route" "internet" {
  route_table_id         = aws_route_table.public.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this.id
}

resource "aws_route_table_association" "public" {
  count = length(aws_subnet.public)

  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# Private subnets: the internal load balancer and CloudFront's VPC origin. Their route
# table has only the VPC's local route.
resource "aws_subnet" "private" {
  count = length(local.azs)

  vpc_id            = aws_vpc.this.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr_block, local.subnet_bits, length(local.azs) + count.index)

  tags = {
    Name = "${local.name}-private-${local.azs[count.index]}"
  }
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${local.name}-private"
  }
}

resource "aws_route_table_association" "private" {
  count = length(aws_subnet.private)

  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

# Private DNS for Service-to-Service calls, for example
# http://identity.hasoub-dev.internal:8000 (requirement 6.4).
resource "aws_service_discovery_private_dns_namespace" "this" {
  name        = "${local.name}.internal"
  description = "Private names of the ${var.environment} Services"
  vpc         = aws_vpc.this.id
}
