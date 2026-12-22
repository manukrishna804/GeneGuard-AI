# Module 4: Consanguinity and Offspring Genetic Risk Assessment (`consanguinity`)

## Purpose and scope

This module is a **research and decision-support prototype**. It assesses
offspring genetic risk from two parental VCF files, structured family history,
reported parental relatedness, and optional annotation/carrier-frequency
resources. It reports preliminary Mendelian probabilities, structured
findings, context, optional Bayesian model estimates, and discussion options.

It is **not a diagnostic test**, does **not** provide diagnosis, treatment,
reproductive directives, or reassurance, and does **not** replace review by a
clinical geneticist or genetic counsellor. Every output is intended for
clinical review and confirmatory testing.

The module is self-contained under `backend/app/modules/consanguinity/` and is
stateless: it does not persist request bodies, uploaded VCFs, results, or
explanation data. It also has no authentication layer of its own; the host
application is responsible for access control.

## Architecture and pipeline

Text view of the assessment and follow-on endpoints:

```text
POST /consanguinity/assess-vcf
  request_parsing.py
    validate multipart form, JSON family-history/previous-child fields,
    limits, sexes, penetrance, ROH thresholds, population label
        |
        v
  router.py
    stream uploaded parent1_vcf and parent2_vcf to temporary files
    (2 MB / configurable GENEGUARD_MAX_VCF_MB cap, .vcf / .vcf.gz only)
        |
        v
  service.py  --assess_offspring_risk_from_vcfs()--
    vcf_parser.py
      parse both VCFs, normalize, apply sample/depth/quality/PASS filters,
      record skipped-record reasons and warnings
        |
        v
    Annotation source selection
      GENEGUARD_REFERENCE_INDEX set -> offline_provider.py + reference_index.py
      else GENEGUARD_ALLOW_LIVE_CLINVAR == "1" -> clinvar_provider.py
      else no annotation ("none"; all variants unclassified)
      variant_annotation.py tracks annotated / not-found / failed variants
        |
        v
    parent_comparison.py + compound_heterozygous.py
      compare parental calls, zygosity, genes, and classifications
        |
        v
    finding_builder.py
      build structured RiskFinding items and eligibility/reasons
      deterministic engine: genetics_engine.py + inheritance.py +
      status_mapper.py + compound_het.py
        |
        +--> roh.py / roh_data.py (optional runs-of-homozygosity context)
        +--> family_context.py (affected relatives / previous children)
        +--> consanguinity_context.py (relationship context only)
        +--> bayesian_priors.py + carrier_frequencies.py
        |      (optional model-based estimates, kept separate)
        +--> intervention_engine.py (options for clinical discussion)
        |
        v
    assessment_builder.py
        |
        v
    OffspringRiskAssessmentResponse (JSON)

POST /consanguinity/report   -> report_builder.py -> standalone HTML document
POST /consanguinity/explain  -> explanation.py  -> validated grounded text
GET  /consanguinity/annotation-status -> router.py -> configuration summary
```

### Key design boundaries in the pipeline

- The deterministic Mendelian/gamete calculation supplies the definitive risk
  findings and probabilities. VUS and uncertain classifications are excluded
  from those definitive calculations.
- ROH findings, family history, previous-child history, and reported
  consanguinity are context. They do not supply a fixed relationship risk or
  replace variant-level calculations.
- Bayesian model estimates are displayed separately and are never fed into the
  deterministic risk results or recommendations.
- Report rendering and explanations are additive presentation layers. They
  never change probabilities, classifications, inheritance models, or
  recommendations.

