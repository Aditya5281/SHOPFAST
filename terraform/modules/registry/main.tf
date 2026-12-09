# Premium Azure Container Registry: private endpoint only, zone redundant, no admin user.
resource "azurerm_container_registry" "this" {
  name                          = var.name
  location                      = var.location
  resource_group_name           = var.resource_group_name
  sku                           = "Premium"
  admin_enabled                 = false
  public_network_access_enabled = false
  network_rule_bypass_option    = "AzureServices" # lets ACR Tasks (az acr build) and Defender reach the registry
  zone_redundancy_enabled       = true
  retention_policy_in_days      = 30
  tags                          = var.tags
}

module "private_endpoint" {
  source = "../private_endpoint"

  name                = "pe-acr-${var.base_name}"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
  subnet_id           = var.subnet_pe_id
  target_resource_id  = azurerm_container_registry.this.id
  subresource_name    = "registry"
  dns_zone_id         = var.dns_zone_id
}

resource "azurerm_monitor_diagnostic_setting" "this" {
  name                       = "to-law"
  target_resource_id         = azurerm_container_registry.this.id
  log_analytics_workspace_id = var.law_id

  enabled_log {
    category_group = "allLogs"
  }

  enabled_metric {
    category = "AllMetrics"
  }
}
