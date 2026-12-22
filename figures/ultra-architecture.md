# M365 ultra architecture

`ultra` runs one action as a series of **waves**. Each wave is one phase whose
lanes run in parallel under a single authorization and call ceiling:
frame -> draft -> screen -> repair -> audit -> synthesis. Lanes are GPT-6.3
Astra plus a second family at max: Fable on Chat where offered, otherwise
the newest Opus on the agent runtime. Every lane is still its own frozen
request with its own intent and receipt.

Draft lanes never see each other's results. Each candidate is reviewed by at
least two model families. A clean wave yields an audited candidate, not an
accepted theorem: agreement between lanes is never treated as proof. A
throttle holds the unsent lanes, which can also run natively, and an unknown
lane is reconciled, never rerun.

```mermaid
---
title: M365 ultra - parallel waves, independent lanes
config:
  theme: base
  fontFamily: Arial, sans-serif
  themeVariables: {fontFamily: "Arial, sans-serif", fontSize: "18px", lineColor: "#526073", edgeLabelBackground: "#ffffff", primaryTextColor: "#172b3a"}
  flowchart: {htmlLabels: false, curve: linear, nodeSpacing: 28, rankSpacing: 28, wrappingWidth: 360}
---
flowchart TB
    coordinator["COORDINATOR + PROOF GRAPH<br/>One action; complete sources; call ceiling"]:::control
    frame["FRAME - 1 ASTRA LANE<br/>Exact problem, quantifiers, success test"]:::astra
    draft["DRAFT WAVE - 3-4 PARALLEL LANES<br/>Astra strategy A / Astra strategy B<br/>Fable or Opus alternative / counterexample lane"]:::fable
    screen["SCREEN WAVE - 2 FRESH REVIEWS PER CANDIDATE<br/>At least two model families: Astra + Fable or Opus"]:::astra
    repair["REPAIR WAVE<br/>Best candidates, against named obligations"]:::fable
    audit["AUDIT WAVE - 3 FRESH AUDITS<br/>Every scope covered; disagreements kept"]:::astra
    synthesis["SYNTHESIS - 1 ASTRA LANE<br/>Exposition and citations"]:::astra
    dispatch{"launch-wave<br/>authorized? under ceiling?<br/>throttle budget?"}:::guard
    held["HOLD OR HAND OVER UNSENT LANES<br/>Throttled lane = not started; m365 fallback runs<br/>unsent lanes natively; unknown lane = reconcile"]:::guard
    publication["CHECK PROOF + GRAPH; PERSIST + PUBLISH<br/>Audited candidate is not theorem acceptance<br/>Validate, commit, push and verify remote"]:::finish

    coordinator --> frame --> draft --> screen
    screen -->|named defect| repair --> screen
    screen -->|clean| audit --> synthesis --> publication
    draft -.-> dispatch
    dispatch -->|no| held
    publication -. next action or replan .-> coordinator

    classDef control fill:#edf2f7,stroke:#64788b,color:#172b3a,stroke-width:2px
    classDef astra fill:#eaf2ff,stroke:#3565a5,color:#14355a,stroke-width:2px
    classDef fable fill:#f1ebff,stroke:#7d5aa8,color:#503373,stroke-width:2px
    classDef guard fill:#fff5df,stroke:#bd8b2c,color:#624611,stroke-width:2px
    classDef finish fill:#eaf6ef,stroke:#38775a,color:#214c38,stroke-width:2px
    linkStyle default stroke:#526073,stroke-width:2px
```

Protocol: [ultra waves](../references/ultra-waves.md); M365 commands: [M365 waves](../references/m365-backend.md#ultra-waves).
