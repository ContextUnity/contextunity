"""Question analysis component for QA plugin."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_str
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.brain.core import BrainConfig

from ...utils.llm import llm_generate

logger = get_contextunit_logger(__name__)


class QuestionAnalyzer:
    """Validate question/answer text and derive pairs from conversation chunks."""

    def __init__(self, core_cfg: BrainConfig) -> None:
        """Store the Brain configuration used for model requests.

        Args:
            core_cfg (BrainConfig): Brain model and ingestion settings.
        """
        self.core_cfg: BrainConfig = core_cfg

    def _validate_question_with_llm(self, question_text: str) -> bool:
        """Check a model response for yes/true, falling back to word heuristics.

        Args:
            question_text (str): Candidate question to validate.

        Returns:
            bool: Whether the response is affirmative or the fallback matches.
        """
        try:
            # Import here to avoid circular imports
            from ...core.prompts import qa_validate_question_prompt

            prompt = qa_validate_question_prompt(raw_text=question_text, answer_context="")
            response = llm_generate(
                core_cfg=self.core_cfg,
                prompt=prompt,
                model=self.core_cfg.models.ingestion.preprocess.model,
                max_tokens=100,
                temperature=0.0,
            )

            # Simple yes/no check
            response_lower = str(response).lower().strip()
            return "yes" in response_lower or "true" in response_lower

        except Exception as e:
            logger.debug("LLM question validation failed: %s", e)
            # Fallback to simple heuristics
            return self._is_question_like(question_text)

    def _is_question_like(self, text: str) -> bool:
        """Accept a question mark or a recognized first question word.

        Args:
            text (str): Candidate text, with surrounding whitespace ignored.

        Returns:
            bool: Whether the text looks like a question.
        """
        text = text.strip()
        if not text:
            return False

        # Check for question marks
        if "?" in text:
            return True

        # Check for question words
        question_words = [
            "what",
            "how",
            "why",
            "when",
            "where",
            "who",
            "which",
            "can",
            "could",
            "would",
            "should",
            "do",
            "does",
            "did",
            "is",
            "are",
            "was",
            "were",
        ]
        first_word = text.lower().split()[0] if text else ""

        return first_word in question_words

    def _validate_answer_with_llm(self, question_text: str, answer_text: str) -> bool:
        """Check a model response for yes/true, keeping the answer on error.

        Args:
            question_text (str): Question used as the validation topic.
            answer_text (str): Candidate answer.

        Returns:
            bool: Whether the answer is accepted; model failures return true.
        """
        try:
            # Import here to avoid circular imports
            from ...core.prompts import qa_validate_answer_prompt

            prompt = qa_validate_answer_prompt(answer_text=answer_text, topic=question_text)
            response = llm_generate(
                core_cfg=self.core_cfg,
                prompt=prompt,
                model=self.core_cfg.models.ingestion.preprocess.model,
                max_tokens=100,
                temperature=0.0,
            )

            # Simple yes/no check
            response_lower = str(response).lower().strip()
            return "yes" in response_lower or "true" in response_lower

        except Exception as e:
            logger.debug("LLM answer validation failed: %s (keeping answer)", e)
            # Default to keeping the answer
            return True

    def analyze_segments_batch(self, chunks: list[JsonDict]) -> dict[int, dict[str, str]]:
        """Send segment text to the model and derive pairs from input chunks.

        After a successful model call, split each chunk at 100 characters.
        On model failure, split at the first period or after 50 characters.

        Args:
            chunks (list[JsonDict]): Conversation chunks with optional ``text``.

        Returns:
            dict[int, dict[str, str]]: Question and answer text keyed by chunk index.
        """
        try:
            # Import here to avoid circular imports
            from ...core.prompts import qa_batch_analysis_prompt

            # Prepare content for batch analysis
            content_parts: list[str] = []
            for i, chunk in enumerate(chunks):
                if is_json_dict(chunk) and "text" in chunk:
                    content_parts.append(f"[{i}] {as_str(chunk.get('text'))}")

            content = "\n".join(content_parts)

            prompt = qa_batch_analysis_prompt(items_text=content)
            response = llm_generate(
                core_cfg=self.core_cfg,
                prompt=prompt,
                model=self.core_cfg.models.ingestion.preprocess.model,
                max_tokens=2048,
                temperature=0.0,
            )

            return self._parse_batch_analysis(response, chunks)

        except Exception as e:
            logger.warning("LLM batch analysis failed: %s, using fallback", e)
            return self._fallback_analysis(chunks)

    def _parse_batch_analysis(
        self, _response: object, chunks: list[JsonDict]
    ) -> dict[int, dict[str, str]]:
        """Split each input chunk into a 100-character prefix and remainder.

        Args:
            _response (object): Model response passed by the caller.
            chunks (list[JsonDict]): Input chunks with optional ``text``.

        Returns:
            dict[int, dict[str, str]]: Prefix and remainder keyed by chunk index.
        """
        results: dict[int, dict[str, str]] = {}

        # Simple parsing - can be enhanced
        for i, chunk in enumerate(chunks):
            text = as_str(chunk.get("text"))
            results[i] = {
                "question": text[:100],  # Placeholder
                "answer": text[100:],  # Placeholder
            }

        return results

    def _fallback_analysis(self, chunks: list[JsonDict]) -> dict[int, dict[str, str]]:
        """Split each chunk at its first period or after 50 characters.

        Args:
            chunks (list[JsonDict]): Input chunks with optional ``text``.

        Returns:
            dict[int, dict[str, str]]: Heuristic question and answer pairs.
        """
        results: dict[int, dict[str, str]] = {}

        for i, chunk in enumerate(chunks):
            text = as_str(chunk.get("text"))
            # Simple split: first sentence as question, rest as answer
            sentences = text.split(".", 1)
            if len(sentences) >= 2:
                question = sentences[0].strip() + "?"
                answer = sentences[1].strip()
            else:
                question = text[:50] + "..."
                answer = text[50:]

            results[i] = {
                "question": question,
                "answer": answer,
            }

        return results
