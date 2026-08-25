from types import SimpleNamespace

from django.test import SimpleTestCase

from .text_processing import build_answer, rank_chunks


class RetrievalTests(SimpleTestCase):
    def test_unrelated_question_is_refused(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content=(
                    "The form is automatically generated from the Question model. "
                    "Run python manage.py migrate to apply migrations to the database."
                ),
            )
        ]

        ranked = rank_chunks("What's up?", chunks)
        result = build_answer("What's up?", ranked)

        self.assertEqual(ranked, [])
        self.assertEqual(result["confidence"], 0)
        self.assertIn("could not find", result["answer"].lower())

    def test_answer_returns_only_most_relevant_sentence(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content=(
                    "Users can upload txt, pdf, and docx files for document question answering. "
                    "JWT refresh tokens stay valid for seven days."
                ),
            )
        ]

        ranked = rank_chunks("Which files can users upload?", chunks)
        result = build_answer("Which files can users upload?", ranked)

        self.assertEqual(
            result["answer"],
            "Users can upload txt, pdf, and docx files for document question answering.",
        )
        self.assertNotIn("JWT refresh tokens", result["answer"])

    def test_definition_question_does_not_return_document_question(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content=(
                    "What are the types of LLM? "
                    "LLM stands for Large Language Model, a model trained on large amounts of text to understand and generate language."
                ),
            )
        ]

        ranked = rank_chunks("what is LLM?", chunks)
        result = build_answer("what is LLM?", ranked)

        self.assertEqual(
            result["answer"],
            "LLM stands for Large Language Model, a model trained on large amounts of text to understand and generate language.",
        )
        self.assertNotIn("What are the types", result["answer"])

    def test_acronym_question_matches_expanded_definition(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content=(
                    "Large Language Models are neural network models trained on text data. "
                    "They can answer questions and generate text."
                ),
            )
        ]

        ranked = rank_chunks("what is LLM?", chunks)
        result = build_answer("what is LLM?", ranked)

        self.assertEqual(
            result["answer"],
            "Large Language Models are neural network models trained on text data.",
        )

    def test_matching_document_question_returns_following_exact_answer(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content=(
                    "What is RAG? "
                    "RAG is a retrieval augmented generation pattern that uses retrieved context before answering. "
                    "What are embeddings? Embeddings are numeric representations of text."
                ),
            )
        ]

        ranked = rank_chunks("What is RAG?", chunks)
        result = build_answer("What is RAG?", ranked)

        self.assertEqual(
            result["answer"],
            "RAG is a retrieval augmented generation pattern that uses retrieved context before answering.",
        )

    def test_matching_document_question_returns_full_answer_until_next_question(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content=(
                    "1. What is LLM? "
                    "A large language model (LLM) is a language model trained with self-supervised machine learning. "
                    "It is trained on a vast amount of text for natural language processing tasks. "
                    "It can recognize and generate text. "
                    "2. What are the types of LLM? Base LLM predicts the next word."
                ),
            )
        ]

        ranked = rank_chunks("what is llm", chunks)
        result = build_answer("what is llm", ranked)

        self.assertEqual(
            result["answer"],
            (
                "A large language model (LLM) is a language model trained with self-supervised machine learning. "
                "It is trained on a vast amount of text for natural language processing tasks. "
                "It can recognize and generate text."
            ),
        )
        self.assertNotIn("What are the types", result["answer"])

    def test_contact_question_matches_phone_only(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content="Santhosh L. +91 9087103284 | santhosh17august2003@gmail.com | LinkedIn: https://linkedin.com/in/santhosh"
            )
        ]
        ranked = rank_chunks("give me my contact plz", chunks)
        result = build_answer("give me my contact plz", ranked)
        self.assertEqual(result["answer"], "+91 9087103284")

    def test_email_question_matches_email_only(self):
        chunks = [
            SimpleNamespace(
                id=1,
                position=1,
                content="Santhosh L. +91 9087103284 | santhosh17august2003@gmail.com | LinkedIn: https://linkedin.com/in/santhosh"
            )
        ]
        ranked = rank_chunks("give me my email plz", chunks)
        result = build_answer("give me my email plz", ranked)
        self.assertEqual(result["answer"], "santhosh17august2003@gmail.com")
