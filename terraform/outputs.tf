# Values the Azure DevOps variable groups / Helm chart need (same keys as `deploy.py outputs`).
output "resource_group" {
  value = azurerm_resource_group.this.name
}

output "tenant_id" {
  value = data.azurerm_client_config.current.tenant_id
}

output "acr_login_server" {
  value = module.registry.login_server
}

output "key_vault_name" {
  value = module.keyvault.name
}

output "aks_name" {
  value = module.aks.name
}

output "workload_identity_client_id" {
  value = module.identity.client_id
}

output "app_gateway_public_ip" {
  value = module.appgw.public_ip
}

output "nat_outbound_ip" {
  description = "Allow-list this IP on external services that must accept traffic from the cluster."
  value       = module.network.nat_public_ip
}

output "grafana_endpoint" {
  value = module.monitoring.grafana_endpoint
}

output "agent_scale_set" {
  value = one(module.agents[*].scale_set_name)
}
