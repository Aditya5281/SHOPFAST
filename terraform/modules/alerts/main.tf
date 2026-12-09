# Production alerts: Prometheus rules for the cluster/workloads + metric alerts for Cosmos DB and App Gateway.
locals {
  ns = "namespace=\"${var.kubernetes_namespace}\""

  prometheus_rules = [
    {
      alert       = "PodCrashLooping"
      expression  = "max_over_time(kube_pod_container_status_waiting_reason{reason=\"CrashLoopBackOff\", ${local.ns}}[5m]) >= 1"
      for         = "PT5M"
      severity    = 2
      description = "Pod {{ $labels.pod }} in {{ $labels.namespace }} is crash looping."
    },
    {
      alert       = "DeploymentReplicasUnavailable"
      expression  = "kube_deployment_status_replicas_available{${local.ns}} < kube_deployment_spec_replicas{${local.ns}}"
      for         = "PT10M"
      severity    = 2
      description = "Deployment {{ $labels.deployment }} has fewer available replicas than desired for 10m."
    },
    {
      alert       = "ContainerMemoryNearLimit"
      expression  = "max by (namespace, pod, container) (container_memory_working_set_bytes{${local.ns}, container!=\"\"}) / max by (namespace, pod, container) (kube_pod_container_resource_limits{${local.ns}, resource=\"memory\"}) > 0.9"
      for         = "PT10M"
      severity    = 3
      description = "Container {{ $labels.container }} in pod {{ $labels.pod }} is above 90% of its memory limit."
    },
    {
      alert       = "NodeNotReady"
      expression  = "kube_node_status_condition{condition=\"Ready\", status=\"true\"} == 0"
      for         = "PT10M"
      severity    = 1
      description = "Node {{ $labels.node }} has not been Ready for 10 minutes."
    },
    {
      alert       = "HpaMaxedOut"
      expression  = "kube_horizontalpodautoscaler_status_current_replicas{${local.ns}} == kube_horizontalpodautoscaler_spec_max_replicas{${local.ns}}"
      for         = "PT15M"
      severity    = 3
      description = "HPA {{ $labels.horizontalpodautoscaler }} has been at max replicas for 15m."
    },
  ]
}

resource "azurerm_monitor_alert_prometheus_rule_group" "kubernetes" {
  name                = "alerts-k8s-${var.base_name}"
  location            = var.location
  resource_group_name = var.resource_group_name
  cluster_name        = var.aks_name
  rule_group_enabled  = true
  interval            = "PT1M"
  scopes              = [var.amw_id, var.aks_id]
  tags                = var.tags

  dynamic "rule" {
    for_each = local.prometheus_rules
    content {
      alert      = rule.value.alert
      expression = rule.value.expression
      for        = rule.value.for
      severity   = rule.value.severity
      enabled    = true

      annotations = {
        description = rule.value.description
      }

      action {
        action_group_id = var.action_group_id
      }
    }
  }
}

# ------------------------------------------------------------------------------------------------ metric alerts
resource "azurerm_monitor_metric_alert" "cosmos_ru" {
  name                = "alert-cosmos-ru-${var.base_name}"
  resource_group_name = var.resource_group_name
  scopes              = [var.cosmos_id]
  description         = "Cosmos DB normalized RU consumption above 80% (risk of 429 throttling)."
  severity            = 2
  frequency           = "PT5M"
  window_size         = "PT15M"
  tags                = var.tags

  criteria {
    metric_namespace = "Microsoft.DocumentDB/databaseAccounts"
    metric_name      = "NormalizedRUConsumption"
    aggregation      = "Maximum"
    operator         = "GreaterThan"
    threshold        = 80
  }

  action {
    action_group_id = var.action_group_id
  }
}

resource "azurerm_monitor_metric_alert" "cosmos_429" {
  name                = "alert-cosmos-429-${var.base_name}"
  resource_group_name = var.resource_group_name
  scopes              = [var.cosmos_id]
  description         = "Cosmos DB is returning HTTP 429 (throttled) responses."
  severity            = 2
  frequency           = "PT5M"
  window_size         = "PT5M"
  tags                = var.tags

  criteria {
    metric_namespace = "Microsoft.DocumentDB/databaseAccounts"
    metric_name      = "TotalRequests"
    aggregation      = "Count"
    operator         = "GreaterThan"
    threshold        = 50

    dimension {
      name     = "StatusCode"
      operator = "Include"
      values   = ["429"]
    }
  }

  action {
    action_group_id = var.action_group_id
  }
}

resource "azurerm_monitor_metric_alert" "appgw_unhealthy" {
  name                = "alert-agw-unhealthy-${var.base_name}"
  resource_group_name = var.resource_group_name
  scopes              = [var.appgw_id]
  description         = "Application Gateway has unhealthy backend hosts."
  severity            = 1
  frequency           = "PT1M"
  window_size         = "PT5M"
  tags                = var.tags

  criteria {
    metric_namespace = "Microsoft.Network/applicationGateways"
    metric_name      = "UnhealthyHostCount"
    aggregation      = "Average"
    operator         = "GreaterThan"
    threshold        = 0
  }

  action {
    action_group_id = var.action_group_id
  }
}

resource "azurerm_monitor_metric_alert" "appgw_5xx" {
  name                = "alert-agw-5xx-${var.base_name}"
  resource_group_name = var.resource_group_name
  scopes              = [var.appgw_id]
  description         = "Application Gateway is returning a high number of 5xx responses."
  severity            = 2
  frequency           = "PT5M"
  window_size         = "PT5M"
  tags                = var.tags

  criteria {
    metric_namespace = "Microsoft.Network/applicationGateways"
    metric_name      = "ResponseStatus"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 25

    dimension {
      name     = "HttpStatusGroup"
      operator = "Include"
      values   = ["5xx"]
    }
  }

  action {
    action_group_id = var.action_group_id
  }
}
