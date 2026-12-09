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

variable "law_name" {
  type = string
}

variable "amw_name" {
  type = string
}

variable "dce_name" {
  type = string
}

variable "grafana_name" {
  type = string
}

variable "action_group_name" {
  type = string
}

variable "alert_email" {
  type = string
}

variable "log_retention_days" {
  type = number
}
