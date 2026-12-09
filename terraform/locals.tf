data "azurerm_client_config" "current" {}

locals {
  subscription_id = coalesce(var.subscription_id, data.azurerm_client_config.current.subscription_id)
  base            = "${var.workload}-${var.environment}"

  # Same deterministic suffix as the Python tool (infra/shopfast_deploy/config.py), so both produce identical names.
  uniq     = substr(sha1("${local.subscription_id}/${var.workload}/${var.environment}"), 0, 6)
  workload = replace(lower(var.workload), "/[^a-z0-9]/", "")

  tags = merge(var.tags, {
    workload    = var.workload
    environment = var.environment
    managedBy   = "terraform"
  })

  names = {
    resource_group = "rg-${local.base}"
    vnet           = "vnet-${local.base}"
    law            = "log-${local.base}"
    amw            = "amw-${local.base}"
    dce            = "dce-${local.base}"
    grafana        = "amg-${substr(local.base, 0, 19)}"
    action_group   = "ag-${local.base}"
    acr            = "acr${local.workload}${var.environment}${local.uniq}"
    key_vault      = "kv-${substr(local.workload, 0, 8)}-${substr(var.environment, 0, 4)}-${local.uniq}"
    cosmos         = "cosmos-${local.workload}-${var.environment}-${local.uniq}"
    aks            = "aks-${local.base}"
    appgw          = "agw-${local.base}"
    identity       = "id-wl-${local.base}"
    vmss           = "vmss-agents-${local.base}"
  }
}
