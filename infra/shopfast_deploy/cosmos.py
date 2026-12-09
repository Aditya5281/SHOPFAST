"""Cosmos DB for MongoDB (RU, API 7.0): zone redundant, continuous backup, private endpoint only.

Creates the three service databases and their collections WITH indexes, and writes each service's connection string
straight into Key Vault, so no human ever handles the account key.
"""
import logging

from . import keyvault, network

log = logging.getLogger("shopfast")

API = "2024-05-15"

DATABASES = [
    {"name": "shopfast_users", "secret": "mongodb-uri-users"},
    {"name": "shopfast_products", "secret": "mongodb-uri-products"},
    {"name": "shopfast_orders", "secret": "mongodb-uri-orders"},
]

# Cosmos (Mongo API) needs an index on every field used in sort(); createdAt is sorted by the list endpoints.
# Unique indexes can only be created on empty collections, so they are created here, before the app starts.
COLLECTIONS = [
    {"db": "shopfast_users", "name": "users", "indexes": [("email", True)]},
    {"db": "shopfast_products", "name": "products",
     "indexes": [("sku", True), ("name", False), ("category", False), ("createdAt", False)]},
    {"db": "shopfast_orders", "name": "orders", "indexes": [("userId", False), ("createdAt", False)]},
]


def _connection_string(ctx):
    if ctx.arm.dry_run:
        return "mongodb://dry-run:key@account.mongo.cosmos.azure.com:10255/?ssl=true&replicaSet=globaldb&retrywrites=false"
    from azure.mgmt.cosmosdb import CosmosDBManagementClient

    client = CosmosDBManagementClient(ctx.arm.credential, ctx.cfg.subscription_id)
    result = client.database_accounts.list_connection_strings(ctx.cfg.rg, ctx.cfg.cosmos_name)
    return result.connection_strings[0].connection_string


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out

    locations = [{"locationName": c.location, "failoverPriority": 0, "isZoneRedundant": True}]
    if c.cosmos_secondary_location:
        locations.append({"locationName": c.cosmos_secondary_location, "failoverPriority": 1, "isZoneRedundant": False})

    account = c.rid("Microsoft.DocumentDB/databaseAccounts", c.cosmos_name)
    arm.put(account, API, {
        "location": c.location, "tags": c.all_tags, "kind": "MongoDB",
        "properties": {
            "databaseAccountOfferType": "Standard",
            "apiProperties": {"serverVersion": "7.0"},
            "capabilities": [{"name": "EnableMongo"}],
            "consistencyPolicy": {"defaultConsistencyLevel": "Session"},
            "locations": locations,
            "enableAutomaticFailover": True,
            "publicNetworkAccess": "Disabled",
            "networkAclBypass": "None",
            "minimalTlsVersion": "Tls12",
            "backupPolicy": {"type": "Continuous", "continuousModeProperties": {"tier": "Continuous7Days"}},
        },
    })

    for db in DATABASES:
        arm.put(f"{account}/mongodbDatabases/{db['name']}", API, {
            "properties": {
                "resource": {"id": db["name"]},
                "options": {"autoscaleSettings": {"maxThroughput": c.cosmos_max_throughput_per_db}},
            },
        })

    for coll in COLLECTIONS:
        indexes = [{"key": {"keys": ["_id"]}}]
        for field_name, unique in coll["indexes"]:
            idx = {"key": {"keys": [field_name]}}
            if unique:
                idx["options"] = {"unique": True}
            indexes.append(idx)
        arm.put(f"{account}/mongodbDatabases/{coll['db']}/collections/{coll['name']}", API, {
            "properties": {"resource": {"id": coll["name"], "indexes": indexes}},
        })

    network.private_endpoint(ctx, f"pe-cosmos-{c.base}", account, "MongoDB", out["dns_zone_cosmos"])

    # Connection strings -> Key Vault (one per database / service). The database name goes between host and query.
    base_uri = _connection_string(ctx)
    for db in DATABASES:
        keyvault.put_secret(ctx, db["secret"], base_uri.replace("/?", f"/{db['name']}?", 1),
                            content_type="Cosmos DB Mongo connection string")

    arm.diagnostics(account, out["law_id"],
                    [{"category": "MongoRequests"}, {"category": "ControlPlaneRequests"},
                     {"category": "PartitionKeyStatistics"}], ["Requests"])
    out["cosmos_id"] = account
    log.info("cosmos: done")
