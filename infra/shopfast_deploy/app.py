"""Application delivery: build images in ACR (ACR Tasks), scan them, and deploy the Helm chart to AKS.

Uses the az / kubectl / kubelogin / helm / trivy CLIs. Because the AKS API server and ACR are private, run this
from a machine inside the VNet (the Azure DevOps scale-set agents, or a jump host).
"""
import logging
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from .util import dig

log = logging.getLogger("shopfast")

REPO_ROOT = Path(__file__).resolve().parents[2]
CHART = REPO_ROOT / "helm" / "shopfast"

# (image name, build context relative to the repo root)
IMAGES = [
    ("frontend", "frontend"),
    ("user-service", "services/user-service"),
    ("product-service", "services/product-service"),
    ("order-service", "services/order-service"),
]
DEPLOYMENTS = [name for name, _ in IMAGES]


# ---------------------------------------------------------------------------------------------- outputs
def collect_outputs(ctx):
    """Everything the pipelines / Helm need, read from Azure (no secrets)."""
    c, arm = ctx.cfg, ctx.arm
    uami = arm.get(c.rid("Microsoft.ManagedIdentity/userAssignedIdentities", c.uami_name), "2023-01-31")
    pip = arm.get(c.rid("Microsoft.Network/publicIPAddresses", f"pip-agw-{c.base}"), "2023-11-01")
    nat = arm.get(c.rid("Microsoft.Network/publicIPAddresses", f"pip-nat-{c.base}"), "2023-11-01")
    return {
        "environment": c.environment,
        "resource_group": c.rg,
        "location": c.location,
        "acr_name": c.acr_name,
        "acr_login_server": f"{c.acr_name}.azurecr.io",
        "aks_name": c.aks_name,
        "key_vault_name": c.kv_name,
        "cosmos_account": c.cosmos_name,
        "tenant_id": arm.tenant_id(),
        "workload_identity_client_id": dig(uami, "properties.clientId"),
        "app_gateway_public_ip": dig(pip, "properties.ipAddress"),
        "nat_egress_ip": dig(nat, "properties.ipAddress"),
        "grafana_name": c.grafana_name,
        "agent_scale_set": c.vmss_name if c.deploy_agents else None,
    }


# ---------------------------------------------------------------------------------------------- process helpers
def _tool(name):
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"Required tool '{name}' was not found on PATH")
    return path


def _run(ctx, cmd, env=None, capture=False, input_text=None, check=True):
    printable = " ".join(cmd)
    if ctx.arm.dry_run:
        log.info("[dry-run] $ %s", printable)
        return ""
    log.info("$ %s", printable)
    full_env = {**os.environ, **(env or {})}
    result = subprocess.run(cmd, env=full_env, text=True, input=input_text, check=check,
                            capture_output=capture, cwd=str(REPO_ROOT))
    return result.stdout if capture else ""


def _kubeconfig(ctx):
    """A dedicated kubeconfig file so the user's own ~/.kube/config is never touched."""
    path = Path(tempfile.gettempdir()) / f"shopfast-{ctx.cfg.environment}.kubeconfig"
    return str(path)


def _login_cluster(ctx):
    c = ctx.cfg
    kubeconfig = _kubeconfig(ctx)
    env = {"KUBECONFIG": kubeconfig}
    _run(ctx, [_tool("az") if not ctx.arm.dry_run else "az", "aks", "get-credentials", "--resource-group", c.rg,
               "--name", c.aks_name, "--file", kubeconfig, "--overwrite-existing"])
    # Entra-only auth: AKS local accounts are disabled
    _run(ctx, [_tool("kubelogin") if not ctx.arm.dry_run else "kubelogin", "convert-kubeconfig", "-l", "azurecli"],
         env=env)
    return env


# ---------------------------------------------------------------------------------------------- build & scan
def build_images(ctx, tag):
    c = ctx.cfg
    az = "az" if ctx.arm.dry_run else _tool("az")
    for name, context in IMAGES:
        _run(ctx, [az, "acr", "build", "--registry", c.acr_name, "--image", f"shopfast/{name}:{tag}", context])


