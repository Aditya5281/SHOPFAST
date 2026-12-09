output "law_id" {
  value = azurerm_log_analytics_workspace.this.id
}

output "amw_id" {
  value = azurerm_monitor_workspace.this.id
}

output "dce_id" {
  value = azurerm_monitor_data_collection_endpoint.this.id
}

output "action_group_id" {
  value = azurerm_monitor_action_group.this.id
}

output "grafana_endpoint" {
  value = azurerm_dashboard_grafana.this.endpoint
}
