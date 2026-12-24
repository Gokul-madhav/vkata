resource "aws_cloudwatch_log_group" "server" {
  name              = "/${local.name}/programs"
  retention_in_days = 30
}

# ---- alarms by email (AWS first sends a link: click it, or no alarm ever arrives) ----
resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  on_server = { InstanceId = aws_instance.server.id }
  alarms = {
    server-down = {
      text      = "The server fails AWS's own checks. Calls are down. See incident.md."
      namespace = "AWS/EC2", metric = "StatusCheckFailed", stat = "Maximum"
      limit     = 1, period = 60, times = 3, missing = "breaching"
    }
    cpu-high = {
      text      = "CPU above 80% for 15 minutes. Calls may sound slow."
      namespace = "AWS/EC2", metric = "CPUUtilization", stat = "Average"
      limit     = 80, period = 300, times = 3, missing = "missing"
    }
    disk-filling = {
      text      = "The disk is more than 80% full. The database stops when it is full."
      namespace = "CWAgent", metric = "disk_used_percent", stat = "Maximum"
      limit     = 80, period = 300, times = 2, missing = "breaching"
    }
    memory-high = {
      text      = "Memory above 90% for 15 minutes. Think about t4g.large."
      namespace = "CWAgent", metric = "mem_used_percent", stat = "Average"
      limit     = 90, period = 300, times = 3, missing = "breaching"
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "server" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  alarm_description   = each.value.text
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = local.on_server
  statistic           = each.value.stat
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = each.value.limit
  period              = each.value.period
  evaluation_periods  = each.value.times
  treat_missing_data  = each.value.missing
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# AWS's own hardware broke: move the server to other hardware (same disk, same address).
resource "aws_cloudwatch_metric_alarm" "recover" {
  alarm_name          = "${local.name}-recover"
  alarm_description   = "AWS hardware problem: the server is moved by itself."
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed_System"
  dimensions          = local.on_server
  statistic           = "Maximum"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  period              = 60
  evaluation_periods  = 2
  alarm_actions       = ["arn:aws:automate:${var.region}:ec2:recover", aws_sns_topic.alerts.arn]
}

# backup.sh reports each good copy, every 6 hours. No report for 8 hours = one was missed.
resource "aws_cloudwatch_metric_alarm" "no_backup" {
  alarm_name          = "${local.name}-no-backup"
  alarm_description   = "No database copy in the last 8 hours. See backup-restore.md."
  namespace           = "Vakta"
  metric_name         = "BackupSucceeded"
  statistic           = "Sum"
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  period              = 3600
  evaluation_periods  = 8
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# ---- the bill ----
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  dynamic "notification" {
    for_each = { ACTUAL = 80, FORECASTED = 100 }
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = notification.key
      subscriber_email_addresses = [var.alert_email]
    }
  }
}

# ---- a copy of the whole disk every day, kept 7 days. A second safety net, for when the database
# copies in S3 or the settings are lost too: backup-restore.md, "Get something back from a disk copy"
data "aws_iam_policy_document" "snapshots_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["dlm.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "snapshots" {
  name               = "${local.name}-snapshots"
  assume_role_policy = data.aws_iam_policy_document.snapshots_trust.json
}

resource "aws_iam_role_policy_attachment" "snapshots" {
  role       = aws_iam_role.snapshots.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSDataLifecycleManagerServiceRole"
}

resource "aws_dlm_lifecycle_policy" "snapshots" {
  description        = "Vakta daily disk copy"
  execution_role_arn = aws_iam_role.snapshots.arn
  state              = "ENABLED"
  policy_details {
    resource_types = ["VOLUME"]
    target_tags    = { Snapshots = local.name }
    schedule {
      name      = "daily"
      copy_tags = true
      create_rule {
        interval      = 24
        interval_unit = "HOURS"
        times         = ["22:00"] # UTC = 03:30 in India, after the database copy
      }
      retain_rule { count = 7 }
    }
  }
}
