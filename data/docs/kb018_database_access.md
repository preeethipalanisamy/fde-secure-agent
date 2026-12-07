# Database Access Guidelines

## Rules
- Use read replicas for analytics queries.
- Direct writes to production databases are not allowed. Use the break-glass process with a ticket.
- The maximum query time on production read replicas is 60 seconds.

## Credentials
- Connection strings come from the secrets manager and must never be pasted into chat or tickets.
