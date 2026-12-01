output "domain_name" {
  description = "The Public_Origin's address (*.cloudfront.net)."
  value       = aws_cloudfront_distribution.this.domain_name
}

output "distribution_id" {
  description = "Distribution id, for the pipeline's invalidation after an SPA deploy."
  value       = aws_cloudfront_distribution.this.id
}

output "distribution_arn" {
  description = "Distribution ARN."
  value       = aws_cloudfront_distribution.this.arn
}

output "load_balancer_arn_suffix" {
  description = "ARN suffix of the load balancer, for the monitoring module's 5xx alarms."
  value       = aws_lb.this.arn_suffix
}

output "target_group_arns" {
  description = "Public prefix => target group ARN, for each Service module. Available only once the listener rules exist, since ECS refuses a target group no load balancer uses."
  value       = { for prefix, group in aws_lb_target_group.service : prefix => group.arn }

  depends_on = [aws_lb_listener_rule.service]
}

output "target_group_arn_suffixes" {
  description = "Public prefix => target group ARN suffix, for the monitoring module's healthy-count alarms."
  value       = { for prefix, group in aws_lb_target_group.service : prefix => group.arn_suffix }
}
