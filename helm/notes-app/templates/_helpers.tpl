{{- define "notes.name" -}}{{ .Release.Name }}{{- end -}}
{{- define "notes.pg" -}}{{ .Release.Name }}-pg{{- end -}}
{{- define "notes.labels" -}}
app.kubernetes.io/name: notes-app
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end -}}
{{- define "notes.selector" -}}
app.kubernetes.io/name: notes-app
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