## Module and file map

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `annotation.py` | Apply an annotation provider to one variant; return the original if no annotation is found. |
| `annotation_provider.py` | `AnnotationProvider` abstract interface and a local no-op provider. |
| `assessment_builder.py` | Assemble the full `OffspringRiskAssessmentResponse` from findings, data-quality summaries, context, estimates, and recommendations. |
| `bayesian_priors.py` | Optional Bayesian carrier-prior calculations using user-supplied carrier frequencies; kept separate from deterministic findings. |
| `carrier_frequencies.py` | Load, validate, and look up the optional carrier-frequency CSV from `GENEGUARD_CARRIER_FREQUENCIES`. |
| `clinvar_provider.py` | Opt-in live ClinVar annotation provider (only when `GENEGUARD_ALLOW_LIVE_CLINVAR=1` and no reference index is selected). |
| `compound_het.py` | Exact compound-heterozygous transmission probability evaluation. |
| `compound_heterozygous.py` | Find same-gene/different-variant candidate pairs; does not establish phase or calculate risk. |
| `consanguinity_context.py` | Report relationship/inbreeding context without adding a fixed risk value. |
| `explanation.py` | Build grounded fact sheet, prompts, deterministic template, validation, provider interface/registry, and fallback logic for `/explain`. |
| `family_context.py` | Link structured family-history and previous-child entries to findings as non-numeric context. |
| `finding_builder.py` | Build structured findings, eligibility decisions, reasons, missing-evidence notes, and deterministic calculations. |
| `genetics_engine.py` | Deterministic inheritance/offspring engine (`calculate_offspring_risk`) with legacy re-exports. |
| `inheritance.py` | Parse variant annotation inheritance text and resolve inheritance mode/source, including non-authoritative condition fallback. |
| `intervention_engine.py` | Build clinical-discussion options such as genetic counselling, confirmatory testing, and PGT-M discussion; not directives. |
| `normalization.py` | Normalize chromosomes/coordinates/alleles, trim non-reference padding, and detect GRCh37/GRCh38 evidence. |
| `offline_provider.py` | Offline SQLite reference-index annotation provider using normalized chromosome/position/allele matches. |
| `parent_comparison.py` | Compare parental variants and derive per-parent genotype/zygosity comparisons. |
| `pedigree_legacy.py` | Deprecated legacy pedigree helpers moved out of `genetics_engine.py` while preserving re-exports. |
| `reference_index.py` | Build and inspect the offline SQLite reference index from ClinVar and Orphadata files; usable as a module CLI. |
| `report_builder.py` | Render a deterministic standalone HTML report, including probability formatting, evidence/context sections, and security-safe escaping. |
| `request_parsing.py` | Validate and bound multipart form fields, JSON history lists, gene symbols, ROH options, population labels, and upload limits. |
| `risk_calculator.py` | Deprecated `calculate_shared_variant_risks` wrapper retained for compatibility. |
| `risk_filter.py` | Deprecated preliminary risk-relevant variant filter retained for compatibility. |
| `risk_interpreter.py` | Legacy short text explanation for `VariantRiskResult`. |
| `roh.py` | Compute/summarize runs of homozygosity, candidate notes, and ROH caveats. |
| `roh_data.py` | GRCh37/GRCh38 autosome lengths and ROH data helpers. |
| `router.py` | FastAPI router implementing `/assess-vcf`, `/report`, `/explain`, and `/annotation-status`. |
| `schemas.py` | Pydantic request, response, finding, context, Bayesian, status, and `Explanation` models. |
| `service.py` | Pipeline orchestration for parsing, annotation, ROH, findings, context, and response construction. |
| `status_mapper.py` | Map zygosity/genotypes to engine genotypes and status labels; includes deprecated AR status mapper. |
| `tests/` | Offline unit, pipeline, API, reference-index, report, explanation, and independence tests. |
| `variant_annotation.py` | Annotate variant lists and produce per-call failure reports; includes deprecated simple wrapper. |
| `variant_comparator.py` | Normalized variant key and parental variant comparison helpers. |
| `vcf_parser.py` | Parse plain/gzipped VCFs, sample selection, filters, skip reasons, genome-build diagnostics, and deprecated `parse_vcf` wrapper. |

## HTTP endpoints

The module router uses the prefix `/consanguinity`. In the host application it
is mounted under the API prefix `/api/v1`, so the full paths are typically
`/api/v1/consanguinity/...`. Examples below use the host-mounted path from the
`backend/` working directory:

```bash
BASE=http://localhost:8000/api/v1/consanguinity
```

### `POST /assess-vcf`

Multipart form upload of two parental VCFs and optional structured form fields.
The response is `OffspringRiskAssessmentResponse` JSON. Temp uploads are
deleted after the request; request bodies are not logged.

#### Form fields

