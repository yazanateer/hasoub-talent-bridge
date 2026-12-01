# The Environment's buckets (design: Cloud implementations, S3ObjectStore; Edge;
# requirement 4.3, NFR 1.1).
#
# Both buckets are private, owner-enforced, encrypted with SSE-S3 and reachable only
# over TLS. Bucket names carry the account ID, since S3 names are global.

data "aws_caller_identity" "current" {}

locals {
  name = "hasoub-${var.environment}"
}

# --- CV bucket: each CV version's Original_File, written by candidate-service. ------

resource "aws_s3_bucket" "cv" {
  bucket = "${local.name}-cvs-${data.aws_caller_identity.current.account_id}"

  tags = {
    Service = "candidate-service"
  }
}

resource "aws_s3_bucket_ownership_controls" "cv" {
  bucket = aws_s3_bucket.cv.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "cv" {
  bucket = aws_s3_bucket.cv.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "cv" {
  bucket = aws_s3_bucket.cv.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# No versioning: a deleted CV must be gone, not kept as an earlier version (NFR 1.5).
resource "aws_s3_bucket_versioning" "cv" {
  bucket = aws_s3_bucket.cv.id

  versioning_configuration {
    status = "Disabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "cv" {
  bucket = aws_s3_bucket.cv.id

  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# No CORS rule: uploads go through candidate-service, and downloads are presigned
# GET links the browser follows (design, task 2.2 note).

resource "aws_s3_bucket_policy" "cv" {
  bucket = aws_s3_bucket.cv.id
  policy = data.aws_iam_policy_document.cv.json

  depends_on = [aws_s3_bucket_public_access_block.cv]
}

data "aws_iam_policy_document" "cv" {
  statement {
    sid     = "TlsOnly"
    effect  = "Deny"
    actions = ["s3:*"]

    resources = [
      aws_s3_bucket.cv.arn,
      "${aws_s3_bucket.cv.arn}/*",
    ]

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

# --- SPA bucket: the built frontend, served only through CloudFront. ---------------
#
# Its bucket policy (TLS only, and read for CloudFront's Origin Access Control) is
# written by the edge module, which knows the distribution; a bucket has one policy.

resource "aws_s3_bucket" "spa" {
  bucket = "${local.name}-spa-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_ownership_controls" "spa" {
  bucket = aws_s3_bucket.spa.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "spa" {
  bucket = aws_s3_bucket.spa.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "spa" {
  bucket = aws_s3_bucket.spa.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "spa" {
  bucket = aws_s3_bucket.spa.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "spa" {
  bucket = aws_s3_bucket.spa.id

  rule {
    id     = "keep-earlier-builds-briefly"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = var.spa_noncurrent_version_days
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  depends_on = [aws_s3_bucket_versioning.spa]
}
