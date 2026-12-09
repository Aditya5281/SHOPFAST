{{/* Full image reference. ctx = dict "svc" <service values> "root" $ */}}
{{- define "shopfast.image" -}}
{{- printf "%s/%s:%s" (required "global.imageRegistry is required" .root.Values.global.imageRegistry) .svc.image (required "global.imageTag is required" .root.Values.global.imageTag) -}}
{{- end -}}

{{/* ctx = dict "name" <service name> "root" $ */}}
{{- define "shopfast.selectorLabels" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
{{- end -}}

{{- define "shopfast.labels" -}}
{{ include "shopfast.selectorLabels" . }}
app.kubernetes.io/part-of: shopfast
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version }}
{{- end -}}

{{/* True ("true") when the service needs anything from Key Vault (secrets and/or the TLS cert). */}}
{{- define "shopfast.needsTlsCert" -}}
{{- if and .root.Values.ingress.enabled .root.Values.ingress.tls.enabled .svc.tlsCert -}}true{{- end -}}
{{- end -}}

{{- define "shopfast.usesKeyVault" -}}
{{- if or .svc.secrets (include "shopfast.needsTlsCert" .) -}}true{{- end -}}
{{- end -}}
