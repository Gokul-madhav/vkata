variable "region" {
  description = "AWS region. ap-south-1 (Mumbai) keeps the calls close to the callers."
  type        = string
  default     = "ap-south-1"
}

variable "environment" {
  description = "Name used on everything that is made: production or staging."
  type        = string
  default     = "production"
  validation {
    condition     = contains(["production", "staging"], var.environment)
    error_message = "Use production or staging."
  }
}

variable "alert_email" {
  description = "Where alarms and budget warnings are sent. AWS first sends a link to confirm it."
  type        = string
  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "Enter an email address."
  }
}

variable "github_repository" {
  description = "The repository that may deploy, as owner/name."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository)) && !strcontains(var.github_repository, "CHANGE_ME")
    error_message = "Use owner/name, for example my-company/vkata."
  }
}

variable "github_owner_id" {
  description = "GitHub's number for the owner (shown by the ci workflow). Empty only for a repository made before 15 July 2026."
  type        = string
  validation {
    condition     = can(regex("^[0-9]*$", var.github_owner_id))
    error_message = "Only digits, as shown in the summary of the ci workflow."
  }
}

variable "github_repository_id" {
  description = "GitHub's number for the repository (shown by the ci workflow)."
  type        = string
  validation {
    condition     = can(regex("^[0-9]*$", var.github_repository_id)) && (var.github_repository_id == "") == (var.github_owner_id == "")
    error_message = "Only digits, as shown in the summary of the ci workflow. Fill in both numbers."
  }
}

variable "create_github_oidc_provider" {
  description = "An AWS account can have only one GitHub login provider. False = use the existing one."
  type        = bool
  default     = true
}

variable "instance_type" {
  description = "Must be an arm64 type (t4g, m7g, ...). t4g.large doubles the memory."
  type        = string
  default     = "t4g.medium"
}

variable "disk_gb" {
  description = "Size of the server's encrypted disk. It can grow later, never shrink."
  type        = number
  default     = 40
}

variable "monthly_budget_usd" {
  description = "Monthly AWS bill, in US dollars, that triggers warning emails."
  type        = number
  default     = 60
}

variable "backup_days" {
  description = "Days that the daily database copies are kept (the 6-hour ones: 2 days)."
  type        = number
  default     = 14
}
