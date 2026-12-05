# Install the CoinJoin Scenario Lab with your own account

This guide runs the Lab on your computer using published container images. Emulations
run in Kubernetes; analysis and mainnet jobs run on MetaCentrum PBS compute nodes.
Your computer runs the web interface and the `cj-frontend` orchestration container.
You do not need to clone or build the pipeline, emulator, or analysis repositories.

The examples use the fictional account **`alice`**, home
**`/storage/brno2/home/alice`**, bucket **`alice-coinjoin`**, and Kubernetes namespace
**`alice-coinjoin-ns`**. Replace these with resources assigned to you. Your home may
be on another storage volume. Changing a login in `.env` does not automatically change
paths or buckets in `site/site.json`.

## 1. Arrange access before installing

Obtain these from the relevant service or your project administrator:

| Requirement | What to obtain |
| --- | --- |
| MetaCentrum | An active account, its Kerberos principal such as `alice@META`, PBS access, and your actual shared home path. |
| Kubernetes | An existing namespace on the intended cluster, sufficient quota and permissions, and a kubeconfig usable from the frontend container. |
| CESNET S3 | An existing bucket, endpoint URL, access key ID, and secret access key. Use your own bucket or an explicitly assigned prefix. |
| Published images | Read access to this repository and the container packages used by your installation. |
| Mainnet, if needed | Shared multijob storage and storage quota sufficient for Core, the BlockSci index, block archives, and backups. |

