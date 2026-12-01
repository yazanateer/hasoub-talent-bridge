# The five Services and two Workers (task 3.7; design: Service runtime, Data Models).
#
# Every Switch takes its cloud value. Services reach each other at their Cloud Map
# names (requirement 6.4), so ai-matching reads jobs and AI-usable notes over HTTP
# inside the Environment. Each task reads only its own SSM parameters, and its task
# role allows only the calls its code makes (5.2, 5.7).

locals {
  namespace = module.network.namespace_name
  port      = module.network.service_port

  base_url = {
    for name in ["identity", "candidate", "job", "application", "ai-matching"] :
    name => "http://${name}.${local.namespace}:${local.port}"
  }

  # Settings every Service shares.
  common = {
    APP_ENV               = "aws-dev"
    CLOUD_REGION          = var.region
    EMAIL_SENDER          = "ses"
    SES_SENDER_ADDRESS    = module.email.sender_address
    SES_CONFIGURATION_SET = module.email.configuration_set_name
    EMAIL_LINK_BASE_URL   = local.public_origin
  }

  queue_max_attempts = tostring(module.queues.max_receive_count)

  environment = {
    identity = merge(local.common, {
      AUTH_PROVIDER        = "cognito"
      COGNITO_USER_POOL_ID = module.identity.user_pool_id
      COGNITO_CLIENT_ID    = module.identity.client_id
      TOKEN_NOTIFIER       = "email"
    })

    candidate = merge(local.common, {
      IDENTITY_SERVICE_BASE_URL      = local.base_url["identity"]
      AI_MATCHING_SERVICE_BASE_URL   = local.base_url["ai-matching"]
      APPLICATION_SERVICE_BASE_URL   = local.base_url["application"]
      OBJECT_STORE_KIND              = "s3"
      OBJECT_STORE_BUCKET            = module.storage.cv_bucket_name
      REMINDER_TRIGGER               = "scheduled"
      NOTIFIER                       = "email"
      CANDIDATE_ACTIVITY_SOURCE_KIND = "http"
      FRONTEND_BASE_URL              = local.public_origin
      SCHEDULING_ORGANIZER_EMAIL     = module.email.sender_address
    })

    job = merge(local.common, {
      IDENTITY_SERVICE_BASE_URL         = local.base_url["identity"]
      CANDIDATE_SERVICE_BASE_URL        = local.base_url["candidate"]
      APPLICATION_SERVICE_BASE_URL      = local.base_url["application"]
      REFERRAL_COUNT_SOURCE_KIND        = "http"
      JOB_APPLICATION_COUNT_SOURCE_KIND = "http"
      EXPIRY_SWEEP_TRIGGER              = "scheduled"
      THREAD_NOTIFIER                   = "email"
      FRONTEND_BASE_URL                 = local.public_origin

      # X-Forwarded-For arrives as "viewer, CloudFront": the viewer is two hops back.
      PUBLIC_JOBS_TRUSTED_PROXY_HOPS = "2"
    })

    application = merge(local.common, {
      IDENTITY_SERVICE_BASE_URL  = local.base_url["identity"]
      JOB_SERVICE_BASE_URL       = local.base_url["job"]
      CANDIDATE_SERVICE_BASE_URL = local.base_url["candidate"]
      SWEEP_TRIGGER              = "scheduled"
      QUEUE_KIND                 = "sqs"
      QUEUE_URL                  = module.queues.queue_urls["application"]
      QUEUE_MAX_ATTEMPTS         = local.queue_max_attempts
      NOTIFIER                   = "email"
    })

    ai-matching = merge(local.common, {
      CANDIDATE_SERVICE_BASE_URL   = local.base_url["candidate"]
      IDENTITY_SERVICE_BASE_URL    = local.base_url["identity"]
      JOB_SERVICE_BASE_URL         = local.base_url["job"]
      APPLICATION_SERVICE_BASE_URL = local.base_url["application"]
      QUEUE_KIND                   = "sqs"
      QUEUE_URL                    = module.queues.queue_urls["ai-matching-parse"]
      MATCH_QUEUE_URL              = module.queues.queue_urls["ai-matching-match"]
      QUEUE_MAX_ATTEMPTS           = local.queue_max_attempts
      MODEL_CLIENT_KIND            = "bedrock"
      BEDROCK_MODEL_SMALL          = var.bedrock_model_small
      BEDROCK_MODEL_LARGE          = var.bedrock_model_large
      EMBEDDING_CLIENT_KIND        = "bedrock"
      BEDROCK_EMBEDDING_MODEL      = var.bedrock_embedding_model
      JOB_SOURCE_KIND              = "http"
      NOTES_SOURCE_KIND            = "http"
    })
  }

  # --- Task role permissions (5.7) ---------------------------------------------------

  send_email = {
    sid       = "SendEmail"
    actions   = ["ses:SendEmail", "ses:SendRawEmail"]
    resources = [module.email.identity_arn, module.email.configuration_set_arn]
  }

  # A model id may be a cross-region inference profile ("eu.anthropic..."): allow the
  # profile in this account and the model it routes to in any region.
  bedrock_models = [var.bedrock_model_small, var.bedrock_model_large, var.bedrock_embedding_model]
  invoke_models = {
    sid     = "InvokeChosenModels"
    actions = ["bedrock:InvokeModel"]
    resources = concat(
      [for m in local.bedrock_models : "arn:${data.aws_partition.current.partition}:bedrock:*::foundation-model/${replace(m, "/^(us|eu|apac|global)\\./", "")}"],
      [for m in local.bedrock_models : "arn:${data.aws_partition.current.partition}:bedrock:${var.region}:${data.aws_caller_identity.current.account_id}:inference-profile/${m}"],
    )
  }

  send_application_queue = {
    sid       = "SendToOwnQueue"
    actions   = ["sqs:SendMessage"]
    resources = [module.queues.queue_arns["application"]]
  }

  send_ai_queues = {
    sid       = "SendToOwnQueues"
    actions   = ["sqs:SendMessage"]
    resources = [module.queues.queue_arns["ai-matching-parse"], module.queues.queue_arns["ai-matching-match"]]
  }

  # What a Worker adds to its Service's permissions: consuming the Service's queues.
  consume = {
    application = {
      sid       = "ConsumeOwnQueue"
      actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"]
      resources = [module.queues.queue_arns["application"]]
    }
    ai-matching = {
      sid       = "ConsumeOwnQueues"
      actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"]
      resources = [module.queues.queue_arns["ai-matching-parse"], module.queues.queue_arns["ai-matching-match"]]
    }
  }

  iam_statements = {
    identity = [
      local.send_email,
      {
        sid       = "ManageOwnPoolUsers"
        actions   = ["cognito-idp:AdminCreateUser", "cognito-idp:AdminAddUserToGroup", "cognito-idp:AdminSetUserPassword", "cognito-idp:AdminInitiateAuth", "cognito-idp:AdminDeleteUser"]
        resources = [module.identity.user_pool_arn]
      },
    ]
    candidate = [
      local.send_email,
      {
        sid       = "OwnCvObjects"
        actions   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"]
        resources = ["${module.storage.cv_bucket_arn}/*"]
      },
    ]
    job         = [local.send_email]
    application = [local.send_email, local.send_application_queue]
    ai-matching = [local.send_email, local.send_ai_queues, local.invoke_models]
  }

  # --- The ECS services ---------------------------------------------------------------

  services = {
    identity = {
      service      = "identity-service"
      public_route = "identity"
      cpu          = 256
      memory       = 512
    }
    candidate = {
      service      = "candidate-service"
      public_route = "candidates"
      cpu          = 256
      memory       = 512
    }
    job = {
      service      = "job-service"
      public_route = "jobs"
      cpu          = 256
      memory       = 512
    }
    application = {
      service      = "application-service"
      public_route = "applications"
      cpu          = 256
      memory       = 512
    }
    ai-matching = {
      service      = "ai-matching-service"
      public_route = "ai"
      cpu          = 512
      memory       = 1024
    }
  }

  # Workers run their Service's image with `python -m app.worker` (design 2.3, 2.4).
  workers = {
    application-worker = {
      of     = "application"
      cpu    = 256
      memory = 512
    }
    ai-matching-worker = {
      of     = "ai-matching"
      cpu    = 512
      memory = 1024
    }
  }
}

