# Eltako EEP compatibility matrix

The original Eltako workbook is stored in the repository as
[EEP-Navigator-Wer-passt-zu-wem-1.xlsx](EEP-Navigator-Wer-passt-zu-wem-1.xlsx).
It was downloaded from the official Eltako source on 2026-12-09:

<https://www.eltako.com/fileadmin/downloads/de/Auswahltabellen/EEP-Navigator-Wer-passt-zu-wem-1.xlsx>

SHA-256 of the stored source file:

```text
b41bab28e991960ccc6c80719c025dd7d1cdce907c42b6bccddeca4fdb24bae9
```

## Coverage check

The workbook contains 44 unique EEP strings. The current library registry
contains 42 of them directly. `F2-02-01` is an alias used by the matrix for
the RPS profile implemented as `F6-02-01`; it does not require a second wire
profile. `A5-FF-7F` is the only matrix profile without a library implementation.

| Matrix entry | Library status | Notes |
|---|---|---|
| `A5-02-05`, `A5-04-01`, `A5-04-02`, `A5-04-03` | implemented | Public registry, decoding and encoding |
| `A5-06-01`, `A5-06-02`, `A5-06-03`, `A5-07-01`, `A5-08-01` | implemented | Public registry, decoding and encoding |
| `A5-09-04`, `A5-09-05`, `A5-09-0C`, `A5-10-03`, `A5-10-06`, `A5-10-12` | implemented | Public registry, profile metadata and tests |
| `A5-12-01`, `A5-12-02`, `A5-12-03`, `A5-13-01`, `A5-13-02`, `A5-13-04` | implemented | Public registry and profile tests |
| `A5-14-01`, `A5-14-03`, `A5-14-05`, `A5-14-07`, `A5-14-08`, `A5-14-09`, `A5-14-0A` | implemented | Public registry and profile tests |
| `A5-20-01` | implemented | MD15/FKS/FKS-SV bidirectional status, control and teach-in |
| `A5-20-04` | implemented | FKS-H status variants, error code and teach-in |
| `A5-30-01`, `A5-30-03`, `A5-38-08` | implemented | Public registry, decoding and encoding |
| `A5-3F-7F`, `D2-00-01`, `D2-14-40`, `D2-14-41`, `D5-00-01` | implemented | Public registry and transport/profile tests |
| `F6-01-01`, `F6-02-01`, `F6-05-01`, `F6-10-00` | implemented | `F2-02-01` is treated as the matrix alias of `F6-02-01` |
| `A5-FF-7F` | not implemented | Proprietary FMP3 direct-control profile; the matrix provides no byte-level wire definition |

## Assessment

The matrix-referenced profiles needed for the current FKS/MD15 work are
covered sufficiently for library use. In particular, the catalog maps
`FKS`, `FKS-E`, `FKS-MD15` and `FKS-SV` to `A5-20-01`, and `FKS-H` to
`A5-20-04`.

`A5-FF-7F` should not be implemented by guessing from the matrix name alone.
It needs an authoritative telegram description or verified captures for its
ORG, DB3..DB0 semantics, teach-in and command validation. The current matrix
is retained as the source reference and as a gap record for that future work.
