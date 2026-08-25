# ADR-054: private S3-compatible document object storage

## Status

Accepted.

## Decision

PR66 stores document bytes in a private S3-compatible bucket through a server-side adapter. The browser receives only short-lived presigned PUT and GET URLs. Bucket names, object keys, credentials and storage-provider details never cross the API boundary.

`boto3` is introduced as the provider-neutral S3 Signature V4 client. It replaces unsafe custom request signing and supports common S3-compatible storage deployments.

Document metadata remains tenant-scoped in PostgreSQL; completion verifies object metadata and digest before a document becomes `AVAILABLE`.
