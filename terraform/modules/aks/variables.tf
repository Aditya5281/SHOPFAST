variable "name" {
  type = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "resource_group_id" {
  type = string
}

variable "tags" {
  type = map(string)
}

variable "tenant_id" {
  type = string
}

variable "admin_group_object_id" {
  type = string
}

variable "kubernetes_version" {
  type    = string
  default = ""
}

variable "system_vm_size" {
  type = string
}

variable "user_vm_size" {
  type = string
}

variable "user_min_count" {
  type = number
}

variable "user_max_count" {
  type = number
}

variable "os_disk_type" {
  type = string
}

variable "subnet_aks_id" {
  type = string
}

variable "subnet_appgw_id" {
  type = string
}

variable "appgw_id" {
  type = string
}

variable "acr_id" {
  type = string
}

variable "law_id" {
  type = string
}

variable "amw_id" {
  type = string
}

variable "dce_id" {
  type = string
}
