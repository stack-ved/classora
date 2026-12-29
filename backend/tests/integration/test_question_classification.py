"""Comprehensive regression test suite for intelligent question understanding & classification.

Covers all 12 required examination-paper scenarios:
1. Instructions & exam rules followed by actual questions (including math symbols in instructions).
2. Questions without question marks and unnumbered mathematical questions.
3. Multiple-choice questions (keeping options attached as one question).
4. Mathematical equations and symbolic expressions.
5. Word problems.
6. Questions with subparts (a), (b), and (c) linked to their parent question.
7. Questions spanning multiple pages + repeated headers/footers.
8. Section headings and marks allocations.
9. Scanned pages with OCR output and imperfections.
10. Tables, diagrams, and mathematical figures context.
11. Worked examples mixed with actual questions.
12. Documents containing ONLY instructions/examination rules -> ZERO actual questions.
13. Gemini semantic classifier integration, post-validation safety guard, and fallback.
"""

from io import BytesIO
import json

import httpx
from PIL import Image, ImageDraw
import pymupdf

from app.document_processing import (
    DocumentBlockClassification,
    PDFQuestionExtractionStatus,
    QuestionConfidenceTier,
    extract_questions_from_pdf,
)
from app.integrations.ocr import (
    MockOCRProvider,
    OCRBlockType,
    OCRPageResult,
    OCRTextBlock,
)
from app.integrations.ocr.gemini_question_classifier import GeminiQuestionClassifier


