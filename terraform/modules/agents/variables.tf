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

variable "ssh_public_key" {
  type = string

  validation {
    condition     = startswith(var.ssh_public_key, "ssh-")
    error_message = "ssh_public_key must be an SSH public key."
  }
}

variable "bootstrap_script_path" {
  description = "Shell script run on every VM at provisioning time (installs az, kubectl, helm, trivy...)."
  type        = string
}