The Lab does not register accounts, allocate namespaces or quotas, or create your S3
bucket. A MetaCentrum password does not grant S3 or Kubernetes access: these use their
own credentials. Service registration and account policies are described in the
[MetaCentrum documentation](https://docs.metacentrum.cz/).

PBS nodes must have the runtime tools the generated jobs invoke: Python 3,
Singularity/Apptainer exposed as `singularity`, `s5cmd`, `tar`, and `zstd` on their
job `PATH`. Streaming backups require `s5cmd` with `pipe` support. Ask the site
administrator to provide a suitable job environment if these are unavailable.
Installing a tool in the local frontend container does not install it on PBS nodes.

For Kubernetes emulations, your permissions must cover quota reads, pods and logs,
services, jobs, the S3 Secret, and creation of the service accounts, config maps,
roles, and role bindings used by the emulator. The Lab's namespace check reports
missing permissions. Provision the namespace first rather than relying on the Lab
to create one.

## 2. Prepare your computer

Use a Linux x86-64 machine with Docker Engine and the Docker Compose plugin. The
current frontend image downloads amd64 tools; this guide does not establish support
for ARM/Apple Silicon or Docker Desktop on Windows/macOS. The frontend uses host
networking and needs IPv6 connectivity to the configured MetaCentrum PBS server.

Check your Docker installation:

```bash
docker version
docker compose version
```

Docker must be usable by your account. Git is needed to clone this deployment
repository. You do not need host installations of Python, Node.js, Kubernetes tools,
or Kerberos. The frontend supplies the client programs, and this repository supplies
the public MetaCentrum Kerberos configuration in `config/krb5.conf`.

If package access requires authentication, run `docker login ghcr.io` and enter a
GitHub credential that can read the required packages at the password prompt.
Logging into the local registry does not authenticate remote PBS nodes or Kubernetes
image pulls; the workload images must also be accessible from those environments.

Clone the repository and create your local configuration files:

```bash
git clone https://github.com/OndrejMan/coinjoin-lab-deploy.git
cd coinjoin-lab-deploy
cp .env.example .env
cp site/site.example.json site/site.json
```

Private repository access must already be granted to your GitHub account. `.env`,
`site/site.json`, and `compose.override.yaml` are ignored by Git. The example site file
names the fictional account `alice`; every value in it is yours to replace.

## 3. Save your local S3 credentials and kubeconfig

Create a dedicated local directory for the S3 credentials:

```bash
mkdir -p "$HOME/.config/coinjoin-lab/aws" "$HOME/.kube"
chmod 700 "$HOME/.config/coinjoin-lab/aws"
```

Using a text editor, save this as `~/.config/coinjoin-lab/aws/credentials`, replacing
the two placeholder values with the keys issued by the S3 service:

```ini
[coinjoin]
aws_access_key_id = YOUR_ACCESS_KEY_ID
aws_secret_access_key = YOUR_SECRET_ACCESS_KEY
```

The profile is named `coinjoin`; the same name will be used in the site configuration.
Keep key values in this credentials file, not in `.env` or `site/site.json`.

Save the kubeconfig supplied for your cluster as `~/.kube/coinjoin.yaml`. If it uses
external certificate files or an authentication executable, those dependencies must
also be available inside the frontend container. A host-only login helper will not
automatically work in the container. Obtain a suitable kubeconfig from your cluster
administrator when necessary.

```bash
chmod 600 "$HOME/.config/coinjoin-lab/aws/credentials" "$HOME/.kube/coinjoin.yaml"
```

Both files must be readable by the container account, which uses UID 1000 in the
standard deployment. If your host account has a different UID, resolve file access
for that container account before starting; do not make credentials world-readable.

## 4. Configure `.env`

Edit `.env`. For the example account on a computer whose local home is
`/home/alice`, the required settings are:

```dotenv
LAB_TAG=latest
FRONTEND_TAG=latest
CJ_FRONTEND_USER=alice
CJ_FRONTEND_HOME=/storage/brno2/home/alice
CJ_KERBEROS_PRINCIPAL=alice@META
KUBECONFIG_FILE=/home/alice/.kube/coinjoin.yaml
S3_CREDENTIALS_DIR=/home/alice/.config/coinjoin-lab/aws
LAB_SITE_FILE=site.json
```

Use the actual absolute paths on your computer for `KUBECONFIG_FILE` and
`S3_CREDENTIALS_DIR`. `CJ_FRONTEND_HOME` is the path of your **remote** MetaCentrum
home, reproduced inside the local container. It is not your local Linux home.

Leave `KRB5_CONFIG_FILE` unset to use the bundled configuration. Only set it when
your site requires a custom `krb5.conf`; it contains server/domain settings, not
your password or ticket.

The default PBS server is `pbs-m1.metacentrum.cz`; change `CJ_PBS_SERVER` only if your
account/site uses another server. Keep the default `LAB_BIND=127.0.0.1` and
`LAB_PORT=5173` for local use. The web interface has no built-in login.

For reproducible deployments, replace `latest` with specific published image tags
that include the features you need. Local source changes are not included in a
published image until that image has been rebuilt and published.

## 5. Configure `site/site.json`

Replace the example contents with your own settings. A complete example is:

```json
{
  "metacentrum": {
    "checkout": "~/coinjoin-pipeline",
    "namespace": "alice-coinjoin-ns",
    "namespaces": ["alice-coinjoin-ns", "alice-test-ns"],
    "kubeconfig": "/storage/brno2/home/alice/.kube/coinjoin.yaml",
    "artifactUri": "s3://alice-coinjoin/runs",
    "endpoint": "https://s3.cl4.du.cesnet.cz",
    "secret": "coinjoin-s3-credentials",
    "credentialsFile": "/storage/brno2/home/alice/.aws/credentials",
    "profile": "coinjoin",
    "principal": "alice@META",
    "conductorQueue": "oven",
    "conductorModules": ["kubectl/1.22.2"],
    "queueModules": ["node-js/22.11.0-gcc-10.2.1-dkhprr3", "kubectl/1.22.2"]
  },
  "mainnet": {
    "coreRoot": "/scratch/multijob-brno/alice/bitcoin-mainnet",
    "rootUri": "s3://alice-coinjoin/bitcoin-mainnet",
    "stateUri": "s3://alice-coinjoin/bitcoin-mainnet/sync",
    "notebookStorageUri": "s3://alice-coinjoin/bitcoin-mainnet/sync/notebook-storage.json",
    "coreBackupUri": "s3://alice-coinjoin/bitcoin-mainnet/core-checkpoint",
    "indexDir": "/scratch/multijob-brno/alice/blocksci-mainnet",
    "notebookRoot": "/scratch/multijob-brno/alice/mainnet-notebook",
    "indexBackupUri": "s3://alice-coinjoin/bitcoin-mainnet/blocksci-index",
    "indexStateUri": "s3://alice-coinjoin/bitcoin-mainnet/index",
    "multijob": "brno",
    "blocksUri": "s3://alice-coinjoin/bitcoin-mainnet/blocks",
    "dumplingsUri": "s3://alice-coinjoin/bitcoin-mainnet/dumplings",
    "explorerUri": "s3://alice-coinjoin/bitcoin-mainnet/explorer",
    "scanScript": "~/coinjoin-pipeline/scripts/metacentrum_mainnet_coinjoin_scan.py"
  }
}
```

Use your assigned S3 endpoint and storage location. If you change the multijob
location, change both `multijob` and the corresponding `/scratch/multijob-.../` paths.
The mainnet worker's state, Core backup, index backup, block archive, and Dumplings
prefixes must be separate; do not nest one of those prefixes inside another.

The configuration files have different purposes:

| Setting | Meaning |
| --- | --- |
| `.env: KUBECONFIG_FILE` | File on your computer, mounted into `cj-frontend`. |
| `.env: S3_CREDENTIALS_DIR` | Local directory containing the file named `credentials`. |
| `site: metacentrum.kubeconfig` | Path used inside the frontend and, when needed, on remote PBS nodes. |
| `site: metacentrum.credentialsFile` | S3 credentials path used inside the frontend and on remote PBS nodes. |
| `site: metacentrum.artifactUri` | Root of emulation/analysis runs in your S3 bucket. |
| `site: metacentrum.secret` | Existing Kubernetes Secret used by emulation uploaders. |
| `site: metacentrum.namespace` | Kubernetes namespace that new runs use until Settings changes it. |
| `site: metacentrum.namespaces` | Namespaces that Settings offers to choose from; any other can still be typed in. |
| `site: mainnet.*` | Your mainnet storage paths and S3 prefixes. These are not derived from the login. |

`checkout` and `scanScript` resolve to the pipeline shipped in the frontend image.
This guide uses **Frontend container** throughout. Keep both principal settings
consistent: `.env: CJ_KERBEROS_PRINCIPAL` and
`site: metacentrum.principal`.

Every key is required and nothing is inherited: the images hold no account or storage
of their own. A missing file, a missing or unknown key and a value that is not a string
stop the Lab at startup with a message that names it. `conductorQueue` names the PBS
queue of the two jobs that work for the Lab on MetaCentrum, the job that drives one run and
the job that ticks the experiment queue (`oven`). Both run with the node's own Python,
`s5cmd` and PBS client after loading MetaCentrum's environment modules: `conductorModules`
(its `kubectl`) and `queueModules` (its Node.js and `kubectl`), so nothing is downloaded or
converted on MetaCentrum and no image is needed there. No source checkout or container
rebuild is needed to supply a different site file.

## 6. Start the containers and sign in

Validate the Compose configuration, download images, and start the application:

```bash
docker compose config --quiet
docker compose pull
docker compose up -d
docker compose ps
docker exec -it cj-frontend cj-kinit
```

Enter your MetaCentrum password at the `kinit` prompt. This creates a ticket inside
the frontend container; your password is not entered in the web interface. Check it:

```bash
docker exec cj-frontend klist -f
```

The principal should be your account and the ticket should be renewable. The
container renews it hourly while renewal is allowed. `7d` is the requested renewal
window, not a guarantee that one ticket remains valid for seven days without renewal.
When renewal is no longer possible, run `cj-kinit` again. A ticket on your host
computer is separate from this container's ticket.

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Do not launch a remote run until
the remaining remote credentials and Kubernetes Secret have been prepared.

## 7. Put the credentials where PBS nodes can read them

The local container's `/storage/brno2/home/alice` is a Docker volume. It is **not**
a mount of the actual MetaCentrum storage. Its locally linked credentials do not
become visible to remote compute nodes.

Using your account's supported file-transfer method outside the Lab, upload your
dedicated local S3 credentials file and kubeconfig to exactly the paths in
`site/site.json`:

| Local file | Remote destination in this example |
| --- | --- |
| `~/.config/coinjoin-lab/aws/credentials` | `/storage/brno2/home/alice/.aws/credentials` |
| `~/.kube/coinjoin.yaml` | `/storage/brno2/home/alice/.kube/coinjoin.yaml` |

In a session on MetaCentrum, prepare the remote directories before uploading:

```bash
mkdir -p /storage/brno2/home/alice/.aws /storage/brno2/home/alice/.kube
chmod 700 /storage/brno2/home/alice/.aws /storage/brno2/home/alice/.kube
```

After uploading, set the remote file permissions:

```bash
chmod 600 /storage/brno2/home/alice/.aws/credentials \
  /storage/brno2/home/alice/.kube/coinjoin.yaml
```

These commands are for your real MetaCentrum storage, not the similarly named
directories in the local container. Use the same S3 profile (`coinjoin`) and keys as
in the local file. When rotating those keys, update the local file, remote file,
and Kubernetes Secret together.

You perform this upload explicitly. The Lab does not copy credentials to or from
MetaCentrum automatically. PBS jobs use the remote S3 file to download inputs and
upload outputs. The remote kubeconfig is required by the job that drives a run: it
starts the emulation in Kubernetes from MetaCentrum, so that a run does not need this
computer after it was launched. Kerberos access to PBS does not replace either file.

## 8. Create the Kubernetes S3 Secret

Skip this step if your administrator has already provisioned the Secret named in
`metacentrum.secret` with the same keys. Otherwise, use the tools inside the frontend
container, so no local `kubectl` installation is needed:

```bash
docker exec -it --user 1000:1000 cj-frontend bash
```

Run the following **inside that container**, after adjusting the example namespace
and paths. The temporary file is created privately from your credentials file, so
the key values do not need to appear in shell command arguments:

```bash
set -euo pipefail
umask 077
cj_secret_env=$(mktemp)
trap 'rm -f "$cj_secret_env"' EXIT
python3 - /storage/brno2/home/alice/.aws/credentials coinjoin "$cj_secret_env" <<'PY'
import configparser
import sys
from pathlib import Path

config = configparser.ConfigParser(interpolation=None)
if not config.read(sys.argv[1]):
    raise SystemExit("Cannot read the S3 credentials file")
profile = config[sys.argv[2]]
Path(sys.argv[3]).write_text(
    "S3_ACCESS_KEY_ID=" + profile["aws_access_key_id"] + "\n"
    "S3_SECRET_ACCESS_KEY=" + profile["aws_secret_access_key"] + "\n"
    "S3_DEFAULT_REGION=us-east-1\n"
)
PY

kubectl --kubeconfig /storage/brno2/home/alice/.kube/coinjoin.yaml \
  -n alice-coinjoin-ns create secret generic coinjoin-s3-credentials \
  --from-env-file="$cj_secret_env" --dry-run=client -o yaml | \
kubectl --kubeconfig /storage/brno2/home/alice/.kube/coinjoin.yaml \
  -n alice-coinjoin-ns apply -f -

rm -f "$cj_secret_env"
exit
```

This creates or updates the named Secret in your existing namespace. It does not
create the namespace or grant permissions. If either command fails, resolve the
reported access or configuration error before launching an emulation.

## 9. Verify access and run a small experiment

In the Lab's **Settings**, select **Frontend container** and your Kubernetes
namespace. The frontend container is the `cj-frontend` container on your own computer. Keep this frontend selected for
the following steps.

Save the namespace setting and resolve any permission errors. Check the Lab's
connection/ticket status. A valid Kerberos ticket confirms PBS authentication;
it does not by itself prove S3 or Kubernetes access.

For your first end-to-end run:

1. Choose a small included scenario with the desired engine in the scenario/experiment UI.
2. Review the generated configuration: your namespace, bucket, credentials paths,
   resource requests, and a fresh run ID must be used.
3. Select the full emulation and analysis workflow if you want a comparison report.
4. Launch it and follow the run's live log and individual stages.
5. Confirm that the emulation uploads its artifacts, PBS analyses complete, and
   the resulting report appears in the run view.

The full workflow launches a Kubernetes emulation, uploads its artifacts to S3,
then submits the configured PBS analysis/report jobs. The submitting container must
stay running while it orchestrates the workflow. Queue waiting is normal and is
separate from a failed stage. CPU/RAM quotas and PBS availability determine how soon
jobs start; the Lab cannot guarantee immediate allocation.

The first successful run under your own account is the deployment check. Configuration
validation alone does not prove that all remote services, images, and node tools work.

## 10. Mainnet synchronization and Jupyter

The **Mainnet** page uses the storage paths in `mainnet.*`. A new bucket has no
existing blockchain, index, or baseline. Start a synchronization to produce them,
or arrange a compatible dataset explicitly. The first synchronization downloads
and indexes history and can take substantial time and storage.

The default target `400000` exercises Dumplings, whose mainnet scan starts at
`336861`. The target is a stopping threshold and the final frozen height can be
higher. An empty target requests the current chain tip. No cron is installed:
you start subsequent synchronizations manually.

After a completed synchronization, open **Notebook over the index**, choose its
CPU/RAM/walltime and data source, and submit the notebook job. It reads an existing
index; it does not parse the blockchain again. With the default scratch option,
the job restores the index from its S3 backup. Scratch space must fit the unpacked
index, and RAM must fit the analysis you actually perform.

Open the notebook link once its PBS job is running. Container notebook support must
be present in the published Lab, frontend, and pipeline images you selected. The
connection transport is documented in the README's [Jupyter section](README.md#jupyter-on-metacentrum).
The assigned node must be reachable from this computer over SSH and permit
your Kerberos login; a valid PBS ticket alone does not prove this network access.

Save your notebook in JupyterLab. The default notebook directory is under your real
MetaCentrum home (`coinjoin-notebooks/<run-id>`); a custom notebook directory must
already exist on shared storage. Closing the browser tab does not stop the PBS job.
Use the Lab's stop action when finished; PBS also stops it when walltime expires.
When the job ends it uploads the saved files to the run's `blocksci-notebooks_data`
in S3 and, once that copy is verified, removes the default directory from your home;
a custom directory stays. The Lab's **Notebooks** page opens the uploaded files as
text and can start a new job from one. The in-memory Python session ends with the job.

## Daily use, updates, and retained data

- Start existing containers with `docker compose up -d` and renew login with
  `docker exec -it cj-frontend cj-kinit` when needed.
- Read local service logs with `docker compose logs --tail=100 frontend lab`.
- To sign out of PBS access, run
  `docker exec --user 1000:1000 cj-frontend kdestroy`. This removes the ticket;
  it does not cancel already submitted remote jobs or close existing connections.
  Stop the relevant runs/notebooks separately before signing out.
- Update using `git pull`, `docker compose pull`, then `docker compose up -d`. Runs
  and the experiment queue are PBS jobs on MetaCentrum and go on while the containers are
  recreated, stopped or this computer is off; recreating the frontend only interrupts a
  submission in flight, open notebook tunnels and a re-analysis or mainnet
  synchronization it is waiting on.
- After changing `.env` or `site/site.json`, recreate the services with
  `docker compose up -d --force-recreate`, between runs. The site configuration
  is loaded at startup.
- `docker compose down` stops the local deployment. It does not cancel
  Kubernetes/PBS work: launched runs finish and queued drafts keep starting. Start the
  containers again, here or on another computer with the same site file, to see or stop
  them. Named volumes retain run records, downloads, the
  frontend home, and tickets; do not add `--volumes` when you want to keep them.
- Mainnet synchronization keeps its working dataset on the multijob by default, so
  later jobs can read the retained copy. Turn on **Empty the multijob after the
  synchronization** to clear it once the backups are complete. Multijob is temporary
  storage either way; S3 backups are the recovery source. Do not remove evidence or
  backups as part of an application update.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Git clone or image pull is denied | Repository/package access and `docker login ghcr.io`. |
| Container fails before startup | Required `.env` values, the local kubeconfig/credentials files, valid site JSON, and read access for UID 1000. |
| `krb5.conf` bind mount fails | Keep `config/krb5.conf` from this repository, or correct `KRB5_CONFIG_FILE`. A custom path must name an existing file. |
| Wrong principal or no ticket | Match both configured principals and run `cj-kinit` inside the container. Host tickets are separate. |
| Renewal or GSS authentication fails | Run `klist -f`, obtain a fresh renewable ticket, and check the PBS server configuration. |
| PBS connection times out | IPv6 routing/firewall access from the frontend container, PBS hostname, and service availability. |
| S3 denies access | Endpoint, bucket, profile, key permissions, and consistency of local/remote/Kubernetes copies. |
| Namespace check fails | Correct cluster/context, existing namespace, quota, and the reported RBAC permissions. |
| Kubernetes upload fails | The configured Secret exists in that namespace and has `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`. |
| PBS job cannot read credentials | The file must exist on actual MetaCentrum shared storage at the configured path. The local Docker volume is separate. |
| PBS job reports a missing program | Runtime tools must be available on the compute node's job `PATH`, not only in `cj-frontend`. |
| A job cannot pull a workload image | Confirm that the specific image/tag exists and is accessible from that remote environment. |
| Jupyter stays queued or starting | Check PBS allocation, index restore progress, remote credentials, and matching image versions. |
| Jupyter tunnel cannot connect | The transport's node/network reachability and Kerberos SSH policy. Do not assume successful `qsub` proves SSH access. |
| Changes to site settings are ignored | Recreate the containers after editing; existing runs retain their original frontend and settings. |

When requesting help, include the affected run ID, stage, image tags, and the relevant
error lines. Keep passwords, S3 keys, kubeconfig contents, Kerberos caches, and private
Jupyter connection metadata out of shared logs and issue reports.