| Field | Type / default | Notes |
| --- | --- | --- |
| `parent1_vcf` | File, required | `.vcf` or `.vcf.gz`; max size controlled by `GENEGUARD_MAX_VCF_MB` (default 50 MB). |
| `parent2_vcf` | File, required | Same rules as `parent1_vcf`. |
| `relationship` | String, `unknown` | `unrelated`, `first_cousin`, `second_cousin`, `third_cousin`, `first_cousin_once_removed`, `second_cousin_once_removed`, `double_first_cousin`, `half_sibling`, `uncle_niece`, `other`, `unknown`. |
| `user_inbreeding_coefficient` | Float, optional | `0..0.5`; honored only for `relationship=other`; context, not a fixed risk adjustment. |
| `relationship_notes` | String, optional | Max 200 characters; honored only for context and for `relationship=other`. |
| `family_history` | JSON string, `[]` | List of family-member objects (up to 200 entries, 100 KB). |
| `previous_children` | JSON string, `[]` | List of previous-child objects (up to 50 entries, 100 KB). |
| `parent1_sex` | String, `unknown` | `male`, `female`, `unknown`. |
| `parent2_sex` | String, `unknown` | `male`, `female`, `unknown`. |
| `parent1_tested_negative_genes` | String, optional | JSON list (`["CFTR","HBB"]`) or comma/whitespace/semicolon-delimited gene symbols; max 500; symbols uppercased and validated. |
| `parent2_tested_negative_genes` | String, optional | Same format/rules as parent 1. |
| `penetrance` | Float, optional | `0..1`; used only where the model explicitly applies penetrance. |
| `parent1_sample` | String, optional | Select a sample column from the VCF; otherwise parser chooses. |
| `parent2_sample` | String, optional | Same for parent 2. |
| `require_pass` | Boolean, `true` | Accept `true/false/1/0/yes/no/on/off`; filters variants not marked `PASS`. |
| `min_depth` | Integer, optional | Non-negative per-sample read-depth filter. |
| `min_genotype_quality` | Integer, optional | Non-negative genotype-quality filter. |
| `compute_roh` | Boolean, `true` | Enable/disable runs-of-homozygosity summaries. |
| `roh_min_length_mb` | Float, `1.0` | `0.5..10` MB minimum run length. |
| `roh_min_sites` | Integer, `25` | `5..1000` minimum informative sites per run. |
| `population` | String, optional | Max 50 characters, letters/digits/spaces/`_`/`-`; optional population label for Bayesian carrier-prior lookups; no population is auto-selected when omitted. |

`family_history` objects accept: `relationship` (required), `sex`
(`male/female/unknown`), `health_status` (`affected/unaffected/unknown`),
`condition`, `known_variant`, `inheritance_pattern`, `notes` (max 200 chars),
`side` (`maternal/paternal/unspecified`), `of_parent`
(`parent1/parent2/unspecified`), `gene`, `variant`, and
`genetically_confirmed` (boolean).

`previous_children` objects accept: `condition`, `affected` (boolean),
`genetically_confirmed` (boolean), `known_variant`, `notes`, `status`
(`affected/unaffected/carrier/unknown`), `outcome`
(`live_birth/stillbirth/miscarriage/termination/unknown`), `sex`, `gene`, and
`variant`.

Example (bash):

```bash
curl -X POST "$BASE/assess-vcf" \
  -F "parent1_vcf=@/path/to/parent1.vcf.gz" \
  -F "parent2_vcf=@/path/to/parent2.vcf" \
  -F "relationship=first_cousin" \
  -F 'family_history=[{"relationship":"sibling","sex":"male","health_status":"affected","condition":"Cystic fibrosis","gene":"CFTR"}]' \
  -F 'previous_children=[]' \
  -F "parent1_sex=female" \
  -F "parent2_sex=male" \
  -F "parent1_tested_negative_genes=CFTR,HBB" \
  -F "compute_roh=true" \
  -F "population=European" \
  -o assessment.json
```

Error behavior: validation failures return safe `422` JSON details without
echoing request bodies or internal paths; oversized uploads return `413`;
unexpected failures return a generic `500` detail. Request bodies and uploaded
file contents are never logged.

### `POST /report`

Renders a standalone HTML report from an `OffspringRiskAssessmentResponse`
JSON body. The body must be a JSON object matching the response schema; max
body size is 2 MB. Returns `text/html` with no-store security headers.

