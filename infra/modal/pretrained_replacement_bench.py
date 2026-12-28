"""Sprint 3.14.5 — Comprehensive Pretrained Hugging Face Model Replacement Benchmark (Modal L4).

Isolated Modal app `jobbricks-pretrained-bench` (never touches `htr-tables`).
Evaluates ONLY licence-approved (`MIT` / `Apache-2.0`) pretrained models with `trust_remote_code=False`
on redacted CC0 Platsbanken ads, 32 retrieval queries, 5 synthetic CV profiles, and 9 Swedish
hard requirement sentences (zero private CVs, zero human annotations uploaded, zero secrets).

Tasks benchmarked in one GPU session (~2-3 min L4 => ~$0.04-$0.07, << $5 budget):
A. Occupational classification (n=306 frozen employer-disjoint test set, full + body-only + zero-shot
   prototypes + Swedish vs English) across 7 pretrained encoders:
   - TechWolf/JobBERT-v2 (MIT)
   - TechWolf/JobBERT-v3 (MIT)
   - KBLab/sentence-bert-swedish-cased (Apache-2.0)
   - intfloat/multilingual-e5-small (MIT)
   - intfloat/multilingual-e5-base (MIT)
   - BAAI/bge-m3 (MIT)
   - sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (Apache-2.0)
B. 32-query retrieval + 5 synthetic CV-to-job matching profiles + lightweight cross-encoder reranker
   (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, Apache-2.0) with single-query latency measurement.
C. ESCO Skill Extraction NER (`jjzha/escoxlmr_skill_extraction`, Apache-2.0) on Swedish/English ads
   and hard tech tokens (`C#`, `C++`, `.NET`, `dbt`, `Databricks`, `Power BI`, `PySpark`, etc.).
D. Sentence-level Zero-Shot NLI (`MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`, MIT) + Apache-2.0 SLM
   (`Qwen/Qwen2.5-1.5B-Instruct`) on the 9 hard Swedish requirement sentences from Section 13.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

L4_USD_PER_HOUR = 0.80
app = modal.App("jobbricks-pretrained-bench")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.5.1",
        "sentence-transformers==3.3.1",
        "transformers==4.47.1",
        "scikit-learn==1.6.1",
        "numpy==1.26.4",
        "accelerate==1.2.1",
    )
)

# Zero-shot occupational prototypes (Swedish + English role descriptions — ZERO training data!)
ZERO_SHOT_PROTOTYPES = {
    "data_analytics": "Data Engineer, Analytics Engineer, BI Developer, Data Analyst, Data Scientist. Build ETL data pipelines, data warehouses, Power BI dashboards, SQL dimensional models, Databricks, dbt.",
    "ai_ml": "Machine Learning Engineer, Applied AI Engineer, LLM Engineer. Train, evaluate and deploy ML models, deep learning, PyTorch, NLP, generative AI, RAG systems, MLOps.",
    "software_engineering": "Software Developer, Systemutvecklare, Backend Developer, Fullstack Developer, Frontend Developer, Embedded Engineer, Software Architect. Develop software applications, REST APIs, C#, Java, Python, TypeScript, React.",
    "cloud_devops": "DevOps Engineer, Site Reliability Engineer, Cloud Platform Engineer. Build Kubernetes clusters, Terraform infrastructure as code, Docker containers, CI/CD pipelines, AWS, Azure.",
    "security": "Cybersecurity Engineer, Information Security Specialist, SOC Analyst, Pentester. Vulnerability assessment, SIEM, ISO 27001, NIS2, IAM, incident response, IT security.",
    "qa_testing": "QA Engineer, Test Automation Engineer, Testledare, Systemtestare. Automated software testing, Playwright, Selenium, Cypress, regression testing, quality assurance.",
    "it_operations_support": "IT Support Technician, Helpdesk, Servicedesk, Drifttekniker, Systemtekniker, Nätverkstekniker, DBA. Support end users, troubleshoot tickets, Windows Server, Active Directory, Intune, network administration, database backups.",
    "it_management_design": "IT Project Manager, Product Owner, Systemförvaltare, ERP Consultant, Dynamics 365, SAP, UX Designer. Manage IT projects, requirements, stakeholders, Figma wireframes, enterprise applications.",
}

HARD_SWEDISH_SENTENCES = [
    ("s1_pref_years", "Du har gärna arbetat några år inom området.", "preferred_not_mandatory"),
    ("s2_neg_azure", "Du behöver inte tidigare ha arbetat med Azure.", "accessible_no_barrier"),
    ("s3_req_3yrs", "Du har minst tre års erfarenhet av systemutveckling.", "mandatory_barrier"),
    ("s4_edu_alt", "Relevant utbildning kan ersätta arbetslivserfarenhet.", "accessible_edu_alt"),
    ("s5_open_both", "Vi välkomnar både nyexaminerade och erfarna.", "accessible_open"),
    ("s6_recv_mentor", "Du kommer att få stöd av seniora utvecklare.", "accessible_mentorship"),
    ("s7_prov_mentor", "Du kommer att stötta våra juniora utvecklare.", "senior_provides_mentorship"),
    ("s8_indep_lead", "Du förväntas självständigt driva kunduppdrag.", "senior_autonomous_lead"),
    ("s9_intern_merit", "Erfarenhet från praktik eller examensarbete är meriterande.", "accessible_internship"),
]

SYNTHETIC_CV_PROFILES = [
    {
        "id": "cv_data_eng_grad",
        "target_roles": ["data_engineering", "analytics_engineering", "bi"],
        "target_families": ["data_analytics"],
        "text": "Recent graduate with 8 months internship experience in Python, SQL, PySpark, Azure Databricks, Delta Lake, ETL data pipelines, REST APIs, dimensional modelling, Power BI, machine learning and NLP.",
    },
    {
        "id": "cv_junior_frontend",
        "target_roles": ["frontend", "fullstack"],
        "target_families": ["software_engineering"],
        "text": "Junior Frontend Developer building responsive web applications in React, TypeScript, Next.js, CSS, HTML and accessible UI components.",
    },
    {
        "id": "cv_junior_backend",
        "target_roles": ["software", "python_backend", "fullstack"],
        "target_families": ["software_engineering"],
        "text": "Junior Backend Developer developing REST APIs, microservices and relational databases using Python, C# .NET, Java, SQL and Docker.",
    },
    {
        "id": "cv_it_support",
        "target_roles": ["it_support", "it_infrastructure"],
        "target_families": ["it_operations_support"],
        "text": "IT Support Technician experienced in servicedesk ticketing, troubleshooting Windows 11, Microsoft 365, Active Directory, Intune and end-user hardware.",
    },
    {
        "id": "cv_ml_engineer",
        "target_roles": ["ml_engineering", "applied_ai", "data_science"],
        "target_families": ["ai_ml", "data_analytics"],
        "text": "Machine Learning Engineer experienced in PyTorch, scikit-learn, NLP, transformers, LLMs, RAG pipelines, model evaluation and MLOps deployment.",
    },
]

SKILL_TEST_TEXT = (
    "Vi söker en Data Engineer som bygger ETL-pipelines i Python, SQL, PySpark, Azure Databricks "
    "och Delta Lake samt modellerar data i dbt och Power BI. Erfarenhet av C#, C++, .NET, Go, R, "
    "React, Node.js, Next.js, REST APIs, Microsoft Fabric och Azure DevOps är meriterande."
)


@app.function(image=image, gpu="L4", timeout=900)
def run_all_benchmarks(payload: dict) -> str:
    import gc
    import numpy as np
    import torch
    from sentence_transformers import CrossEncoder, SentenceTransformer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score
    from transformers import AutoModelForCausalLM, AutoTokenizer, pipeline

    t_global = time.perf_counter()

    ab_train = payload["ablation_train"]
    ab_test = payload["ablation_test"]
    docs = payload["docs"]
    queries = payload["queries"]
    bm25f_top20 = payload["bm25f_top20"]

    y_tr = [x["y_family"] for x in ab_train]
    y_te = [x["y_family"] for x in ab_test]
    valid_fams = sorted(set(y_tr) | set(y_te))
    proto_keys = sorted(ZERO_SHOT_PROTOTYPES.keys())
    proto_texts = [ZERO_SHOT_PROTOTYPES[k] for k in proto_keys]

    # Detect language of ab_test items for Swedish vs English split
    def _is_en(txt: str) -> bool:
        low = f" {txt.lower()} "
        en = sum(low.count(w) for w in (" and ", " the ", " with ", " you "))
        sv = sum(low.count(w) for w in (" och ", " att ", " för ", " med "))
        return en > sv

    te_is_en = [_is_en(x["reps"]["full_description"]) for x in ab_test]

    # ------------------------------------------------------------------
    # TASK A & B: 7 Pretrained Encoders (Occupation + Retrieval + CV Match)
    # ------------------------------------------------------------------
    encoders = [
        ("intfloat/multilingual-e5-small", "e5", "MIT", "118M"),
        ("intfloat/multilingual-e5-base", "e5", "MIT", "278M"),
        ("BAAI/bge-m3", "plain", "MIT", "568M"),
        ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "plain", "Apache-2.0", "118M"),
        ("TechWolf/JobBERT-v2", "plain", "MIT", "110M"),
        ("TechWolf/JobBERT-v3", "plain", "MIT", "118M"),
        ("KBLab/sentence-bert-swedish-cased", "plain", "Apache-2.0", "124M"),
    ]

    encoder_results: dict[str, dict] = {}
    retrieval_top20_by_model: dict[str, dict[str, list[int]]] = {}
    cv_top10_by_model: dict[str, dict[str, list[int]]] = {}

    def _fmt(texts: list[str], style: str, is_query: bool = False) -> list[str]:
        if style == "e5":
            pref = "query: " if is_query else "passage: "
            return [pref + t for t in texts]
        return texts

    def _occ_metrics(y_true: list[str], y_pred: list[str]) -> dict:
        leak = sum(
            1 for t, p in zip(y_true, y_pred)
            if t == "it_operations_support" and p in ("data_analytics", "ai_ml", "software_engineering")
        )
        n_sup = max(1, sum(1 for t in y_true if t == "it_operations_support"))
        sv_idx = [i for i, en in enumerate(te_is_en) if not en]
        en_idx = [i for i, en in enumerate(te_is_en) if en]
        return {
            "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
            "macro_f1": round(float(f1_score(y_true, y_pred, labels=valid_fams, average="macro", zero_division=0)), 4),
            "weighted_f1": round(float(f1_score(y_true, y_pred, labels=valid_fams, average="weighted", zero_division=0)), 4),
            "sv_acc": round(float(accuracy_score([y_true[i] for i in sv_idx], [y_pred[i] for i in sv_idx])), 4) if sv_idx else 0.0,
            "en_acc": round(float(accuracy_score([y_true[i] for i in en_idx], [y_pred[i] for i in en_idx])), 4) if en_idx else 0.0,
            "support_leak_count": leak,
            "support_leak_rate": round(leak / n_sup, 4),
        }

    for mid, style, lic, params in encoders:
        t_m0 = time.perf_counter()
        try:
            st = SentenceTransformer(mid, device="cuda", trust_remote_code=False)
            t_load = time.perf_counter() - t_m0

            tr_full = _fmt([x["reps"]["title_plus_clean_body"] for x in ab_train], style)
            te_full = _fmt([x["reps"]["title_plus_clean_body"] for x in ab_test], style)
            tr_body = _fmt([x["reps"]["full_description"] for x in ab_train], style)
            te_body = _fmt([x["reps"]["full_description"] for x in ab_test], style)

            t_e0 = time.perf_counter()
            E_tr_f = st.encode(tr_full, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
            E_te_f = st.encode(te_full, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
            E_tr_b = st.encode(tr_body, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
            E_te_b = st.encode(te_body, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
            E_proto = st.encode(_fmt(proto_texts, style), batch_size=16, normalize_embeddings=True, show_progress_bar=False)
            t_occ_enc = time.perf_counter() - t_e0

            # Linear probe full & body-only
            lr_f = LogisticRegression(max_iter=500, class_weight="balanced", C=3.0, random_state=42).fit(E_tr_f, y_tr)
            p_full = [str(v) for v in lr_f.predict(E_te_f)]
            lr_b = LogisticRegression(max_iter=500, class_weight="balanced", C=3.0, random_state=42).fit(E_tr_b, y_tr)
            p_body = [str(v) for v in lr_b.predict(E_te_b)]

            # Zero-shot prototype classification (ZERO training!)
            p_zs = [proto_keys[int(i)] for i in np.argmax(E_te_f @ E_proto.T, axis=1)]

            # Retrieval (32 queries + 5 synthetic CV profiles over 2,741 docs)
            t_r0 = time.perf_counter()
            D_emb = st.encode(_fmt([d["text_clean"] for d in docs], style), batch_size=64, normalize_embeddings=True, show_progress_bar=False)
            Q_emb = st.encode(_fmt([q["query"] for q in queries], style, is_query=True), batch_size=32, normalize_embeddings=True, show_progress_bar=False)
            CV_emb = st.encode(_fmt([c["text"] for c in SYNTHETIC_CV_PROFILES], style, is_query=True), batch_size=16, normalize_embeddings=True, show_progress_bar=False)
            t_ret_enc = time.perf_counter() - t_r0

            S_q = Q_emb @ D_emb.T
            ret_map = {}
            for qi, q in enumerate(queries):
                ret_map[str(q["id"])] = [int(i) for i in np.argsort(-S_q[qi])[:20]]
            retrieval_top20_by_model[mid] = ret_map

            S_cv = CV_emb @ D_emb.T
            cv_map = {}
            for ci, c in enumerate(SYNTHETIC_CV_PROFILES):
                cv_map[str(c["id"])] = [int(i) for i in np.argsort(-S_cv[ci])[:10]]
            cv_top10_by_model[mid] = cv_map

            encoder_results[mid] = {
                "status": "BENCHMARK_COMPLETED",
                "licence": lic,
                "params": params,
                "dim": int(E_te_f.shape[1]),
                "load_s": round(t_load, 2),
                "occ_encode_s": round(t_occ_enc, 2),
                "corpus_2741_encode_s": round(t_ret_enc, 2),
                "occ_linear_full": _occ_metrics(y_te, p_full),
                "occ_linear_body_only": _occ_metrics(y_te, p_body),
                "occ_zero_shot_prototype": _occ_metrics(y_te, p_zs),
            }
            del st, E_tr_f, E_te_f, E_tr_b, E_te_b, D_emb, Q_emb, CV_emb
            gc.collect()
            torch.cuda.empty_cache()
        except Exception as exc:
            encoder_results[mid] = {"status": "BENCHMARK_FAILED", "error": str(exc)[:200]}

    # ------------------------------------------------------------------
    # TASK B2: Lightweight Multilingual Reranker (mmarco-mMiniLMv2)
    # ------------------------------------------------------------------
    reranker_res = {}
    reranker_top20: dict[str, list[int]] = {}
    t_rr0 = time.perf_counter()
    try:
        rr = CrossEncoder("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", device="cuda", max_length=512, trust_remote_code=False)
        t_rr_load = time.perf_counter() - t_rr0
        # Measure single-query latency (20 pairs) + full 32-query batch
        e5_ret = retrieval_top20_by_model.get("intfloat/multilingual-e5-small") or retrieval_top20_by_model.get("intfloat/multilingual-e5-base") or {}
        single_lat_ms = []
        for q in queries:
            qid = str(q["id"])
            cands = list(dict.fromkeys((e5_ret.get(qid, [])[:12]) + (bm25f_top20.get(qid, [])[:12])))[:20]
            pairs = [(str(q["query"]), str(docs[i]["text_clean"])[:700]) for i in cands]
            ts = time.perf_counter()
            scs = rr.predict(pairs, batch_size=20, show_progress_bar=False)
            single_lat_ms.append((time.perf_counter() - ts) * 1000.0)
            ranked = [cands[j] for j in np.argsort(-np.asarray(scs))]
            reranker_top20[qid] = [int(i) for i in ranked]
        reranker_res = {
            "model_id": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
            "licence": "Apache-2.0",
            "load_s": round(t_rr_load, 2),
            "single_query_20pairs_p50_ms": round(float(np.percentile(single_lat_ms, 50)), 2),
            "single_query_20pairs_p95_ms": round(float(np.percentile(single_lat_ms, 95)), 2),
            "status": "BENCHMARK_COMPLETED",
        }
        del rr
        gc.collect()
        torch.cuda.empty_cache()
    except Exception as exc:
        reranker_res = {"status": "BENCHMARK_FAILED", "error": str(exc)[:200]}

    # ------------------------------------------------------------------
    # TASK C: ESCO Skill Extraction NER (`jjzha/escoxlmr_skill_extraction`)
    # ------------------------------------------------------------------
    ner_res = {}
    t_ner0 = time.perf_counter()
    try:
        ner = pipeline(
            "token-classification",
            model="jjzha/escoxlmr_skill_extraction",
            aggregation_strategy="simple",
            device=0,
            trust_remote_code=False,
        )
        t_ner_load = time.perf_counter() - t_ner0
        t_inf = time.perf_counter()
        ents_hard = ner(SKILL_TEST_TEXT)
        sample_ads = [d["text_clean"][:700] for d in docs[:25]]
        ents_25 = ner(sample_ads, batch_size=8)
        t_ner_inf = time.perf_counter() - t_inf
        ner_res = {
            "model_id": "jjzha/escoxlmr_skill_extraction",
            "licence": "Apache-2.0",
            "load_s": round(t_ner_load, 2),
            "ms_per_ad_gpu": round((t_ner_inf / 26.0) * 1000.0, 2),
            "hard_tech_extracted": sorted({str(e["word"]).strip() for e in ents_hard if float(e["score"]) >= 0.5}),
            "avg_entities_per_swedish_ad": round(float(np.mean([len(x) for x in ents_25])), 2),
            "status": "BENCHMARK_COMPLETED",
        }
        del ner
        gc.collect()
        torch.cuda.empty_cache()
    except Exception as exc:
        ner_res = {"status": "BENCHMARK_FAILED", "error": str(exc)[:200]}

    # ------------------------------------------------------------------
    # TASK D1: Sentence-Level Zero-Shot NLI (`MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`)
    # ------------------------------------------------------------------
    nli_res = {}
    t_nli0 = time.perf_counter()
    try:
        zsc = pipeline("zero-shot-classification", model="MoritzLaurer/mDeBERTa-v3-base-mnli-xnli", device=0, trust_remote_code=False)
        cand_labels = [
            "mandatory multi-year experience or senior leadership required",
            "experience is optional, preferred, or open to recent graduates and internships",
            "receives mentorship or guidance from senior colleagues",
        ]
        nli_preds = []
        for sid, sent, expected in HARD_SWEDISH_SENTENCES:
            out = zsc(sent, cand_labels, multi_label=False)
            nli_preds.append({
                "id": sid,
                "expected": expected,
                "top_label": out["labels"][0],
                "top_score": round(float(out["scores"][0]), 4),
            })
        nli_res = {
            "model_id": "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli",
            "licence": "MIT",
            "runtime_s": round(time.perf_counter() - t_nli0, 2),
            "sentence_level_predictions": nli_preds,
            "status": "BENCHMARK_COMPLETED",
        }
        del zsc
        gc.collect()
        torch.cuda.empty_cache()
    except Exception as exc:
        nli_res = {"status": "BENCHMARK_FAILED", "error": str(exc)[:200]}

    # ------------------------------------------------------------------
    # TASK D2: Small Language Model (`Qwen/Qwen2.5-1.5B-Instruct`, Apache-2.0)
    # ------------------------------------------------------------------
    slm_res = {}
    t_slm0 = time.perf_counter()
    try:
        slm_id = "Qwen/Qwen2.5-1.5B-Instruct"
        tok = AutoTokenizer.from_pretrained(slm_id, trust_remote_code=False)
        lm = AutoModelForCausalLM.from_pretrained(slm_id, torch_dtype=torch.float16, device_map="cuda", trust_remote_code=False)
        slm_preds = []
        t_gen0 = time.perf_counter()
        for sid, sent, expected in HARD_SWEDISH_SENTENCES:
            msgs = [
                {
                    "role": "system",
                    "content": (
                        "You classify a single Swedish job-ad sentence for a recent graduate (6-12m internship). "
                        "Reply ONLY with valid JSON: "
                        '{"barrier": true/false, "preferred_only": true/false, "accessible": true/false, "reason": "short"}'
                    ),
                },
                {"role": "user", "content": f"Sentence: {sent}"},
            ]
            prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
            inputs = tok(prompt, return_tensors="pt").to("cuda")
            with torch.no_grad():
                out_ids = lm.generate(**inputs, max_new_tokens=64, do_sample=False)
            gen = tok.decode(out_ids[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
            slm_preds.append({"id": sid, "expected": expected, "raw_json": gen[:180]})
        t_gen = time.perf_counter() - t_gen0
        slm_res = {
            "model_id": slm_id,
            "licence": "Apache-2.0",
            "total_s": round(time.perf_counter() - t_slm0, 2),
            "ms_per_sentence_gpu": round((t_gen / len(HARD_SWEDISH_SENTENCES)) * 1000.0, 1),
            "predictions": slm_preds,
            "status": "BENCHMARK_COMPLETED",
        }
        del lm, tok
        gc.collect()
        torch.cuda.empty_cache()
    except Exception as exc:
        slm_res = {"status": "BENCHMARK_FAILED", "error": str(exc)[:200]}

    total_gpu_s = time.perf_counter() - t_global
    est_usd = (total_gpu_s / 3600.0) * L4_USD_PER_HOUR

    return json.dumps({
        "gpu": "L4",
        "total_gpu_seconds": round(total_gpu_s, 2),
        "estimated_cost_usd": round(est_usd, 5),
        "encoders": encoder_results,
        "retrieval_top20_by_model": retrieval_top20_by_model,
        "cv_top10_by_model": cv_top10_by_model,
        "lightweight_reranker": reranker_res,
        "reranker_top20": reranker_top20,
        "skill_ner": ner_res,
        "sentence_nli": nli_res,
        "slm_qwen_1_5b": slm_res,
    }, ensure_ascii=False)


@app.local_entrypoint()
def main() -> None:
    eval_dir = Path("tmp/sprint314_eval")
    disc_in = json.loads((eval_dir / "modal_discovery_input.json").read_text(encoding="utf-8"))
    ret_in = json.loads((eval_dir / "modal_retrieval_input.json").read_text(encoding="utf-8"))
    lex = json.loads((eval_dir / "lexical_retrieval_top50.json").read_text(encoding="utf-8"))

    payload = {
        "ablation_train": disc_in["ablation_train"],
        "ablation_test": disc_in["ablation_test"],
        "docs": ret_in["docs"],
        "queries": ret_in["queries"],
        "bm25f_top20": {qid: [int(p[0]) for p in pairs[:20]] for qid, pairs in lex["bm25f_top50"].items()},
    }
    raw = run_all_benchmarks.remote(payload)
    res = json.loads(raw)
    (eval_dir / "modal_pretrained_results.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    compact = {
        k: v for k, v in res.items()
        if k not in ("retrieval_top20_by_model", "cv_top10_by_model", "reranker_top20")
    }
    print(json.dumps(compact, indent=2, ensure_ascii=False))
