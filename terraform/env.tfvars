# Single variable file for one environment. Usage:
#   terraform plan -var-file=env.tfvars
# For another environment copy this file (e.g. prod.tfvars) and change the values, or use the files in environments/.
#
# NOT set here (secret / tenant-specific) - the pipeline passes them as TF_VAR_* from the "shopfast-terraform" variable group:
#   aks_admin_group_object_id   (TF_VAR_aks_admin_group_object_id)
#   agent_ssh_public_key        (TF_VAR_agent_ssh_public_key)

# ---------------------------------------------------------------------------------------------- general
environment     = "dev"     # dev | prod
location        = "eastus2" # must support availability zones
workload        = "shopfast"
subscription_id = null # null = ARM_SUBSCRIPTION_ID / az CLI context (set by the pipeline)
alert_email     = "dev-alerts@example.com"

tags = {
  owner       = "platform-team"
  cost-center = "shopfast"
}

# ---------------------------------------------------------------------------------------------- network
vnet_address_prefix  = "10.10.0.0/16"
aks_subnet_prefix    = "10.10.0.0/22"
appgw_subnet_prefix  = "10.10.4.0/24"
pe_subnet_prefix     = "10.10.5.0/24"
agents_subnet_prefix = "10.10.6.0/24"

# ---------------------------------------------------------------------------------------------- monitoring
log_retention_days = 30

# ---------------------------------------------------------------------------------------------- cosmos
cosmos_max_throughput_per_db = 1000
cosmos_secondary_location    = "" # e.g. "centralus" for geo-replication; empty = single region

# ---------------------------------------------------------------------------------------------- aks
kubernetes_version   = "" # empty = AKS default GA version
kubernetes_namespace = "shopfast"

aks_system_vm_size = "Standard_D2ds_v5"
aks_user_vm_size   = "Standard_D2ds_v5"
aks_user_min_count = 2
aks_user_max_count = 4
aks_os_disk_type   = "Managed" # "Ephemeral" only with sizes whose cache >= 100 GB (e.g. Standard_D4ds_v5)

# ---------------------------------------------------------------------------------------------- app gateway
appgw_min_capacity = 1
appgw_max_capacity = 3

# ---------------------------------------------------------------------------------------------- build agents
deploy_agents = true # VNet-joined Azure DevOps agent scale set (needs agent_ssh_public_key)
