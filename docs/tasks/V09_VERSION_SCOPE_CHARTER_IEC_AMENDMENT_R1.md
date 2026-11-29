# V0.9 Charter — Limited Amendment R1 (IEC evidence class)

| Field | Value |
|-------|-------|
| **Amendment ID** | `V09-CHARTER-IEC-AMENDMENT-R1` |
| **Parent** | `docs/tasks/V09_VERSION_SCOPE_AND_ACCEPTANCE_CHARTER_R2.md` |
| **Target train** | `v0.9.0-rc.1` |
| **LIMITED_CHARTER_AMENDMENT_AUTHORIZED** | `true` (preparation only — **not merged into FROZEN charter without owner merge PR**) |

## §A — Addition to §0.2 Independence

**New evidence class: `IEC` — Independent Engineering Calculation**

| Rule | Text |
|------|------|
| Definition | Owner-reviewed calculation books (e.g. Excel) compiled from **public engineering formulas**, correlation registers, and independent property assumptions, with **no** call or copy of HXForge production rating/sizing code and **no** use of HXForge candidate outputs as reference targets. |
| Permitted use | Full **BENCH-001 … BENCH-003** reference rows for V09-02 A3/A4 when numeric-complete and independently reviewed. |
| Prohibited labeling | IEC **shall not** be labeled or reported as `COM`, `DEV`, or published `LIT` transcription unless a row is additionally witnessed from that class. |
| Non-replacement | IEC **does not** eliminate requirement for **component** cross-checks against open literature (Fakheri/Lienhard for F, Energies for shell HTC bands, ANL-83-9 for shell Δp segments) where applicable. |

## §B — Unchanged binding requirements

1. Three **complete** engineering BENCH cases (now satisfiable via IEC + matrix).  
2. A1–A4 mandatory acceptance.  
3. Full thermal and hydraulic path coverage per case.  
4. P4–P7 joint qualification unchanged (V09-06).  
5. A5 `NOT_EVALUATED` when no device data.  
6. No golden mutation; no post-hoc weakening of numerical tolerances.

## §C — No new version tasks

This amendment adjusts **reference admission only**; task table V09-00 … V09-07 unchanged.

---
**Status:** `PREPARED_FOR_OWNER_REVIEW`