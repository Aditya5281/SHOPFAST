"""Thin, idempotent Azure Resource Manager client built on the Azure SDK.

Every resource is created with a PUT of its ARM JSON body (the same schema as an ARM/Bicep template), through
``ResourceManagementClient.resources.begin_create_or_update_by_id``. PUT is idempotent, so re-running the
deployment converges the environment instead of failing.

``dry_run=True`` never contacts Azure: it records and logs every call so the whole plan can be reviewed offline.
"""
import json
import logging
import threading
import time
import uuid

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError

from .util import ZERO_GUID, last

log = logging.getLogger("shopfast")

ROLES = {
    "acr_pull": "7f951dda-4ed3-4680-a7ca-43fe172d538d",
    "contributor": "b24988ac-6180-42a0-ab88-20f7382dd24c",
    "reader": "acdd72a7-3385-48ef-bd42-f606fba81ae7",
    "network_contributor": "4d97b98b-1d4f-4787-a291-9e0a6edd9a9c",
    "monitoring_metrics_publisher": "3913510d-42f4-4e42-8a64-420c390055eb",
    "monitoring_data_reader": "b0d8363b-8ddd-447d-831f-62ca05bff136",
    "monitoring_reader": "43d0d8ad-25c7-4714-9337-8ba259a9fe05",
    "aks_rbac_cluster_admin": "b1ff04bb-8a4e-4dc4-8eb5-8693973ce19b",
    "key_vault_secrets_user": "4633458b-17de-408a-b874-0445c86b69e6",
}


class Pending:
    """Wraps a long-running operation so callers can start several and wait for all of them."""

    def __init__(self, arm, poller):
        self._arm, self._poller = arm, poller

    def result(self):
        return self._arm._as_dict(self._poller.result())


class Arm:
    def __init__(self, subscription_id, dry_run=False, credential=None):
        self.subscription_id = subscription_id
        self.dry_run = dry_run
        self._credential = credential
        self._client = None
        self._lock = threading.Lock()
        self.calls = []  # (method, resource_id, api_version) - used by dry-run reporting and tests

    # ------------------------------------------------------------------ clients
    @property
    def credential(self):
        if self._credential is None:
            from azure.identity import DefaultAzureCredential

            # Works with `az login`, Azure DevOps AzureCLI@2 (workload identity federation), env vars, managed identity
            self._credential = DefaultAzureCredential()
        return self._credential

    @property
    def client(self):
        with self._lock:
            if self._client is None:
                from azure.mgmt.resource.resources import ResourceManagementClient

                self._client = ResourceManagementClient(self.credential, self.subscription_id)
            return self._client

    def tenant_id(self):
        if self.dry_run:
            return ZERO_GUID
        import base64

        token = self.credential.get_token("https://management.azure.com/.default").token
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))["tid"]

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _as_dict(model):
        return model.as_dict() if hasattr(model, "as_dict") else dict(model)

    def _fake(self, resource_id, body):
        return {
            "id": resource_id,
            "name": last(resource_id),
            "properties": json.loads(json.dumps((body or {}).get("properties", {}))),
            "identity": {"principalId": ZERO_GUID, "tenantId": ZERO_GUID},
        }

    # ------------------------------------------------------------------ operations
    def put(self, resource_id, api_version, body, wait=True):
        """Create or update a resource. Returns its JSON (wait=True) or a Pending (wait=False)."""
        self.calls.append(("PUT", resource_id, api_version))
        payload = json.dumps(body)  # fail fast on non-serialisable bodies (also in dry-run)
        if self.dry_run:
            log.info("[dry-run] PUT %s  (api %s)", resource_id, api_version)
            fake = self._fake(resource_id, body)
            return fake if wait else _Done(fake)
        log.info("PUT %s", resource_id)
        poller = self.client.resources.begin_create_or_update_by_id(
            resource_id, payload.encode("utf-8"), api_version=api_version, content_type="application/json"
        )
        return self._as_dict(poller.result()) if wait else Pending(self, poller)

    def get(self, resource_id, api_version):
        self.calls.append(("GET", resource_id, api_version))
        if self.dry_run:
            log.info("[dry-run] GET %s", resource_id)
            return self._fake(resource_id, {})
        return self._as_dict(self.client.resources.get_by_id(resource_id, api_version=api_version))

    def exists(self, resource_id, api_version):
        if self.dry_run:
            return False
        try:
            self.client.resources.get_by_id(resource_id, api_version=api_version)
            return True
        except ResourceNotFoundError:
            return False

    def ensure_resource_group(self, name, location, tags):
        self.calls.append(("PUT", f"/subscriptions/{self.subscription_id}/resourceGroups/{name}", "rg"))
        if self.dry_run:
            log.info("[dry-run] PUT resource group %s (%s)", name, location)
            return
        log.info("Resource group %s (%s)", name, location)
        self.client.resource_groups.create_or_update(name, {"location": location, "tags": tags})

    def delete_resource_group(self, name):
        self.calls.append(("DELETE", name, "rg"))
        if self.dry_run:
            log.info("[dry-run] DELETE resource group %s", name)
            return
        self.client.resource_groups.begin_delete(name).result()

    def assign_role(self, scope, principal_id, role_key, principal_type="ServicePrincipal"):
        """Idempotent role assignment (deterministic GUID). Retries while a new principal replicates in Entra ID."""
        role_id = ROLES[role_key]
        name = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{scope}|{principal_id}|{role_id}"))
        resource_id = f"{scope}/providers/Microsoft.Authorization/roleAssignments/{name}"
        body = {
            "properties": {
                "roleDefinitionId": f"/subscriptions/{self.subscription_id}/providers/Microsoft.Authorization/roleDefinitions/{role_id}",
                "principalId": principal_id,
                "principalType": principal_type,
            }
        }
        if self.dry_run:
            self.calls.append(("PUT", resource_id, "2022-04-01"))
            log.info("[dry-run] ROLE %s -> %s on %s", role_key, principal_id, scope)
            return
        for attempt in range(1, 9):
            try:
                self.put(resource_id, "2022-04-01", body)
                return
            except HttpResponseError as err:
                code = getattr(getattr(err, "error", None), "code", "") or ""
                if code == "RoleAssignmentExists":
                    return
                if code in ("PrincipalNotFound", "NoRegisteredProviderFound") or "PrincipalNotFound" in str(err):
                    log.info("Principal not replicated yet (attempt %d/8), waiting 15s...", attempt)
                    time.sleep(15)
                    continue
                raise
        raise RuntimeError(f"Could not assign role {role_key} on {scope}")

    def diagnostics(self, resource_id, workspace_id, logs, metrics, name="to-law"):
        """Send a resource's logs/metrics to Log Analytics. logs: list of {'category'|'categoryGroup': ...}."""
        body = {
            "properties": {
                "workspaceId": workspace_id,
                "logs": [{**entry, "enabled": True} for entry in logs],
                "metrics": [{"category": m, "enabled": True} for m in metrics],
            }
        }
        self.put(f"{resource_id}/providers/Microsoft.Insights/diagnosticSettings/{name}", "2021-05-01-preview", body)


class _Done:
    """Already-completed Pending (dry-run)."""

    def __init__(self, value):
        self._value = value

    def result(self):
        return self._value
