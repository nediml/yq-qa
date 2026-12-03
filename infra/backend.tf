# State lives in Cloudflare R2 (S3-compatible). The account-specific endpoint and the
# R2 token's keys come from the environment:
#   AWS_ENDPOINT_URL_S3=https://<account_id>.r2.cloudflarestorage.com
#   AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
# Runs are serialised by the infra workflow's concurrency group instead of a lock.
terraform {
  backend "s3" {
    bucket = "yq-index-tfstate"
    key    = "yq-index.tfstate"
    region = "auto"

    use_path_style              = true
    skip_credentials_validation = true
    skip_metadata_api_check     = true
    skip_region_validation      = true
    skip_requesting_account_id  = true
    skip_s3_checksum            = true
  }
}
