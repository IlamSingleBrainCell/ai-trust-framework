{{- define "aitrust.labels" -}}
app.kubernetes.io/name: ai-trust
app.kubernetes.io/instance: {{ .Release.Name | quote }}
{{- end -}}

{{- define "aitrust.config" -}}
[server]
host = "0.0.0.0"
port = 8080
[knowledge]
tenant = {{ .Values.tenant | toJson }}
{{ if ne .Values.environment "development" }}
[security]
enabled = true
issuer = {{ .Values.security.issuer | toJson }}
audience = {{ .Values.security.audience | toJson }}
{{ end }}
{{ .Values.extraConfig }}
{{- end -}}
