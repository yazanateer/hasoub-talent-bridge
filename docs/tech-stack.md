# Hasoub Talent Bridge — Proposed Tech Stack

## Frontend
- React 18 + Vite + TypeScript
- React Router — routing
- TanStack Query + axios — data fetching and server-state caching (or axios + custom hooks if the team prefers plain React)
- Tailwind CSS + shadcn/ui — UI components
- react-i18next — EN / AR / HE translations, with RTL toggle on the root element
- React Hook Form + Zod — forms and validation
- Amplify UI auth components — prebuilt login/signup/reset flows for Cognito

## Backend
- Python 3.12 + FastAPI
- Pydantic v2 — schemas and validation; generates TS types for the frontend
- SQLAlchemy 2 + Alembic — ORM and migrations
- SQLAdmin — auto-generated admin panel for HL admins
- FastAPI WebSockets — in-platform chat

## AWS platform
- Compute: ECS Fargate (required for WebSockets)
- Database: RDS PostgreSQL + pgvector (embeddings stored in the same DB)
- Auth: Cognito user pools, with groups for roles (HL admin / candidate / referrer)
- Storage: S3 for CV files, presigned URLs for upload
- Background jobs: SQS + worker service (same container image, different entrypoint)
- Frontend hosting: S3 + CloudFront (or Amplify Hosting)
- Secrets: SSM Parameter Store
- IaC: Terraform or CDK — no click-ops; HasoubLabs will inherit this

## AI / CV pipeline
- pypdfium2 (PDF text), python-docx (Word) — BSD/MIT licensed; avoid PyMuPDF (AGPL)
- Tesseract with heb + ara language packs — OCR fallback for scanned CVs
- Bedrock — Claude with structured JSON outputs: Haiku 4.5 for CV parsing/extraction, Sonnet 4.6 for CV tips, ranking, and suitability scoring
- Bedrock — Cohere embed-multilingual-v3 for candidate–job matching embeddings

## Infra & observability
- Docker — backend and worker images
- GitHub Actions — CI/CD (lint, tests, build, deploy to ECS)
- CloudWatch — logs and metrics
- Sentry — error tracking (free tier)

## Dev tooling
- ESLint + Prettier (frontend), Ruff + mypy (backend)
- Vitest (frontend), pytest (backend)
- pre-commit hooks — one config for both frontend and backend (no Husky)

## Cost (3 months of development, one dev environment)
Everything above is free/open source except AWS usage:
- RDS db.t4g.micro: ~$15/month
- ECS Fargate (API + worker): ~$18/month
- Application Load Balancer: ~$20/month (fixed charge, easy to forget)
- Bedrock: ~$10–30/month at dev volumes

Estimated total: **$190–250 over 3 months**, largely offset by the up-to-$200 credits on a new AWS account.

Watch out for: NAT Gateway (~$33/month, use public subnets for dev) and using Sonnet where Haiku is enough.

## Open decisions
- TanStack Query vs plain hooks
- Terraform vs CDK
- Hosting budget and AWS account ownership (HasoubLabs)
