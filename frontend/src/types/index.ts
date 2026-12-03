export interface User {
  uid: string
  email: string
  name: string
  is_staff: boolean
  is_premium: boolean
  is_org_admin: boolean
  role: 'user' | 'staff' | 'admin'
}

export interface SavedCohort {
  id: number
  name: string
  description: string
  filters: CohortFilters
  created_at: string
  updated_at: string
}

export interface CohortFilters {
  disease?: string
  stage?: string[]
  age_min?: number
  age_max?: number
  gender?: string
  race?: string[]
  country?: string[]
  region?: string[]
  ecog?: number[]
  cytogenetic_markers?: string[]
  high_risk_cytogenetics?: boolean
  tp53_disruption?: boolean
  first_line_therapy?: string[]
  second_line_therapy?: string[]
  later_therapy?: string[]
  first_line_outcome?: string[]
  second_line_outcome?: string[]
  later_outcome?: string[]
  refractory_status?: string[]
  therapy_lines_min?: number
  therapy_lines_max?: number
  has_sct?: boolean
  meets_crab?: boolean
  has_bone_lesions?: boolean
  plasma_cell_leukemia?: boolean
  diagnosis_year_min?: number
  diagnosis_year_max?: number
  mrd_status?: string[]
  smoking_status?: string[]
  hemoglobin_min?: number
  hemoglobin_max?: number
  creatinine_max?: number
  b2m_min?: number
  b2m_max?: number
  er_status?: string[]
  her2_status?: string[]
  tnbc_status?: boolean
  org?: string
  date?: string
}

export interface FormSettings {
  diseases: string[]
  disease_counts?: Record<string, number>
  stages: string[]
  first_line_therapies: string[]
  second_line_therapies: string[]
  later_line_therapies: string[]
  outcome_options: string[]
  cytogenetic_markers: string[]
  refractory_statuses: string[]
  countries: string[]
  regions: string[]
  race_options: string[]
  mrd_status_options: string[]
  ecog_values: number[]
  smoking_options: string[]
  therapy_line_options: number[]
  extra_filters?: {
    mm_specific?: boolean
    bc_specific?: boolean
    has_sct_filter?: boolean
    crab_filter?: boolean
    er_pr_her2?: boolean
  }
}

export interface TherapyOutcomes {
  therapy: string
  outcomes: Record<string, number>
  total: number
  orr_pct: number
  /** ORR with Wilson 95% CI and thin-denominator flag. */
  orr?: Rate
}

/** A proportion with its uncertainty (percentages; CI is Wilson 95%). */
export interface Rate {
  count: number
  n: number
  pct: number
  ci_low: number | null
  ci_high: number | null
  /** Denominator below the configured threshold — too thin for conclusions. */
  low_n: boolean
}

export interface TherapyCount {
  therapy: string
  count: number
  pct: number
}

export interface LabStats {
  median: number
  q1: number
  q3: number
  min: number
  max: number
  n: number
  unit: string
  label: string
}

export interface TreatmentDurationRow {
  therapy: string
  outcome: string
  median_months: number
  mean_months: number
  count: number
}

