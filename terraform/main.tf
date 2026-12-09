resource "azurerm_resource_group" "this" {
  name     = local.names.resource_group
  location = var.location
  tags     = local.tags
}

module "network" {
  source = "./modules/network"

  base_name            = local.base
  vnet_name            = local.names.vnet
  location             = var.location
  resource_group_name  = azurerm_resource_group.this.name
  tags                 = local.tags
  vnet_address_prefix  = var.vnet_address_prefix
  aks_subnet_prefix    = var.aks_subnet_prefix
  appgw_subnet_prefix  = var.appgw_subnet_prefix
  pe_subnet_prefix     = var.pe_subnet_prefix
  agents_subnet_prefix = var.agents_subnet_prefix
}

module "monitoring" {
  source = "./modules/monitoring"

  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  resource_group_id   = azurerm_resource_group.this.id
  tags                = local.tags
  law_name            = local.names.law
  amw_name            = local.names.amw
  dce_name            = local.names.dce
  grafana_name        = local.names.grafana
  action_group_name   = local.names.action_group
  alert_email         = var.alert_email
  log_retention_days  = var.log_retention_days
}

module "registry" {
  source = "./modules/registry"

  name                = local.names.acr
  base_name           = local.base
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
  subnet_pe_id        = module.network.subnet_pe_id
  dns_zone_id         = module.network.dns_zone_ids["acr"]
  law_id              = module.monitoring.law_id
}

module "keyvault" {
  source = "./modules/keyvault"

  name                = local.names.key_vault
  base_name           = local.base
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
  tenant_id           = data.azurerm_client_config.current.tenant_id
  subnet_pe_id        = module.network.subnet_pe_id
  dns_zone_id         = module.network.dns_zone_ids["keyvault"]
  law_id              = module.monitoring.law_id
}

module "cosmos" {
  source = "./modules/cosmos"

  name                  = local.names.cosmos
  base_name             = local.base
  location              = var.location
  resource_group_name   = azurerm_resource_group.this.name
  tags                  = local.tags
  secondary_location    = var.cosmos_secondary_location
  max_throughput_per_db = var.cosmos_max_throughput_per_db
  subnet_pe_id          = module.network.subnet_pe_id
  dns_zone_id           = module.network.dns_zone_ids["cosmos"]
  key_vault_id          = module.keyvault.id
  law_id                = module.monitoring.law_id
}

module "appgw" {
  source = "./modules/appgw"

  name                = local.names.appgw
  base_name           = local.base
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
  subnet_id           = module.network.subnet_appgw_id
  min_capacity        = var.appgw_min_capacity
  max_capacity        = var.appgw_max_capacity
  law_id              = module.monitoring.law_id
}

module "aks" {
  source = "./modules/aks"

  name                  = local.names.aks
  location              = var.location
  resource_group_name   = azurerm_resource_group.this.name
  resource_group_id     = azurerm_resource_group.this.id
  tags                  = local.tags
  tenant_id             = data.azurerm_client_config.current.tenant_id
  admin_group_object_id = var.aks_admin_group_object_id
  kubernetes_version    = var.kubernetes_version
  system_vm_size        = var.aks_system_vm_size
  user_vm_size          = var.aks_user_vm_size
  user_min_count        = var.aks_user_min_count
  user_max_count        = var.aks_user_max_count
  os_disk_type          = var.aks_os_disk_type
  subnet_aks_id         = module.network.subnet_aks_id
  subnet_appgw_id       = module.network.subnet_appgw_id
  appgw_id              = module.appgw.id
  acr_id                = module.registry.id
  law_id                = module.monitoring.law_id
  amw_id                = module.monitoring.amw_id
  dce_id                = module.monitoring.dce_id
}

module "identity" {
  source = "./modules/identity"

  name                 = local.names.identity
  location             = var.location
  resource_group_name  = azurerm_resource_group.this.name
  tags                 = local.tags
  oidc_issuer_url      = module.aks.oidc_issuer_url
  kubernetes_namespace = var.kubernetes_namespace
  key_vault_id         = module.keyvault.id
}

module "alerts" {
  source = "./modules/alerts"

  base_name            = local.base
  location             = var.location
  resource_group_name  = azurerm_resource_group.this.name
  tags                 = local.tags
  kubernetes_namespace = var.kubernetes_namespace
  action_group_id      = module.monitoring.action_group_id
  amw_id               = module.monitoring.amw_id
  aks_id               = module.aks.id
  aks_name             = module.aks.name
  cosmos_id            = module.cosmos.id
  appgw_id             = module.appgw.id
}

module "agents" {
  source = "./modules/agents"
  count  = var.deploy_agents ? 1 : 0

  name                  = local.names.vmss
  location              = var.location
  resource_group_name   = azurerm_resource_group.this.name
  tags                  = local.tags
  subnet_id             = module.network.subnet_agents_id
  ssh_public_key        = var.agent_ssh_public_key
  bootstrap_script_path = "${path.root}/scripts/agent-bootstrap.sh"
}
