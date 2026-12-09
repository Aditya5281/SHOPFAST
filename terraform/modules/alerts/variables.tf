variable "base_name" {
  type = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "tags" {
  type = map(string)
}

variable "kubernetes_namespace" {
  type = string
}

variable "action_group_id" {
  type = string
}

variable "amw_id" {
  type = string
}

variable "aks_id" {
  type = string
}

variable "aks_name" {
  type = string
}

variable "cosmos_id" {
  type = string
}

variable "appgw_id" {
  type = string
}
