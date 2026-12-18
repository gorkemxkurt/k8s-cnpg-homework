# Ödev: Kubernetes — Notes App (k3s + Helm + CloudNativePG)

[![CI / Security](https://github.com/gorkemxkurt/k8s-cnpg-homework/actions/workflows/security.yml/badge.svg)](https://github.com/gorkemxkurt/k8s-cnpg-homework/actions/workflows/security.yml)

Basit bir not uygulamasını (Python/Flask) **k3s** üzerinde, **Helm** ile,
**birden fazla instance** olarak ve **CloudNativePG (CNPG)** tarafından yönetilen
**1 primary + 2 replica** PostgreSQL kümesiyle deploy ettim.

k3s, macOS üzerinde **k3d** ile çalıştırıldı (k3d, gerçek k3s düğümlerini Docker
container'ları olarak çalıştırır). Küme 3 düğümlü: 1 server + 2 agent.

## Gereksinimler ve karşılıkları

| Gereksinim | Nasıl karşılandı |
|---|---|
| k3s / Kubernetes (+10) | **k3s v1.36.4+k3s1**, 3 düğüm (k3d v5.9 ile) |
| cnpg: primary + replica(lar) | `Cluster` kaynağı, `instances: 3` → 1 primary + 2 streaming replica, her biri ayrı düğümde |
| helm | CNPG operatörü resmi Helm chart'ı ile, uygulama + DB kendi Helm chart'ım (`helm/notes-app`) ile kuruldu |
| uygulamanın birden fazla instance'ı | `Deployment` `replicas: 3` (her düğümde bir pod), önünde yükü dağıtan bir `Service` |

## Mimari

```
                     localhost:8080 ──► Service: notes (NodePort 30080)
                                              │
          ┌───────────────────────────────────┼───────────────────────────────────┐
     notes pod (server-0)            notes pod (agent-0)              notes pod (agent-1)
          │ yazma                                                     okuma │
          ▼                                                                 ▼
   Service: notes-pg-rw                                           Service: notes-pg-ro
          │                                                                 │
   PRIMARY (notes-pg-x) ─────────── streaming replication ──────────► 2 × REPLICA
          └──────────── CNPG operator yönetir (failover, servisler, secret) ───────────┘
```

- Uygulama **yazmaları** primary'ye (`notes-pg-rw`), **okumaları** replikalara (`notes-pg-ro`) gönderir.
- Bağlantı bilgisi (kullanıcı/şifre/URI) CNPG'nin otomatik oluşturduğu `notes-pg-app` secret'ından gelir; şifre hiçbir dosyada yok.
- Ana sayfa, isteği hangi pod'un karşıladığını ve hangi DB sunucusundan okunup yazıldığını gösterir.

## Dosya yapısı

```
app/                     Flask uygulaması + Dockerfile
helm/notes-app/          Helm chart
  values.yaml            replicaCount: 3, postgres.instances: 3
  templates/
    postgres-cluster.yaml   CNPG Cluster (primary + replicas)
    deployment.yaml         Uygulama (3 pod, initContainer DB'yi bekler, probe'lar)
    service.yaml            NodePort servis
.github/workflows/
  security.yml           CI/CD güvenlik pipeline'ı (gitleaks + Trivy)
deploy.sh                Tüm kurulum tek komut
cleanup.sh               Her şeyi siler
```

## Kurulum

Ön koşul: Docker Desktop, `k3d`, `kubectl`, `helm` (`brew install k3d helm`).

```bash
./deploy.sh
```

Adım adım yapılanlar:

```bash
# k3s kümesi: 1 server + 2 agent
k3d cluster create hw --servers 1 --agents 2 -p "8080:30080@server:0" --wait

# CNPG operatörü (Helm)
helm repo add cnpg https://cloudnative-pg.github.io/charts
helm upgrade --install cnpg cnpg/cloudnative-pg -n cnpg-system --create-namespace --wait

# Uygulama imajı
docker build -t notes-app:1.0.1 ./app
k3d image import notes-app:1.0.1 -c hw

# Uygulama + PostgreSQL kümesi (Helm)
helm upgrade --install notes ./helm/notes-app
```

Uygulama: http://localhost:8080

## Doğrulama (gerçek çıktılar)

### 1. k3s düğümleri

```
$ kubectl get nodes
NAME              STATUS   ROLES           VERSION        CONTAINER-RUNTIME
k3d-hw-agent-0    Ready    <none>          v1.36.4+k3s1   containerd://2.3.4-k3s1.36
k3d-hw-agent-1    Ready    <none>          v1.36.4+k3s1   containerd://2.3.4-k3s1.36
k3d-hw-server-0   Ready    control-plane   v1.36.4+k3s1   containerd://2.3.4-k3s1.36
```

### 2. Helm release'leri

```
$ helm list -A
NAME     NAMESPACE    STATUS    CHART                   APP VERSION
cnpg     cnpg-system  deployed  cloudnative-pg-0.30.0   1.31.0
notes    default      deployed  notes-app-0.1.0         1.0.0
```

### 3. CNPG kümesi ve pod'lar (3 düğüme dağılmış)

```
$ kubectl get cluster,pods -o wide
NAME                                  INSTANCES   READY   STATUS                     PRIMARY
cluster.postgresql.cnpg.io/notes-pg   3           3       Cluster in healthy state   notes-pg-1

NAME                         READY   STATUS    IP          NODE
pod/notes-6f4944554d-74c9s   1/1     Running   10.42.2.6   k3d-hw-server-0
pod/notes-6f4944554d-dp65x   1/1     Running   10.42.0.6   k3d-hw-agent-0
pod/notes-6f4944554d-rrlbm   1/1     Running   10.42.1.4   k3d-hw-agent-1
pod/notes-pg-1               1/1     Running   10.42.2.8   k3d-hw-server-0
pod/notes-pg-2               1/1     Running   10.42.0.8   k3d-hw-agent-0
pod/notes-pg-3               1/1     Running   10.42.1.6   k3d-hw-agent-1
```

### 4. Servisler (CNPG'nin oluşturduğu rw / ro / r servisleri)

```
$ kubectl get svc
NAME          TYPE        CLUSTER-IP      PORT(S)
notes         NodePort    10.43.20.67     80:30080/TCP
notes-pg-r    ClusterIP   10.43.55.65     5432/TCP
notes-pg-ro   ClusterIP   10.43.51.152    5432/TCP
notes-pg-rw   ClusterIP   10.43.106.103   5432/TCP
```

### 5. Replikasyon (primary üzerinde)

```
$ kubectl exec notes-pg-1 -c postgres -- psql -U postgres -tAc \
    "select application_name, state, sync_state from pg_stat_replication"
notes-pg-2|streaming|async
notes-pg-3|streaming|async
```

Replikada veri var ve replika salt-okunur (recovery modunda):

```
$ kubectl exec notes-pg-2 -c postgres -- psql -U postgres -d notes -tAc \
    "select pg_is_in_recovery(), count(*) from notes"
t|3
```

### 6. Okuma replikadan, yazma primary'den

```
$ curl localhost:8080/api/info
{"notes":3,"pod":"notes-6f4944554d-dp65x",
 "read_db":{"role":"replica","server":"10.42.0.8/32"},
 "write_db":{"role":"primary","server":"10.42.2.8/32"}}
```

### 7. Yük dağılımı: 3 uygulama pod'u

Servise 12 istek:

```
$ for i in $(seq 1 12); do curl -s localhost:8080/api/info; done
   2 notes-6f4944554d-74c9s
   3 notes-6f4944554d-dp65x
   7 notes-6f4944554d-rrlbm
```

### 8. Ek: Otomatik failover

Primary pod'u silindi; CNPG bir replikayı otomatik olarak primary yaptı, silinen
pod replika olarak geri geldi ve uygulama yazmaya devam etti:

```
$ kubectl delete pod notes-pg-1
$ kubectl get cluster notes-pg
NAME       INSTANCES   READY   STATUS                     PRIMARY
notes-pg   3           3       Cluster in healthy state   notes-pg-2

$ kubectl get pods -l cnpg.io/cluster=notes-pg -L role
NAME         READY   STATUS    ROLE
notes-pg-1   1/1     Running   replica
notes-pg-2   1/1     Running   primary
notes-pg-3   1/1     Running   replica

$ curl -X POST -d '{"body":"after failover"}' localhost:8080/notes
{"ok":true,"pod":"notes-6f4944554d-74c9s"}
$ curl localhost:8080/api/info
{"notes":4,"write_db":{"role":"primary","server":"10.42.0.8/32"}, ...}
```

## CI/CD güvenlik pipeline'ı (Ödev 2)

Dosya: [`.github/workflows/security.yml`](.github/workflows/security.yml). GitHub Actions ile
her `push`, her `pull request`, elle tetikleme ve haftalık zamanlanmış çalıştırmada (yeni
yayınlanan CVE'ler için) çalışır. HIGH veya CRITICAL bir bulgu olursa pipeline **başarısız olur**.

| Job | Araç | Ne kontrol ediyor |
|---|---|---|
| Secret scanning | **gitleaks** | Tüm git geçmişinde sızdırılmış şifre, API anahtarı, token |
| Dependency & IaC scan | **Trivy** (`fs`) | `requirements.txt` bağımlılık açıkları, repo'da secret, Helm chart ve Dockerfile yanlış yapılandırmaları |
| Build & scan image | **Trivy** (`image`) | Helm lint, Docker imajını build edip işletim sistemi paketleri ve Python paketlerindeki CVE'ler |

Trivy sonuçları SARIF formatında GitHub'ın **Security → Code scanning** sekmesine de yüklenir.

```
 push / PR ──► secret-scan (gitleaks) ──┐
           └─► repo-scan (Trivy fs)   ──┴──► build-and-scan-image (helm lint, docker build, Trivy image)
```

### Taramaların bulduğu ve düzelttiğim sorunlar

İlk yerel taramada iki tür sorun çıktı; pipeline'ı yeşile çevirmek için bunları görmezden gelmek
yerine düzelttim:

1. **İmajda 11 HIGH CVE** (glibc, openssl, zstd, shadow-utils, temel Debian imajından geliyor)
   → Dockerfile'a `apt-get upgrade` eklendi. Sonuç: **0** HIGH/CRITICAL.
2. **Helm chart'ta 5 HIGH yanlış yapılandırma** (KSV-0014, KSV-0118: varsayılan security context, root yetkisi mümkün)
   → Pod'lar sıkılaştırıldı:
   - `runAsNonRoot: true`, `runAsUser: 10001`
   - `readOnlyRootFilesystem: true` (gunicorn için sadece `/tmp` bir `emptyDir` olarak yazılabilir)
   - `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`
   - `seccompProfile: RuntimeDefault`, `automountServiceAccountToken: false`

   Sonuç: **0** bulgu. Sıkılaştırılmış chart k3s'te tekrar deploy edilip test edildi:

```
$ kubectl exec <app-pod> -c app -- sh -c 'id; touch /app/x; touch /tmp/ok && echo tmp-writable'
uid=10001(app) gid=10001(app) groups=10001(app)
touch: cannot touch '/app/x': Read-only file system
tmp-writable
```

### Pipeline sonucu

```
$ gh run view
✓ main CI / Security
✓ Secret scanning (gitleaks) in 6s
✓ Dependency & IaC scan (Trivy) in 38s
✓ Build & scan image (Trivy) in 46s
```

### Pipeline gerçekten hata yakalıyor mu? (deneme)

Ayrı bir deneme repo'sunda sahte bir AWS anahtarı ve eski bir Flask sürümü (`flask==2.0.0`) ile:

```
$ gitleaks git .
RuleID:  aws-access-token
File:    config.env
leaks found: 1                      → exit code 1 (pipeline durur)

$ trivy fs --severity HIGH,CRITICAL --exit-code 1 .
flask  CVE-2023-30861  HIGH  2.0.0 → 2.3.2, 2.2.5
Total: 1 (HIGH: 1)                  → exit code 1 (pipeline durur)
```

### Yerelde çalıştırmak

```bash
brew install gitleaks trivy
gitleaks git .
trivy fs --scanners vuln,secret,misconfig --severity HIGH,CRITICAL .
docker build -t notes-app:test ./app && trivy image --severity HIGH,CRITICAL --ignore-unfixed notes-app:test
```

## Ölçekleme

```bash
# uygulama instance sayısı
helm upgrade notes ./helm/notes-app --set app.replicaCount=5
# PostgreSQL replika sayısı
helm upgrade notes ./helm/notes-app --set postgres.instances=4
```

## Temizlik

```bash
./cleanup.sh
```
