# Cosmos DB for MongoDB (RU, API 7.0): zone redundant, continuous backup, private endpoint only.
#
# Creates the three service databases and their collections WITH indexes, and writes each service's connection
# string straight into Key Vault (via ARM), so no human ever handles the account key.

locals {
  databases = {
    shopfast_users    = "mongodb-uri-users"
    shopfast_products = "mongodb-uri-products"
    shopfast_orders   = "mongodb-uri-orders"
  }

  # Cosmos (Mongo API) needs an index on every field used in sort(); createdAt is sorted by the list endpoints.
  # Unique indexes can only be created on empty collections, so they are created here, before the app starts.
  collections = {
    users = {
      db      = "shopfast_users"
      indexes = [{ field = "email", unique = true }]
    }
    products = {
      db = "shopfast_products"
      indexes = [
        { field = "sku", unique = true },
        { field = "name", unique = false },
        { field = "category", unique = false },
        { field = "createdAt", unique = false },
      ]
    }
    orders = {
      db = "shopfast_orders"
      indexes = [
        { field = "userId", unique = false },
        { field = "createdAt", unique = false },
      ]
    }
  }
}

resource "azurerm_cosmosdb_account" "this" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group_name
  offer_type          = "Standard"
  kind                = "MongoDB"
  mongo_server_version = "7.0"
  tags                = var.tags

  capabilities {
    name = "EnableMongo"
  }

  consistency_policy {
    consistency_level = "Session"
  }

  geo_location {
    location          = var.location
    failover_priority = 0
    zone_redundant    = true
  }

  dynamic "geo_location" {
    for_each = var.secondary_location != "" ? [var.secondary_location] : []
    content {
      location          = geo_location.value
      failover_priority = 1
      zone_redundant    = false
    }
  }

  automatic_failover_enabled            = true
  public_network_access_enabled         = false
  network_acl_bypass_for_azure_services = false
  minimal_tls_version                   = "Tls12"

  backup {
    type = "Continuous"
    tier = "Continuous7Days"
  }
}

resource "azurerm_cosmosdb_mongo_database" "this" {
  for_each            = local.databases
  name                = each.key
  resource_group_name = var.resource_group_name
  account_name        = azurerm_cosmosdb_account.this.name

  autoscale_settings {
    max_throughput = var.max_throughput_per_db
  }
}

resource "azurerm_cosmosdb_mongo_collection" "this" {
  for_each            = local.collections
  name                = each.key
  resource_group_name = var.resource_group_name
  account_name        = azurerm_cosmosdb_account.this.name
  database_name       = azurerm_cosmosdb_mongo_database.this[each.value.db].name
  shard_key           = "_id"

  index {
    keys   = ["_id"]
    unique = true
  }

  dynamic "index" {
    for_each = each.value.indexes
    content {
      keys   = [index.value.field]
      unique = index.value.unique
    }
  }
}

module "private_endpoint" {
  source = "../private_endpoint"

  name                = "pe-cosmos-${var.base_name}"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
  subnet_id           = var.subnet_pe_id
  target_resource_id  = azurerm_cosmosdb_account.this.id
  subresource_name    = "MongoDB"
  dns_zone_id         = var.dns_zone_id
}

# Connection strings -> Key Vault (one per database / service). The database name goes between host and query.
resource "azapi_resource" "connection_string" {
  for_each  = local.databases
  type      = "Microsoft.KeyVault/vaults/secrets@2023-07-01"
  name      = each.value
  parent_id = var.key_vault_id

  body = {
    properties = {
      contentType = "Cosmos DB Mongo connection string"
    }
  }

  sensitive_body = {
    properties = {
      value = replace(azurerm_cosmosdb_account.this.primary_mongodb_connection_string, "/?", "/${each.key}?")
    }
  }
}

resource "azurerm_monitor_diagnostic_setting" "this" {
  name                       = "to-law"
  target_resource_id         = azurerm_cosmosdb_account.this.id
  log_analytics_workspace_id = var.law_id

  enabled_log {
    category = "MongoRequests"
  }

  enabled_log {
    category = "ControlPlaneRequests"
  }

  enabled_log {
    category = "PartitionKeyStatistics"
  }

  enabled_metric {
    category = "Requests"
  }
}