def scan_images(ctx, tag):
    """Fail the run on fixable HIGH/CRITICAL vulnerabilities before anything is deployed."""
    c = ctx.cfg
    if not ctx.arm.dry_run and not shutil.which("trivy"):
        raise RuntimeError("trivy is not installed (use --skip-scan to bypass, not recommended for production)")
    az = "az" if ctx.arm.dry_run else _tool("az")
    token = ""
    if not ctx.arm.dry_run:
        token = _run(ctx, [az, "acr", "login", "--name", c.acr_name, "--expose-token", "--output", "tsv",
                           "--query", "accessToken"], capture=True).strip()
    env = {"TRIVY_USERNAME": "00000000-0000-0000-0000-000000000000", "TRIVY_PASSWORD": token}
    for name, _ in IMAGES:
        _run(ctx, ["trivy", "image", "--severity", "HIGH,CRITICAL", "--ignore-unfixed", "--exit-code", "1",
                   f"{c.acr_name}.azurecr.io/shopfast/{name}:{tag}"], env=env)


# ---------------------------------------------------------------------------------------------- deploy
def deploy_chart(ctx, tag, outputs, app_host="", tls_cert="", smoke_url="", release="shopfast"):
    c = ctx.cfg
    ns = c.kubernetes_namespace
    env = _login_cluster(ctx)
    kubectl = "kubectl" if ctx.arm.dry_run else _tool("kubectl")
    helm = "helm" if ctx.arm.dry_run else _tool("helm")

    # Namespace with the "restricted" Pod Security Standard enforced
    manifest = _run(ctx, [kubectl, "create", "namespace", ns, "--dry-run=client", "-o", "yaml"], env=env, capture=True)
    _run(ctx, [kubectl, "apply", "-f", "-"], env=env, input_text=manifest)
    _run(ctx, [kubectl, "label", "namespace", ns, "pod-security.kubernetes.io/enforce=restricted",
               "pod-security.kubernetes.io/warn=restricted", "--overwrite"], env=env)

    cmd = [helm, "upgrade", "--install", release, str(CHART), "--namespace", ns,
           "--values", str(CHART / f"values-{c.environment}.yaml"),
           "--set", f"global.imageRegistry={outputs['acr_login_server']}",
           "--set", f"global.imageTag={tag}",
           "--set", f"global.keyVaultName={outputs['key_vault_name']}",
           "--set", f"global.tenantId={outputs['tenant_id']}",
           "--set", f"global.workloadIdentityClientId={outputs['workload_identity_client_id']}"]
    if app_host:
        cmd += ["--set", f"ingress.host={app_host}"]
    if tls_cert:
        cmd += ["--set", "ingress.tls.enabled=true", "--set", f"ingress.tls.keyVaultCertName={tls_cert}"]
    # --atomic: on failure Helm rolls back to the previous good release automatically
    cmd += ["--atomic", "--wait", "--timeout", "10m"]
    _run(ctx, cmd, env=env)
    _run(ctx, [helm, "history", release, "--namespace", ns, "--max", "5"], env=env)

    for name in DEPLOYMENTS:
        _run(ctx, [kubectl, "-n", ns, "rollout", "status", f"deploy/{name}", "--timeout=300s"], env=env)
    _run(ctx, [kubectl, "-n", ns, "get", "pods", "-o", "wide"], env=env)

    smoke_test(ctx, smoke_url or (f"http://{outputs['app_gateway_public_ip']}" if outputs.get("app_gateway_public_ip") else ""))


def smoke_test(ctx, base_url):
    if not base_url:
        log.info("No smoke-test URL available - skipping HTTP smoke test")
        return
    if ctx.arm.dry_run:
        log.info("[dry-run] smoke test GET %s/ and %s/api/products", base_url, base_url)
        return
    for path in ("/", "/api/products"):
        url = base_url.rstrip("/") + path
        for attempt in range(1, 11):
            try:
                with urllib.request.urlopen(url, timeout=15) as resp:  # noqa: S310 - fixed http(s) URL we built
                    log.info("smoke test OK: %s -> HTTP %s", url, resp.status)
                    break
            except (urllib.error.URLError, TimeoutError) as err:
                log.warning("smoke test %s failed (%s), attempt %d/10", url, err, attempt)
                time.sleep(10)
        else:
            raise RuntimeError(f"Smoke test failed: {url}")
