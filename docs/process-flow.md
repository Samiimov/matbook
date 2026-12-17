# Matbook workflow

```mermaid
flowchart TD
  A[Owner selects a source] --> B{Authorized analysis input?}
  B -->|No| C[Save reference and manual notes]
  B -->|Yes| D[Check effective policy and preview cost]
  D -->|Local only or declined| C
  D -->|Approved| E[Prepare permitted inputs locally]
  E --> F{Policy still permits request?}
  F -->|No| G[Block and explain]
  F -->|Yes| H[Cloud analysis and local validation]
  H -->|Failure| G
  H -->|Valid| I[Source draft with citations]
  I --> J[Match technique and preserve variations]
  J --> K[Combined guide or revision candidate]
  C --> L[Search by position and tags]
  I --> L
  K --> L
  L --> M[Quick review or detailed study]
  M --> N[Open source or related technique]
  M --> O[Edit, flag or verify]
```

Recheck permission for each cloud request, including synthesis. A blocked job never prevents reading existing guides.
