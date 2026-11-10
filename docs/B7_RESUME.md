# Resume interview and privacy

`POST /resume/extract` uses pdfplumber locally with a 5 MiB upload limit, PDF MIME/header validation, at most 15 pages and at most 30,000 extracted characters. The uploaded PDF is closed/discarded, not saved. Invalid, encrypted/unreadable, scanned/no-text and oversized documents get actionable errors; OCR is not claimed. Extracted text is editable before preparation.

`POST /resume/prepare` accepts resume text, job description, `save=false` and `allow_llm=false` by default. A typed `RESUME_MATCHER=module:match` adapter calls Member A's `(resume_text, jd_text)` when available and validates scores and exact supporting resume lines. Missing/invalid matchers use labelled keyword matching. Keyword coverage is separately labelled a proxy; the trained match score remains null. This is not Member A's relevance model.

Five local questions quote actual supplied resume excerpts and probe missing skills. LLM tailoring is opt-in and uses B6's bounded server-only wrapper; invalid or ungrounded output falls back locally. The five-question plan runs through the existing microphone, upload and feedback session flow. The normal three-question Focus flow is unchanged for non-resume sessions.

Full resume/job text is stored only when the explicit save checkbox is selected. Otherwise it stays in request/tab memory. As disclosed on the Resume page, submitted answers and their asked question text are persisted as practice feedback; quoted excerpts in questions may therefore appear in that feedback. No full PDF or full resume is implicitly retained. B11 should add user-data deletion, retention controls and stronger production identity/authentication before deployment.

Verified with a real text PDF fixture, blank/scanned and malformed PDFs, type/page/size limits, matcher schema/evidence checks, no-save/save database assertions and a browser resume-to-five-question flow. Member A's actual matcher and a live LLM provider are not available and were not claimed as verified.
