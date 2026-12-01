# The Public_Origin's uptime check (task 3.10; requirement 7.5).
#
# Route 53 checks https://<Public_Origin>/api/identity/health/live from several
# regions every 30 seconds; the alarm fires after 3 failing minutes. Route 53 publishes
# its metrics in us-east-1 only, so this alarm and its topic live there, beside the
# monitoring module's topic. Each address confirms this subscription too.

resource "aws_route53_health_check" "public_origin" {
  fqdn              = module.edge.domain_name
  type              = "HTTPS"
  port              = 443
  resource_path     = "/api/identity/health/live"
  enable_sni        = true
  request_interval  = 30
  failure_threshold = 3

  tags = {
    Name = "hasoub-${var.environment}-public-origin"
  }
}

resource "aws_sns_topic" "uptime" {
  provider = aws.us_east_1

  name = "hasoub-${var.environment}-alerts-uptime"
}

resource "aws_sns_topic_subscription" "uptime" {
  provider = aws.us_east_1
  for_each = toset(var.alert_emails)

  topic_arn = aws_sns_topic.uptime.arn
  protocol  = "email"
  endpoint  = each.value
}

resource "aws_cloudwatch_metric_alarm" "uptime" {
  provider = aws.us_east_1

  alarm_name          = "hasoub-${var.environment}-public-origin-down"
  alarm_description   = "${var.environment} / Public_Origin: https://${module.edge.domain_name}/api/identity/health/live has failed for 3 minutes. Check CloudFront, the load balancer and identity-service."
  namespace           = "AWS/Route53"
  metric_name         = "HealthCheckStatus"
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.uptime.arn]
  ok_actions          = [aws_sns_topic.uptime.arn]

  dimensions = {
    HealthCheckId = aws_route53_health_check.public_origin.id
  }
}
