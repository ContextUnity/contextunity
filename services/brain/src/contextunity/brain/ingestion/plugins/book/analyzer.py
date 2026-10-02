"""Book analysis component for Book plugin."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import str_list_as_json
from contextunity.core.types import JsonDict

from contextunity.brain.core import BrainConfig

logger = get_contextunit_logger(__name__)


class BookAnalyzer:
    """Extract simple themes and topics and estimate book reading time."""

    def __init__(self, core_cfg: BrainConfig) -> None:
        """Store the Brain configuration for this analyzer.

        Args:
            core_cfg (BrainConfig): Brain configuration retained on the instance.
        """
        self.core_cfg: BrainConfig = core_cfg

    def analyze_batch(self, chunks: list[str]) -> list[JsonDict]:
        """Apply keyword and sentence heuristics to each chunk.

        Args:
            chunks (list[str]): Book text chunks in output order.

        Returns:
            list[JsonDict]: Per-chunk content, themes, topics, and neutral sentiment.
        """
        analyses: list[JsonDict] = []

        for i, chunk in enumerate(chunks):
            analysis: JsonDict = {
                "chunk_id": str(i),
                "content": chunk,
                "themes": str_list_as_json(self._extract_themes_basic(chunk)),
                "topics": str_list_as_json(self._extract_topics_basic(chunk)),
                "sentiment": "neutral",
            }
            analyses.append(analysis)

        return analyses

    def _extract_themes_basic(self, text: str) -> list[str]:
        """Match fixed keyword groups and return up to three themes.

        Args:
            text (str): Text to scan, case insensitively.

        Returns:
            list[str]: Matched theme names in keyword-group order.
        """
        # Simple keyword-based theme detection
        themes: list[str] = []

        text_lower = text.lower()

        theme_keywords = {
            "introduction": ["introduction", "overview", "preface"],
            "technical": ["implementation", "architecture", "design"],
            "theory": ["theory", "concept", "principle"],
            "practice": ["example", "case study", "application"],
        }

        for theme, keywords in theme_keywords.items():
            if any(keyword in text_lower for keyword in keywords):
                themes.append(theme)

        return themes[:3]  # Limit to top 3 themes

    def _extract_topics_basic(self, text: str) -> list[str]:
        """Use the first four words of qualifying early sentences as topics.

        Args:
            text (str): Text whose first five period-separated sentences are scanned.

        Returns:
            list[str]: Up to three topic phrases from sentences over 20 characters.
        """
        # Simple sentence start analysis
        topics: list[str] = []
        sentences = text.split(".")

        for sentence in sentences[:5]:  # Check first 5 sentences
            sentence = sentence.strip()
            if sentence and len(sentence) > 20:
                # First few words as topic indicator
                words = sentence.split()[:4]
                if words:
                    topics.append(" ".join(words))

        return topics[:3]

    def chunk_by_chapters(self, content: str, chapters: list[JsonDict]) -> list[JsonDict]:
        """Build one whole-book chunk starting at page one.

        Args:
            content (str): Full book text.
            chapters (list[JsonDict]): Extracted chapter metadata supplied by the caller.

        Returns:
            list[JsonDict]: One ``Full Book`` chunk starting at page one.
        """
        if not chapters:
            return [{"content": content, "chapter": "Full Book", "start_page": 1}]

        return [{"content": content, "chapter": "Full Book", "start_page": 1}]

    def estimate_reading_time(self, text: str) -> int:
        """Estimate whole minutes at 225 words per minute, with a minimum of one.

        Args:
            text (str): Book text to count by whitespace-separated words.

        Returns:
            int: Truncated reading time in minutes, at least one.
        """
        words = len(text.split())
        # Average reading speed: 200-250 words per minute
        return max(1, words // 225)
