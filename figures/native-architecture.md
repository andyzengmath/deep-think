# Native max architecture

Native `max`, the portable default, runs one capability-checked Astra worker
at a time; the Python recorder only prepares and reconciles artifacts. An
independent audit needs a new worker with complete candidate/premise bodies,
not another turn with the constructor. The return arrow is a coordinator
decision, not an automatic model loop. For parallel lanes with Claude Opus as
a second family, see [native ultra](native-ultra-architecture.md).

```mermaid
---
title: Native max - the host executes, the recorder preserves
config:
  theme: base
  fontFamily: Arial, sans-serif
  themeVariables: {fontFamily: "Arial, sans-serif", fontSize: "18px", lineColor: "#526073", edgeLabelBackground: "#ffffff", primaryTextColor: "#172b3a"}
  flowchart: {htmlLabels: false, curve: linear, nodeSpacing: 28, rankSpacing: 28, wrappingWidth: 360}
---
flowchart TB
    coordinator["COORDINATOR + PROOF GRAPH<br/>One role, exact scope, authorized budget"]:::control
    packet["LOCAL PREPARATION - NO INFERENCE<br/>Select advertised Astra 6.3, then 6.2, then 6<br/>ultra before max; freeze full source/history"]:::record
    worker["ONE HOST-NATIVE ASTRA WORKER<br/>Bounded construction, challenge, audit or synthesis<br/>Independent audit = fresh, unprimed worker"]:::astra
    identity["ATTACH + READ THE SAME AGENT<br/>Actual agent ID, complete answer and handoff"]:::record
    delivery{"Complete delivery?<br/>Context retained?"}:::guard
    unresolved["PRESERVE + RECONCILE<br/>Unknown is not safe to relaunch"]:::guard
    assessment["COORDINATOR PROOF SCRUTINY<br/>Check argument; update scoped claims and gaps<br/>Delivery alone never accepts a theorem"]:::control
    publication["PERSIST + PUBLISH<br/>Validate graph, commit, push, verify remote"]:::finish

    coordinator --> packet --> worker --> identity --> delivery
    delivery -->|no| unresolved
    delivery -->|yes| assessment --> publication
    publication -. next authorized action .-> coordinator

    classDef control fill:#edf2f7,stroke:#64788b,color:#172b3a,stroke-width:2px
    classDef astra fill:#eaf2ff,stroke:#3565a5,color:#14355a,stroke-width:2px
    classDef record fill:#f8fafc,stroke:#8796a5,color:#243746,stroke-width:2px
    classDef guard fill:#fff5df,stroke:#bd8b2c,color:#624611,stroke-width:2px
    classDef finish fill:#eaf6ef,stroke:#38775a,color:#214c38,stroke-width:2px
    linkStyle default stroke:#526073,stroke-width:2px
```

Protocol: [native configuration](../CONFIGURATION.md) and
[host compatibility](../references/native-hosts.md).
