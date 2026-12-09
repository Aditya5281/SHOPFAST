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

variable "secondary_location" {
  description = "Optional paired region for geo-replication (empty = single region)."
  type        = string
  default     = ""
}

variable "max_throughput_per_db" {
  description = "Autoscale max RU/s per database."
  type        = number
}

variable "subnet_pe_id" {
  type = string
}

variable "dns_zone_id" {
  type = string
}

variable "key_vault_id" {
  type = string
}

variable "law_id" {
  type = string
}
