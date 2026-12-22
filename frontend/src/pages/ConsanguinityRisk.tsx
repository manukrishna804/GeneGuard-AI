import { useEffect, useRef, useState } from 'react';
import {
  ConsanguinityApiError,
  assessVcf,
  fetchAnnotationStatus,
  isAbortError,
} from '../api/consanguinity';
import { useAuth } from '../context/AuthContext';
import FindingsTable from '../components/consanguinity/FindingsTable';
import NeedsInfoList from '../components/consanguinity/NeedsInfoList';
import type { ConfirmedGeneTarget } from '../components/consanguinity/NeedsInfoList';
import OptionalInfo from '../components/consanguinity/OptionalInfo';
import ResultsSummary from '../components/consanguinity/ResultsSummary';
import SecondaryPanels from '../components/consanguinity/SecondaryPanels';
import UploadForm from '../components/consanguinity/UploadForm';
import {
  getCalculatedFindings,
  getGenomeBuild,
  getNeedsInfoFindings,
} from '../components/consanguinity/format';
import { Icon } from '../components/consanguinity/ui';
import {
  DEFAULT_MAX_VCF_MB,
  addGeneToInput,
  buildAssessmentFormData,
  parentFromError,
  previewGeneInput,
  removeGeneFromInput,
  validateAssessmentInput,
} from '../components/consanguinity/validation';
import type { VcfFilePair } from '../components/consanguinity/validation';
import type {
  AnnotationStatusResponse,
  AssessmentFormValues,
  FieldErrors,
  OffspringRiskAssessmentResponse,
  ParentId,
  ParentSex,
} from '../types/consanguinity';

type PendingAction =
  | { kind: 'finding'; findingId: string }
  | { kind: 'all' }
  | { kind: 'chip'; key: string }
  | null;

function withTestedNegativeGene(
  form: AssessmentFormValues,
  parent: ParentId,
  gene: string,
  mode: 'add' | 'remove',
): AssessmentFormValues {
  const update = (raw: string) =>
    mode === 'add' ? addGeneToInput(raw, gene) : removeGeneFromInput(raw, gene);
  if (parent === 'parent1') {
    return {
      ...form,
      parent1TestedNegativeGenes: update(form.parent1TestedNegativeGenes),
    };
  }
  return {
    ...form,
    parent2TestedNegativeGenes: update(form.parent2TestedNegativeGenes),
  };
}

function createInitialForm(): AssessmentFormValues {
  return {
    relationship: 'unknown',
    userInbreedingCoefficient: '',
    relationshipNotes: '',
    parent1Sex: 'unknown',
    parent2Sex: 'unknown',
    parent1TestedNegativeGenes: '',
    parent2TestedNegativeGenes: '',
    population: '',
    familyHistory: [],
    previousChild: { enabled: false, condition: '', gene: '', genetically_confirmed: 'unknown' },
  };
}

interface SubmitMapping {
  message: string;
  retryable: boolean;
  fieldErrors: FieldErrors;
}

function serverFieldKey(message: string, parent: ParentId | undefined): string | undefined {
  const lowered = message.toLowerCase();
  const mappings: Array<[string, string]> = [
    ['parent1_tested_negative_genes', 'parent1TestedNegativeGenes'],
    ['parent2_tested_negative_genes', 'parent2TestedNegativeGenes'],
    ['parent1_vcf', 'parent1_vcf'],
    ['parent2_vcf', 'parent2_vcf'],
    ['family_history', 'familyHistory'],
    ['previous_children', 'previousChild'],
    ['relationship_notes', 'relationshipNotes'],
    ['user_inbreeding_coefficient', 'userInbreedingCoefficient'],
    ['population', 'population'],
  ];
  for (const [needle, key] of mappings) {
    if (lowered.includes(needle)) return key;
  }
  return parent ? `${parent}_vcf` : undefined;
}

