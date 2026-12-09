variable "name" {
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

variable "subnet_id" {
  type = string
}

variable "target_resource_id" {
  type = string
}

variable "subresource_name" {
  description = "Private link group id, e.g. vault, registry, MongoDB."
  type        = string
}

variable "dns_zone_id" {
  type = string
}
