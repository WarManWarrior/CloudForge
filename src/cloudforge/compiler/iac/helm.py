"""Helm chart rendering for Sprint 11E."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from cloudforge.compiler.iac.backing_services import DataServices
from cloudforge.compiler.sizing import compute_resource_spec
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig, Phase1Artifacts

_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates" / "iac"


def _chart_yaml(name: str, app_name: str, image_tag: str) -> str:
    env = Environment(  # nosec B701
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,
    )
    return env.get_template("helm/Chart.yaml.j2").render(
        name=name,
        app_name=app_name,
        version="0.1.0",
        app_version=image_tag,
    )


def _safe_name(value: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", value.lower()).strip("-")[:50] or "app"


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value))


def _calibration_values(
    calibration: CalibrationBounds | None,
    phase1: Phase1Artifacts | None,
) -> dict[str, Any]:
    available = bool(calibration and calibration.c_max_cpu_cores > 0)
    return {
        "available": available,
        "cMaxCpuCores": calibration.c_max_cpu_cores if available else None,
        "cMaxMemBytes": calibration.c_max_mem_bytes if available else None,
        "mIdleBytes": calibration.m_idle_bytes if available else None,
        "mPeakBytes": calibration.m_peak_bytes if available else None,
        "deltaTBootSeconds": calibration.delta_t_boot_seconds if available else None,
        "calibrationId": getattr(calibration, "calibration_id", None) if available else None,
        "calibrationSha256": (
            getattr(calibration, "artifact_sha256", None) if available else None
        ),
        "priorKind": (phase1.prior_kind if phase1 else "ast"),
        "source": "stage3b_residual_ridge" if available else "not_measured",
    }


def _resource_values(calibration: CalibrationBounds | None) -> dict[str, dict[str, str]]:
    """Measured sizes once a run has calibrated the app; cautious defaults before."""

    if calibration is None or calibration.c_max_cpu_cores <= 0:
        return {
            "requests": {"cpu": "250m", "memory": "256Mi"},
            "limits": {"memory": "512Mi"},
        }
    spec = compute_resource_spec(calibration)
    return {
        "requests": {"cpu": spec.cpu_request, "memory": spec.memory_request},
        "limits": {"memory": spec.memory_limit},
    }


def _values(
    config: CompilerConfig,
    data: DataServices,
    calibration: CalibrationBounds | None,
    phase1: Phase1Artifacts | None,
) -> dict[str, Any]:
    calibration_values = _calibration_values(calibration, phase1)
    n_max = 1 if config.support_tier == "tier2_universal" and not config.stateless_confirmed else config.n_max
    security = {
        "runAsNonRoot": not config.relaxed_security_context,
        "readOnlyRootFilesystem": not config.relaxed_security_context,
        "allowPrivilegeEscalation": False,
        "dropAllCapabilities": True,
    }
    return {
        "app": {
            "name": _safe_name(config.app_name),
            "framework": config.framework,
            "supportTier": config.support_tier,
            "adapterId": config.adapter_id,
            "adapterVersion": config.adapter_version,
            "priorKind": phase1.prior_kind if phase1 else calibration_values["priorKind"],
            "partialDiscovery": bool(phase1.partial_discovery) if phase1 else False,
            "containerPort": config.port,
            "healthPath": config.health_path or (phase1.probe_path if phase1 else "/healthz"),
            "startupPath": "/healthz",
            "hostname": config.hostname or "app.example.com",
        },
        "image": {
            "repository": config.image_repo,
            "tag": config.image_tag,
            "pullPolicy": "IfNotPresent",
        },
        "replicaCount": 1,
        "nMin": 1,
        "nMax": n_max,
        "statelessConfirmed": config.stateless_confirmed,
        "securityContext": security,
        "writablePaths": config.writable_paths,
        "calibration": calibration_values,
        "resources": _resource_values(calibration),
        "backingServices": [
            {"name": name, "port": port}
            for name, port in data.ports.items()
        ],
        "ingress": {
            "enabled": True,
            "className": "alb",
            "annotations": {
                "alb.ingress.kubernetes.io/scheme": "internet-facing",
                "alb.ingress.kubernetes.io/target-type": "ip",
                "alb.ingress.kubernetes.io/listen-ports": '[{"HTTP":80},{"HTTPS":443}]',
                "alb.ingress.kubernetes.io/ssl-redirect": "443",
                "alb.ingress.kubernetes.io/healthcheck-path": config.health_path
                or (phase1.probe_path if phase1 else "/healthz"),
            },
            "tls": [{"hosts": [config.hostname or "app.example.com"], "secretName": "cloudforge-tls"}],
        },
        "externalSecrets": {
            "enabled": True,
            "secretStore": "aws-secrets-manager",
            "remoteRefs": [{"secretKey": "cloudforge/app", "remoteKey": f"cloudforge/{_safe_name(config.app_name)}"}],
        },
        "autoscaling": {
            "enabled": n_max > 1,
            "minReplicas": 1,
            "maxReplicas": n_max,
            "targetCPUUtilizationPercentage": 70,
        },
        "topologySpread": {
            "enabled": True,
            "topologyKey": "topology.kubernetes.io/zone",
            "whenUnsatisfiable": "ScheduleAnyway",
        },
    }


def _values_yaml(values: dict[str, Any]) -> str:
    lines: list[str] = []
    for key, value in values.items():
        if isinstance(value, dict):
            lines.append(f"{key}:")
            for sub_key, sub_value in value.items():
                if isinstance(sub_value, dict):
                    lines.append(f"  {sub_key}:")
                    for nested_key, nested_value in sub_value.items():
                        lines.append(f"    {nested_key}: {_yaml_scalar(nested_value)}")
                elif isinstance(sub_value, list):
                    lines.append(f"  {sub_key}:")
                    for item in sub_value:
                        if isinstance(item, dict):
                            lines.append("    -")
                            for item_key, item_value in item.items():
                                if isinstance(item_value, list):
                                    lines.append(f"      {item_key}:")
                                    for nested in item_value:
                                        lines.append(f"        - {_yaml_scalar(nested)}")
                                else:
                                    lines.append(f"      {item_key}: {_yaml_scalar(item_value)}")
                        else:
                            lines.append(f"    - {_yaml_scalar(item)}")
                else:
                    lines.append(f"  {sub_key}: {_yaml_scalar(sub_value)}")
        elif isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                if isinstance(item, dict):
                    lines.append("  -")
                    for item_key, item_value in item.items():
                        lines.append(f"    {item_key}: {_yaml_scalar(item_value)}")
                else:
                    lines.append(f"  - {_yaml_scalar(item)}")
        else:
            lines.append(f"{key}: {_yaml_scalar(value)}")
    return "\n".join(lines) + "\n"


def _deployment(values: dict[str, Any]) -> str:
    security = values["securityContext"]
    writable = values["writablePaths"]
    volume_mounts = "\n".join(
        f"            - name: writable-{idx}\n              mountPath: {json.dumps(path)}"
        for idx, path in enumerate(writable, start=1)
    )
    volumes = "\n".join(
        f"        - name: writable-{idx}\n          emptyDir: {{}}" for idx, _ in enumerate(writable, start=1)
    )
    return f"""apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{{{ .Values.app.name }}}}
  labels:
    app.kubernetes.io/name: {{{{ .Values.app.name }}}}
    cloudforge.io/support-tier: {{{{ .Values.app.supportTier }}}}
  annotations:
    cloudforge.io/adapter-id: {{{{ .Values.app.adapterId }}}}
    cloudforge.io/adapter-version: {{{{ .Values.app.adapterVersion | quote }}}}
    cloudforge.io/prior-kind: {{{{ .Values.app.priorKind }}}}
    cloudforge.io/calibration-source: {{{{ .Values.calibration.source }}}}
    cloudforge.io/n-max: {{{{ .Values.nMax | quote }}}}
