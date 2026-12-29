# Site Infrastructure — CloudFormation

Infrastructure as Code for the [khaledzaky.com](https://khaledzaky.com) static site hosting stack.

## Stacks

| Stack | Region | Template | Description |
|-------|--------|----------|-------------|
| **`khaledzaky-infra`** | us-east-1 | `template.yaml` | CloudFront, OAC, security headers, viewer-request function (redirects + index rewrite) and viewer-response function, IAM role, Route 53 health check, CloudWatch alarm + dashboard, CloudTrail |
| **`khaledzaky-storage`** | us-east-2 | `storage.yaml` | S3 site bucket (versioning, AES-256 + BucketKey, 90-day non-current version lifecycle) |

The S3 bucket is in us-east-2 (where it was originally created), so it lives in a separate stack from the us-east-1 resources.

## Deploying

```bash
cd infra
./deploy.sh <notification-email> <acm-cert-arn> <hosted-zone-id> [stack-name]
```

Example:
```bash
./deploy.sh you@example.com \
  arn:aws:acm:us-east-1:123456789012:certificate/abc-123 \
  Z1234567890
```

The storage stack must be deployed separately:
```bash
aws cloudformation deploy \
  --template-file storage.yaml \
  --stack-name khaledzaky-storage \
  --region us-east-2
```

## Public URL contract

One URL per page: `https://khaledzaky.com/<path>/`, with the trailing slash. The viewer-request
function sends every other form there in one 301 and keeps the query string (UTM tags included):
`www`, page paths without the slash, `/feed.xml`, the 14 old Jekyll post URLs, and the twelve
category pages merged on 2026-12-24 (`CATEGORIES` in `template.yaml`; a merge needs its redirect
live before the page goes). Files and unknown paths are never redirected, so a bad URL stays a
real 404. Test before deploying:

```bash
node --test infra/tests/viewer-request.test.mjs
```

## Resources Not in CloudFormation

These resources don't support CFN import and are managed outside the stacks:

| Resource | Reason |
|----------|--------|
| **CodeBuild project** (`khaledzaky_com`) | `AWS::CodeBuild::Project` doesn't support import |
| **AWS Budget** (`Monthly-25-USD`) | `AWS::Budgets::Budget` doesn't support import |
| **S3 bucket policy** | Cross-region — bucket in us-east-2, CloudFront in us-east-1 |

Templates for these resources are preserved as comments in `template.yaml` for documentation.

### CodeBuild webhook scoping

The CodeBuild webhook is scoped to pushes to `master` only (filter group: `EVENT` =
`PUSH`, `HEAD_REF` = `^refs/heads/master$`, matching the `FilterGroups` documented in
`template.yaml`). This is already applied to the live project, so pull-request and
other-branch events no longer start builds; the GitHub Actions workflow
(`.github/workflows/ci.yml`) covers PR checks. If the webhook is ever recreated, re-apply
the filter with:

```bash
./scripts/set-codebuild-webhook-filter.sh   # defaults to project khaledzaky_com
```

## Security

- No AWS account IDs, emails, or secrets in template defaults
- Sensitive parameters (ACM cert ARN, hosted zone ID, email) passed at deploy time via CLI
- All resources have `DeletionPolicy: Retain` to prevent accidental deletion