```bash
curl -X POST "$BASE/report" \
  -H "Content-Type: application/json" \
  --data-binary @assessment.json \
  -o geneguard_module4_report.html

# Optional download disposition
curl -X POST "$BASE/report?download=true" \
  -H "Content-Type: application/json" \
  --data-binary @assessment.json \
  -o geneguard_module4_report.html
```

Security headers on success:

```text
Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'
X-Content-Type-Options: nosniff
Cache-Control: no-store
```

Invalid/empty JSON, non-object JSON, or schema failures return `422` with a
fixed safe detail; bodies over 2 MB return `413`. Nothing is stored and the
body is not logged.

Report text uses the same humanizing helper as the deterministic explanation:
raw enum tokens are rendered as readable phrases (for example `autosomal
recessive`, `X-linked dominant`, `tested negative`, `not detected in the
supplied data`, `only an uncertain variant detected`, `likely pathogenic`, and
`variant of uncertain significance`), and coordinate-like variant IDs such as
`13:20189344:g:t` are rendered as `13:20189344 G>T`. Only presentation text
changes; calculated values, eligibility, reason codes, and structured response
fields are untouched.

The report footer includes a fixed data-sources attribution paragraph naming
ClinVar (NCBI) and Orphadata/Orphanet (INSERM, CC BY 4.0) with their URLs shown
as printed text (not links), followed by a local-index date sentence and a
reminder to verify classifications against the current database. The date is
read from reference-index metadata when available; if no index metadata is
available, the date is omitted. The UI "Method, data quality and limitations"
panel shows the same attribution as plain text, using the `indexed_at` value
from `/annotation-status` when present.

### `POST /explain`

Returns a grounded plain-language explanation for an
`OffspringRiskAssessmentResponse` JSON body. Response model:

```json
{
  "text": "plain-language explanation",
  "method": "template",
  "validated": true,
  "problems": [],
  "provider_error": null
}
```

- When LLM explanation is disabled (`GENEGUARD_LLM_ENABLED` is not `"1"`) or
  no provider is registered, a deterministic template explanation is returned
  with `method="template"`. The template renders enum tokens and coordinate
  variant IDs in readable form using the report humanizing helper, preserves
  the fixed closing sentence, and emits one sentence per unique gene+variant
  for uncertain variants (annotating `(both parents)` when both parents carry
  the same uncertain variant) instead of repeating a sentence per parent.
  Humanized forms are derived from the same response facts and checked by the
  existing grounding validator without loosening its allowed-term rules.
- When enabled with a registered provider, provider output is used only if it
  passes grounding validation: numbers, percentages, fractions, gene-like
  tokens, and banned phrases are checked against a fact sheet that excludes
  coordinates, variant IDs, sample/file names, raw evidence strings, and
  free-text family details. Any provider failure or validation failure falls
  back to the deterministic template with safe recorded details.
- Explanations never alter the submitted assessment response. Request bodies
  are not logged or stored.

```bash
curl -X POST "$BASE/explain" \
  -H "Content-Type: application/json" \
  --data-binary @assessment.json
```

The body limit is 2 MB (`413` on overflow), and malformed/schema-invalid
bodies return safe `422` details. No real provider adapter is bundled; the
`LlmProvider` interface is injected by the host/deployment integration.

### `GET /annotation-status`

Read-only summary of the configured annotation source, reference-index
metadata, default assembly, upload limit, carrier-frequency table metadata, and
whether the explanation layer is enabled. It contains no file paths or
secrets. `llm_enabled` is `true` only when `GENEGUARD_LLM_ENABLED="1"` and a
non-null LLM provider is registered.

```bash
curl "$BASE/annotation-status"
```

## Environment variables

| Variable | Default / behavior | Purpose |
| --- | --- | --- |
| `GENEGUARD_REFERENCE_INDEX` | Unset (no offline index) | Path to a SQLite reference index built by `reference_index.py`. When set, it takes precedence over live ClinVar. Only safe metadata is exposed by status. |
| `GENEGUARD_DEFAULT_ASSEMBLY` | `GRCh38` | Default assembly reported by status and used when resolving offline-index assembly selection. |
| `GENEGUARD_ALLOW_LIVE_CLINVAR` | Unset (`0`) | Set to `"1"` to enable the live `ClinVarProvider` when no reference index is configured. Live lookup matching is explicitly marked unverified. |
| `GENEGUARD_MAX_VCF_MB` | `50.0` | Per-upload VCF size cap in MB. Invalid/non-positive values log a warning and fall back to 50 MB. |
| `GENEGUARD_CARRIER_FREQUENCIES` | Unset (feature off) | Path to a user-supplied carrier-frequency CSV used by optional Bayesian estimates. Blank/unset means an empty table. |
| `GENEGUARD_LLM_ENABLED` | Unset (disabled) | Set to `"1"` together with a registered `LlmProvider` to allow LLM explanations. Otherwise `/explain` always uses the deterministic template. |

