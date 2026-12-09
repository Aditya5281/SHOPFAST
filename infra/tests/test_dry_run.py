"""Offline tests: run the whole infra plan in dry-run mode (no Azure calls) and check what it would create."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shopfast_deploy import orchestrator  # noqa: E402
from shopfast_deploy.arm import Arm  # noqa: E402
from shopfast_deploy.config import Config  # noqa: E402
from shopfast_deploy.context import Context  # noqa: E402

GROUP = "11111111-2222-3333-4444-555555555555"
SSH = "ssh-ed25519 AAAAC3Nza test@example"


def make_ctx(**over):
    cfg = Config.load(None, {"subscription_id": "00000000-0000-0000-0000-000000000001",
                             "aks_admin_group_object_id": GROUP, "alert_email": "a@b.co",
                             "agent_ssh_public_key": SSH, **over})
    cfg.validate()
    return Context(cfg=cfg, arm=Arm(cfg.subscription_id, dry_run=True))


class DryRunPlan(unittest.TestCase):
    def test_full_plan_creates_expected_resource_types(self):
        ctx = make_ctx()
        orchestrator.run_infra(ctx)
        puts = [rid for method, rid, _ in ctx.arm.calls if method == "PUT"]
        text = "\n".join(puts)
        for needle in ("virtualNetworks/", "natGateways/", "privateEndpoints/", "privateDnsZones/",
                       "registries/", "vaults/", "databaseAccounts/", "mongodbDatabases/", "applicationGateways/",
                       "managedClusters/", "userAssignedIdentities/", "federatedIdentityCredentials/",
                       "prometheusRuleGroups/", "metricAlerts/", "virtualMachineScaleSets/", "roleAssignments/",
                       "dataCollectionRules/", "grafana/"):
            self.assertIn(needle, text, f"plan is missing {needle}")
        # secrets: 3 Cosmos URIs + 4 app secrets
        self.assertEqual(sum("/secrets/" in r for r in puts), 7)
        # every service federated for Workload Identity
        self.assertEqual(sum("federatedIdentityCredentials/" in r for r in puts), 4)

    def test_sequential_and_parallel_produce_same_calls(self):
        a, b = make_ctx(), make_ctx()
        orchestrator.run_infra(a, parallel=False)
        orchestrator.run_infra(b, parallel=True)
        self.assertEqual(sorted(a.arm.calls), sorted(b.arm.calls))

    def test_agents_can_be_disabled(self):
        ctx = make_ctx(deploy_agents=False, agent_ssh_public_key="")
        orchestrator.run_infra(ctx)
        self.assertFalse(any("virtualMachineScaleSets" in r for _, r, _ in ctx.arm.calls))

    def test_only_selected_stage(self):
        ctx = make_ctx()
        orchestrator.run_infra(ctx, only=["registry"])
        puts = [r for m, r, _ in ctx.arm.calls if m == "PUT"]
        self.assertTrue(any("registries/" in r for r in puts))
        self.assertFalse(any("managedClusters/" in r for r in puts))

    def test_names_are_valid_for_azure(self):
        cfg = make_ctx().cfg
        self.assertLessEqual(len(cfg.kv_name), 24)
        self.assertLessEqual(len(cfg.cosmos_name), 44)
        self.assertRegex(cfg.acr_name, r"^[a-z0-9]{5,50}$")
        self.assertLessEqual(len(cfg.grafana_name), 23)

    def test_validation_rejects_bad_config(self):
        with self.assertRaises(ValueError):
            Config.load(None, {"subscription_id": "x", "aks_admin_group_object_id": "nope"}).validate()

    def test_bodies_are_json_serialisable_and_private(self):
        # re-run capturing bodies: public access must be disabled on the data services
        ctx = make_ctx()
        bodies = {}
        real_put = ctx.arm.put

        def spy(resource_id, api, body, wait=True):
            bodies[resource_id] = body
            return real_put(resource_id, api, body, wait)

        ctx.arm.put = spy
        orchestrator.run_infra(ctx)
        for rid, body in bodies.items():
            json.dumps(body)
            if "/registries/" in rid or ("/vaults/" in rid and "/secrets/" not in rid and "diagnostic" not in rid) \
                    or "/databaseAccounts/" in rid and "/mongodb" not in rid and "diagnostic" not in rid:
                if "properties" in body and "publicNetworkAccess" in body["properties"]:
                    self.assertEqual(body["properties"]["publicNetworkAccess"], "Disabled", rid)
        aks = next(b for r, b in bodies.items() if "/managedClusters/" in r and "/providers/" not in r.split("/managedClusters/")[1])
        self.assertTrue(aks["properties"]["apiServerAccessProfile"]["enablePrivateCluster"])
        self.assertTrue(aks["properties"]["disableLocalAccounts"])


if __name__ == "__main__":
    unittest.main()
