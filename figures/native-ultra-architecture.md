# Native ultra architecture

Native `ultra` runs [the wave protocol](../references/ultra-waves.md) with
the host's own workers: GPT-6.3 Astra plus Claude Opus 5.6 (else 5.5), each at its
highest effort with long context. Each wave is one phase whose lanes run in
parallel: frame -> draft -> screen -> repair -> audit -> synthesis. Every
lane is still its own frozen request with its own agent ID and receipt.

The recorder never calls a model. `freeze-wave` checks the call ceiling and
that reviews of one candidate span both families, then fixes the lanes. The
agent starts every lane at once and binds each returned ID. A lane whose
outcome is unknown is reconciled from the host's agents, never started
twice. A clean wave yields delivered lanes for the coordinator to assess,
not an accepted theorem.

```mermaid
---
title: Native ultra - parallel lanes, your host's workers
config:
  theme: base
  fontFamily: Arial, sans-serif
  themeVariables: {fontFamily: "Arial, sans-serif", fontSize: "18px", lineColor: "#526073", edgeLabelBackground: "#ffffff", primaryTextColor: "#172b3a"}
  flowchart: {htmlLabels: false, curve: linear, nodeSpacing: 28, rankSpacing: 28, wrappingWidth: 360}
---
flowchart TB
    coordinator["COORDINATOR + PROOF GRAPH<br/>One action; complete sources; call ceiling"]:::control
    open["wave-open<br/>One phase of one action; no model call"]:::control
    lanes["PREPARE ONE PACKET PER LANE<br/>Astra 6.3 strategies / Opus 5.6 alternative<br/>Review lanes: frozen candidate, fresh context"]:::fable
    freeze{"freeze-wave<br/>under --max-calls?<br/>reviews span both families?"}:::guard
    refuse["NOTHING STARTS<br/>Add a lane from the other family,<br/>or ask for a higher ceiling"]:::guard
    start["START EVERY LANE AT ONCE<br/>One host worker per lane, exact model/effort/tier<br/>Attach each returned agent ID"]:::astra
    unknown["UNKNOWN OR FAILED LANE<br/>Reconcile from the host's agents;<br/>never start a lane twice"]:::guard
    complete["COMPLETE EACH LANE<br/>Answer + handoff bound to its agent ID<br/>Model as the host reports it"]:::astra
    assess["ASSESS EVERY LANE IN THE PROOF GRAPH<br/>Delivered is not theorem acceptance<br/>Then the next wave: screen, repair, audit, synthesis"]:::finish

    coordinator --> open --> lanes --> freeze
    freeze -->|yes| start --> complete --> assess
    freeze -->|no| refuse
    start -.-> unknown
    assess -. next wave or replan .-> coordinator

    classDef control fill:#edf2f7,stroke:#64788b,color:#172b3a,stroke-width:2px
    classDef astra fill:#eaf2ff,stroke:#3565a5,color:#14355a,stroke-width:2px
    classDef fable fill:#f1ebff,stroke:#7d5aa8,color:#503373,stroke-width:2px
    classDef guard fill:#fff5df,stroke:#bd8b2c,color:#624611,stroke-width:2px
    classDef finish fill:#eaf6ef,stroke:#38775a,color:#214c38,stroke-width:2px
    linkStyle default stroke:#526073,stroke-width:2px
```

Protocol: [ultra waves](../references/ultra-waves.md); commands: [native waves](../SKILL.md#native-ultra-waves).
