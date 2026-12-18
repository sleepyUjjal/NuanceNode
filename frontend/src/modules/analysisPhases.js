export const analysisPhases = [
  {
    label: "Claim Received",
    detail: "Packaging your request and gathering the context the analysis will run on.",
    activities: [
      "Normalizing the submitted claim text.",
      "Loading relevant prior-chat context.",
      "Issuing the live search query.",
    ],
  },
  {
    label: "Analyzing Evidence",
    detail: "One model pass covering facts, sources, and logic together.",
    activities: [
      "Extracting factual observations and contradictions.",
      "Grading source quality and coverage gaps.",
      "Testing the reasoning, assumptions, and fallacies.",
    ],
  },
  {
    label: "Belief Dynamics",
    detail: "Separate pass on why the claim persuades people despite the evidence.",
    activities: [
      "Mapping why the claim feels convincing.",
      "Identifying emotional and cognitive drivers.",
      "Noting what keeps the belief alive.",
    ],
  },
  {
    label: "Final Verdict",
    detail: "Independent final read of the evidence digest, with a confidence score.",
    activities: [
      "Weighing the collected evidence.",
      "Scoring confidence conservatively.",
      "Assembling the report and context tree.",
    ],
  },
];
