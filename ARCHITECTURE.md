# Architecture of a deployment

Based on this repository's `compose.yaml`, cj-frontend's `Dockerfile` and
`run.sh`, the Lab's `server/frontend_remote.py` and coinjoin-pipeline's `docs/architecture.md`.
It shows what runs where, what each container mounts, and which jobs and images run on
MetaCentrum.

The four source choices in `.env` default to `image`. The tables below describe
these defaults. [Development](#development) explains how Compose selects
local code and builds dependencies.

## Who talks to whom

```mermaid
flowchart LR
  user["Browser or agent (MCP)"]
  subgraph host["This machine: docker compose"]
    subgraph lab["lab (scenario-lab)"]
      ui["UI, API, MCP"]
      explorer["CoinJoin Explorer<br/>local regtest export · mainnet HTML viewer"]
    end
    fe["frontend (cj-frontend)<br/>cjp, kubectl, qsub, s5cmd<br/>network: host"]
  end
  subgraph meta["MetaCentrum and CESNET"]
    s3[("CESNET S3<br/>run prefixes, index, logs")]
    oven["PBS queue oven<br/>conductor job per run, queue job"]
    k8s["Kubernetes namespace<br/>emulation Job"]
    pbs["PBS<br/>analysis jobs under Apptainer"]
  end
  ghcr[("ghcr.io/ondrejman")]
  user -->|"HTTP :5173, /mcp"| ui
  ui --> explorer
  ui -->|"Unix socket frontend.sock"| fe
  ui -->|"s5cmd: list, read, download"| s3
  s3 -->|"regtest analysis or mainnet HTML"| explorer
  fe -->|"s5cmd: bundles, queue commands"| s3
  fe -->|"qsub, qstat, qdel (Kerberos)"| oven
  fe -->|"qsub: re-analyses, mainnet, notebooks"| pbs
  fe -->|"kubectl: namespace checks"| k8s
  oven -->|"kubectl apply"| k8s
  oven -->|"qsub, depend=afterok"| pbs
  oven <-->|"bundle, state, markers"| s3
  k8s -->|"uploader sync"| s3
  pbs <-->|"inputs, outputs, markers"| s3
  ghcr -.->|"docker pull"| host
  ghcr -.->|"image pull"| k8s
  ghcr -.->|"docker:// in Apptainer"| pbs
```

- **Browser or agent → lab.** The page and the MCP endpoint `/mcp` share one port, bound to
  `127.0.0.1` by default.
- **lab → frontend.** An owner-only Unix socket in the shared `frontend-socket` volume. Each
  request carries the Lab's program (`server/frontend_remote.py` with the site constants) and
  the operation; the frontend runs it as `python3 -c` and returns its JSON line. The frontend
  image therefore holds nothing of the Lab.
- **lab → S3.** Run listing, run files and downloads go straight from the Lab with its own
  `s5cmd` and `~/.aws/credentials`. The frontend never relays run data.
- **CoinJoin Explorer.** Its `cj_browser` sources ship in the Lab image. The Lab renders
  regtest pages from the local `coinjoin_tx_info.json`, downloading the analysis from S3
  when needed. For mainnet, the Lab ships those sources with the Dumplings baseline job
  on PBS and serves the finished pages after downloading them from S3.
- **frontend → MetaCentrum.** S3 with `s5cmd`, Kubernetes with `kubectl` and the namespace's
  kubeconfig, PBS with the OpenPBS client and the container's Kerberos ticket (interactive
  `cj-kinit` or optional automatic login, hourly renewal). The container uses host networking.
  The frontend connects directly to PBS. It serializes `qstat` reads and checks
  local I/O, memory and disk pressure before opening a connection, except
  for `qdel` so that cancellation remains possible under load.
  PBS runs independently of the frontend.
- **PBS jobs that work for the Lab.** A run is driven by its **conductor job** and the
  experiment queue by the **queue job**, both in the site's `conductorQueue` (`oven`), with
  the node's Python, `s5cmd` and PBS client, the site's modules for `kubectl` and Node.js,
  and the ticket PBS gives the job. A launched run and a started queue therefore go on
  while this machine is off.
