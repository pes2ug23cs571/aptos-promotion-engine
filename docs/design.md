# Design notes — candidate review required

These are implementation notes, not a candidate-authored final design document. Review and revise in your own reasoning.

## Assumptions and components
Integer cents, SKU-level targeting, explicit unit quantities, deterministic priority and rule ID ordering. Client provides visit count in this baseline. Order-level eligibility uses original subtotal. Rules default to non-stackable.

```mermaid
flowchart TD
 C[Client] --> A[API replica 1]
 C --> B[API replica 2]
 A --> P[Pure pricing algorithm]
 B --> P
 A --> D[(PostgreSQL)]
 B --> D
```

## Data and consistency
Versions store immutable JSON rule sets; a transaction serializes publication. Each quote stores version, cart and eligibility snapshot. Claims have a customer/rule primary key; a transaction-scoped customer advisory lock serializes order confirmation across replicas. Abandoned quotes consume no offer. Orders retain paid unit prices; refunds lock the order row to prevent excess returned quantities.

## Optimization and money
Generate eligible applications, explore apply/skip branches, reject overlapping non-stackable units and conflicting groups. The sum of remaining nominal savings is an optimistic upper bound. Allocate discounts proportionally using largest remainder with ties to the last unit. Search is exponential in candidate count and not yet suitable for unrestricted production workloads.

## Failure and scope
Database transactions roll back failed writes. Historical replay uses saved context and immutable version. Database outage prevents new quotes; no fallback cache. No external payment, authentication or production deployment. See README for unverified features and performance limitations. Candidate must independently justify or change these decisions.
