"""Experimental shadow profile-matching evaluator for `TechWolf/JobBERT-v3` vs `E5-small` vs Stack Match.

Strictly shadow-only (Section 17). Never uploads private CVs or personal profiles to external
infrastructure. Uses synthetic multi-occupation candidate profiles and preserves deterministic
hard filters (mandatory experience, location, qualifications) independently of semantic similarity.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from helpers.model_registry import assert_model_allowed

JOBBERT_MODEL_ID = "TechWolf/JobBERT-v3"


@dataclass(frozen=True)
class SyntheticCandidateProfile:
    profile_id: str
    target_family: str
    desired_roles: tuple[str, ...]
    skills: tuple[str, ...]
    responsibilities: str
    education: str
    max_years_experience: int
    preferred_city: str = "Stockholm"

    def to_embedding_text(self) -> str:
        return (
            f"Roles: {', '.join(self.desired_roles)}. "
            f"Skills: {', '.join(self.skills)}. "
            f"Responsibilities: {self.responsibilities} "
            f"Education: {self.education}."
        )


SYNTHETIC_PROFILES_12: tuple[SyntheticCandidateProfile, ...] = (
    SyntheticCandidateProfile(
        "p01_data_eng",
        "data_analytics",
        ("Data Engineer", "Analytics Engineer"),
        ("Python", "SQL", "Azure Databricks", "Delta Lake", "dbt"),
        "Build ETL pipelines, medallion warehouse models and automated data quality checks.",
        "BSc Data Engineering",
        1,
    ),
    SyntheticCandidateProfile(
        "p02_bi_analyst",
        "data_analytics",
        ("BI Developer", "Data Analyst"),
        ("Power BI", "SQL", "DAX", "Python", "Excel"),
        "Build executive dashboards, KPI reporting and customer segmentation analyses.",
        "BSc Business Analytics",
        1,
    ),
    SyntheticCandidateProfile(
        "p03_backend_dotnet",
        "software_engineering",
        ("Backend Developer", ".NET Developer"),
        ("C#", ".NET", "SQL", "Azure", "REST API"),
        "Develop scalable backend microservices, APIs and database integrations.",
        "BSc Computer Science",
        2,
    ),
    SyntheticCandidateProfile(
        "p04_frontend_react",
        "software_engineering",
        ("Frontend Developer", "Web Developer"),
        ("TypeScript", "React", "CSS", "HTML", "Next.js"),
        "Build accessible responsive web interfaces and design-system components.",
        "Higher Vocational Frontend",
        1,
    ),
    SyntheticCandidateProfile(
        "p05_ml_nlp",
        "ai_ml",
        ("Machine Learning Engineer", "NLP Engineer"),
        ("Python", "PyTorch", "Transformers", "SQL", "Docker"),
        "Train, evaluate and deploy language models and retrieval pipelines.",
        "MSc Machine Learning",
        2,
    ),
    SyntheticCandidateProfile(
        "p06_devops_cloud",
        "cloud_devops",
        ("DevOps Engineer", "Platform Engineer"),
        ("Kubernetes", "Terraform", "Docker", "Azure", "Linux", "CI/CD"),
        "Automate cloud infrastructure, container orchestration and observability.",
        "BSc Systems Engineering",
        2,
    ),
    SyntheticCandidateProfile(
        "p07_embedded_cpp",
        "software_engineering",
        ("Embedded Software Engineer", "Firmware Developer"),
        ("C", "C++", "Linux", "RTOS", "Git"),
        "Develop low-level real-time firmware and embedded control systems.",
        "MSc Electrical Engineering",
        2,
    ),
    SyntheticCandidateProfile(
        "p08_security",
        "security",
        ("Cybersecurity Analyst", "Security Engineer"),
        ("SIEM", "IAM", "Azure", "Linux", "Python"),
        "Monitor security alerts, conduct vulnerability assessments and harden cloud IAM.",
        "BSc Information Security",
        2,
    ),
    SyntheticCandidateProfile(
        "p09_qa_test",
        "qa_testing",
        ("QA Automation Engineer", "Test Engineer"),
        ("Playwright", "Python", "TypeScript", "CI/CD", "SQL"),
        "Design automated end-to-end test suites and verify release quality.",
        "Higher Vocational QA",
        1,
    ),
    SyntheticCandidateProfile(
        "p10_it_support",
        "it_operations_support",
        ("IT Support Technician", "Service Desk Engineer"),
        ("Windows", "Active Directory", "Microsoft 365", "Intune", "ITIL"),
        "Resolve first-line user incidents, manage laptops and administer M365 accounts.",
        "IT Support Diploma",
        1,
    ),
    SyntheticCandidateProfile(
        "p11_fullstack_node",
        "software_engineering",
        ("Fullstack Developer", "JavaScript Developer"),
        ("Node.js", "TypeScript", "React", "PostgreSQL", "Docker"),
        "Build end-to-end web features across Node.js APIs and React frontends.",
        "BSc Software Engineering",
        2,
    ),
    SyntheticCandidateProfile(
        "p12_data_scientist",
        "ai_ml",
        ("Data Scientist", "Applied Statistician"),
        ("Python", "R", "SQL", "scikit-learn", "Statistics"),
        "Perform statistical modelling, A/B experimentation and forecasting.",
        "MSc Statistics",
        1,
    ),
)


def evaluate_profile_matcher(
    profile_vectors: np.ndarray,
    job_vectors: np.ndarray,
    job_families: Sequence[str],
    profiles: Sequence[SyntheticCandidateProfile] = SYNTHETIC_PROFILES_12,
    k: int = 10,
) -> dict[str, object]:
    """Compute Family P@K and MRR for any L2-normalized profile & job embedding matrices."""
    assert_model_allowed(JOBBERT_MODEL_ID)
    P = np.asarray(profile_vectors, dtype=np.float32)
    J = np.asarray(job_vectors, dtype=np.float32)
    sims = P @ J.T
    fams = list(job_families)
    per_profile = []
    for i, prof in enumerate(profiles):
        order = np.argsort(-sims[i])[:k]
        hits = [1 if fams[int(idx)] == prof.target_family else 0 for idx in order]
        p_at_k = sum(hits) / max(1, len(hits))
        mrr = next((1.0 / (r + 1) for r, h in enumerate(hits) if h == 1), 0.0)
        per_profile.append(
            {
                "profile_id": prof.profile_id,
                "target_family": prof.target_family,
                "family_p_at_k": round(p_at_k, 4),
                "mrr": round(mrr, 4),
            }
        )
    return {
        "k": k,
        "profile_count": len(profiles),
        "mean_family_p_at_k": round(float(np.mean([r["family_p_at_k"] for r in per_profile])), 4),
        "mean_mrr": round(float(np.mean([r["mrr"] for r in per_profile])), 4),
        "per_profile": per_profile,
    }
