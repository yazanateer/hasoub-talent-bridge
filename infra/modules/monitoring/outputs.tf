output "alerts_topic_arn" {
  description = "The alerts topic, in the Environment's region."
  value       = aws_sns_topic.alerts.arn
}
