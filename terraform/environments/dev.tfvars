# Development: smaller footprint. Pass tenant-specific values as environment variables:
#   export TF_VAR_aks_admin_group_object_id=<Entra group object id>
#   export TF_VAR_agent_ssh_public_key="$(cat ~/.ssh/id_ed25519.pub)"
environment = "dev"
location    = "eastus2"
alert_email = "dev-alerts@example.com"

aks_system_vm_size = "Standard_D2ds_v5"
aks_user_vm_size   = "Standard_D2ds_v5"
aks_user_min_count = 2
aks_user_max_count = 4
aks_os_disk_type   = "Managed" # D2ds_v5 cache is too small for a 100 GB ephemeral OS disk

cosmos_max_throughput_per_db = 1000

appgw_min_capacity = 1
appgw_max_capacity = 3

deploy_agents = true