All other behavior is controlled by request fields. The module itself does not
read `backend/.env`; set variables in the process environment (or through the
host application's environment loading).

## Building the offline reference index

The offline index is a SQLite file containing normalized ClinVar variants,
Orphadata disorder-gene associations, and Orphadata inheritance annotations.
Build it from the `backend/` directory using the module CLI:

```bash
cd backend

python -m app.modules.consanguinity.reference_index build \
  --clinvar /data/clinvar/variant_summary.txt.gz \
  --orphadata-genes /data/orphadata/en_product6.xml \
  --orphadata-inheritance /data/orphadata/en_product9.xml \
  --out /data/geneguard/reference_index.sqlite3

# Overwrite existing output only explicitly
python -m app.modules.consanguinity.reference_index build \
  --clinvar /data/clinvar/variant_summary.txt.gz \
  --orphadata-genes /data/orphadata/en_product6.xml \
  --orphadata-inheritance /data/orphadata/en_product9.xml \
  --out /data/geneguard/reference_index.sqlite3 \
  --force

# Inspect metadata
python -m app.modules.consanguinity.reference_index info \
  --index /data/geneguard/reference_index.sqlite3
```

Then point the service at it:

```bash
export GENEGUARD_REFERENCE_INDEX=/data/geneguard/reference_index.sqlite3
```

The build writes to a temporary file and atomically replaces the output only
on success; without `--force`, an existing output file raises an error. By
default the build also fails with a clear error when `clinvar_rows_indexed`,
`orphanet_gene_associations_indexed`, or `orphanet_inheritance_rows` is zero,
because that usually means an input layout did not match. The temporary index
is removed and the output is not replaced. Use `--no-strict` on the CLI (or
`strict=False` in Python) only when an empty input is intentional.

### Required ClinVar input assumptions

The ClinVar TSV/TSV.gz file is parsed with tab-delimited headers. Its header row
is the first non-empty row; leading `#` on header names is stripped. Required
columns (exact names):

```text
GeneSymbol, ClinicalSignificance, PhenotypeList, PhenotypeIDS, Assembly,
Chromosome, PositionVCF, ReferenceAlleleVCF, AlternateAlleleVCF, VariationID,
ReviewStatus, LastEvaluated
```

Rows are skipped and counted when assembly is not `GRCh37`/`GRCh38`, required
coordinates/alleles are missing, position is invalid, chromosome is
unrecognized, alleles are not A/C/G/T, or reference and alternate are equal
after trimming common non-reference sequence padding. A gzip input is detected
by its magic bytes, so `.gz` content is accepted even without relying on the
extension.

### Required Orphadata input assumptions

The Orphadata inputs are XML files. Parsing matches local element names (XML
namespaces are tolerated). Both the real Orphadata layouts and the
synthetic/legacy layouts used by the module tests are supported:

- **Disorder-gene associations (product6):** the real layout has root
  `NJDBOR` and uses `DisorderList/Disorder`, direct `Disorder/Name` and
  `Disorder/OrphaCode` (the code may appear after the association list),
  `DisorderGeneAssociationList/DisorderGeneAssociation`, a direct `Type`
  child with `class="DisorderGeneAssociationType"`, and `Gene/Smb` for the
  gene symbol. The synthetic/legacy layout uses root `JDBOR`, a direct
  `DisorderGeneAssociationType` child, and `Gene/Symbol`. Only local
  element names are matched, so either root is accepted.
  - The association type is read from the direct `Name` child of the type
    element, falling back to the type element's own text.
  - The gene symbol is read from direct `Gene/Smb` first, then direct
    `Gene/Symbol`; surrounding whitespace is stripped and empty values are
    ignored. A gene's `OrphaNumber` is never used as a symbol or as the
    disorder code.
  - Only associations whose type text contains
    `disease-causing germline mutation` (case-insensitive) are indexed;
    other associations are counted as ignored. The additive
    `orphanet_gene_association_types` metadata key counts associations per
    distinct association type text, including ignored types.
- **Disorder inheritance (product9):** the real layout has root `NJDBOR`
  and uses `DisorderTypeOfInheritanceAssociationList/`
  `DisorderTypeOfInheritanceAssociation/TypeOfInheritance/Name`; the
  synthetic/legacy layout uses root `JDBOR` and
  `TypeOfInheritanceList/TypeOfInheritance/Name`. The direct
  `Disorder/OrphaCode` may appear after the association list.

If the source files use a different element layout, update the documented
assumption constants or preprocess the files before building the index.

### ClinVar phenotype and inheritance pairing

ClinVar `PhenotypeList` and `PhenotypeIDS` are parsed at two levels. Both are
split first on `|` (one ClinVar record) and then each entry on `;` (one
condition inside the record), with comma-separated IDs inside a condition.
Providers pair conditions with ID entries at the `;` level; if the `;` counts
do not match for an entry, that entry is treated as unpaired (none of its
conditions receives IDs) and the evidence records `condition/id lists could not
be paired for one ClinVar record`. Placeholder conditions (`Not provided`,
`Not specified`) are dropped together with their aligned ID entry. Identical
conditions across entries are de-duplicated case-insensitively while their
Orphanet IDs are merged. The reported condition is always a single condition
string and never contains `;` or `|`.

Inheritance is selected per single condition rather than by unioning all
Orphanet IDs on the record. Conditions with at least one Orphanet ID that has
Orphadata inheritance are candidates; the first candidate becomes the reported
condition, and its Orphanet IDs appear in the inheritance evidence. If all
candidates resolve to the same single inheritance value, that value is
assigned. If candidate values conflict, or a candidate itself has multiple
inheritance values, inheritance is left unassigned and the evidence names the
ambiguous values across conditions.

When no condition has a usable Orphanet link (an Orphanet ID with Orphadata
inheritance rows), gene-level inheritance is used only when the selected
condition is generic: either no condition remains after dropping placeholders,
or the condition matches a `<SYMBOL>-related (disorder|disease|condition|
syndrome)` label (case-insensitive). Gene-level fallback still requires all
Orphadata disorders linked to the resolved gene to agree. A named, specific
condition with no usable Orphanet link does not receive gene-level inheritance;
its inheritance stays unassigned and the evidence states `No Orphadata
inheritance found for condition '<name>'; gene-level inference not applied to a
named condition.`

When the top-level `PhenotypeList` and `PhenotypeIDS` `|` lists cannot be
paired and more than one phenotype remains (or a single remaining phenotype has
no Orphanet ID), inheritance is not assigned and no union or gene-level
fallback is used. The single exception is an unaligned record with exactly one
remaining phenotype and available Orphanet IDs, which is handled as if aligned.

When a finding carries actual `Orphadata inheritance via gene-level` evidence,
`finding_builder.py` adds a caveat explaining that the inheritance model was
inferred at gene level for all linked Orphadata disorders rather than from the
variant's specific condition. The negative named-condition message above does
not trigger that caveat.

## Carrier-frequency CSV format

`GENEGUARD_CARRIER_FREQUENCIES` points to a UTF-8 (optional BOM) CSV supplied
by the user; values are never downloaded or invented. Comments beginning with
`#` and blank lines are ignored. Header names are case-insensitive.

Required columns:

| Column | Validation |
| --- | --- |
| `gene` | Non-empty gene symbol; normalized uppercase. |
| `population` | Non-empty population label; lookup is case-insensitive and whitespace-tolerant. |
| `carrier_frequency` | Finite number strictly between `0` and `1` (proportion of individuals who are heterozygous carriers). |
| `source` | Non-empty source citation/label. |
| `version` | Non-empty version label for the data. |

Optional columns:

| Column | Validation / meaning |
| --- | --- |
| `detection_rate` | Optional; if non-empty, finite number in `[0, 1)` representing carrier detection by the negative test. |
| `note` | Optional free-text note; stored as text, not used in calculations. |

Additional rules: duplicate `(gene, population)` pairs (after normalization)
fail the whole file with line numbers; any invalid row fails the whole file and
is never silently skipped; columns beyond the header are rejected. An unset,
blank, or whitespace-only environment variable yields an empty table (feature
off). The file basename and version(s) may appear in response metadata; full
local paths are not exposed.

Example:

```csv
gene,population,carrier_frequency,detection_rate,source,version,note
CFTR,European,0.04,0.95,Example frequency table,2026.1,
HBB,European,0.0125,,Example frequency table,2026.1,Illustrative value
```

```bash
export GENEGUARD_CARRIER_FREQUENCIES=/data/geneguard/carrier_frequencies.csv
```

## Running the tests

All tests are offline and use synthetic data/reference fixtures. From
`backend/`:

```bash
python -m pytest app/modules/consanguinity -q
```

This includes unit tests for parsing, normalization, inheritance, engines,
Bayesian priors, ROH, reports, explanations, reference index, API behavior,
and the module-independence AST check. The optional runtime dependencies for
this module are listed in `backend/requirements-module4.txt` (with runtime and
test-only comments).

## Scientific assumptions and design rules

1. **VUS are never used in definitive calculations.** Variants classified as
   uncertain significance (and other non-risk-relevant classifications) do not
   produce definitive probabilities or recommendations; they remain listed as
   uncertain findings where applicable.
2. **Absence in a VCF is not a negative test.** A missing variant means the
   supplied VCF did not report it, not that the parent was tested and found
   negative. Only explicit `parent*_tested_negative_genes` assertions (with
   optional carrier-frequency/detection-rate data) can inform Bayesian carrier
   prior estimates, which remain separate from deterministic findings.
3. **No fixed risk from relationship labels.** Consanguinity labels report
   expected relatedness/inbreeding context and caveats; they do not add a
   fixed relationship risk number or override variant-level calculations.
4. **Deterministic and Bayesian layers are separate.** Mendelian/gamete
   calculations use explicit parental genotype/zygosity and inheritance models.
   Bayesian estimates use user-supplied carrier frequencies and prior
   assumptions and are displayed separately; they are never used for the
   definitive risk results or recommendations.
5. **LLM only explains.** The explanation layer receives a reduced grounded
   fact sheet and never changes a computed probability, classification,
   inheritance model, or recommendation. Invalid/failed/disabled LLM output
   falls back to a deterministic template. The validator is heuristic and is
   not a substitute for clinical review.
6. **Missing/unknown inputs are explicit.** Unknown parent statuses, missing
   evidence, assembly/annotation issues, and non-calculable models yield
   explicit not-calculable/pending statuses, caveats, and missing-evidence
   notes instead of guessed distributions.
7. **Outputs are decision support, not directives.** Recommendations are
   options for discussion with a clinical geneticist or genetic counsellor,
   never medical instructions.

## Known limitations

- No OMIM ingestion or gnomAD ingestion is included.
- No gene alias resolution is performed; gene symbols are compared as
  normalized reported strings.
- No genome liftover is performed; GRCh37/GRCh38 mismatches are reported as
  caveats/unsupported comparisons rather than transformed.
- Condition compatibility is based on normalized string comparison, not
  ontology/HPO mapping; different spellings of the same condition may not link.
- ROH analysis is sensitive to sparse exome data and thresholds; exome ROH
  results carry caveats and are genomic context only, not risk calculations.
- No authentication, authorization, rate limiting, or persistence is
  implemented by this module.
- The explanation validator is heuristic, English-oriented, and cannot prove
  semantic correctness; no real LLM provider adapter is bundled and the
  explanation layer is disabled by default.
- Reference-index behavior depends on the exact ClinVar/Orphadata input
  layouts and assumptions documented above; live ClinVar matching is marked
  unverified and is opt-in.
- This prototype is not a diagnosis or a substitute for confirmatory clinical
  testing and genetic counselling.

## Module independence

Module 4 imports only Python standard-library modules, third-party packages
(`fastapi`, `pydantic`, `starlette`), and sibling modules via relative imports.
It has **no imports from `app.core` and no imports from other
`app.modules.*` packages**. This was verified by repo-wide grep and is enforced
by `tests/test_module_independence.py`, which AST-scans every `.py` file in the
module (including tests) and fails on any `app.core` or
`app.modules.<other>` import. The host application may import this module's
router to mount it; that is an external integration dependency, not an import
by Module 4.
