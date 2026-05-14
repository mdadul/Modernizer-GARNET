# Deployment (GitHub Actions — fully optional)

**Primary model:** run the agent on **any server** with **`modernize-web`** (dashboard + autonomous scheduler + agent jobs). See **[deployment-server.md](deployment-server.md)**.

This page is for teams that **also** want discover/worker steps inside **GitHub Actions** in the target monolith (e.g. change-control), with **AWS Bedrock** via **OIDC** and a **GitHub PAT** when default `GITHUB_TOKEN` is insufficient. You do **not** need Actions to operate the product day-to-day.

## Prerequisites

- Python **3.11+** on the runner (`ubuntu-latest` is fine).
- **AWS account** with Amazon Bedrock enabled for your chosen model in the target **region**.
- **IAM role** trusted by GitHub OIDC (`token.actions.githubusercontent.com`) with `bedrock:InvokeModel` on the chosen model ARN or `*` for a narrow pilot (tighten before production).
- **GitHub secret**: `MODERNIZER_GH_PAT` — fine-grained or classic PAT with `contents: write`, `pull_requests: write`, and `metadata: read` on the monolith (exact scopes depend on org policy).
- **GitHub secret**: `AWS_ROLE_ARN` — IAM role ARN assumed via OIDC.

## Recommended secrets

| Name | Purpose |
|------|---------|
| `MODERNIZER_GH_PAT` | Push branches and open/update PRs as the bot user or machine account. |
| `AWS_ROLE_ARN` | OIDC-assumable role for Bedrock invoke. |

Optional: `BEDROCK_MODEL_ID` to override the profile’s `bedrock.model_id`.

## Workflow permissions

```yaml
permissions:
  contents: read
  id-token: write
```

`id-token: write` is required for OIDC. The PAT provides write access to git remotes and the REST API independent of `GITHUB_TOKEN` permissions.

## AWS OIDC (sketch)

Trust policy (replace `ORG`, `REPO`, and optionally restrict `sub` to a branch or environment):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com"
        },
        "StringLike": {
          "token.actions.githubusercontent.com:sub": "repo:ORG/REPO:*"
        }
      }
    }
  ]
}
```

Attach an inline or managed policy allowing `bedrock:InvokeModel` on the model resource.

## Installing the package in CI

Options:

1. **Vendor** this repo as a subdirectory of the monolith and `pip install -e ./tools/legacy-moderizer`.
2. **Publish** to a private package index and `pip install legacy-modernizer==…`.
3. **Git+HTTPS** install from a private repo (requires token in pip URL — less ideal).

## Triggering work from Actions

**Recommended:** run **`modernize-web`** on a host your team controls and trigger **agent jobs** over HTTP. Copy the example workflow from **[docs/snippets/gha-trigger-agent-job.yml](snippets/gha-trigger-agent-job.yml)** (secrets: `MODERNIZER_BASE_URL`, `MODERNIZER_REPO_ID`).

**Alternative (no dashboard process):** call the synchronous REST API from a job after `pip install -e .`, using the same JSON bodies as [OpenAPI `/docs`](../README.md#web-ui-browser) for **`POST /api/discover`**, **`/api/worker`**, **`/api/run-cycle`**, and **`/api/governance`** (paths in the JSON payload). The checkout must match `repo_root` in the body.

Persist `data/processed/backlog.json` on a **dedicated state branch** (recommended) or attach as a **workflow artifact** between discover and worker jobs.

## Concurrency

Use a single concurrency group for all worker jobs that mutate backlog or push branches, for example:

```yaml
concurrency:
  group: legacy-modernizer-worker
  cancel-in-progress: false
```

## Compliance

Confirm with security which paths and snippets may be sent to Bedrock; tune profile `include_globs` / `exclude_globs` and add redaction in later iterations if required.
