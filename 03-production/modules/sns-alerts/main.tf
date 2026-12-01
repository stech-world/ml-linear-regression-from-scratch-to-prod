# Topic SNS per gli allarmi, con iscrizione email.
# Possono pubblicare: allarmi CloudWatch ed EventBridge dello stesso account.
#
# Dopo il primo `apply` arriva una mail "AWS Notification - Subscription Confirmation":
# finché non si clicca il link di conferma, gli allarmi NON vengono recapitati.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.0"
    }
  }
}

variable "name" {
  type = string
}

variable "email" {
  description = "Indirizzo che riceve gli allarmi."
  type        = string
}

data "aws_caller_identity" "current" {}

resource "aws_sns_topic" "this" {
  name = var.name
}

data "aws_iam_policy_document" "publish" {
  statement {
    sid       = "AllowAwsServicesFromThisAccount"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.this.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com", "events.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }

  statement {
    sid       = "AllowAccountOwner"
    actions   = ["sns:Publish", "sns:Subscribe", "sns:GetTopicAttributes"]
    resources = [aws_sns_topic.this.arn]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }
}

resource "aws_sns_topic_policy" "this" {
  arn    = aws_sns_topic.this.arn
  policy = data.aws_iam_policy_document.publish.json
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.this.arn
  protocol  = "email"
  endpoint  = var.email
}

output "topic_arn" {
  value = aws_sns_topic.this.arn
}