export interface MetricsResponse {
  cohort: { count: number }
  eligibility?: {
    total: number
    eligible: number
    eligible_pct: number
    steps: { key: string; label: string; count: number }[]
  }
  response_rates: {
    first_line: TherapyOutcomes[]
    second_line: TherapyOutcomes[]
    later_line: TherapyOutcomes[]
  }
  treatment_patterns: {
    first_line: TherapyCount[]
    second_line: TherapyCount[]
    later_line: TherapyCount[]
    overall?: TherapyCount[]
    line_funnel: { line: number; label: string; count: number; pct: number }[]
    line_distribution: { lines: number; label: string; count: number; pct: number }[]
    burden?: { median_lines: number | null; ge2_pct: number; ge3_pct: number }
    sequences: { sequence: string; count: number }[]
  }
  demographics: {
    age_distribution: { bucket: string; count: number; pct: number }[]
    gender: { gender: string; count: number; pct: number }[]
    race: { race: string; count: number; pct: number }[]
    ethnicity: { ethnicity: string; count: number; pct: number }[]
    region: { region: string; count: number }[]
    smoking: { status: string; count: number; pct: number }[]
  }
  staging: {
    stages: { stage: string; count: number; pct: number }[]
    ecog: { ecog: number; count: number; pct: number }[]
    crab: { label: string; count: number; pct: number }[]
    cytogenetics: { marker: string; count: number; pct: number; high_risk: boolean }[]
    sct_count: number
    sct_pct: number
    bone_lesions: { type: string; count: number; pct: number }[]
    refractory_status: { status: string; count: number; pct: number }[]
  }
  labs: Record<string, LabStats>
  treatment_duration: {
    first_line: TreatmentDurationRow[]
    second_line: TreatmentDurationRow[]
    later_line: TreatmentDurationRow[]
    time_to_first_treatment: {
      median_days: number
      distribution: { bucket: string; count: number }[]
    }
  }
  survival: {
    os:  SurvivalLine
    pfs: SurvivalLine
    efs: SurvivalLine
  }
  ttnt?: {
    line_1_to_2: SurvivalLine
    line_2_to_3: SurvivalLine
  }
  switching?: {
    from_1l: SwitchingRow[]
    from_2l: SwitchingRow[]
  }
  subgroup_survival?: {
    by_stage:        SubgroupStratification
    by_cytogenetics: SubgroupStratification
    by_sct:          SubgroupStratification
    by_mrd:          SubgroupStratification
  }
  dor?: {
    first_line:  SurvivalLine
    second_line: SurvivalLine
  }
  pathway_sunburst?: {
    total: number
    children: {
      name: string
      count: number
      children: {
        name: string
        count: number
        children: { name: string; count: number }[]
      }[]
    }[]
  }
  forest_plot?: ForestPlotRow[]
  cohort_characterization?: {
    n: number
    demographics?: { age_median: number|null; age_q1: number|null; age_q3: number|null; female_n: number; female_pct: number|null }
    receptor_status?: { er_positive_n: number; er_positive_pct: number|null; er_tested: number; her2_positive_n: number; her2_positive_pct: number|null; her2_tested: number; tnbc_n: number; tnbc_pct: number|null; tnbc_tested: number }
    stages?: { stage: string; n: number; pct: number|null }[]
    ecog?: { score: number; n: number; pct: number|null }[]
    treatment?: { received_2l_n: number; received_2l_pct: number|null; received_3l_n: number; received_3l_pct: number|null }
    mrd?: { negative_n: number; negative_pct: number|null; positive_n: number; positive_pct: number|null; tested: number }
    labs?: { hemoglobin_median: number|null; hemoglobin_q1: number|null; hemoglobin_q3: number|null; creatinine_median: number|null; creatinine_q1: number|null; creatinine_q3: number|null; b2m_median: number|null; b2m_q1: number|null; b2m_q3: number|null }
  }
  incidence?: { quarter: string; diagnoses: number; treatment_starts: number }[]
  time_to_treatment?: { median_days: number|null; n: number; histogram: { label: string; count: number; lo: number; hi: number|null }[] }
  landmark_survival?: SurvivalLine & { landmark_months: number }
  disease_state?: {
    states: { key: string; label: string; count: number; pct: number }[]
    total: number
  }
  therapy_categories?: {
    first_line: { category: string; count: number; pct: number }[]
    second_line: { category: string; count: number; pct: number }[]
    later_line: { category: string; count: number; pct: number }[]
  }
  pod24?: {
    clock_start: string
    window_months: number
    landmark_months: number
    groups: { key: string; label: string; count: number; pct: number }[]
    os: SubgroupSurvivalLine[]
    os_p: number | null
    os_hr?: HazardRatioRow[]
    /** Kaplan-Meier estimate of progression by 24 months; count = POD24 events, low_n = too few events. */
    pod24_rate?: Rate
  }
  landmark_response?: {
    clock_start: string
    landmarks: {
      months: number; cr_count: number; evaluable: number; pct: number
      ci_low?: number | null; ci_high?: number | null; low_n?: boolean
    }[]
  }
  pathway_outcomes?: {
    min_n: number
    pathways: { label: string; n: number; os: SurvivalLine }[]
    os_p?: number | null
    os_hr?: HazardRatioRow[]
  }
  /** Filtered cohort vs. the rest of its disease population; absent when the cohort is the whole population. */
  survival_vs_rest?: {
    reference_label: string
    /**
     * Active filters defined after the survival clock starts. When non-empty the
     * comparison is withheld (it would be biased) and os / pfs / efs are null.
     */
    not_comparable?: string[]
    os:  HazardRatio | null
    pfs: HazardRatio | null
    efs: HazardRatio | null
  }
  transformation?: {
    evaluable: number
    unknown: number
    transformed_count: number
    transformed_pct: number
    transformed_rate?: Rate
    time_to_transformation: {
      n: number
      median_months: number | null
      histogram: { label: string; count: number; lo: number; hi: number | null }[]
    }
    outcome_distribution: { outcome: string; count: number; pct: number }[]
    os_post_transformation: SurvivalLine
  }
}

