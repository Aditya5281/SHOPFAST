"""Production alerts: Prometheus rules for the cluster/workloads + metric alerts for Cosmos DB and App Gateway."""
import logging

log = logging.getLogger("shopfast")

NS = 'namespace="shopfast"'


def _prom_rule(alert, expression, duration, severity, description, action_group):
    return {
        "alert": alert, "expression": expression, "for": duration, "severity": severity,
        "actions": [{"actionGroupId": action_group}],
        "annotations": {"description": description},
    }


def _metric_alert(ctx, name, description, severity, scope, freq, window, metric, operator, threshold, aggregation,
                  dimensions=None):
    c = ctx.cfg
    criterion = {"name": name, "metricName": metric, "operator": operator, "threshold": threshold,
                 "timeAggregation": aggregation, "criterionType": "StaticThresholdCriterion"}
    if dimensions:
        criterion["dimensions"] = dimensions
    ctx.arm.put(c.rid("Microsoft.Insights/metricAlerts", f"alert-{name}-{c.base}"), "2018-03-01", {
        "location": "global", "tags": c.all_tags,
        "properties": {
            "description": description, "severity": severity, "enabled": True, "scopes": [scope],
            "evaluationFrequency": freq, "windowSize": window,
            "criteria": {"odata.type": "Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria",
                         "allOf": [criterion]},
            "actions": [{"actionGroupId": ctx.out["action_group_id"]}],
        },
    })


def deploy(ctx):
    c, arm, out = ctx.cfg, ctx.arm, ctx.out
    ag = out["action_group_id"]

    rules = [
        _prom_rule("PodCrashLooping",
                   f'max_over_time(kube_pod_container_status_waiting_reason{{reason="CrashLoopBackOff", {NS}}}[5m]) >= 1',
                   "PT5M", 2, "Pod {{ $labels.pod }} in {{ $labels.namespace }} is crash looping.", ag),
        _prom_rule("DeploymentReplicasUnavailable",
                   f"kube_deployment_status_replicas_available{{{NS}}} < kube_deployment_spec_replicas{{{NS}}}",
                   "PT10M", 2, "Deployment {{ $labels.deployment }} has fewer available replicas than desired for 10m.", ag),
        _prom_rule("ContainerMemoryNearLimit",
                   f'max by (namespace, pod, container) (container_memory_working_set_bytes{{{NS}, container!=""}}) / '
                   f'max by (namespace, pod, container) (kube_pod_container_resource_limits{{{NS}, resource="memory"}}) > 0.9',
                   "PT10M", 3, "Container {{ $labels.container }} in pod {{ $labels.pod }} is above 90% of its memory limit.", ag),
        _prom_rule("NodeNotReady",
                   'kube_node_status_condition{condition="Ready", status="true"} == 0',
                   "PT10M", 1, "Node {{ $labels.node }} has not been Ready for 10 minutes.", ag),
        _prom_rule("HpaMaxedOut",
                   f"kube_horizontalpodautoscaler_status_current_replicas{{{NS}}} == "
                   f"kube_horizontalpodautoscaler_spec_max_replicas{{{NS}}}",
                   "PT15M", 3, "HPA {{ $labels.horizontalpodautoscaler }} has been at max replicas for 15m.", ag),
    ]
    arm.put(c.rid("Microsoft.AlertsManagement/prometheusRuleGroups", f"alerts-k8s-{c.base}"), "2023-03-01", {
        "location": c.location, "tags": c.all_tags,
        "properties": {"enabled": True, "interval": "PT1M", "clusterName": c.aks_name,
                       "scopes": [out["amw_id"], out["aks_id"]], "rules": rules},
    })

    _metric_alert(ctx, "cosmos-ru", "Cosmos DB normalized RU consumption above 80% (risk of 429 throttling).", 2,
                  out["cosmos_id"], "PT5M", "PT15M", "NormalizedRUConsumption", "GreaterThan", 80, "Maximum")
    _metric_alert(ctx, "cosmos-429", "Cosmos DB is returning HTTP 429 (throttled) responses.", 2,
                  out["cosmos_id"], "PT5M", "PT5M", "TotalRequests", "GreaterThan", 50, "Count",
                  dimensions=[{"name": "StatusCode", "operator": "Include", "values": ["429"]}])
    _metric_alert(ctx, "agw-unhealthy", "Application Gateway has unhealthy backend hosts.", 1,
                  out["appgw_id"], "PT1M", "PT5M", "UnhealthyHostCount", "GreaterThan", 0, "Average")
    _metric_alert(ctx, "agw-5xx", "Application Gateway is returning a high number of 5xx responses.", 2,
                  out["appgw_id"], "PT5M", "PT5M", "ResponseStatus", "GreaterThan", 25, "Total",
                  dimensions=[{"name": "HttpStatusGroup", "operator": "Include", "values": ["5xx"]}])
    log.info("alerts: done")
