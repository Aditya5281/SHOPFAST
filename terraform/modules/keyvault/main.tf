# Key Vault: RBAC authorization, purge protection, private endpoint only.
#
# The vault has no public data plane, so secrets are written through the ARM control plane (azapi) rather than the
# azurerm_key_vault_secret resource (which talks to the data plane and would fail from outside the VNet).
resource "azurerm_key_vault" "this" {
  name                          = var.name
  location                      = var.location
  resource_group_name           = var.resource_group_name
  tenant_id                     = var.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  soft_delete_retention_days    = 90
  purge_protection_enabled      = true
  public_network_access_enabled = false
  tags                          = var.tags

  network_acls {
    default_action = "Deny"
    bypass         = "AzureServices"
  }
}

module "private_endpoint" {
  source = "../private_endpoint"

  name                = "pe-kv-${var.base_name}"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
  subnet_id           = var.subnet_pe_id
  target_resource_id  = azurerm_key_vault.this.id
  subresource_name    = "vault"
  dns_zone_id         = var.dns_zone_id
}

resource "azurerm_monitor_diagnostic_setting" "this" {
  name                       = "to-law"
  target_resource_id         = azurerm_key_vault.this.id
  log_analytics_workspace_id = var.law_id

  enabled_log {
    category_group = "audit"
  }

  enabled_metric {
    category = "AllMetrics"
  }
}

# ------------------------------------------------------------------------------------------------ app secrets
# Generated once and kept in state; `terraform apply -replace=module.keyvault.random_password.jwt_secret` rotates one.
# (Cosmos connection strings are written by the cosmos module.)
resource "random_password" "jwt_secret" {
  length  = 64
  special = false
}

resource "random_password" "internal_api_key" {
  length  = 48
  special = false
}

resource "random_password" "admin_password" {
  length  = 20
  special = false
}

locals {
  app_secrets = {
    "jwt-secret"       = random_password.jwt_secret.result # services require >= 32 chars
    "internal-api-key" = random_password.internal_api_key.result
    "admin-password"   = "Aa1!${random_password.admin_password.result}" # change it in the app after first login
    "admin-email"      = var.admin_email
  }
  # Static names for for_each (the values above are sensitive and cannot be used as keys).
  app_secret_names = toset(["jwt-secret", "internal-api-key", "admin-password", "admin-email"])
}

resource "azapi_resource" "app_secret" {
  for_each  = local.app_secret_names
  type      = "Microsoft.KeyVault/vaults/secrets@2023-07-01"
  name      = each.value
  parent_id = azurerm_key_vault.this.id

  body = {
    properties = {
      contentType = "text/plain"
    }
  }

  sensitive_body = {
    properties = {
      value = local.app_secrets[each.value]
    }
  }
}
