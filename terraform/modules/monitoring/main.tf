# Log Analytics, Azure Monitor workspace (managed Prometheus), data collection endpoint, Managed Grafana, action group.

resource "azurerm_log_analytics_workspace" "this" {
  name                          = var.law_name
  location                      = var.location
  resource_group_name           = var.resource_group_name
  sku                           = "PerGB2018"
  retention_in_days             = var.log_retention_days
  allow_resource_only_permissions = true
  tags                          = var.tags
}

resource "azurerm_monitor_workspace" "this" {
  name                = var.amw_name
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

resource "azurerm_monitor_data_collection_endpoint" "this" {
  name                          = var.dce_name
  location                      = var.location
  resource_group_name           = var.resource_group_name
  kind                          = "Linux"
  public_network_access_enabled = true
  tags                          = var.tags
}

resource "azurerm_dashboard_grafana" "this" {
  name                          = var.grafana_name
  location                      = var.location
  resource_group_name           = var.resource_group_name
  grafana_major_version         = 11
  api_key_enabled               = false
  deterministic_outbound_ip_enabled = false
  zone_redundancy_enabled       = true
  public_network_access_enabled = true # Entra ID sign-in only; use a private endpoint if policy requires
  tags                          = var.tags

  identity {
    type = "SystemAssigned"
  }

  azure_monitor_workspace_integrations {
    resource_id = azurerm_monitor_workspace.this.id
  }
}

resource "azurerm_role_assignment" "grafana_reads_amw" {
  scope                            = azurerm_monitor_workspace.this.id
  role_definition_name             = "Monitoring Data Reader"
  principal_id                     = azurerm_dashboard_grafana.this.identity[0].principal_id
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "grafana_reads_rg" {
  scope                            = var.resource_group_id
  role_definition_name             = "Monitoring Reader"
  principal_id                     = azurerm_dashboard_grafana.this.identity[0].principal_id
  skip_service_principal_aad_check = true
}

resource "azurerm_monitor_action_group" "this" {
  name                = var.action_group_name
  resource_group_name = var.resource_group_name
  short_name          = "shopfast"
  enabled             = true
  tags                = var.tags

  email_receiver {
    name                    = "oncall"
    email_address           = var.alert_email
    use_common_alert_schema = true
  }
}
