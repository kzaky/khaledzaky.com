# Outstanding: needs the author

Work that is done in the repo but cannot be finished from a cloud session, or needs a
device or decision only the author has. Keep each item until it is done, then delete it.

- **Deploy the site infra stack** so the CloudWatch dashboard picks up the Bedrock widgets that
  search every model ID (`infra/template.yaml`, merged 2026-12-28). Run `infra/deploy.sh` with
  the notification email, ACM cert ARN and hosted zone ID. Until then the live dashboard still
  queries the 4.6/4.5 model IDs and shows no Bedrock usage.
