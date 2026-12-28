# Module 4 demo data (SYNTHETIC)

All genes (DEMO*), conditions, coordinates, IDs and frequencies are **made up** for testing. They are not real variants.
Verified against branch `mod4` (commit 35b9d27) by running the real service.

## 1. Put the files in the backend folder (it is mounted into Docker)
    backend/data/demo/   <- copy all files from this folder here
(keep `backend/data/` out of git)

## 2. Configure the server (add to the repo-root `.env`)
    GENEGUARD_REFERENCE_INDEX=/app/data/demo/demo_ref.sqlite
    GENEGUARD_CARRIER_FREQUENCIES=/app/data/demo/demo_carrier_frequencies.csv
then:  docker compose up -d backend      (recreates the container with the new env)
(`docker compose restart` does NOT reload .env changes.)

Optional: rebuild the index yourself instead of using demo_ref.sqlite
    docker compose exec backend python -m app.modules.consanguinity.reference_index build \
      --clinvar /app/data/demo/demo_variant_summary.tsv \
      --orphadata-genes /app/data/demo/demo_orphadata_genes.xml \
      --orphadata-inheritance /app/data/demo/demo_orphadata_inheritance.xml \
      --out /app/data/demo/demo_ref.sqlite --force

## 3. Form inputs
| Field | Value |
|---|---|
| Parent 1 VCF | parent1_demo.vcf |
| Parent 2 VCF | parent2_demo.vcf |
| Parent 1 sex | Female |
| Parent 2 sex | Male |
| Parent 1 tested-negative genes | DEMOAR4 |
| Parent 2 tested-negative genes | DEMOAR2, DEMOXL1, DEMOAD1 |
| Relationship | First cousin |
| Population | Demo |
| Affected relative | relationship: sibling, condition: Demo unmatched condition |
| Previous child | status: affected, condition: Demo recessive syndrome A, genetically confirmed: yes |
| Advanced options | leave defaults |

Note: Parent 1's file uses `chr1` names and Parent 2's uses `1` (tests normalization). Both use GRCh38.

## 4. Expected results (per pregnancy)
**Calculated (Calculated results section)**
| Gene | Why | Affected | Carrier | Unaffected |
|---|---|---|---|---|
| DEMOAR1 | both parents carry the same pathogenic variant (AR) | 25% | 50% | 25% |
| DEMOCH1 | different pathogenic variants in same gene, one per parent (compound het, AR) | 25% | 50% | 25% |
| DEMOAR2 | P1 carrier, P2 explicitly tested negative (AR) | 0% | 50% | 50% |
| DEMOAD1 | P1 heterozygous, P2 tested negative (AD) | 50% | 0% | 50% |
| DEMOXL1 | X-linked recessive; mother carrier, father tested negative (needs sexes) | 25% | 25% | 50% |
| DEMOAR4 | P2 homozygous (affected), P1 tested negative | 0% | 100% | 0% |

**Not calculated:** DEMOAR3 (P1 carrier, P2 status unknown -> "other parent's status not established").
**Excluded/uncertain:** DEMOVUS1 (VUS in both parents) -> uncertain count 2, no probability. DEMOBEN1 (benign) never appears as a finding.
**Unclassified:** thousands of background variants with no ClinVar row (expected; counts as "unclassified").
**Model-based estimates panel (separate):** DEMOAR3 population prior 1% and relationship prior 4%; DEMOAR2 residual after negative test about 0.05%.
**Family history:** previous affected child matches DEMOAR1 ("supports"); the sibling entry is listed as unmatched with a warning; consistency note for recessive inheritance.
**Consanguinity:** first cousin -> expected offspring inbreeding coefficient 1/16 (context only, no added percentage).
**ROH:** Parent 1 one run on chr1 (~30-34 Mb), Parent 2 one run on chr2 (~20-24 Mb); F_ROH about 0.0014 each; Parent 2 lists DEMOAR4 as a homozygous qualifying variant inside a run.
**Interventions:** 4 (only for findings with affected probability above 0).

## 5. Control experiments
1. Set parent sexes to Unknown -> DEMOXL1 disappears from calculated results (not calculable: sex needed).
2. Clear Parent 2's tested-negative genes -> DEMOAR2, DEMOAD1, DEMOXL1 become "not calculated".
3. Change relationship to Unrelated -> every probability stays identical; only context text changes.
4. Remove GENEGUARD_REFERENCE_INDEX -> banner "No annotation source configured", no findings.
