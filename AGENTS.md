# Local deployment secrets

- Never read, print, search, copy, upload, modify or commit the contents of
  `.secrets/`, including `aws/`, `kube/`, `metacentrum_password` and temporary files.
  The same applies to the actual files selected by `S3_CREDENTIALS_DIR`,
  `KUBECONFIG_FILE` or `CJ_PASSWORD_FILE` when they live elsewhere.
- Keep secrets out of chat, logs, images and command arguments. Use `.env.example`
  and `site/site.example.json` for examples. Avoid printing the resolved Compose
  configuration. Use `docker compose config --quiet` for validation.
- Only the user creates or updates the private password file manually.
  Check local login state with `docker exec cj-frontend cj-auth-status`.
  Never inspect the mounted password or the Kerberos cache contents.
- Use disposable test files outside the deployment checkout and fake Kerberos
  tools. Do not start the live frontend to test authentication.
