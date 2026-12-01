output "schedule_names" {
  description = "The schedules, by name."
  value       = sort(keys(aws_scheduler_schedule.this))
}

output "schedule_group_name" {
  description = "The schedule group; env-stop.sh disables its schedules."
  value       = aws_scheduler_schedule_group.this.name
}