function mapSubmitError(error: unknown): SubmitMapping {
  if (error instanceof ConsanguinityApiError) {
    if (error.kind === 'network') {
      return {
        message: 'Unable to reach the assessment service.',
        retryable: true,
        fieldErrors: {},
      };
    }
    const detail = error.detail ?? error.message;
    if (error.kind === 'too_large' || error.kind === 'validation') {
      const parent = parentFromError(error.parent, detail);
      const key = serverFieldKey(detail, parent) ?? error.field;
      const fieldErrors: FieldErrors = {};
      if (key) fieldErrors[key] = detail;
      return { message: detail, retryable: false, fieldErrors };
    }
    const isServerError = error.status === 500 || error.status === null;
    return {
      message: isServerError ? 'Assessment failed due to an internal error.' : error.message,
      retryable: isServerError,
      fieldErrors: {},
    };
  }
  return {
    message: 'Assessment failed due to an internal error.',
    retryable: true,
    fieldErrors: {},
  };
}

export default function ConsanguinityRisk() {
  const { token } = useAuth();
  const [annotationStatus, setAnnotationStatus] = useState<AnnotationStatusResponse | null>(null);
  const [form, setForm] = useState<AssessmentFormValues>(createInitialForm);
  const [files, setFiles] = useState<VcfFilePair>({ parent1: null, parent2: null });
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [loading, setLoading] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [retryable, setRetryable] = useState(false);
  const [notice, setNotice] = useState('');
  const [result, setResult] = useState<OffspringRiskAssessmentResponse | null>(null);
  const [resultRun, setResultRun] = useState(0);
  const [resultParentSexes, setResultParentSexes] = useState<{
    parent1: ParentSex;
    parent2: ParentSex;
  }>({ parent1: 'unknown', parent2: 'unknown' });
  const [pendingAction, setPendingAction] = useState<PendingAction>(null);
  const [rerunError, setRerunError] = useState('');
  const submitController = useRef<AbortController | null>(null);

  const maxVcfMb =
    annotationStatus?.max_vcf_mb &&
    Number.isFinite(annotationStatus.max_vcf_mb) &&
    annotationStatus.max_vcf_mb > 0
      ? annotationStatus.max_vcf_mb
      : DEFAULT_MAX_VCF_MB;

  useEffect(() => {
    const controller = new AbortController();
    fetchAnnotationStatus({ token, signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) setAnnotationStatus(data);
      })
      .catch((error: unknown) => {
        // Status loading failures stay silent; submission errors appear near the form.
        if (controller.signal.aborted || isAbortError(error)) return;
      });
    return () => controller.abort();
  }, [token]);

  useEffect(() => {
    return () => {
      submitController.current?.abort();
    };
  }, []);

  const refreshErrorsIfNeeded = (nextForm: AssessmentFormValues, nextFiles: VcfFilePair) => {
    if (Object.keys(fieldErrors).length > 0) {
      setFieldErrors(validateAssessmentInput(nextFiles, nextForm, maxVcfMb));
    }
  };

  const clearMessages = () => {
    setSubmitError('');
    setRetryable(false);
    setNotice('');
  };

  const handleFormChange = (patch: Partial<AssessmentFormValues>) => {
    const nextForm = { ...form, ...patch };
    setForm(nextForm);
    clearMessages();
    refreshErrorsIfNeeded(nextForm, files);
  };

  const handleFileChange = (parent: ParentId, file: File | null) => {
    const nextFiles = { ...files, [parent]: file };
    setFiles(nextFiles);
    clearMessages();
    refreshErrorsIfNeeded(form, nextFiles);
  };

  const handleCancel = () => submitController.current?.abort();

  const runAssessment = async (
    formToUse: AssessmentFormValues,
    options: { preserveResult: boolean; pending: PendingAction },
  ) => {
    if (loading) return;
    const errors = validateAssessmentInput(files, formToUse, maxVcfMb);
    const errorCount = Object.keys(errors).length;
    if (errorCount > 0) {
      setFieldErrors(errors);
      setSubmitError(`Please correct the highlighted fields (${errorCount}) before submitting.`);
      setRetryable(false);
      setNotice('');
      setPendingAction(null);
      return;
    }
    if (!files.parent1 || !files.parent2) return;

    submitController.current?.abort();
    const controller = new AbortController();
    submitController.current = controller;
    setLoading(true);
    setPendingAction(options.pending);
    setFieldErrors({});
    setSubmitError('');
    setRetryable(false);
    setNotice('');
    setRerunError('');
    if (!options.preserveResult) setResult(null);
    try {
      const formData = buildAssessmentFormData(
        { parent1: files.parent1, parent2: files.parent2 },
        formToUse,
      );
      const data = await assessVcf(formData, { token, signal: controller.signal });
      if (controller.signal.aborted) return;
      setResult(data);
      setResultParentSexes({
        parent1: formToUse.parent1Sex,
        parent2: formToUse.parent2Sex,
      });
      setResultRun((value) => value + 1);
    } catch (error) {
      if (
        controller.signal.aborted ||
        isAbortError(error) ||
        (error instanceof ConsanguinityApiError && error.kind === 'aborted')
      ) {
        if (options.preserveResult) {
          setRerunError('Update cancelled. Showing the previous results.');
        } else {
          setNotice('Assessment cancelled. No results were returned.');
        }
      } else {
        const mapped = mapSubmitError(error);
        if (options.preserveResult) {
          setRerunError(mapped.message);
        } else {
          setFieldErrors(mapped.fieldErrors);
          setSubmitError(mapped.message);
          setRetryable(mapped.retryable);
        }
      }
    } finally {
      if (submitController.current === controller) {
        submitController.current = null;
        setLoading(false);
        setPendingAction(null);
      }
    }
  };

  const handleSubmit = () => {
    void runAssessment(form, { preserveResult: false, pending: null });
  };

  const applyTestedNegativeChanges = (
    changes: Array<{ parent: ParentId; gene: string; mode: 'add' | 'remove' }>,
    pending: PendingAction,
  ) => {
    if (loading) return;
    let nextForm = form;
    for (const change of changes) {
      nextForm = withTestedNegativeGene(nextForm, change.parent, change.gene, change.mode);
    }
    setForm(nextForm);
    setFieldErrors({});
    clearMessages();
    void runAssessment(nextForm, { preserveResult: true, pending });
  };

  const handleConfirmNegative = (findingId: string, parent: ParentId, gene: string) => {
    applyTestedNegativeChanges([{ parent, gene, mode: 'add' }], {
      kind: 'finding',
      findingId,
    });
  };

  const handleConfirmAll = (targets: ConfirmedGeneTarget[]) => {
    applyTestedNegativeChanges(
      targets.map((target) => ({ ...target, mode: 'add' as const })),
      { kind: 'all' },
    );
  };

  const handleRemoveTestedNegative = (parent: ParentId, gene: string) => {
    applyTestedNegativeChanges([{ parent, gene, mode: 'remove' }], {
      kind: 'chip',
      key: `${parent}:${gene.trim().toUpperCase()}`,
    });
  };

  const annotationWarning =
    annotationStatus?.source === 'none'
      ? 'No variant annotation source is configured on the server; variants cannot be classified.'
      : annotationStatus?.source === 'live_clinvar'
        ? 'Live ClinVar matching is enabled, but matches are unverified.'
        : '';
  const populationEnabled = Boolean(annotationStatus?.carrier_frequencies?.configured);
  const calculatedFindings = result ? getCalculatedFindings(result) : [];
  const needsInfoFindings = result ? getNeedsInfoFindings(result) : [];
  const parent1GenomeBuild = result ? getGenomeBuild(result, ['parent1']) : null;
  const parent2GenomeBuild = result ? getGenomeBuild(result, ['parent2']) : null;
  const testedNegativeGenes: Array<{ parent: ParentId; gene: string }> = [];
  for (const parent of ['parent1', 'parent2'] as const) {
    const raw =
      parent === 'parent1'
        ? form.parent1TestedNegativeGenes
        : form.parent2TestedNegativeGenes;
    for (const gene of previewGeneInput(raw)) {
      testedNegativeGenes.push({ parent, gene });
    }
  }
  const pendingFindingId =
    pendingAction?.kind === 'finding' ? pendingAction.findingId : null;
  const pendingAll = pendingAction?.kind === 'all';
  const busyChipKey = pendingAction?.kind === 'chip' ? pendingAction.key : null;

  return (
    <div className="flex h-full flex-col gap-5 pb-10">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Consanguinity Risk</h1>
        <p className="mt-1 max-w-4xl text-sm text-gray-600">
          Assess potential offspring genetic risks from two parental VCF files,
          reported relatedness, and optional clinical information. Results are
          decision support only and must be reviewed with a clinical geneticist.
        </p>
      </div>
      {annotationWarning && (
        <p
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm text-amber-950"
        >
          <Icon name="warning" className="text-base text-amber-700" />
          <span>{annotationWarning}</span>
        </p>
      )}
      <main className="space-y-5">
        <UploadForm
          form={form}
          files={files}
          errors={fieldErrors}
          maxVcfMb={maxVcfMb}
          loading={loading}
          submitError={submitError}
          retryable={retryable}
          notice={notice}
          onFormChange={handleFormChange}
          onFileChange={handleFileChange}
          onSubmit={handleSubmit}
          onRetry={handleSubmit}
          onCancel={handleCancel}
        >
          <OptionalInfo
            form={form}
            errors={fieldErrors}
            populationEnabled={populationEnabled}
            disabled={loading}
            onFormChange={handleFormChange}
          />
        </UploadForm>
        {result && (
          <section key={resultRun} aria-labelledby="results-heading" className="space-y-5">
            <h2 id="results-heading" className="text-xl font-semibold text-gray-900">
              Results
            </h2>
            <ResultsSummary
              result={result}
              token={token}
              testedNegativeGenes={testedNegativeGenes}
              busyChipKey={busyChipKey}
              disabled={loading}
              onRemoveTestedNegative={handleRemoveTestedNegative}
            />
            {rerunError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
              >
                <Icon name="error" className="text-base" />
                <span>{rerunError}</span>
              </div>
            )}
            {calculatedFindings.length > 0 ? (
              <FindingsTable
                findings={calculatedFindings}
                parent1Sex={resultParentSexes.parent1}
                parent2Sex={resultParentSexes.parent2}
                parent1GenomeBuild={parent1GenomeBuild}
                parent2GenomeBuild={parent2GenomeBuild}
              />
            ) : (
              <section
                aria-labelledby="empty-results-heading"
                className="rounded-lg border border-sky-200 bg-sky-50 p-4 text-sky-950"
              >
                <h3 id="empty-results-heading" className="text-lg font-semibold">
                  No findings could be calculated
                </h3>
                <p className="mt-1 text-sm">
                  The absence of findings does not mean the absence of risk.
                </p>
                {needsInfoFindings.length > 0 && (
                  <p className="mt-1 text-sm">
                    Reasons that prevented calculation are listed under Needs
                    more information below.
                  </p>
                )}
              </section>
            )}
            {needsInfoFindings.length > 0 && (
              <NeedsInfoList
                findings={needsInfoFindings}
                pendingFindingId={pendingFindingId}
                pendingAll={pendingAll}
                disabled={loading}
                onConfirmNegative={handleConfirmNegative}
                onConfirmAll={handleConfirmAll}
              />
            )}
            <SecondaryPanels
              result={result}
              indexedAt={annotationStatus?.indexed_at ?? null}
            />
          </section>
        )}
      </main>
    </div>
  );
}