# tflint cannot evaluate each.value in a for_each module call, so its tag check (see
# .tflint-tags.hcl) cannot read the tags these resources get from the provider's
# default_tags. They get them like every other resource; terraform test checks their
# Service tag.
module "service" {
  source   = "../../modules/service"
  for_each = local.services

  environment = var.environment
  name        = each.key
  service     = each.value.service # tflint-ignore: aws_resource_missing_tags
  cluster_arn = aws_ecs_cluster.this.arn
  image_tag   = var.image_tag
  cpu         = each.value.cpu
  memory      = each.value.memory
  port        = local.port

  environment_variables = local.environment[each.key]
  secrets               = module.secrets.service_secrets[each.key]
  secrets_kms_key_arn   = module.secrets.kms_key_arn
  iam_statements        = local.iam_statements[each.key]

  subnet_ids        = module.network.public_subnet_ids
  security_group_id = module.network.task_security_group_id
  namespace_id      = module.network.namespace_id
  target_group_arn  = module.edge.target_group_arns[each.value.public_route]

  register_in_namespace = true
}

# tflint cannot evaluate each.value in a for_each module call, so its tag check (see
# .tflint-tags.hcl) cannot read the tags these resources get from the provider's
# default_tags. They get them like every other resource; terraform test checks their
# Service tag.
module "worker" {
  source   = "../../modules/service"
  for_each = local.workers

  environment       = var.environment
  name              = each.key
  service           = local.services[each.value.of].service # tflint-ignore: aws_resource_missing_tags
  cluster_arn       = aws_ecs_cluster.this.arn
  create_repository = false
  repository_url    = module.service[each.value.of].repository_url
  repository_arn    = module.service[each.value.of].repository_arn
  image_tag         = var.image_tag
  command           = ["python", "-m", "app.worker"]
  cpu               = each.value.cpu
  memory            = each.value.memory

  environment_variables = local.environment[each.value.of]
  secrets               = module.secrets.service_secrets[each.value.of]
  secrets_kms_key_arn   = module.secrets.kms_key_arn
  iam_statements        = concat(local.iam_statements[each.value.of], [local.consume[each.value.of]])

  subnet_ids        = module.network.public_subnet_ids
  security_group_id = module.network.task_security_group_id
}