- **Kubernetes → S3 → PBS.** The stages hand data to each other only through the run's S3
  prefix. A PBS node sees no shared run directory: each job downloads its inputs, runs its
  image under Apptainer, uploads its outputs and a `done` or `failed` marker.
- **Images.** Docker on this machine pulls `scenario-lab` and `cj-frontend`. The pipeline pins
  every stage image to its registry digest at submission, so the jobs run `name@sha256:`.
- **Jupyter.** A notebook is its own PBS job. The frontend opens an SSH tunnel with its ticket
  directly to the compute node and relays HTTP and WebSocket traffic through the same socket.

## Mounts and volumes

### lab: `ghcr.io/ondrejman/scenario-lab`, port `${DANGEROUS_LAB_BIND}:${LAB_PORT}` → 5173

| In the container | Source | Holds |
|---|---|---|
| `/workspace/lab-runs` | volume `lab-runs` | drafts, launched run records, settings, PBS usage (the queue is in S3) |
| `/workspace/metacentrum-data` | volume `lab-downloads` | downloaded runs |
| `/workspace/aws` | host `${S3_CREDENTIALS_DIR:-~/.aws}`, read-only | S3 key |
| `/workspace/site` | host `${LAB_SITE_DIR:-./site}`, read-only | `site.json` |
| `${LAB_MCP_FILES_DIR}` | volume `mcp-files`, or that host directory | files saved by MCP tools |
| `/workspace/coinjoin-scenarios` | volume `scenarios`, or host `${LAB_SCENARIOS_DIR}` | your scenario catalogue: scenarios, prepared notebooks, recorded fin runs (empty by default) |
| `/workspace/scenario-lab/.frontend-container` | volume `frontend-socket` | socket to the frontend |

In the image: CoinJoin Explorer, `s5cmd`, Python for the scenario generator. No scenario
catalogue: it is each user's data, so the Lab starts with an empty one.

### frontend: `ghcr.io/ondrejman/cj-frontend`, `network_mode: host`

| In the container | Source | Holds |
|---|---|---|
| `/secrets/aws` | host `${S3_CREDENTIALS_DIR:-~/.aws}`, read-only | S3 key, linked to the site's `metacentrum.credentialsFile` |
| `/secrets/kube/kubeconfig.yaml` | host `${KUBECONFIG_FILE}`, read-only | namespace kubeconfig, linked to `metacentrum.kubeconfig` |
| `/etc/krb5.conf` | host `${KRB5_CONFIG_FILE:-./config/krb5.conf}`, read-only | MetaCentrum realm |
| `/workspace/site` | host `${LAB_SITE_DIR:-./site}`, read-only | `site.json` |
| `/krb` | volume `frontend-ticket` | Kerberos ticket, renewal record, persistent logout and blocked login flags |
| `/run/secrets/kerberos` | `${CJ_KERBEROS_DIR:-./.secrets/kerberos}`, read-only | Optional `password` file for the frontend launcher |
| `${CJ_FRONTEND_HOME}` | volume `frontend-home` | the frontend's home: the Lab's run directories |
| `/workspace/coinjoin-pipeline/scenarios/lab` | volume `frontend-lab-scenarios` | scenarios the Lab saves per run |
| `/workspace/coinjoin-pipeline/examples/lab` | volume `frontend-lab-examples` | experiment files the Lab saves per run |
| `/workspace/coinjoin-pipeline/coinjoin-runs` | volume `frontend-runs` | the pipeline's run directories |
| `/run/cj-frontend` | volume `frontend-socket` | the socket it serves |

In the image: `coinjoin-pipeline-runtime` pinned by digest (Python 3.12, the pipeline and its
dependencies in `/workspace/coinjoin-pipeline`), the OpenPBS 23.06.06 client with GSS,
`kubectl`, `s5cmd`, the Kerberos client and OpenSSH.

