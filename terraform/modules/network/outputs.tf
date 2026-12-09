# Subnet ids are only released once their NAT / NSG associations exist, so consumers (AKS, agents) never race them.
output "vnet_id" {
  value = azurerm_virtual_network.this.id
}

output "subnet_aks_id" {
  value      = azurerm_subnet.aks.id
  depends_on = [azurerm_subnet_nat_gateway_association.aks, azurerm_nat_gateway_public_ip_association.this]
}

output "subnet_appgw_id" {
  value      = azurerm_subnet.appgw.id
  depends_on = [azurerm_subnet_network_security_group_association.appgw]
}

output "subnet_pe_id" {
  value      = azurerm_subnet.pe.id
  depends_on = [azurerm_subnet_network_security_group_association.pe]
}

output "subnet_agents_id" {
  value      = azurerm_subnet.agents.id
  depends_on = [azurerm_subnet_nat_gateway_association.agents, azurerm_nat_gateway_public_ip_association.this]
}

output "dns_zone_ids" {
  description = "Private DNS zone ids keyed by keyvault | acr | cosmos."
  value       = { for k, z in azurerm_private_dns_zone.this : k => z.id }
  depends_on  = [azurerm_private_dns_zone_virtual_network_link.this]
}

output "nat_public_ip" {
  description = "Fixed outbound IP of the cluster and agents."
  value       = azurerm_public_ip.nat.ip_address
}
