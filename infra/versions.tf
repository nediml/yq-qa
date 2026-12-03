# OpenTofu, not Terraform: the state is encrypted client-side and committed to the
# repo as infra/terraform.tfstate (no backend block = local state). The passphrase
# comes from TF_VAR_state_passphrase (repo secret TOFU_STATE_PASSPHRASE); without it
# the state can't be read, and `enforced` stops tofu from ever writing it in plaintext.
terraform {
  required_version = "~> 1.13"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.29"
    }
  }

  encryption {
    key_provider "pbkdf2" "state" {
      passphrase = var.state_passphrase
    }
    method "aes_gcm" "state" {
      keys = key_provider.pbkdf2.state
    }
    state {
      method   = method.aes_gcm.state
      enforced = true
    }
    plan {
      method   = method.aes_gcm.state
      enforced = true
    }
  }
}

variable "state_passphrase" {
  description = "State encryption passphrase (TF_VAR_state_passphrase)."
  type        = string
  sensitive   = true
}

# Reads CLOUDFLARE_API_TOKEN from the environment.
provider "cloudflare" {}
