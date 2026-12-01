# The role GitHub Actions assumes through OIDC (requirement 1.7): no long-lived AWS key
# exists anywhere. Only this repository's `main` branch and its `dev` environment (which
# carries the manual approval) can assume it; a pull request, another branch, a fork or
# another repository cannot. A pull request's plan uses the separate, read-only plan
# role at the end of this file.

locals {
  github_oidc_url = "https://token.actions.githubusercontent.com"
  github_oidc_arn = (
    var.create_github_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
    : data.aws_iam_openid_connect_provider.github[0].arn
  )
  deploy_role_name = "hasoub-${var.environment}-github-deploy"
  plan_role_name   = "hasoub-${var.environment}-github-plan"
  account_arn      = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}"
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 1 : 0

  url            = local.github_oidc_url
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1

  url = local.github_oidc_url
}

data "aws_iam_policy_document" "github_trust" {
  statement {
    sid     = "GitHubMainAndDevEnvironmentOnly"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:${var.github_repository}:ref:refs/heads/${var.github_branch}",
        "repo:${var.github_repository}:environment:${var.github_environment}",
      ]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name                 = local.deploy_role_name
  description          = "Assumed by ${var.github_repository} (${var.github_branch}, environment ${var.github_environment}) to plan, apply and deploy"
  assume_role_policy   = data.aws_iam_policy_document.github_trust.json
  max_session_duration = 3600
}

# What the pipeline may do: read and lock the state, and manage the services the
# Environment is built from (design "Infrastructure_Code layout"). IAM is limited to
# roles and policies named hasoub-*; the role cannot create IAM users or access keys,
# cannot change itself, and cannot remove the state bucket or its key.
data "aws_iam_policy_document" "github_deploy" {
  statement {
    sid       = "StateBucket"
    actions   = ["s3:ListBucket", "s3:GetBucketVersioning"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    sid       = "StateObjectsAndLocks"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/*"]
  }

  statement {
    sid       = "StateKey"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey", "kms:DescribeKey"]
    resources = [aws_kms_key.state.arn]
  }

  statement {
    sid = "EnvironmentServices"
    actions = [
      "acm:*",
      "application-autoscaling:*",
      "bedrock:Get*",
      "bedrock:List*",
      "budgets:*",
      "cloudfront:*",
      "cloudwatch:*",
      "cognito-idp:*",
      "ec2:*",
      "ecr:*",
      "ecs:*",
      "elasticloadbalancing:*",
      "events:*",
      "kms:*",
      "logs:*",
      "rds:*",
      "route53:*",
      "s3:*",
      "scheduler:*",
      "servicediscovery:*",
      "ses:*",
      "sns:*",
      "sqs:*",
      "ssm:*",
      "sts:GetCallerIdentity",
    ]
    resources = ["*"]
  }

  statement {
    sid     = "EnvironmentRolesAndPolicies"
    actions = ["iam:*"]
    resources = [
      "${local.account_arn}:role/hasoub-*",
      "${local.account_arn}:policy/hasoub-*",
    ]
  }

  statement {
    sid       = "ReadIamAndServiceLinkedRoles"
    actions   = ["iam:Get*", "iam:List*", "iam:CreateServiceLinkedRole"]
    resources = ["*"]
  }

  statement {
    sid       = "NeverChangeItself"
    effect    = "Deny"
    actions   = ["iam:*"]
    resources = [aws_iam_role.github_deploy.arn]
  }

  statement {
    sid    = "NeverRemoveTheState"
    effect = "Deny"
    actions = [
      "s3:DeleteBucket",
      "s3:DeleteBucketPolicy",
      "s3:PutBucketPolicy",
      "s3:PutBucketVersioning",
      "s3:PutEncryptionConfiguration",
      "s3:PutLifecycleConfiguration",
    ]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    sid       = "NeverRemoveTheStateKey"
    effect    = "Deny"
    actions   = ["kms:ScheduleKeyDeletion", "kms:DisableKey", "kms:PutKeyPolicy"]
    resources = [aws_kms_key.state.arn]
  }
}

resource "aws_iam_role_policy" "github_deploy" {
  name   = "hasoub-${var.environment}-github-deploy"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy.json
}

# The role a pull request's plan assumes (requirement 1.2; design "Pipeline"). A pull
# request cannot assume the deploy role above, and a plan on a pull request must not
# need it: this role can read the state and make the lookups of AWS-owned names that the
# plan's data sources make (availability zones, CloudFront's managed policies), and
# nothing else. It cannot read the Environment's resources or parameters, so a pull
# request's author cannot read a secret through it. Drift is reported by the plans that
# run on `main` and weekly, with the deploy role. Add a statement here when a module gains
# a data source that reads from AWS.
data "aws_iam_policy_document" "github_plan_trust" {
  statement {
    sid     = "GitHubPullRequestsOfThisRepositoryOnly"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repository}:pull_request"]
    }
  }
}

resource "aws_iam_role" "github_plan" {
  name                 = local.plan_role_name
  description          = "Assumed by pull requests of ${var.github_repository} to plan without refreshing: reads the state and nothing else"
  assume_role_policy   = data.aws_iam_policy_document.github_plan_trust.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "github_plan" {
  statement {
    sid       = "StateBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    sid       = "StateObjects"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.state.arn}/envs/*"]
  }

  statement {
    sid       = "StateKey"
    actions   = ["kms:Decrypt", "kms:DescribeKey"]
    resources = [aws_kms_key.state.arn]
  }

  statement {
    sid       = "AvailabilityZonesLookup"
    actions   = ["ec2:DescribeAvailabilityZones"]
    resources = ["*"]
  }

  # modules/edge looks CloudFront's managed cache, origin request and response headers
  # policies up by name.
  statement {
    sid = "CloudFrontManagedPolicyLookups"
    actions = [
      "cloudfront:GetCachePolicy",
      "cloudfront:GetOriginRequestPolicy",
      "cloudfront:GetResponseHeadersPolicy",
      "cloudfront:ListCachePolicies",
      "cloudfront:ListOriginRequestPolicies",
      "cloudfront:ListResponseHeadersPolicies",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_plan" {
  name   = "hasoub-${var.environment}-github-plan"
  role   = aws_iam_role.github_plan.id
  policy = data.aws_iam_policy_document.github_plan.json
}
