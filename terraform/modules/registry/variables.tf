variable "name" {
  type = string
}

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

variable "subnet_pe_id" {
  type = string
}

variable "dns_zone_id" {
  type = string
}

variable "law_id" {
  type = string
}
