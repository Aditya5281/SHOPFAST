output "id" {
  value = azurerm_key_vault.this.id
}

output "name" {
  value = azurerm_key_vault.this.name
}

output "app_secret_names" {
  value = sort(tolist(local.app_secret_names))
}