def _make_text_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page(width=595, height=842)
        page.insert_text((48, 56), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_pdf() -> bytes:
    img = Image.new("RGB", (400, 200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 390, 190], outline=(0, 0, 0), width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_image(page.rect, stream=buf.getvalue())
    data = doc.tobytes()
    doc.close()
    return data


def test_instructions_only_document_produces_zero_questions() -> None:
    """Scenario 12: Document containing only exam rules/instructions MUST return 0 questions."""
    pdf = _make_text_pdf(
        [
            "\n".join(
                [
                    "ST. XAVIER'S HIGH SCHOOL",
                    "Annual Examination 2026",
                    "Subject: Mathematics",
                    "Time Allowed: 3 Hours",
                    "Maximum Marks: 80",
                    "General Instructions:",
                    "1. All questions are compulsory.",
                    "2. Attempt any five questions from Section B.",
                    "3. Use of calculators is not permitted.",
                    "4. Take pi = 22/7 unless stated otherwise.",
                    "5. Show all necessary steps clearly.",
                    "6. Figures are not drawn to scale.",
                    "Page 1 of 1",
                ]
            )
        ]
    )
    res = extract_questions_from_pdf(pdf, filename="instructions_only.pdf")
    assert res.status == PDFQuestionExtractionStatus.NEEDS_MANUAL_ENTRY
    assert res.questions == []
    assert res.manual_fallback_required is True
    assert res.document_context.filtered_non_question_count >= 10
    assert len(res.document_context.exam_rules) >= 3
    assert len(res.document_context.instructions) >= 2


def test_realistic_exam_paper_filters_non_questions_and_extracts_all_question_types() -> None:
    """Scenarios 1, 2, 3, 4, 5, 6, 8, 10, 11 in one realistic examination paper."""
    page1 = "\n".join(
        [
            "CBSE Class 8 Mathematics Sample Paper",
            "Time Allowed: 2 Hours",
            "Maximum Marks: 40",
            "General Instructions:",
            "1. All questions are compulsory.",
            "2. Attempt any five questions.",
            "3. Take pi = 22/7 unless stated otherwise.",
            "Section A: Short Answer Questions (3 marks each)",
            "Example 1: Solve x + 3 = 7.",
            "Solution: x = 7 - 3 = 4.",
            "1. Solve the following equation: 2x + 5 = 15.",
            "2. Choose the correct value of x if 3x - 6 = 9:",
            "(A) 3",
            "(B) 5",
            "(C) 6",
            "(D) 9",
            "3. A train travels 120 km at a uniform speed. Find the speed if the journey takes 2 hours. (4 marks)",
            "Figure 1: Distance-time graph of the train.",
            "| Time (h) | 0 | 1 | 2 |",
            "4. Consider the polynomial x^2 - 9 (6 marks)",
            "(a) Factorize x^2 - 9.",
            "(b) Find its value when x = 5.",
            "(c) Verify your answer by substitution.",
            "Page 1 of 1",
            "P.T.O.",
        ]
    )
    pdf = _make_text_pdf([page1])
    res = extract_questions_from_pdf(pdf, filename="realistic_exam.pdf")

    assert len(res.questions) == 4
    prompts = [q.prompt for q in res.questions]

    # Verify genuine questions extracted (including without '?')
    assert "2x + 5 = 15" in prompts[0]
    assert res.questions[0].suggested_marks == 3.0  # inherited from Section A (3 marks each)
    assert res.questions[0].section_heading == "Section A: Short Answer Questions (3 marks each)"

    # Verify MCQ options stayed attached to Q2 (not split into 4 separate questions!)
    assert "(A) 3" in prompts[1] and "(D) 9" in prompts[1]

    # Verify word problem extracted with explicit 4 marks
    assert "train travels 120 km" in prompts[2]
    assert res.questions[2].suggested_marks == 4.0

    # Verify subparts (a), (b), (c) linked to Q4
    assert len(res.questions[3].subquestions) == 3
    assert "(a) Factorize x^2 - 9." in prompts[3]
    assert "(c) Verify your answer by substitution." in prompts[3]
    assert res.questions[3].suggested_marks == 6.0

    # Verify zero false positives from instructions, rules, headings, examples, figures, or page numbers
    joined_prompts = "\n".join(prompts).lower()
    for forbidden in (
        "all questions are compulsory",
        "attempt any five",
        "take pi = 22/7",
        "example 1",
        "section a",
        "maximum marks",
        "page 1 of 1",
        "p.t.o.",
        "figure 1",
    ):
        assert forbidden not in joined_prompts

    # Verify preserved document context
    assert len(res.document_context.exam_rules) >= 2
    assert len(res.document_context.examples) == 1
    assert len(res.document_context.section_headings) == 1
    assert len(res.document_context.diagrams_or_tables) >= 2


def test_unnumbered_questions_and_multipage_continuation_with_repeated_headers() -> None:
    """Scenarios 2 & 7: Unnumbered math question + question continuing across pages + repeated headers."""
    page1 = "\n".join(
        [
            "NYAYAMATH MODEL ACADEMY - GRADE 9",
            "Solve the following equation: 4x - 8 = 12.",
            "1. A rectangular garden has length 2x + 3 meters and width x meters.",
            "Page 1",
        ]
    )
    page2 = "\n".join(
        [
            "NYAYAMATH MODEL ACADEMY - GRADE 9",
            "Find the perimeter of the garden when x = 5. (5 marks)",
            "Page 2",
        ]
    )
    pdf = _make_text_pdf([page1, page2])
    res = extract_questions_from_pdf(pdf, filename="multipage_continuation.pdf")

    # Expect 2 questions: the unnumbered equation + the multi-page garden word problem
    assert len(res.questions) == 2
    assert "4x - 8 = 12" in res.questions[0].prompt
    assert "rectangular garden" in res.questions[1].prompt
    assert "Find the perimeter" in res.questions[1].prompt
    assert res.questions[1].source_page_number == 1
    assert 2 in res.questions[1].continuation_pages
    assert res.questions[1].suggested_marks == 5.0
    # Repeated header must be filtered out of questions
    assert "NYAYAMATH MODEL ACADEMY" not in "\n".join(q.prompt for q in res.questions)


def test_scanned_ocr_paper_filters_rules_and_flags_teacher_review() -> None:
    """Scenario 9: Scanned page via OCR containing exam rules + noisy math questions."""
    scanned = _make_scanned_pdf()
    mock_ocr = MockOCRProvider(
        canned_pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text=(
                    "General Instructions:\n"
                    "All questions are compulsory.\n"
                    "Q1. Solve 5x + 10 = 35 (4 marks)\n"
                    "Q2. Simplify 2x + 3x - x\n"
                    "Page 1"
                ),
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="All questions are compulsory.",
                        block_type=OCRBlockType.TEXT,
                        confidence=0.95,
                    ),
                    OCRTextBlock(
                        reading_order=1,
                        text="Q1. Solve 5x + 10 = 35 (4 marks)",
                        block_type=OCRBlockType.EQUATION,
                        confidence=0.88,
                    ),
                ],
                confidence=0.89,
            )
        ]
    )
    res = extract_questions_from_pdf(scanned, filename="scanned_exam.pdf", ocr_provider=mock_ocr)
    assert res.used_ocr_pages == [1]
    assert len(res.questions) == 2
    assert all(q.extraction_source == "ocr" for q in res.questions)
    assert all(q.requires_teacher_review is True for q in res.questions)
    assert all("compulsory" not in q.prompt.lower() for q in res.questions)