spec:
  replicas: {{{{ .Values.replicaCount }}}}
  selector:
    matchLabels:
      app.kubernetes.io/name: {{{{ .Values.app.name }}}}
  template:
    metadata:
      labels:
        app.kubernetes.io/name: {{{{ .Values.app.name }}}}
    spec:
      securityContext:
        runAsNonRoot: {str(security["runAsNonRoot"]).lower()}
        seccompProfile:
          type: RuntimeDefault
      topologySpreadConstraints:
        - maxSkew: 1
          topologyKey: {{{{ .Values.topologySpread.topologyKey }}}}
          whenUnsatisfiable: {{{{ .Values.topologySpread.whenUnsatisfiable }}}}
          labelSelector:
            matchLabels:
              app.kubernetes.io/name: {{{{ .Values.app.name }}}}
      containers:
        - name: app
          image: "{{{{ .Values.image.repository }}}}:{{{{ .Values.image.tag }}}}"
          imagePullPolicy: {{{{ .Values.image.pullPolicy }}}}
          ports:
            - name: http
              containerPort: {{{{ .Values.app.containerPort }}}}
          env:
            - name: PORT
              value: {{{{ .Values.app.containerPort | quote }}}}
          securityContext:
            allowPrivilegeEscalation: {str(security["allowPrivilegeEscalation"]).lower()}
            readOnlyRootFilesystem: {str(security["readOnlyRootFilesystem"]).lower()}
            capabilities:
              drop:
                - ALL
          readinessProbe:
            httpGet:
              path: {{{{ .Values.app.healthPath }}}}
              port: http
            initialDelaySeconds: 5
            periodSeconds: 5
          livenessProbe:
            httpGet:
              path: {{{{ .Values.app.healthPath }}}}
              port: http
            initialDelaySeconds: 15
            periodSeconds: 10
          startupProbe:
            httpGet:
              path: {{{{ .Values.app.healthPath }}}}
              port: http
            failureThreshold: 30
            periodSeconds: 5
          resources:
            requests:
              cpu: {{{{ .Values.resources.requests.cpu | quote }}}}
              memory: {{{{ .Values.resources.requests.memory | quote }}}}
            limits:
              memory: {{{{ .Values.resources.limits.memory | quote }}}}
          volumeMounts:
{volume_mounts}
      volumes:
{volumes}
"""


def _networkpolicy(values: dict[str, Any]) -> str:
    ports = values["backingServices"]
    egress_items = [
        """    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: kube-system
      ports:
        - protocol: UDP
          port: 53"""
    ]
    for service in ports:
        egress_items.append(
            f"""    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: default
      ports:
        - protocol: TCP
          port: {service["port"]}"""
        )
    egress = "\n".join(egress_items)
    return f"""apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: {{{{ .Values.app.name }}}}-default-deny
