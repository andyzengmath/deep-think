# Legacy API architecture

The explicit `azure` command retains historical Azure/OpenAI behavior:
persistent API context, complete visible transcripts, bounded configured
routing, and request-journal recovery. It is not a fallback from another
backend. Known jobs are polled on their original provider/resource;
an ambiguous submission is not safe to resubmit.

Context rollover is recorded and preserves its sources/transcript, not a
promise of exact hidden-reasoning replay. Independent mathematical review
still requires fresh scrutiny rather than trusting a continuing conversation.

```mermaid
---
title: Legacy API - persistent conversation and journaled recovery
config:
  theme: base
  fontFamily: Arial, sans-serif
  themeVariables: {fontFamily: "Arial, sans-serif", fontSize: "18px", lineColor: "#526073", edgeLabelBackground: "#ffffff", primaryTextColor: "#172b3a"}
  flowchart: {htmlLabels: false, curve: linear, nodeSpacing: 28, rankSpacing: 28, wrappingWidth: 360}
---
flowchart TB
    coordinator["EXPLICIT LEGACY API AUTHORIZATION<br/>Coordinator selects one bounded turn<br/>Never automatic native / M365 fallback"]:::control
    state["PERSISTENT CONVERSATION<br/>API context + full visible transcript and sources<br/>Context rollover is journaled, not hidden replay"]:::record
    provider["JOURNAL FIRST, THEN SUBMIT<br/>Configured Azure / OpenAI Responses API<br/>Historical model, auth and bounded routing"]:::astra
    polling["PERSIST RESPONSE ID; POLL ORIGINAL JOB<br/>Same provider / resource; no duplicate submission"]:::record
    result{"Response outcome?"}:::guard
    ambiguity["PRESERVE FAILED / UNKNOWN ATTEMPT<br/>Keep journal, IDs and context<br/>Reconcile any unresolved remote work"]:::guard
    recovery["WAIT / RETRIEVE THE SAME ID<br/>No new model request"]:::record
    committed["COMMIT ANSWER + NEXT API CONTEXT<br/>Coordinator audits argument and sources<br/>Follow-up conversation is not independent audit"]:::control
    publication["PERSIST + PUBLISH<br/>Validate graph, commit, push and verify remote"]:::finish

    coordinator --> state --> provider --> polling --> result
    provider -. ambiguous submission .-> ambiguity
    result -->|unknown / failed| ambiguity
    result -->|queued / in progress| recovery
    recovery --> polling
    result -->|completed| committed --> publication
    publication -. next authorized turn .-> coordinator

    classDef control fill:#edf2f7,stroke:#64788b,color:#172b3a,stroke-width:2px
    classDef astra fill:#eaf2ff,stroke:#3565a5,color:#14355a,stroke-width:2px
    classDef record fill:#f8fafc,stroke:#8796a5,color:#243746,stroke-width:2px
    classDef guard fill:#fff5df,stroke:#bd8b2c,color:#624611,stroke-width:2px
    classDef finish fill:#eaf6ef,stroke:#38775a,color:#214c38,stroke-width:2px
    linkStyle default stroke:#526073,stroke-width:2px
```

Protocol: [legacy execution, context and recovery](../references/legacy-azure.md).
