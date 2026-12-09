#!/usr/bin/env python3
"""ShopFast Azure deployment tool.

  python deploy.py infra   --config config/prod.json              # create/update all Azure resources (idempotent)
  python deploy.py infra   --config config/prod.json --dry-run    # print the plan, change nothing, no Azure login needed
  python deploy.py secrets --config config/prod.json              # create app secrets in Key Vault if missing
  python deploy.py outputs --config config/prod.json              # print values needed by pipelines / Helm
  python deploy.py app     --config config/prod.json --image-tag 123   # build + scan images, helm deploy
  python deploy.py all     --config config/prod.json --image-tag 123   # infra + app
  python deploy.py destroy --config config/prod.json --yes        # delete the whole resource group

Authentication uses DefaultAzureCredential: `az login` locally, or the AzureCLI@2 task in Azure DevOps.
"""
import argparse
import json
import logging
import sys
import time
from pathlib import Path

from shopfast_deploy import app, orchestrator, secrets_bootstrap
from shopfast_deploy.arm import Arm
from shopfast_deploy.config import Config
from shopfast_deploy.context import Context
from shopfast_deploy.util import pretty

OUT_DIR = Path(__file__).resolve().parent / ".out"


def parse_overrides(pairs):
    overrides = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise SystemExit(f"--set expects key=value, got: {pair}")
        key, value = pair.split("=", 1)
        try:
            overrides[key] = json.loads(value)
        except json.JSONDecodeError:
            overrides[key] = value
    return overrides


def build_parser():
    p = argparse.ArgumentParser(description="ShopFast Azure deployment tool", formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--config", required=False, help="path to a JSON config file (see config/*.example.json)")
        sp.add_argument("--set", action="append", metavar="KEY=VALUE", help="override a config value (repeatable)")
        sp.add_argument("--dry-run", action="store_true", help="log what would be done; no Azure calls, no changes")

    infra = sub.add_parser("infra", help="create / update the Azure infrastructure")
    common(infra)
    infra.add_argument("--only", nargs="+", metavar="STAGE", help=f"run only these stages: {orchestrator.STAGE_NAMES}")
    infra.add_argument("--sequential", action="store_true", help="do not run independent stages in parallel")
    infra.add_argument("--no-secrets", action="store_true", help="do not create the app secrets in Key Vault")

    common(sub.add_parser("secrets", help="create the application secrets in Key Vault (never overwrites)"))
    common(sub.add_parser("outputs", help="print deployment outputs (also saved to infra/.out/<env>.json)"))

    for name, helptext in (("app", "build, scan and deploy the application"), ("all", "infra + app")):
        sp = sub.add_parser(name, help=helptext)
        common(sp)
        sp.add_argument("--image-tag", default=time.strftime("%Y%m%d%H%M%S", time.gmtime()), help="image tag (default: UTC timestamp)")
        sp.add_argument("--skip-build", action="store_true", help="deploy an image tag that is already in ACR")
        sp.add_argument("--skip-scan", action="store_true", help="skip the Trivy gate (not recommended)")
        sp.add_argument("--app-host", default="", help="public DNS name, e.g. shop.example.com")
        sp.add_argument("--tls-cert", default="", help="Key Vault certificate name (PEM) to enable HTTPS")
        sp.add_argument("--smoke-url", default="", help="URL for the post-deploy smoke test (default: gateway public IP)")

    destroy = sub.add_parser("destroy", help="delete the environment's resource group")
    common(destroy)
    destroy.add_argument("--yes", action="store_true", help="confirm deletion")
    return p


def make_context(args, for_infra):
    cfg = Config.load(args.config, parse_overrides(args.set))
    if args.dry_run and not cfg.subscription_id:
        cfg.subscription_id = "00000000-0000-0000-0000-000000000000"  # plan offline, no login needed
    cfg.validate(for_infra=for_infra)
    return Context(cfg=cfg, arm=Arm(cfg.subscription_id, dry_run=args.dry_run))


def save_outputs(ctx, outputs):
    OUT_DIR.mkdir(exist_ok=True)
    path = OUT_DIR / f"{ctx.cfg.environment}.json"
    path.write_text(pretty(outputs), encoding="utf-8")
    logging.getLogger("shopfast").info("outputs saved to %s", path)


def cmd_infra(args):
    ctx = make_context(args, for_infra=True)
    orchestrator.run_infra(ctx, only=args.only, parallel=not args.sequential, with_secrets=not args.no_secrets)
    if args.dry_run:
        print(f"\n[dry-run] {len(ctx.arm.calls)} ARM calls planned; nothing was changed.")
        return
    outputs = app.collect_outputs(ctx)
    save_outputs(ctx, outputs)
    print(pretty(outputs))


def cmd_secrets(args):
    ctx = make_context(args, for_infra=False)
    secrets_bootstrap.deploy(ctx)


def cmd_outputs(args):
    ctx = make_context(args, for_infra=False)
    outputs = app.collect_outputs(ctx)
    save_outputs(ctx, outputs)
    print(pretty(outputs))


def cmd_app(args, ctx=None):
    ctx = ctx or make_context(args, for_infra=False)
    outputs = app.collect_outputs(ctx)
    if not args.skip_build:
        app.build_images(ctx, args.image_tag)
        if not args.skip_scan:
            app.scan_images(ctx, args.image_tag)
    app.deploy_chart(ctx, args.image_tag, outputs, app_host=args.app_host, tls_cert=args.tls_cert,
                     smoke_url=args.smoke_url)


def cmd_all(args):
    ctx = make_context(args, for_infra=True)
    orchestrator.run_infra(ctx)
    if args.dry_run:
        print(f"\n[dry-run] {len(ctx.arm.calls)} ARM calls planned for infra.")
    cmd_app(args, ctx)


def cmd_destroy(args):
    ctx = make_context(args, for_infra=False)
    if not args.yes and not args.dry_run:
        raise SystemExit(f"Refusing to delete {ctx.cfg.rg} without --yes")
    ctx.arm.delete_resource_group(ctx.cfg.rg)


def main(argv=None):
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(threadName)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("azure").setLevel(logging.WARNING)  # the SDK logs every HTTP request at INFO
    handlers = {"infra": cmd_infra, "secrets": cmd_secrets, "outputs": cmd_outputs, "app": cmd_app, "all": cmd_all,
                "destroy": cmd_destroy}
    try:
        handlers[args.command](args)
    except (ValueError, RuntimeError) as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