spec:
  podSelector:
    matchLabels:
      app.kubernetes.io/name: {{{{ .Values.app.name }}}}
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - namespaceSelector: {{}}
      ports:
        - protocol: TCP
          port: {{{{ .Values.app.containerPort }}}}
  egress:
{egress}
"""


def _external_secret(values: dict[str, Any]) -> str:
    refs = values["externalSecrets"]["remoteRefs"]
    data = "\n".join(
        f"""  - secretKey: {ref["secretKey"]}
    remoteRef:
      key: {ref["remoteKey"]}"""
        for ref in refs
    )
    return f"""apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: {{{{ .Values.app.name }}}}-secrets
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: {{{{ .Values.externalSecrets.secretStore }}}}
    kind: ClusterSecretStore
  target:
    name: {{{{ .Values.app.name }}}}-secrets
  data:
{data}
"""


def _autoscaler(values: dict[str, Any]) -> str:
    calibration = values["calibration"]

    def scalar(key: str) -> str:
        value = calibration.get(key)
        return "not_measured" if value is None else str(value)

    return f"""apiVersion: v1
kind: ConfigMap
metadata:
  name: {{{{ .Values.app.name }}}}-controller-config
data:
  CF_N_MIN: {{{{ .Values.nMin | quote }}}}
  CF_N_MAX: {{{{ .Values.nMax | quote }}}}
  CF_THETA_SAFETY: "0.75"
  CF_POD_PORT: {{{{ .Values.app.containerPort | quote }}}}
  CF_HEALTH_PATH: {{{{ .Values.app.healthPath | quote }}}}
  CF_C_MAX_CPU: {json.dumps(scalar("cMaxCpuCores"))}
  CF_M_IDLE_BYTES: {json.dumps(scalar("mIdleBytes"))}
  CF_M_PEAK_BYTES: {json.dumps(scalar("mPeakBytes"))}
  CF_PRIOR_KIND: {json.dumps(calibration.get("priorKind", "ast"))}
  CF_SUPPORT_TIER: {json.dumps(values["app"]["supportTier"])}
  CF_ADAPTER_ID: {json.dumps(values["app"]["adapterId"])}
  CF_ADAPTER_VERSION: {json.dumps(values["app"]["adapterVersion"])}