## What runs on MetaCentrum

```mermaid
flowchart TB
  fe["cj-frontend"]
  subgraph job["Kubernetes Job: one pod, shared emptyDir"]
    pre["prefix-preflight (init)<br/>coinjoin-pipeline-uploader"]
    ctl["controller<br/>emulator-manager"]
    up["uploader<br/>coinjoin-pipeline-uploader"]
  end
  subgraph engine["Engine pods created by the controller"]
    btc["btc-node<br/>regtest bitcoind"]
    was["Wasabi<br/>wasabi-backend, wasabi-coordinator,<br/>wasabi-client per wallet"]
    jm["JoinMarket<br/>irc-server, joinmarket-client-server"]
  end
  s3[("S3 run prefix")]
  subgraph pbs["PBS jobs under Apptainer"]
    bs["blocksci-complete<br/>blocksci, -parse, -analyze"]
    ca["coinjoin-analysis"]
    cm["coinjoin-mappings-enumerator,<br/>coinjoin-mappings-sake"]
    ur["unified-report<br/>python:3.12-slim, exporters from S3"]
  end
  subgraph oven["PBS queue oven: node tools and MetaCentrum modules"]
    cond["conductor job<br/>cjp run --drive, one per run"]
    queue["queue job<br/>the Lab's experiment queue"]
  end
  fe -->|"bundle to S3, qsub"| cond
  fe -->|"bundle to S3, qsub"| queue
  queue -->|"launches queued runs"| cond
  cond -->|"kubectl apply"| job
  ctl --> engine
  up -->|"sync, then .k8s/upload.done"| s3
  cond -->|"qsub, depend=afterok"| pbs
  s3 <--> pbs
  s3 <-->|"state, commands, markers"| oven
```

The frontend stages a run, uploads a bundle (the pipeline's source, the resolved experiment,
the scenario) to `<run>/.pipeline/conductor/` and submits the conductor job; the job starts
the emulation, waits for the upload and submits and watches the analyses, then writes a
`done` or `failed` marker. A conductor that PBS killed leaves the run where it was and the
Lab offers **Continue**. The queue job reads commands the Lab wrote to
`lab-queue/<login>/` of the bucket, launches the queued drafts that fit the limit and the
quota, writes the queue's state there and ends by itself when nothing is left to move.

The Job also owns its ServiceAccount, ConfigMap with the scenario, Role, RoleBinding and the
run's temporary S3 Secret, so deleting it removes them. The stage graph:

```text
kubernetes-emulation ─┬─ coinjoin-analysis ─┬─ coinjoin-mappings ─┐
  (Kubernetes Job)    │                     └─────────────────────┤
                      └─ blocksci … ──────────────────────────────┴─ unified-report
```

The mainnet synchronization is a separate chain of up to six PBS jobs (restore, producer with
Bitcoin Core and Dumplings, BlockSci, checkpoint, pack, clear) that shares no data with the
emulation runs.

## Development

The two service pairs use independent source switches. The reusable definitions
in `sources.yaml` are loaded through `extends` so they never run as separate
containers. `compose.yaml` selects the Lab variant by `LAB_SOURCE` and
`EXPLORER_SOURCE`. The Lab mounts local code with a separate `node_modules`
volume. When both sources are local, its Dockerfile builds the `deploy` target
with the Explorer repository as a named context. This target also prepares
writable directories for fresh data volumes.

The frontend file in `compose/` is selected by `FRONTEND_SOURCE` followed by
`PIPELINE_SOURCE`. Only the local/local file adds the build-only service
`pipeline-runtime` at scale zero. The local frontend builds on this runtime
or the one pinned in its Dockerfile. Either frontend can mount a live pipeline.

`LAB_SITE_DIR` and `FRONTEND_SOCKET_DIR` apply to both containers. Host paths
for the catalogue, run records, downloads and pipeline runs are independent
of these choices. See [Storage and migration](README.md#storage-and-migration).
