# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 1.x     | Yes       |

## Security Architecture Controls

This platform enforces defense-in-depth controls designed for enterprise multi-agent deployments:

- **Secrets Management**: API keys (`GOOGLE_API_KEY`, `API_AUTH_KEY`) are loaded exclusively from environment variables or secret managers, never hardcoded. In `APP_ENV=production`, startup fails closed if `API_AUTH_KEY` is absent.
- **Structured Log Redaction**: All structured JSON logs pass through a redaction filter that masks API keys, bearer tokens, passwords, emails, and credit-card-like patterns before emission.
- **Prompt & Input Guardrails**: User messages are length-bounded, sanitized, and checked against injection/control-character policies. Tool arguments are strictly validated via Pydantic schemas and allow-lists.
- **SSRF Prevention**: External free API clients restrict outbound requests strictly to HTTPS and an explicit host allow-list (`api.frankfurter.dev`, `www.githubstatus.com`, `status.cloud.google.com`) with redirect following disabled.
- **HTTP Hardening**: The FastAPI service enforces timing-safe API key authentication (`hmac.compare_digest`), per-client sliding-window rate limiting, strict CORS allow-lists, and hardened response headers (`Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Permissions-Policy`, `Cache-Control: no-store`).

## Reporting a Vulnerability

Please report security vulnerabilities responsibly via private security advisory rather than public issues. Include reproduction steps, impact assessment, and affected component versions.