"""


def _pdb(values: dict[str, Any]) -> str:
    return """apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: {{ .Values.app.name }}
spec:
  minAvailable: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: {{ .Values.app.name }}
"""


def _hpa(values: dict[str, Any]) -> str:
    return """apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: {{ .Values.app.name }}
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: {{ .Values.app.name }}
  minReplicas: {{ .Values.autoscaling.minReplicas }}
  maxReplicas: {{ .Values.autoscaling.maxReplicas }}
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: {{ .Values.autoscaling.targetCPUUtilizationPercentage }}
"""


def render_helm(
    config: CompilerConfig,
    data: DataServices,
    calibration: CalibrationBounds | None,
    phase1: Phase1Artifacts | None = None,
) -> dict[str, str]:
    name = _safe_name(config.app_name)
    values = _values(config, data, calibration, phase1)
    base = f"deploy/helm/{name}"
    files: dict[str, str] = {
        f"{base}/Chart.yaml": _chart_yaml(name, config.app_name, config.image_tag),
        f"{base}/values.yaml": _values_yaml(values),
        f"{base}/values-dev.yaml": "replicaCount: 1\nnMax: 1\n",
        f"{base}/values-prod.yaml": f"replicaCount: {values['replicaCount']}\nnMax: {values['nMax']}\n",
        f"{base}/templates/_helpers.tpl": """{{- define \"cloudforge.name\" -}}
{{- .Values.app.name -}}
{{- end -}}
""",
        f"{base}/templates/deployment.yaml": _deployment(values),
        f"{base}/templates/service.yaml": """apiVersion: v1
kind: Service
metadata:
  name: {{ .Values.app.name }}
spec:
  type: ClusterIP
  selector:
    app.kubernetes.io/name: {{ .Values.app.name }}
  ports:
    - name: http
      port: {{ .Values.app.containerPort }}
      targetPort: http
""",
        f"{base}/templates/ingress.yaml": """apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: {{ .Values.app.name }}
  annotations:
    {{- toYaml .Values.ingress.annotations | nindent 4 }}
spec:
  ingressClassName: {{ .Values.ingress.className }}
  tls:
    {{- toYaml .Values.ingress.tls | nindent 4 }}
  rules:
    - host: {{ .Values.app.hostname }}
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: {{ .Values.app.name }}
                port:
                  number: {{ .Values.app.containerPort }}
""",
        f"{base}/templates/networkpolicy.yaml": _networkpolicy(values),
        f"{base}/templates/external-secret.yaml": _external_secret(values),
        f"{base}/templates/autoscaler.yaml": _autoscaler(values),
    }
    if values["nMax"] > 1:
        files[f"{base}/templates/pdb.yaml"] = _pdb(values)
        files[f"{base}/templates/hpa.yaml"] = _hpa(values)
    return files


__all__ = ["render_helm"]
