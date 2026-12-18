# Homework: Kubernetes — Notes App (k3s + Helm + CloudNativePG)


I deployed a simple notes app (Python/Flask) on **k3s** with **Helm**. The app runs as
**multiple instances** and uses a PostgreSQL cluster with **1 primary + 2 replicas**,
managed by **CloudNativePG (CNPG)**.

k3s runs on macOS with **k3d** (k3d runs real k3s nodes as Docker containers).
The cluster has 3 nodes: 1 server + 2 agents.

## Requirements

| Requirement | How it is done |
|---|---|
| k3s / Kubernetes (+10) | **k3s v1.36.4+k3s1**, 3 nodes (with k3d v5.9) |
| cnpg: primary + replica(s) | `Cluster` resource with `instances: 3` → 1 primary + 2 streaming replicas, each on a different node |
| helm | CNPG operator installed with its official Helm chart; the app + database installed with my own Helm chart (`helm/notes-app`) |
| multiple instances of the app | `Deployment` with `replicas: 3` (one pod per node) behind a `Service` that balances the load |

## Architecture

```
                     localhost:8080 ──► Service: notes (NodePort 30080)
                                              │
          ┌───────────────────────────────────┼───────────────────────────────────┐
     notes pod (server-0)            notes pod (agent-0)              notes pod (agent-1)
          │ writes                                                    reads │
          ▼                                                                 ▼
   Service: notes-pg-rw                                           Service: notes-pg-ro
          │                                                                 │
   PRIMARY (notes-pg-x) ─────────── streaming replication ──────────► 2 × REPLICA
          └──────────── managed by the CNPG operator (failover, services, secret) ───────────┘
```

- The app sends **writes** to the primary (`notes-pg-rw`) and **reads** to the replicas (`notes-pg-ro`).
- The connection details (user, password, URI) come from the `notes-pg-app` secret that CNPG creates automatically. The password is not stored in any file.
- The home page shows which pod handled the request and which database server was used for reading and writing.

## Files

```
app/                     Flask app + Dockerfile
helm/notes-app/          Helm chart
  values.yaml            replicaCount: 3, postgres.instances: 3
  templates/
    postgres-cluster.yaml   CNPG Cluster (primary + replicas)
    deployment.yaml         App (3 pods, an initContainer waits for the DB, probes)
    service.yaml            NodePort service
deploy.sh                Full setup with one command
cleanup.sh               Deletes everything
```

## Setup

Requirements: Docker Desktop, `k3d`, `kubectl`, `helm` (`brew install k3d helm`).

```bash
./deploy.sh
```

Step by step:

```bash
# k3s cluster: 1 server + 2 agents
k3d cluster create hw --servers 1 --agents 2 -p "8080:30080@server:0" --wait

# CNPG operator (Helm)
helm repo add cnpg https://cloudnative-pg.github.io/charts
helm upgrade --install cnpg cnpg/cloudnative-pg -n cnpg-system --create-namespace --wait

# App image
docker build -t notes-app:1.0.0 ./app
k3d image import notes-app:1.0.0 -c hw

# App + PostgreSQL cluster (Helm)
helm upgrade --install notes ./helm/notes-app
```

App: http://localhost:8080

## Verification (real outputs)

### 1. k3s nodes

```
$ kubectl get nodes
NAME              STATUS   ROLES           VERSION        CONTAINER-RUNTIME
k3d-hw-agent-0    Ready    <none>          v1.36.4+k3s1   containerd://2.3.4-k3s1.36
k3d-hw-agent-1    Ready    <none>          v1.36.4+k3s1   containerd://2.3.4-k3s1.36
k3d-hw-server-0   Ready    control-plane   v1.36.4+k3s1   containerd://2.3.4-k3s1.36
```

### 2. Helm releases

```
$ helm list -A
NAME     NAMESPACE    STATUS    CHART                   APP VERSION
cnpg     cnpg-system  deployed  cloudnative-pg-0.30.0   1.31.0
notes    default      deployed  notes-app-0.1.0         1.0.0
```

### 3. CNPG cluster and pods (spread over 3 nodes)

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

### 4. Services (rw / ro / r services created by CNPG)

```
$ kubectl get svc
NAME          TYPE        CLUSTER-IP      PORT(S)
notes         NodePort    10.43.20.67     80:30080/TCP
notes-pg-r    ClusterIP   10.43.55.65     5432/TCP
notes-pg-ro   ClusterIP   10.43.51.152    5432/TCP
notes-pg-rw   ClusterIP   10.43.106.103   5432/TCP
```

### 5. Replication (on the primary)

```
$ kubectl exec notes-pg-1 -c postgres -- psql -U postgres -tAc \
    "select application_name, state, sync_state from pg_stat_replication"
notes-pg-2|streaming|async
notes-pg-3|streaming|async
```

The replica has the data and is read-only (in recovery mode):

```
$ kubectl exec notes-pg-2 -c postgres -- psql -U postgres -d notes -tAc \
    "select pg_is_in_recovery(), count(*) from notes"
t|3
```

### 6. Reads from a replica, writes to the primary

```
$ curl localhost:8080/api/info
{"notes":3,"pod":"notes-6f4944554d-dp65x",
 "read_db":{"role":"replica","server":"10.42.0.8/32"},
 "write_db":{"role":"primary","server":"10.42.2.8/32"}}
```

### 7. Load balancing: 3 app pods

12 requests to the service:

```
$ for i in $(seq 1 12); do curl -s localhost:8080/api/info; done
   2 notes-6f4944554d-74c9s
   3 notes-6f4944554d-dp65x
   7 notes-6f4944554d-rrlbm
```

### 8. Extra: automatic failover

I deleted the primary pod. CNPG automatically promoted a replica to primary, the deleted
pod came back as a replica, and the app could still write:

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

## Scaling

```bash
# number of app instances
helm upgrade notes ./helm/notes-app --set app.replicaCount=5
# number of PostgreSQL instances
helm upgrade notes ./helm/notes-app --set postgres.instances=4
```

## Cleanup

```bash
./cleanup.sh
```
