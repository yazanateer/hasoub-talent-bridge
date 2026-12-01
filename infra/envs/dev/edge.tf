# The Public_Origin (task 3.8): CloudFront for the SPA and /api/*, and the internal
# load balancer that routes /api/{service} to each Service.

module "edge" {
  source = "../../modules/edge"

  environment           = var.environment
  vpc_id                = module.network.vpc_id
  private_subnet_ids    = module.network.private_subnet_ids
  alb_security_group_id = module.network.alb_security_group_id
  service_port          = module.network.service_port
  routes                = { for name, s in local.services : s.public_route => name }

  spa_bucket_name                 = module.storage.spa_bucket_name
  spa_bucket_arn                  = module.storage.spa_bucket_arn
  spa_bucket_regional_domain_name = module.storage.spa_bucket_regional_domain_name
}

locals {
  # Email links, FRONTEND_BASE_URL and the Google redirect start here (6.1, 6.6).
  public_origin = "https://${module.edge.domain_name}"
}
