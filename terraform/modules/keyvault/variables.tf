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

variable "tenant_id" {
  type = string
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

variable "admin_email" {
  description = "Seeded application admin account (changed after first login)."
  type        = string
  default     = "admin@shopfast.local"
}
