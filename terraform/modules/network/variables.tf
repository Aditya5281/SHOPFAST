variable "base_name" {
  type = string
}

variable "vnet_name" {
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

variable "vnet_address_prefix" {
  type = string
}

variable "aks_subnet_prefix" {
  type = string
}

variable "appgw_subnet_prefix" {
  type = string
}

variable "pe_subnet_prefix" {
  type = string
}

variable "agents_subnet_prefix" {
  type = string
}
