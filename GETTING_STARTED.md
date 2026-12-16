# Install the CoinJoin Scenario Lab with your own account

This guide covers `prod` using published container images.
For local builds use [the development profile](README.md#local-development) in the same project. Emulations
run in Kubernetes; analysis and mainnet jobs run on MetaCentrum PBS compute nodes.
Your computer runs the web interface and the `cj-frontend` container that submits work to MetaCentrum.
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
services, jobs, and creation of the service accounts, config maps, roles and role
bindings used by the emulator. Secret permissions depend on the
[mode you choose](#8-choose-the-kubernetes-s3-secret-mode). The Lab's namespace check reports
missing permissions. Provision the namespace first rather than relying on the Lab
to create one.

## 2. Prepare your computer

Use a Linux machine with Docker Engine and the Docker Compose plugin. For native ARM64,
choose tags that include `linux/arm64` for both `scenario-lab` and `cj-frontend`.
Each repository's GitHub Actions workflow builds only `linux/amd64` when `BUILD_ARM`
is unset. Setting the repository variable `BUILD_ARM=true` adds `linux/arm64` to future
builds. Existing images keep their original platforms until rebuilt.

This guide does not establish support for Docker Desktop on Windows or macOS.
The frontend uses host networking and needs connectivity to the configured
MetaCentrum PBS server.

Check your Docker installation:

```bash
docker version
docker compose version
```

Docker must be usable by your account. Git is needed to clone this deployment
repository. No host installation of Python is needed. The
frontend supplies the client programs, and this repository supplies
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
COMPOSE_PROFILES=prod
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
account/site uses another server. Leave `DANGEROUS_LAB_BIND` unset (localhost only) and keep
`LAB_PORT=5173` for local use. The web interface has no built-in login.

For SSH fallback, set `CJ_QSTAT_SSH_HOST` in `.env` to a trusted login
host for the same PBS cluster. Use a frontend image with `pbs_client.py`. First verify
the host key independently and ensure it is in the frontend account's known_hosts.
After a direct connection error the container runs the query once via `ssh -K`,
delegating its Kerberos ticket to that host. SSH rejects unknown or changed keys.
An empty host disables the fallback. By default only `qstat` uses it.

Set `CJ_PBS_SSH_WRITES=1` to allow the Lab to submit scripts and cancel jobs
through the same host. The host needs Python 3 and the PBS commands. Recreate
the frontend after changing these settings. A direct `qstat -B` check selects
the route before each write. If the reply is lost, check PBS before retrying.

To suspend direct access on a frontend with this feature, place an empty
`pbs-direct.disabled` file next to `frontend.sock` in the shared socket directory
(`.frontend-container/` of the Lab checkout in development). The wrappers then
skip direct requests and probes. Only already permitted SSH operations can run.
This takes effect on the next command and persists across restarts with that
directory. Keep it in place until the PBS operator confirms direct access can resume.

The two `latest` tags can change at different times. For a repeatable deployment
follow [Checking a release and rolling back](README.md#checking-a-release-and-rolling-back).
Use both environment files on each `up` while keeping the pair pinned.

## 5. Configure `site/site.json`

Replace every value of the copied `site/site.example.json` (user `alice`) with your own.
Keep its keys: each one is required.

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
| `site: metacentrum.secret` | Required name in the site file. Only the `existing` mode uses this name to look up a Kubernetes Secret. |
| `site: metacentrum.namespace` | Kubernetes namespace that new runs use until Settings changes it. |
| `site: metacentrum.namespaces` | Namespaces that Settings offers to choose from; any other can still be typed in. |
| `site: metacentrum.conductorQueue` | PBS queue of the job that drives a run and of the job that ticks the experiment queue (`oven`). |
| `site: metacentrum.conductorModules` | MetaCentrum environment modules the run's job loads: its `kubectl`. |
| `site: metacentrum.queueModules` | Modules the queue job loads: its Node.js and `kubectl`. |
| `site: mainnet.*` | Your mainnet storage paths and S3 prefixes. These are not derived from the login. |

`checkout` and `scanScript` resolve to the pipeline shipped in the frontend image.
Keep both principal settings
consistent: `.env: CJ_KERBEROS_PRINCIPAL` and
`site: metacentrum.principal`.

Every key is required and nothing is inherited: the images hold no account or storage
of their own. A missing file, a missing or unknown key and a value that is not a string
stop the Lab at startup with a message that names it. Every value is a string except
`namespaces`, `conductorModules` and `queueModules`, which are lists of strings. The two
jobs on `oven` run with the node's own Python, `s5cmd` and PBS client and the modules
listed, so no image is needed for them; the example's module versions are MetaCentrum's
of December 2026, and `module avail kubectl` on a frontend lists the current ones. No
source checkout or container rebuild is needed to supply a different site file.

## 6. Start the containers and sign in

If you want automatic login at startup, prepare the optional file below first.
Run these commands from `coinjoin-lab-deploy`:

```bash
docker compose config --quiet
docker compose up -d
docker exec cj-frontend cj-auth-status
```

In manual mode run `docker exec -it cj-frontend cj-kinit` if you need a ticket.
The frontend renews it hourly for up to seven days. The Lab never asks for a password.

### Optional automatic sign-in

Both `dev` and `prod` use the same directory. To keep interactive login, leave
it empty. To enable automatic login, create `.secrets/kerberos/` with mode 0700
before the first start and save the password in `password` (one line, mode 0600).
Compose can create a missing directory as root. To use another directory set
`CJ_KERBEROS_DIR` in `.env` and recreate the frontend. Keep this dedicated directory
outside Lab mounts and build contexts. Host and Docker administrators can read
the plaintext. Never put the password in `.env`.

The frontend checks the file at startup and on its timer. To use a new or
replaced file immediately, run `docker exec cj-frontend cj-login`. A rejected
password pauses attempts until you correct the file and run that command again.
`docker exec cj-frontend cj-logout` signs out across restarts even with the file
present. Removing the file leaves the current ticket and its renewal intact.

**Upgrading:** use a frontend image that supports directory mounts. Replace
`dev-auto` or `prod-auto` with `dev` or `prod`. Remove the old `COMPOSE_FILE`
and `CJ_PASSWORD_FILE` settings. For automatic login move the old
`.secrets/metacentrum_password` to `.secrets/kerberos/password` before recreating
the service. Keep the existing project name to retain its volumes.

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Complete steps 7 and 8 before
launching a remote run.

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
in the local file. When rotating those keys, update both files. If you use
`existing` mode, also update the named Secret in each selected namespace.

You perform this upload explicitly. The Lab does not copy credentials to or from
MetaCentrum automatically. PBS jobs use the remote S3 file to download inputs and
upload outputs. The remote kubeconfig is required by the job that drives a run: it
starts the emulation in Kubernetes from MetaCentrum, so that a run does not need this
computer after it was launched. Kerberos access to PBS does not replace either file.

## 8. Choose the Kubernetes S3 Secret mode

The setting in **Settings → Execution settings** applies to all selected namespaces.

**Temporary Secret for each run (recommended)** is the default (`per-run`).
The pipeline creates a Secret from the configured S3 profile for each emulation
and deletes it after upload. You need `create`, `list`, `patch` and `delete` on
Secrets in each namespace. Skip the commands below and go to
[step 9](#9-verify-access-and-run-a-small-experiment).

**Secret kept in the namespace** (`existing`) reuses the Secret named by
`metacentrum.secret`. You need `get` on that Secret in every selected namespace.
The pipeline leaves it in place. If your administrator has already provisioned
it in each namespace, go to step 9.

### Optional setup for existing mode

If you manage the Secret yourself, use the frontend container to provision it
in each selected namespace before switching to `existing`. Adjust the example
Secret name to match `metacentrum.secret`.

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

In **Settings → Execution settings**, select your Kubernetes namespaces and the
Secret mode from step 8. Save the settings and resolve any permission errors.
The Lab checks permissions in each namespace. In `existing` mode it also checks
that the named Secret exists, without validating the keys inside it. Check the Lab's
connection/ticket status. A valid Kerberos ticket confirms PBS authentication;
it does not by itself prove S3 or Kubernetes access.

For your first end-to-end run:

1. Open a small scenario with the desired engine in the scenario/experiment UI. The image
   ships no scenario catalogue: with an empty `scenarios` volume the editor starts from a
   three-wallet scenario you can edit, or point `LAB_SCENARIOS_DIR` at your own catalogue
   (layout in coinjoin-scenarios/README.md).
2. Review the generated configuration: your namespace, bucket, credentials paths,
   resource requests, and a fresh run ID must be used.
3. Select the full emulation and analysis workflow if you want a comparison report.
4. Launch it and follow the run's live log and individual stages.
5. Confirm that the emulation uploads its artifacts, PBS analyses complete, and
   the resulting report appears in the run view.

The full workflow launches a Kubernetes emulation, uploads its artifacts to S3,
then submits the configured PBS analysis/report jobs. A PBS job on MetaCentrum (the run's
conductor) does all of that; the frontend only submits it, and the Lab follows it. Queue waiting is normal and is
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
  `docker exec cj-frontend cj-logout`. This removes the ticket and pauses login and
  renewal across restarts. It does not cancel already submitted jobs or close existing connections.
  Stop the relevant runs/notebooks separately before signing out.
- Update deployment files with `git pull`. Each `docker compose up -d` checks both
  image tags on GHCR, so keep Docker signed in for private images. The
  README's [Updating](README.md#updating) says what recreating the frontend interrupts.
- After changing `.env` or `site/site.json`, recreate the services with
  `docker compose up -d --force-recreate`. The site configuration is loaded at
  startup; launched runs and a running queue job keep the settings they were submitted with.
- `docker compose down` stops the local deployment. It does not cancel
  Kubernetes/PBS work: launched runs finish and queued drafts keep starting. Start the
  containers again, here or on another computer with the same site file, to see or stop
  them. Named volumes retain run records, downloads, the frontend home, and tickets; do not add `--volumes` when you want to keep them.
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
| PBS connection times out | Routing/firewall access from the frontend container, PBS hostname, and service availability. |
| S3 denies access | Check the endpoint, bucket, profile, key permissions and both credentials files. In `existing` mode also check the named Secret. |
| Namespace check fails | Correct cluster/context, existing namespace, quota, and the reported RBAC permissions. |
| Kubernetes upload fails | In `per-run` mode check Secret permissions and the PBS credentials file. In `existing` mode check that the named Secret in the run's namespace has `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`. |
| PBS job cannot read credentials | The file must exist on actual MetaCentrum shared storage at the configured path. The local Docker volume is separate. |
| PBS job reports a missing program | Runtime tools must be available on the compute node's job `PATH`, not only in `cj-frontend`. |
| A job cannot pull a workload image | Confirm that the specific image/tag exists and is accessible from that remote environment. |
| Jupyter stays queued or starting | Check PBS allocation, index restore progress, remote credentials, and matching image versions. |
| Jupyter tunnel cannot connect | Whether this computer reaches the compute node, and its Kerberos SSH policy. Do not assume successful `qsub` proves SSH access. |
| Changes to site settings are ignored | Recreate the containers after editing; launched runs and a running queue job keep the settings they were submitted with. |

When requesting help, include the affected run ID, stage, image tags, and the relevant
error lines. Keep passwords, S3 keys, kubeconfig contents, Kerberos caches, and private
Jupyter connection metadata out of shared logs and issue reports.