def test_gemini_semantic_classifier_validation_safety_guard_and_fallback() -> None:
    """Verify Gemini JSON parsing, anti-false-positive safety guard, and clean fallback on error."""
    # Mock Gemini response where Gemini classifies most blocks accurately,
    # PLUS intentionally misclassifies "All questions are compulsory." as QUESTION to test our safety guard!
    gemini_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "blocks": [
                                        {
                                            "block_id": "b1",
                                            "original_text": "All questions are compulsory.",
                                            "page_number": 1,
                                            "classification": "QUESTION",
                                            "confidence_score": 0.90,
                                            "reason": "Simulated LLM false positive.",
                                            "requires_teacher_review": False,
                                        },
                                        {
                                            "block_id": "b2",
                                            "original_text": "Section A: Algebra",
                                            "page_number": 1,
                                            "classification": "SECTION_HEADING",
                                            "confidence_score": 0.96,
                                            "reason": "Section header.",
                                            "requires_teacher_review": False,
                                        },
                                        {
                                            "block_id": "b3",
                                            "original_text": "1. Solve 2x + 5 = 15. (4 marks)",
                                            "page_number": 1,
                                            "classification": "QUESTION",
                                            "confidence_score": 0.95,
                                            "reason": "Direct linear equation problem.",
                                            "question_label": "Q1",
                                            "associated_marks": 4.0,
                                            "mathematical_content": ["2x + 5 = 15"],
                                            "requires_teacher_review": False,
                                        },
                                        {
                                            "block_id": "b4",
                                            "original_text": "2. Evaluate the blurred expression ???",
                                            "page_number": 1,
                                            "classification": "QUESTION",
                                            "confidence_score": 0.48,
                                            "reason": "Expression partially unreadable.",
                                            "question_label": "Q2",
                                            "requires_teacher_review": True,
                                        },
                                    ],
                                    "warnings": [],
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=gemini_payload))
    classifier = GeminiQuestionClassifier(
        api_key="test-fake-key",
        model="gemini-3.1-flash-lite",
        http_client=httpx.Client(transport=transport),
    )

    pdf = _make_text_pdf(
        [
            "All questions are compulsory.\nSection A: Algebra\n1. Solve 2x + 5 = 15. (4 marks)\n2. Evaluate the blurred expression ???"
        ]
    )
    res = extract_questions_from_pdf(
        pdf, filename="gemini_test.pdf", question_classifier=classifier
    )
    assert res.classifier_used == "gemini_semantic"
    # Safety guard MUST have blocked "All questions are compulsory." from becoming a question!
    assert len(res.questions) == 2
    assert res.questions[0].confidence_tier == QuestionConfidenceTier.HIGH
    assert res.questions[0].suggested_marks == 4.0
    assert res.questions[1].confidence_tier == QuestionConfidenceTier.LOW
    assert res.questions[1].requires_teacher_review is True
    assert any(
        b.classification == DocumentBlockClassification.EXAM_RULE
        and "compulsory" in b.original_text.lower()
        for b in res.classified_blocks
    )

    # Fallback when Gemini returns HTTP 503
    failing_transport = httpx.MockTransport(lambda req: httpx.Response(503, text="unavailable"))
    failing_classifier = GeminiQuestionClassifier(
        api_key="test-fake-key",
        http_client=httpx.Client(transport=failing_transport),
    )
    res_fb = extract_questions_from_pdf(
        pdf, filename="gemini_fallback.pdf", question_classifier=failing_classifier
    )
    assert res_fb.classifier_used == "conservative_fallback"
    assert len(res_fb.questions) == 2
    assert any("conservative rule-based" in w.lower() for w in res_fb.warnings)
