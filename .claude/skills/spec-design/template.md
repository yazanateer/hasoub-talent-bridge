# Design Document

**Status:** draft

## Overview

[What is being built and the overall approach. Reference the requirements this
design satisfies. Call out any decision that was made between alternatives and why.]

## Architecture

[Where the feature sits in the existing system. Use a Mermaid diagram when there
are more than two moving parts.]

```mermaid
graph TD
    Client --> API
    API --> Service
    Service --> Store[(Data store)]
```

## Components and Interfaces

### [Component name]

- **Responsibility:** [one sentence]
- **Location:** `[path in repo]`
- **Interface:**

```ts
// Public signatures only. No bodies.
```

- **Depends on:** [other components / external services]

## Data Models

```ts
// Types, schemas, table definitions. Include validation rules and invariants.
```

## Sequence / Data Flow

```mermaid
sequenceDiagram
    participant U as User
    participant A as App
    U->>A: [action]
    A-->>U: [result]
```

## Error Handling

| Situation | Detection | Response | Requirement |
|-----------|-----------|----------|-------------|
| [failure] | [how it is noticed] | [what the user/system sees] | [1.2] |

## Testing Strategy

- **Unit:** [what is tested in isolation, which modules]
- **Integration:** [which boundaries are exercised together]
- **End-to-end / manual:** [the acceptance criteria that need a real run]

## Requirements Traceability

| Requirement | Design element(s) |
|-------------|-------------------|
| 1.1 | [component / section] |
