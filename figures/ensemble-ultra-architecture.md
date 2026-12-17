# M365 ensemble-ultra architecture

The default M365 profile assigns landscape/counterexample work to Fable and
construction/audit/repair/synthesis to Astra/max. The advisory search route
is landscape -> construction -> counterexample -> audit -> synthesis;
not every action needs every role. Each invocation is separately authorized,
not part of an automatic ensemble vote or parallel model swarm.

Fable runs at max on the runtime, or on Chat where the live model selector
offers it; otherwise its Chat effort is unknown, never max or ultra. A named
repair requires a new frozen candidate and fresh scrutiny of its changed
dependency closure. Repeated repairs of the same obligation recommend
replanning.

```mermaid
---
title: M365 ensemble-ultra - complementary roles, not a vote
config:
  theme: base
  fontFamily: Arial, sans-serif
  themeVariables: {fontFamily: "Arial, sans-serif", fontSize: "18px", lineColor: "#526073", edgeLabelBackground: "#ffffff", primaryTextColor: "#172b3a"}
  flowchart: {htmlLabels: false, curve: linear, nodeSpacing: 28, rankSpacing: 28, wrappingWidth: 360}
---
flowchart TB
    coordinator["COORDINATOR + PROOF GRAPH<br/>One bounded role; complete sources and budget"]:::control
    role{"Selected role?"}:::control
    fable["FABLE<br/>Landscape / counterexample<br/>Runtime max, else live Chat max; else effort UNKNOWN"]:::fable
    astra["ASTRA 6.3, THEN 6.2, THEN 6 / MAX<br/>Construction / audit / repair / synthesis"]:::astra
    invoke["ONE SOURCE-BOUND M365 REQUEST<br/>prepare, authorize launch, collect original message<br/>Reviews: fresh context + candidate hash + scopes"]:::record
    delivery{"Admit delivery?<br/>Context retained?"}:::guard
    unresolved["PRESERVE + RECONCILE<br/>No blind retry or backend fallback"]:::guard
    assessment["LOCAL COORDINATOR ASSESSMENT<br/>Continue, named repair, replan or inconclusive<br/>Only synthesis can become ready for human review"]:::control
    publication["CHECK PROOF + GRAPH; PERSIST + PUBLISH<br/>Clean model grades are not theorem acceptance<br/>Validate, commit, push and verify remote"]:::finish

    coordinator --> role
    role -->|explore or challenge| fable
    role -->|build, check or consolidate| astra
    fable --> invoke
    astra --> invoke
    invoke --> delivery
    delivery -->|no| unresolved
    delivery -->|yes| assessment --> publication
    publication -. named repair / new strategy .-> coordinator

    classDef control fill:#edf2f7,stroke:#64788b,color:#172b3a,stroke-width:2px
    classDef astra fill:#eaf2ff,stroke:#3565a5,color:#14355a,stroke-width:2px
    classDef fable fill:#f1ebff,stroke:#7d5aa8,color:#503373,stroke-width:2px
    classDef record fill:#f8fafc,stroke:#8796a5,color:#243746,stroke-width:2px
    classDef guard fill:#fff5df,stroke:#bd8b2c,color:#624611,stroke-width:2px
    classDef finish fill:#eaf6ef,stroke:#38775a,color:#214c38,stroke-width:2px
    linkStyle default stroke:#526073,stroke-width:2px
```

Protocol: [M365 profiles, scoped review and recovery](../references/m365-backend.md).
