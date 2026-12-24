output "server_ip" {
  description = "Point your three DNS names (A records) at this address."
  value       = aws_eip.server.public_ip
}

output "instance_id" {
  description = "GitHub variable AWS_INSTANCE_ID; also the server to open in Session Manager."
  value       = aws_instance.server.id
}

output "image_registry" {
  description = "IMAGE_REGISTRY in .env.production."
  value       = "${local.account}.dkr.ecr.${var.region}.amazonaws.com"
}

output "data_bucket" {
  description = "S3_BUCKET in .env.production."
  value       = aws_s3_bucket.this["data"].id
}

output "backup_bucket" {
  description = "BACKUP_BUCKET in .env.production, and the GitHub variable AWS_DEPLOY_BUCKET."
  value       = aws_s3_bucket.this["backups"].id
}

output "deploy_role_arn" {
  description = "GitHub variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.deploy.arn
}

output "deploy_document" {
  description = "GitHub variable AWS_DEPLOY_DOCUMENT."
  value       = aws_ssm_document.deploy.name
}
