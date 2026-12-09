variable "environment" {
  description = "Deployment environment."
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be \"dev\" or \"prod\"."
  }
}

variable "location" {
  description = "Azure region. Must support availability zones."
  type        = string
  default     = "eastus2"
}

variable "workload" {
  description = "Workload name, used in every resource name."
  type        = string
  default     = "shopfast"
}

variable "subscription_id" {
  description = "Target subscription. Leave null to use ARM_SUBSCRIPTION_ID or the az CLI context."
  type        = string
  default     = null
}

variable "aks_admin_group_object_id" {
  description = "Object id of the Entra ID group that administers the AKS cluster."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$", var.aks_admin_group_object_id))
    error_message = "aks_admin_group_object_id must be a GUID."
  }
}

variable "alert_email" {
  description = "Email address that receives alerts."
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "tags" {
  description = "Extra tags applied to every resource."
  type        = map(string)
  default     = {}
}

# ----------------------------------------------------------------------------------------------- network
variable "vnet_address_prefix" {
  type    = string
  default = "10.10.0.0/16"
}

variable "aks_subnet_prefix" {
  type    = string
  default = "10.10.0.0/22"
}

variable "appgw_subnet_prefix" {
  type    = string
  default = "10.10.4.0/24"
}

variable "pe_subnet_prefix" {
  type    = string
  default = "10.10.5.0/24"
}

variable "agents_subnet_prefix" {
  type    = string
  default = "10.10.6.0/24"
}

# ----------------------------------------------------------------------------------------------- monitoring
variable "log_retention_days" {
  type    = number
  default = 90
}

# ----------------------------------------------------------------------------------------------- cosmos
variable "cosmos_max_throughput_per_db" {
  description = "Autoscale max RU/s per database."
  type        = number
  default     = 1000
}

variable "cosmos_secondary_location" {
  description = "Optional paired region for geo-replication (empty = single region)."
  type        = string
  default     = ""
}

# ----------------------------------------------------------------------------------------------- aks
variable "kubernetes_version" {
  description = "Kubernetes version (empty = AKS default GA version)."
  type        = string
  default     = ""
}

variable "kubernetes_namespace" {
  description = "Namespace the Helm chart deploys into (used for workload identity subjects and alert queries)."
  type        = string
  default     = "shopfast"
}

variable "aks_system_vm_size" {
  type    = string
  default = "Standard_D4ds_v5"
}

variable "aks_user_vm_size" {
  type    = string
  default = "Standard_D4ds_v5"
}

variable "aks_user_min_count" {
  type    = number
  default = 3
}

variable "aks_user_max_count" {
  type    = number
  default = 10
}

variable "aks_os_disk_type" {
  description = "Ephemeral needs a VM size whose cache >= 100 GB (e.g. D4ds_v5); use Managed for smaller sizes."
  type        = string
  default     = "Ephemeral"

  validation {
    condition     = contains(["Ephemeral", "Managed"], var.aks_os_disk_type)
    error_message = "aks_os_disk_type must be Ephemeral or Managed."
  }
}

# ----------------------------------------------------------------------------------------------- app gateway
variable "appgw_min_capacity" {
  type    = number
  default = 2
}

variable "appgw_max_capacity" {
  type    = number
  default = 10
}

# ----------------------------------------------------------------------------------------------- build agents
variable "deploy_agents" {
  description = "Create the VNet-joined Azure DevOps agent scale set."
  type        = bool
  default     = true
}

variable "agent_ssh_public_key" {
  description = "SSH public key for the agent VMs (required when deploy_agents = true)."
  type        = string
  default     = ""

  validation {
    condition     = var.agent_ssh_public_key == "" || startswith(var.agent_ssh_public_key, "ssh-")
    error_message = "agent_ssh_public_key must be an SSH public key."
  }
}
