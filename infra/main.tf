locals {
  domain  = "yasirqadhi.info"
  project = "yq-index"
  # Extra domains that only 301 to the main one (path and query kept), so search
  # engines see one site.
  redirect_domains = toset(["yasirqadhi.org", "yasirqadhi.space"])
}

variable "account_id" {
  description = "Cloudflare account id (TF_VAR_account_id)."
  type        = string
}

resource "cloudflare_zone" "site" {
  account = { id = var.account_id }
  name    = local.domain
  type    = "full"
}

resource "cloudflare_zone_setting" "always_use_https" {
  zone_id    = cloudflare_zone.site.id
  setting_id = "always_use_https"
  value      = "on"
}

# The deploy workflow created the project with its first `wrangler pages deploy`;
# deploys keep uploading with Wrangler, OpenTofu owns the project and its domain.
import {
  to = cloudflare_pages_project.site
  id = "${var.account_id}/${local.project}"
}

resource "cloudflare_pages_project" "site" {
  account_id        = var.account_id
  name              = local.project
  production_branch = "main"
}

resource "cloudflare_pages_domain" "apex" {
  account_id   = var.account_id
  project_name = cloudflare_pages_project.site.name
  name         = local.domain
}

resource "cloudflare_dns_record" "apex" {
  zone_id = cloudflare_zone.site.id
  name    = local.domain
  type    = "CNAME"
  content = "${local.project}.pages.dev"
  proxied = true
  ttl     = 1
}

# www only redirects to the apex (rule below); proxied so the rule runs at the edge.
resource "cloudflare_dns_record" "www" {
  zone_id = cloudflare_zone.site.id
  name    = "www.${local.domain}"
  type    = "CNAME"
  content = "${local.project}.pages.dev"
  proxied = true
  ttl     = 1
}

resource "cloudflare_ruleset" "redirects" {
  zone_id = cloudflare_zone.site.id
  name    = "redirects"
  kind    = "zone"
  phase   = "http_request_dynamic_redirect"

  rules = [{
    ref         = "www_to_apex"
    description = "www to apex"
    expression  = "http.host eq \"www.${local.domain}\""
    action      = "redirect"
    action_parameters = {
      from_value = {
        status_code           = 301
        preserve_query_string = true
        target_url = {
          expression = "concat(\"https://${local.domain}\", http.request.uri.path)"
        }
      }
    }
  }]
}

resource "cloudflare_zone" "redirect" {
  for_each = local.redirect_domains
  account  = { id = var.account_id }
  name     = each.key
  type     = "full"
}

# Apex and www of each extra domain. 100:: is the placeholder for "no origin":
# the record is proxied only so the redirect rule below runs at the edge.
resource "cloudflare_dns_record" "redirect" {
  for_each = {
    for p in setproduct(local.redirect_domains, ["", "www."]) : "${p[1]}${p[0]}" => p[0]
  }
  zone_id = cloudflare_zone.redirect[each.value].id
  name    = each.key
  type    = "AAAA"
  content = "100::"
  proxied = true
  ttl     = 1
}

resource "cloudflare_ruleset" "redirect" {
  for_each = local.redirect_domains
  zone_id  = cloudflare_zone.redirect[each.key].id
  name     = "redirects"
  kind     = "zone"
  phase    = "http_request_dynamic_redirect"

  rules = [{
    ref         = "to_main_domain"
    description = "Everything to ${local.domain}"
    expression  = "true"
    action      = "redirect"
    action_parameters = {
      from_value = {
        status_code           = 301
        preserve_query_string = true
        target_url = {
          expression = "concat(\"https://${local.domain}\", http.request.uri.path)"
        }
      }
    }
  }]
}

output "name_servers" {
  description = "Set these as Custom DNS for the domain at Namecheap."
  value       = cloudflare_zone.site.name_servers
}

output "zone_status" {
  value = cloudflare_zone.site.status
}

output "redirect_name_servers" {
  description = "Set these as Custom DNS for each extra domain at Namecheap."
  value       = { for d, z in cloudflare_zone.redirect : d => z.name_servers }
}

output "redirect_zone_status" {
  value = { for d, z in cloudflare_zone.redirect : d => z.status }
}
