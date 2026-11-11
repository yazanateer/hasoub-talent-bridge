"""Typed outbound clients for this service.

Convention (microservices-foundation, Requirement 11):

- Every synchronous call to another service goes through a typed client in this
  package, one module per target (``app/clients/<target>.py``). The client
  consumes the target service's published REST/OpenAPI contract and returns this
  service's own typed models; it never imports the target's ORM models,
  repositories, business logic or internal schemas, and never touches the
  target's database.
- Calls to external APIs are wrapped the same way, in this package.
- Routers (``app/api/``) and business logic (``app/services/``) never make
  outbound HTTP calls inline; they depend on a client from here.
- A service never calls its own HTTP API. Work inside the same service goes
  through its service layer directly.

Clients: ``identity.py`` (identity-service, candidate-registration-and-review) and
``ai_matching.py`` (ai-matching-service: parse contract, artifact erasure).
Add one only when an approved spec introduces a real cross-service or external
dependency.
"""
