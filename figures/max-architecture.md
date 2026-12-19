# M365 max architecture

Every selected role uses an advertised Astra model at max, preferring 6.3,
then 6.2, then 6. The runtime route is strictly selected and wins within a
version; a version offered only on Chat qualifies when its live Chat row
exposes max, which is then requested, not observed. The model family stays
fixed by policy; review independence comes from fresh context and
version-bound candidate/source packets. Roles are selected one at a time,
not dispatched as an automatic chain. If M365 can't start a role, nothing was
sent and it runs natively instead; an unknown outcome is reconciled, never
retried.

```mermaid
---
title: M365 max - one model policy, independent roles
config:
  theme: base
  fontFamily: Arial, sans-serif
  themeVariables: {fontFamily: "Arial, sans-serif", fontSize: "18px", lineColor: "#526073", edgeLabelBackground: "#ffffff", primaryTextColor: "#172b3a"}
  flowchart: {htmlLabels: false, curve: linear, nodeSpacing: 28, rankSpacing: 28, wrappingWidth: 360}
---
flowchart TB
    coordinator["COORDINATOR + PROOF GRAPH<br/>One bounded role, exact scope and budget"]:::control
    roles["ADVERTISED ASTRA 6.3, THEN 6.2, THEN 6 / MAX<br/>Landscape / construction / counterexample<br/>Audit / repair / synthesis"]:::astra
    invoke["ONE EXACT-SELECTION REQUEST<br/>Freeze sources, authorize launch, collect original result<br/>Exact advertised model / max; no substitution or downgrade"]:::record
    independence["INDEPENDENT REVIEW CONTEXT<br/>Fresh candidate + full premises + canonical scopes<br/>Same model family, NOT the constructor's session"]:::astra
    delivery{"Admit delivery?<br/>Context retained?"}:::guard
    unresolved["PRESERVE + RECONCILE<br/>Unknown is not safe to retry"]:::guard
    native["NOTHING SENT: RUN NATIVELY<br/>Sign-in, CLI or network failure; m365 fallback closes it<br/>Same profile on the host's own models"]:::guard
    assessment["LOCAL ASSESSMENT + PROOF SCRUTINY<br/>Named-gap repair, replan or scoped continuation<br/>Only synthesis can become ready for human review"]:::control
    publication["PERSIST + PUBLISH<br/>Validate graph, commit, push and verify remote<br/>Maximum effort is not a proof certificate"]:::finish

    coordinator --> roles --> invoke --> delivery
    invoke -. audit / counterexample .-> independence
    invoke -->|nothing sent| native
    delivery -->|no| unresolved
    delivery -->|yes| assessment --> publication
    publication -. fresh authorized action .-> coordinator

    classDef control fill:#edf2f7,stroke:#64788b,color:#172b3a,stroke-width:2px
    classDef astra fill:#eaf2ff,stroke:#3565a5,color:#14355a,stroke-width:2px
    classDef record fill:#f8fafc,stroke:#8796a5,color:#243746,stroke-width:2px
    classDef guard fill:#fff5df,stroke:#bd8b2c,color:#624611,stroke-width:2px
    classDef finish fill:#eaf6ef,stroke:#38775a,color:#214c38,stroke-width:2px
    linkStyle default stroke:#526073,stroke-width:2px
```

Protocol: [strict selection and the M365 lifecycle](../references/m365-backend.md).