export interface ForestPlotRow {
  subgroup: string
  comparison: string
  reference: string
  n_comparison: number
  n_reference: number
  hr: number
  ci_low: number
  ci_high: number
  p_value: number
}

export interface SurvivalLine {
  /** KM step points; ci_lower / ci_upper are the 95% log-log Greenwood band. */
  curve: { time: number; survival: number; at_risk: number; ci_lower?: number; ci_upper?: number }[]
  n: number
  events?: number
  median: number | null
  /** 95% CI for the median (Brookmeyer-Crowley); null = not estimable. */
  median_ci_lower?: number | null
  median_ci_upper?: number | null
  /** Number at risk at each whole month; index = month. */
  at_risk_monthly?: number[]
  /** Fewer events than `min_events` — too thin to support conclusions. */
  low_events?: boolean
  min_events?: number
  /**
   * Distinct censoring times (0.1-month precision), for tick marks on the curve.
   * null = withheld: the curve has more than `max_censor_marks` of them, too
   * many to draw legibly. An empty list means nobody was censored.
   */
  censor_times?: number[] | null
  max_censor_marks?: number
  /**
   * Reverse Kaplan-Meier median follow-up in months; null = not estimable.
   * Sent only for curves on the overall-survival clock — on any other endpoint
   * censoring is not "last known alive" and the statistic would not be follow-up.
   */
  median_follow_up?: number | null
}

/**
 * RMST of the comparison arm minus the reference arm, both to the same `tau`:
 * the latest time at which each arm still has at least `min_at_risk` patients
 * at risk. The CI is null unless both arms have an estimable variance.
 */
export interface RMSTDifference {
  tau: number
  min_at_risk: number
  comparison: number
  reference: number
  difference: number
  ci_low: number | null
  ci_high: number | null
}

/** Two-group comparison: unadjusted Cox hazard ratio with 95% CI and log-rank p. */
export interface HazardRatio {
  hr: number
  ci_low: number
  ci_high: number
  p_value: number
  n_comparison: number
  events_comparison: number
  n_reference: number
  events_reference: number
  /** Either arm has fewer events than `min_events`. */
  low_events: boolean
  min_events: number
  /** null when either arm has too few patients to support a horizon. */
  rmst?: RMSTDifference | null
}

/**
 * A saved cohort tested against the primary cohort (the reference arm) in
 * compare mode. The test is withheld — os / pfs / efs all null — when the two
 * cohorts share patients, are different diseases, or either is selected on a
 * post-baseline filter; see `isTestable`.
 */
export interface CohortSurvivalComparison {
  /** Series key of the saved cohort: 'saved:<id>'. */
  key: string
  /** Patients who are in both cohorts. */
  overlap: number
  different_diseases: boolean
  /** Post-baseline filters on the primary cohort / on this saved cohort. */
  reference_post_baseline: string[]
  cohort_post_baseline: string[]
  os:  HazardRatio | null
  pfs: HazardRatio | null
  efs: HazardRatio | null
}

/** Saved-cohort survival tests for the current selection, by series key. */
export interface SurvivalTests {
  /** idle = nothing is being compared; loading also covers "not for the curves on screen". */
  status: 'idle' | 'loading' | 'error' | 'ready'
  byKey: Record<string, CohortSurvivalComparison>
}

export interface HazardRatioRow extends HazardRatio {
  comparison: string
  reference: string
}

export interface SubgroupSurvivalLine extends SurvivalLine {
  label: string
}

export interface SubgroupStratification {
  os:    SubgroupSurvivalLine[]
  pfs:   SubgroupSurvivalLine[]
  os_p?: number | null
  pfs_p?: number | null
  os_hr?: HazardRatioRow[]
  pfs_hr?: HazardRatioRow[]
  /**
   * What defines the split when that happens after treatment starts (SCT, MRD).
   * Non-empty means hazard ratios are withheld for immortal-time bias.
   */
  not_comparable?: string[]
}

/** One cohort plotted on the dashboard: the primary cohort or a saved comparison cohort. */
export interface CohortSeries {
  /** Stable identity: 'primary' or 'saved:<id>'. */
  key: string
  label: string
  color: string
  metrics: MetricsResponse | null
  loading: boolean
  /** Saved cohorts only: survival tests against the primary cohort, once loaded. */
  vsPrimary?: CohortSurvivalComparison | null
  /** Saved cohorts only: state of the survival-tests request. */
  testsStatus?: SurvivalTests['status']
}

export interface SwitchingRow {
  from_regimen: string
  n_switched: number
  switches: { to_regimen: string; n: number; pct: number }[]
}
