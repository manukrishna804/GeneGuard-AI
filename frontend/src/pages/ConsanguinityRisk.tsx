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
import OptionalInfo from '../components/consanguinity/OptionalInfo';
import ResultsSummary from '../components/consanguinity/ResultsSummary';
import SecondaryPanels from '../components/consanguinity/SecondaryPanels';
import UploadForm from '../components/consanguinity/UploadForm';
import { getCalculatedFindings, getNeedsInfoFindings } from '../components/consanguinity/format';
import { Icon } from '../components/consanguinity/ui';
import {
  DEFAULT_MAX_VCF_MB,
  buildAssessmentFormData,
  parentFromError,
  validateAssessmentInput,
} from '../components/consanguinity/validation';
import type { VcfFilePair } from '../components/consanguinity/validation';
import type {
  AnnotationStatusResponse,
  AssessmentFormValues,
  FieldErrors,
  OffspringRiskAssessmentResponse,
  ParentId,
} from '../types/consanguinity';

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

  const handleSubmit = async () => {
    if (loading) return;
    const errors = validateAssessmentInput(files, form, maxVcfMb);
    const errorCount = Object.keys(errors).length;
    if (errorCount > 0) {
      setFieldErrors(errors);
      setSubmitError(`Please correct the highlighted fields (${errorCount}) before submitting.`);
      setRetryable(false);
      setNotice('');
      return;
    }
    if (!files.parent1 || !files.parent2) return;

    submitController.current?.abort();
    const controller = new AbortController();
    submitController.current = controller;
    setLoading(true);
    setFieldErrors({});
    setSubmitError('');
    setRetryable(false);
    setNotice('');
    setResult(null);
    try {
      const formData = buildAssessmentFormData(
        { parent1: files.parent1, parent2: files.parent2 },
        form,
      );
      const data = await assessVcf(formData, { token, signal: controller.signal });
      if (controller.signal.aborted) return;
      setResult(data);
      setResultRun((value) => value + 1);
    } catch (error) {
      if (
        controller.signal.aborted ||
        isAbortError(error) ||
        (error instanceof ConsanguinityApiError && error.kind === 'aborted')
      ) {
        setNotice('Assessment cancelled. No results were returned.');
      } else {
        const mapped = mapSubmitError(error);
        setFieldErrors(mapped.fieldErrors);
        setSubmitError(mapped.message);
        setRetryable(mapped.retryable);
      }
    } finally {
      if (submitController.current === controller) {
        submitController.current = null;
        setLoading(false);
      }
    }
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
            <ResultsSummary result={result} token={token} />
            {calculatedFindings.length > 0 ? (
              <FindingsTable findings={calculatedFindings} />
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
            {needsInfoFindings.length > 0 && <NeedsInfoList findings={needsInfoFindings} />}
            <SecondaryPanels result={result} />
          </section>
        )}
      </main>
    </div>
  );
}
