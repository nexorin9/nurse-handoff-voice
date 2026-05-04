# -*- coding: utf-8 -*-
"""护理交班语音记录器 Kubernetes 部署清单

## 目录结构

```
k8s/
├── README.md         # 本文件
├── namespace.yaml    # 命名空间定义
├── configmap.yaml    # 应用配置
├── pvc.yaml          # 持久化存储
├── deployment.yaml   # Deployment 配置
└── service.yaml      # Service 配置
```

## 快速部署

### 1. 创建命名空间

```bash
kubectl apply -f namespace.yaml
```

### 2. 部署应用

```bash
# 按顺序部署
kubectl apply -f configmap.yaml  # 先创建配置
kubectl apply -f pvc.yaml         # 再创建存储
kubectl apply -f deployment.yaml  # 部署 Pod
kubectl apply -f service.yaml     # 暴露服务

# 或一键部署
kubectl apply -f .
```

### 3. 验证部署

```bash
# 查看 Pod 状态
kubectl get pods -n nurse-handoff

# 查看服务状态
kubectl get svc -n nurse-handoff

# 查看部署状态
kubectl get deployment -n nurse-handoff
```

### 4. 访问服务

```bash
# 端口转发 (开发/调试)
kubectl port-forward -n nurse-handoff svc/nurse-handoff-voice 8080:8080

# 查看日志
kubectl logs -n nurse-handoff -l app=nurse-handoff-voice -f
```

## 配置说明

### ConfigMap 配置

编辑 `configmap.yaml` 修改应用配置:

- `APP_MODE`: 运行模式 (cli/web)
- `ASR_ENGINE`: ASR 引擎 (mock/whisper)
- `ASR_MODEL_NAME`: Whisper 模型名称 (tiny/base/small/medium/large)
- `WECHAT_WEBHOOK_URL`: 企业微信 Webhook 地址 (建议使用 Secret)

### Secret 配置 (敏感信息)

创建 Secret 存储敏感信息:

```bash
kubectl create secret generic nurse-handoff-secret \
  -n nurse-handoff \
  --from-literal=wechat-webhook-url='https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=YOUR_KEY_HERE'
```

然后在 `deployment.yaml` 中取消注释 Secret 引用部分。

### 持久化存储

编辑 `pvc.yaml` 调整存储大小:

```yaml
resources:
  requests:
    storage: 10Gi  # 根据实际需求调整
```

如集群使用特定存储类, 修改 `storageClassName`。

## 生产环境注意事项

### 高可用部署

编辑 `deployment.yaml` 调整副本数:

```yaml
spec:
  replicas: 2  # 生产环境建议 >= 2
```

### 资源限制

根据实际负载调整 `deployment.yaml` 中的资源限制:

```yaml
resources:
  requests:
    memory: "512Mi"
    cpu: "500m"
  limits:
    memory: "2Gi"
    cpu: "2000m"
```

### 音频设备

如需在容器中使用真实音频设备, 需要:

1. 集群节点有音频设备
2. 配置 Pod 安全策略或 PSP
3. 在 deployment.yaml 中添加 device 映射

```yaml
spec:
  containers:
    - name: nurse-handoff-voice
      volumeMounts:
        - name: audio-device
          mountPath: /dev/snd
  volumes:
    - name: audio-device
      hostPath:
        path: /dev/snd
```

### Ingress 配置 (可选)

如需从集群外部访问, 配置 Ingress:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: nurse-handoff-ingress
  namespace: nurse-handoff
spec:
  rules:
    - host: nurse-handoff.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: nurse-handoff-voice
                port:
                  number: 8080
```

## 故障排查

### Pod 无法启动

```bash
# 查看 Pod 事件
kubectl describe pod -n nurse-handoff <pod-name>

# 查看容器日志
kubectl logs -n nurse-handoff <pod-name>
```

### 存储挂载失败

```bash
# 检查 PVC 状态
kubectl get pvc -n nurse-handoff

# 检查 PV 状态
kubectl get pv
```

### 健康检查失败

```bash
# 端口转发后测试
kubectl port-forward -n nurse-handoff svc/nurse-handoff-voice 8080:8080
curl http://localhost:8080/health
```

## 卸载

```bash
kubectl delete -f . -n nurse-handoff
```