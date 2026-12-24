# Amazon Linux 2023 for arm64, kept by AWS under this name.
data "aws_ssm_parameter" "ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

resource "aws_instance" "server" {
  ami                    = data.aws_ssm_parameter.ami.value
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.server.id]
  iam_instance_profile   = aws_iam_instance_profile.server.name
  # An address from the first second: the first-boot script downloads Docker before the fixed
  # address below is attached.
  associate_public_ip_address = true
  depends_on                  = [aws_route_table_association.public, aws_vpc_security_group_egress_rule.all]
  disable_api_termination     = true # nobody deletes the server by a wrong click
  monitoring                  = false

  metadata_options {
    http_tokens = "required"
    # 2, not 1: the programs run in containers, one network step further away, and get their S3
    # permission from here.
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.disk_gb
    encrypted             = true
    delete_on_termination = false # the database lives here
    tags                  = { Name = local.name, Snapshots = local.name }
  }

  user_data = templatefile("${path.module}/first-boot.sh.tftpl", {
    log_group = aws_cloudwatch_log_group.server.name
    region    = var.region
  })

  tags = { Name = local.name }

  # A newer system image or first-boot script must not replace a running server.
  lifecycle { ignore_changes = [ami, user_data, associate_public_ip_address] }
}

# The address your DNS names point to. It stays the same if the server is replaced.
resource "aws_eip" "server" {
  domain   = "vpc"
  instance = aws_instance.server.id
  tags     = { Name = local.name }
}

# The one thing GitHub can run on the server. Both inputs are checked against a pattern.
resource "aws_ssm_document" "deploy" {
  name            = "${local.name}-deploy"
  document_type   = "Command"
  document_format = "JSON"
  target_type     = "/AWS::EC2::Instance"
  content = jsonencode({
    schemaVersion = "2.2"
    description   = "Deploy or roll back Vakta"
    parameters = {
      Action = { type = "String", allowedValues = ["deploy", "check", "rollback"] }
      Tag    = { type = "String", default = "", allowedPattern = "^[A-Za-z0-9_.-]{0,128}$" }
    }
    mainSteps = [{
      action = "aws:runShellScript"
      name   = "vakta"
      inputs = {
        timeoutSeconds = "5400"
        runCommand = [
          "#!/bin/bash",
          "set -euo pipefail",
          "export HOME=/root",
          "cd /opt/vakta",
          "action='{{ Action }}' tag='{{ Tag }}'",
          "if [ \"$action\" = rollback ] && [ -z \"$tag\" ]; then tag=\"$(cat state/previous_tag)\"; fi",
          "aws s3 cp --region ${var.region} --only-show-errors \"s3://${local.backup_bucket}/deploy/$tag.tgz\" state/deploy.tgz",
          # Each version has its own folder. The running version's files stay as they are until
          # the new one works (activate_release in scripts/prod/lib.sh).
          "release=/opt/vakta/releases/$tag",
          "mkdir -p \"$release\"",
          "tar -xzf state/deploy.tgz -C \"$release\" --no-same-owner",
          "cd \"$release\"",
          "case \"$action\" in",
          "  deploy) scripts/prod/deploy.sh \"$tag\" ;;",
          "  check) scripts/prod/deploy.sh \"$tag\" --check ;;",
          "  rollback) scripts/prod/rollback.sh \"$tag\" ;;",
          "esac 2>&1",
        ]
      }
    }]
  })
}
