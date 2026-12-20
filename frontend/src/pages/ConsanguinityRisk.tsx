import { useEffect, useRef, useState } from 'react';
import {
  ConsanguinityApiError,
  assessVcf,
  fetchAnnotationStatus,
  isAbortError,
} from '../api/consanguinity';
import { useAuth } from '../context/AuthContext';
import AnnotationStatusBanner from '../components/consanguinity/AnnotationStatusBanner';
import AssessmentForm from '../components/consanguinity/AssessmentForm';
import ResultsView from '../components/consanguinity/ResultsView';
import { Icon } from '../components/consanguinity/ui';
import {
  DEFAULT_MAX_VCF_MB,
  buildAssessmentFormData,
  parentFromError,
  validateAssessmentInput,
} from '../components/consanguinity/validation';
import type {
  AnnotationStatusResponse,
  AssessmentFormValues,
  FamilyHistoryFormEntry,
  FieldErrors,
  OffspringRiskAssessmentResponse,
  ParentId,
  PreviousChildFormEntry,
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
    previousChildren: [],
    penetrance: '',
    computeRoh: true,
    rohMinLengthMb: '1.0',
    rohMinSites: '25',
    requirePass: true,
    minDepth: '',
    minGenotypeQuality: '',
    parent1Sample: '',
    parent2Sample: '',
  };
}

interface SubmitMapping {
  message: string;
  retryable: boolean;
  fieldErrors: FieldErrors;
}

function mapSubmitError(error: unknown): SubmitMapping {
  if (error instanceof ConsanguinityApiError) {
    if (error.kind === 'network') {
      return {
        message:
          'Unable to reach the assessment service. Check your connection and try again.',
        retryable: true,
        fieldErrors: {},
      };
    }
    if (error.kind === 'too_large') {
      const parent = parentFromError(error.parent, error.detail ?? error.message);
      const fieldErrors: FieldErrors = {};
      if (parent) {
        fieldErrors[`${parent}_vcf`] = error.message;
      }
      return {
        message: error.detail ?? error.message,
        retryable: false,
        fieldErrors,
      };
    }
    if (error.kind === 'validation') {
      const parent = parentFromError(error.parent, error.detail ?? error.message);
      const fieldErrors: FieldErrors = {};
      if (parent) {
        fieldErrors[`${parent}_vcf`] = error.message;
      }
      return {
        message: error.message,
        retryable: false,
        fieldErrors,
      };
    }
    return {
      message: error.status === 500 ? 'Assessment failed' : error.message,
      retryable: error.status === 500 || error.status === null,
      fieldErrors: {},
    };
  }
  return {
    message: 'Assessment failed',
    retryable: true,
    fieldErrors: {},
  };
}

export default function ConsanguinityRisk() {
  const { token } = useAuth();
  const [annotationStatus, setAnnotationStatus] =
    useState<AnnotationStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [statusError, setStatusError] = useState('');

  const [form, setForm] = useState<AssessmentFormValues>(createInitialForm);
  const [files, setFiles] = useState<{
    parent1: File | null;
    parent2: File | null;
  }>({ parent1: null, parent2: null });
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});

  const [loading, setLoading] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [retryable, setRetryable] = useState(false);
  const [notice, setNotice] = useState('');
  const [result, setResult] =
    useState<OffspringRiskAssessmentResponse | null>(null);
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
        if (!controller.signal.aborted) {
          setAnnotationStatus(data);
          setStatusError('');
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || isAbortError(error)) {
          return;
        }
        setStatusError(
          error instanceof ConsanguinityApiError
            ? error.message
            : 'Unable to load annotation status.',
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setStatusLoading(false);
        }
      });
    return () => controller.abort();
  }, [token]);

  useEffect(() => {
    return () => {
      submitController.current?.abort();
    };
  }, []);

  const refreshErrorsIfNeeded = (
    nextForm: AssessmentFormValues,
    nextFiles: { parent1: File | null; parent2: File | null },
  ) => {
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

  const handleFamilyHistoryChange = (entries: FamilyHistoryFormEntry[]) => {
    const nextForm = { ...form, familyHistory: entries };
    setForm(nextForm);
    clearMessages();
    refreshErrorsIfNeeded(nextForm, files);
  };

  const handlePreviousChildrenChange = (
    entries: PreviousChildFormEntry[],
  ) => {
    const nextForm = { ...form, previousChildren: entries };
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

  const handleCancel = () => {
    submitController.current?.abort();
  };

  const handleSubmit = async () => {
    if (loading) {
      return;
    }
    const errors = validateAssessmentInput(files, form, maxVcfMb);
    const errorCount = Object.keys(errors).length;
    if (errorCount > 0) {
      setFieldErrors(errors);
      setSubmitError(
        `Please correct the highlighted fields (${errorCount}) before submitting.`,
      );
      setRetryable(false);
      setNotice('');
      return;
    }
    if (!files.parent1 || !files.parent2) {
      return;
    }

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
      const data = await assessVcf(formData, {
        token,
        signal: controller.signal,
      });
      if (controller.signal.aborted) {
        return;
      }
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

  return (
    <div className="flex h-full flex-col gap-6 pb-10">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-3xl font-bold text-gray-900">
            Consanguinity Risk
          </h1>
          <span className="flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-900">
            <Icon name="science" className="text-sm" />
            Research use only
          </span>
        </div>
        <p className="mt-2 max-w-4xl text-gray-600">
          Assess potential offspring genetic risks from two parental VCF files,
          reported parental relatedness, structured family history, and
          optional advanced filtering. Results are decision support only and
          must be reviewed with a clinical geneticist.
        </p>
      </div>

      <AnnotationStatusBanner
        status={annotationStatus}
        loading={statusLoading}
        error={statusError}
      />

      <main className="space-y-6">
        {submitError && (
          <div
            role="alert"
            className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-red-800"
          >
            <div className="flex min-w-0 items-start gap-3">
              <Icon name="error" className="text-red-600" />
              <div>
                <strong className="block font-semibold">
                  Assessment Error
                </strong>
                <p className="mt-1 break-words text-sm">{submitError}</p>
              </div>
            </div>
            {retryable && !loading && (
              <button
                type="button"
                onClick={handleSubmit}
                className="inline-flex items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3 py-2 text-sm font-medium text-red-800 hover:bg-red-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600"
              >
                <Icon name="refresh" className="text-base" />
                Retry assessment
              </button>
            )}
          </div>
        )}

        <div aria-live="polite" role="status">
          {notice && (
            <p className="rounded-xl border border-gray-300 bg-gray-50 p-3 text-sm text-gray-800">
              {notice}
            </p>
          )}
        </div>

        <AssessmentForm
          form={form}
          files={files}
          errors={fieldErrors}
          maxVcfMb={maxVcfMb}
          loading={loading}
          onFormChange={handleFormChange}
          onFamilyHistoryChange={handleFamilyHistoryChange}
          onPreviousChildrenChange={handlePreviousChildrenChange}
          onFileChange={handleFileChange}
          onSubmit={handleSubmit}
          onCancel={handleCancel}
        />

        {result && (
          <ResultsView
            key={resultRun}
            result={result}
            token={token}
            llmEnabled={Boolean(annotationStatus?.llm_enabled)}
          />
        )}
      </main>
    </div>
  );
}
