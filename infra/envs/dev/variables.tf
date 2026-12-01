variable "environment" {
  description = "Environment name."
  type        = string
  default     = "dev"
}

variable "region" {
  description = "AWS region of the Environment (Open Question 2). It must offer the chosen Bedrock models."
  type        = string
}

variable "github_repository" {
  description = "owner/name of this repository, for tags."
  type        = string
  default     = "yazanateer/hasoub-talent-bridge"
}

variable "public_origin" {
  description = "https:// address of the Public_Origin, for email links and FRONTEND_BASE_URL. The CloudFront address until the edge module provides it (task 3.8)."
  type        = string

  validation {
    condition     = startswith(var.public_origin, "https://") && !endswith(var.public_origin, "/")
    error_message = "public_origin must start with https:// and have no trailing slash."
  }
}

variable "ses_sender" {
  description = "SES_SENDER_ADDRESS (Open Question 5)."
  type        = string
}

variable "ses_verify_domain" {
  description = "Verify the sender's whole domain with Easy DKIM instead of the single address."
  type        = bool
  default     = false
}

variable "bedrock_model_small" {
  description = "BEDROCK_MODEL_SMALL: model or inference profile id for extraction and routing (Open Question 6)."
  type        = string
}

variable "bedrock_model_large" {
  description = "BEDROCK_MODEL_LARGE: model or inference profile id for guidance and Answers (Open Question 6)."
  type        = string
}

variable "bedrock_embedding_model" {
  description = "BEDROCK_EMBEDDING_MODEL: the embedding model id, 1024-dimensional (Open Question 6)."
  type        = string
}

variable "image_tag" {
  description = "Image tag of the first task definitions. Deploys register their own revisions."
  type        = string
  default     = "bootstrap"
}
