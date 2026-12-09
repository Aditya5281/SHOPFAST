# Production. Secrets / tenant-specific values are NOT stored here; pass them as environment variables:
#   export TF_VAR_aks_admin_group_object_id=<Entra group object id>
#   export TF_VAR_agent_ssh_public_key="$(cat ~/.ssh/id_ed25519.pub)"
environment = "prod"
location    = "eastus2"
alert_email = "oncall@example.com"

aks_system_vm_size = "Standard_D4ds_v5"
aks_user_vm_size   = "Standard_D4ds_v5"
aks_user_min_count = 3
aks_user_max_count = 10

cosmos_max_throughput_per_db = 4000
cosmos_secondary_location    = ""

appgw_min_capacity = 2
appgw_max_capacity = 10

deploy_agents = true
