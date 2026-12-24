# Two private, encrypted buckets.
#   data:    recordings and uploaded files. The app deletes recordings after each business's
#            retention days; a deleted file can be recovered for 7 more days, then it is gone.
#   backups: database copies every 6 hours (postgres/) and the files of each deploy (deploy/).
locals {
  buckets = { data = local.data_bucket, backups = local.backup_bucket }
}

resource "aws_s3_bucket" "this" {
  for_each = local.buckets
  bucket   = each.value
  # `terraform destroy` must never take customer data with it.
  lifecycle { prevent_destroy = true }
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = aws_s3_bucket.this
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule { object_ownership = "BucketOwnerEnforced" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_versioning" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  versioning_configuration { status = "Enabled" }
}

data "aws_iam_policy_document" "https_only" {
  for_each = aws_s3_bucket.this
  statement {
    sid       = "HttpsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value.arn, "${each.value.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "https_only" {
  for_each   = aws_s3_bucket.this
  bucket     = each.value.id
  policy     = data.aws_iam_policy_document.https_only[each.key].json
  depends_on = [aws_s3_bucket_public_access_block.this]
}

resource "aws_s3_bucket_lifecycle_configuration" "data" {
  bucket     = aws_s3_bucket.this["data"].id
  depends_on = [aws_s3_bucket_versioning.this]
  rule {
    id     = "forget-deleted-files"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration { noncurrent_days = 7 }
    expiration { expired_object_delete_marker = true }
    abort_incomplete_multipart_upload { days_after_initiation = 2 }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "backups" {
  bucket     = aws_s3_bucket.this["backups"].id
  depends_on = [aws_s3_bucket_versioning.this]
  rule {
    id     = "keep-database-copies"
    status = "Enabled"
    filter { prefix = "postgres/" }
    expiration { days = var.backup_days }
    noncurrent_version_expiration { noncurrent_days = var.backup_days }
  }
  # Where two rules fit, S3 follows the one that deletes first.
  rule {
    id     = "keep-6-hour-copies-2-days"
    status = "Enabled"
    filter { prefix = "postgres/6h/" }
    expiration { days = 2 }
    noncurrent_version_expiration { noncurrent_days = 1 }
  }
  rule {
    id     = "keep-deploy-files"
    status = "Enabled"
    filter { prefix = "deploy/" }
    expiration { days = 365 } # how far back a rollback from GitHub can go
    noncurrent_version_expiration { noncurrent_days = 1 }
  }
  rule {
    id     = "clean-up"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload { days_after_initiation = 2 }
  }
}

# ---- program images ----
resource "aws_ecr_repository" "this" {
  for_each             = toset(["api", "worker", "voice-engine", "web"])
  name                 = "vakta-${each.key}"
  image_tag_mutability = "IMMUTABLE" # a version name always means the same program
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 15 versions"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 15 }
      action       = { type = "expire" }
    }]
  })
}
