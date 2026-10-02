"""Web content ingestion plugin."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import urldefrag, urljoin, urlparse

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_json_dict_list, as_str, as_str_list, str_list_as_json
from contextunity.core.parsing import json_loads
from contextunity.core.security import fetch_safe_url_sync
from contextunity.core.types import JsonDict, is_json_dict
from typing_extensions import override

from contextunity.brain.core import BrainConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.core.types import StructData

from ..core.plugins import IngestionPlugin
from ..core.prompts import web_summary_prompt
from ..core.registry import register_plugin
from ..core.types import (
    RawData,
    ShadowRecord,
    TaxonomyEnrichmentResult,
    WebStructData,
)
from ..core.utils import (
    get_taxonomy_enrichment,
    load_taxonomy,
    normalize_clean_text,
)
from ..protocols import (
    bs4_parse,
    soup_anchor_hrefs,
    soup_decompose_tags,
    soup_meta_content,
    soup_plain_text,
    soup_title_text,
    trafilatura_extract,
)
from ..settings import IngestionConfig
from ..utils.llm import llm_generate
from ..utils.records import generate_id

logger = get_contextunit_logger(__name__)


def _normalize_text(s: str) -> str:
    """Replace Unicode line and paragraph separators with newlines.

    Args:
        s (str): Text that may contain Unicode separators.

    Returns:
        str: Text safe for line-oriented output.
    """
    return (s or "").replace("\u2028", "\n").replace("\u2029", "\n")


@register_plugin("web")
class WebPlugin(IngestionPlugin):
    """Plugin for processing web content."""

    @property
    @override
    def source_type(self) -> str:
        """Return the web source type.

        Returns:
            str: Always ``web``.
        """
        return "web"

    @override
    def load(self, assets_path: str, config: IngestionConfig | None = None) -> list[RawData]:
        """Load web content from multiple supported formats.

        Args:
            assets_path (str): Directory containing configured web sources.
            config (IngestionConfig | None): Optional web crawl and URL settings.

        Returns:
            list[RawData]: Successfully loaded web source records.
        """
        source_dir = Path(assets_path)
        if not source_dir.exists():
            logger.warning("Web source directory does not exist: %s", assets_path)
            return []

        raw_data: list[RawData] = []
        sources: list[JsonDict] = []

        # BrainConfig to get web settings (prefer caller-provided config from preprocess stage)
        if config is None:
            from ..config import load_config

            config = load_config()

        url_file_name = config.web.url_file
        user_agent = self._get_user_agent(config.web)
        crawl_enabled = config.web.crawl_enabled
        crawl_max_pages = config.web.crawl_max_pages
        crawl_max_depth = config.web.crawl_max_depth
        crawl_include_subdomains = config.web.crawl_include_subdomains
        crawl_concurrency = config.web.crawl_concurrency
        timeout_s = config.web.timeout_s
        skip_url_substrings = config.web.crawl_skip_url_substrings

        # Preferred: load from url.toml
        url_file = source_dir / url_file_name
        if url_file.exists():
            try:
                try:
                    import tomllib
                except ImportError:
                    import importlib

                    tomllib = importlib.import_module("tomli")

                with open(url_file, "rb") as f:
                    toml_data = tomllib.load(f)
                    if is_json_dict(toml_data):
                        sources = as_json_dict_list(toml_data.get("sources", []))
                    else:
                        sources = as_json_dict_list(toml_data)
                logger.info("Loaded %d web sources from %s", len(sources), url_file)
            except Exception as e:
                logger.warning("Failed to load %s: %s", url_file, e)
                sources = []

        # Also supported: sources.json (explicitly documented)
        if not sources:
            sources_json = source_dir / "sources.json"
            if sources_json.exists():
                try:
                    payload = json_loads(sources_json.read_text(encoding="utf-8"))
                    if is_json_dict(payload):
                        sources = as_json_dict_list(payload.get("sources", []))
                    else:
                        sources = as_json_dict_list(payload)
                    logger.info("Loaded %d web sources from %s", len(sources), sources_json)
                except Exception as e:
                    logger.warning("Failed to load %s: %s", sources_json, e)
                    sources = []

        # Fallback: URL files
        if not sources:
            url_file = source_dir / "urls.txt"
            if url_file.exists():
                urls = [
                    line.strip()
                    for line in url_file.read_text().splitlines()
                    if line.strip() and not line.startswith("#")
                ]
                sources = [{"url": url, "tags": [], "force_reindex": False} for url in urls]

            # Also check for individual URL files
            for url_f in source_dir.glob("*.url"):
                url = url_f.read_text().strip()
                if url:
                    _ = sources.append({"url": url, "tags": [], "force_reindex": False})

        # Filter out example/placeholder entries
        sources = [
            s for s in sources if as_str(s.get("url")) and "example.com" not in as_str(s.get("url"))
        ]

        for source in sources:
            url = as_str(source.get("url"))
            tags = as_str_list(source.get("tags"))
            # force_reindex = source.get("force_reindex", False)  # For future caching

            try:
                urls_to_fetch = [url]
                if crawl_enabled:
                    urls_to_fetch = self._crawl_site(
                        seed_url=url,
                        user_agent=user_agent,
                        max_pages=crawl_max_pages,
                        max_depth=crawl_max_depth,
                        include_subdomains=crawl_include_subdomains,
                        concurrency=crawl_concurrency,
                        timeout_s=timeout_s,
                        skip_url_substrings=skip_url_substrings,
                    )

                # Track seen URLs (after redirects) to avoid duplicates
                seen_urls: set[str] = set()

                for page_url in urls_to_fetch:
                    content, title, summary, final_url = self._fetch_web_content(
                        page_url, user_agent=user_agent, timeout_s=timeout_s
                    )
                    if not content:
                        continue

                    # Normalize final URL for deduplication
                    normalized_final_url = self._normalize_url(final_url)
                    if normalized_final_url in seen_urls:
                        logger.debug(
                            "Skipping duplicate URL after redirect: %s -> %s",
                            page_url,
                            normalized_final_url,
                        )
                        continue
                    seen_urls.add(normalized_final_url)

                    # Summary should be generated during preprocess stage (LLM) if missing;
                    # here we only keep extracted meta/OG summary if available.

                    # Normalize ambiguous unicode during preprocess
                    from ..core.utils import normalize_ambiguous_unicode

                    normalized_content = normalize_ambiguous_unicode(content)
                    normalized_title = normalize_ambiguous_unicode(title or final_url)

                    metadata: JsonDict = {
                        "url": normalized_final_url,  # Use normalized final URL (after redirects)
                        "title": normalized_title,
                        "summary": summary or "",
                        "keywords": str_list_as_json(tags),  # Pass tags as initial keywords
                        "crawl_seed_url": url,
                    }

                    raw_data.append(
                        RawData(
                            content=normalized_content,
                            source_type="web",
                            metadata=metadata,
                        )
                    )

            except Exception as e:
                logger.error("Failed to fetch web content from %s: %s", url, e)
                continue

        return raw_data

    def _crawl_site(
        self,
        *,
        seed_url: str,
        user_agent: str,
        max_pages: int,
        max_depth: int,
        include_subdomains: bool,
        concurrency: int,
        timeout_s: float,
        skip_url_substrings: list[str],
    ) -> list[str]:
        """Crawl allowed links from a seed under page and depth limits.

        Args:
            seed_url: Initial page URL.
            user_agent: User-Agent for page requests.
            max_pages: Maximum visited pages to return.
            max_depth: Maximum link depth from the seed.
            include_subdomains: Whether subdomains of the seed host are allowed.
            concurrency: Maximum concurrent fetches.
            timeout_s: Per-request timeout in seconds.
            skip_url_substrings: URL substrings excluded from the crawl.

        Returns:
            list[str]: Successful final URLs in batch completion order; a
                hostless seed is returned directly.
        """
        seed = self._normalize_url(seed_url)
        if not seed:
            return []

        parsed_seed = urlparse(seed)
        seed_host = parsed_seed.netloc.lower()
        if not seed_host:
            return [seed]

        def host_allowed(url: str) -> bool:
            """Check whether a URL stays on the seed host or allowed subdomain.

            Args:
                url (str): The remote endpoint URL.

            Returns:
                bool: Whether the URL host meets the crawl restriction.
            """
            h = urlparse(url).netloc.lower()
            if not h:
                return False
            if include_subdomains:
                return h == seed_host or h.endswith("." + seed_host)
            return h == seed_host

        visited: set[str] = set()
        out: list[str] = []
        q: deque[tuple[str, int]] = deque([(seed, 0)])

        logger.info(
            "web crawl: seed=%s depth<=%d max_pages=%d concurrency=%d",
            seed_host,
            max_depth,
            max_pages,
            concurrency,
        )

        # Breadth-first crawl by depth; fetch pages in small concurrent batches.
        while q and len(out) < max_pages:
            # Collect a batch of URLs at the same depth.
            batch: list[tuple[str, int]] = []
            while q and len(batch) < max(1, concurrency * 2) and len(out) + len(batch) < max_pages:
                u, d = q.popleft()
                if u in visited:
                    continue
                if d > max_depth:
                    continue
                if not host_allowed(u):
                    continue
                if self._should_skip_url(u, skip_url_substrings=skip_url_substrings):
                    continue
                visited.add(u)
                batch.append((u, d))

            if not batch:
                continue

            with ThreadPoolExecutor(max_workers=max(1, concurrency)) as ex:
                futs = {
                    ex.submit(
                        self._download_html,
                        u,
                        user_agent=user_agent,
                        timeout_s=timeout_s,
                    ): (
                        u,
                        d,
                    )
                    for u, d in batch
                }
                for fut in as_completed(futs):
                    u, d = futs[fut]
                    try:
                        html, final_url = fut.result()
                    except Exception as e:
                        # Skip this page; continue crawling.
                        logger.debug("Failed to download %s: %s", u, e)
                        continue
                    if not html.strip():
                        continue
                    # Always add successfully downloaded page to output
                    # Track final URL (after redirects) in visited for deduplication
                    if final_url not in visited:
                        visited.add(final_url)
                    # Only add to output if not already there (handles original URL == final URL case)
                    if final_url not in out:
                        out.append(final_url)
                    if d >= max_depth:
                        continue
                    # Extract links using final URL as base
                    for link in self._extract_links(html, base_url=final_url):
                        link_n = self._normalize_url(link)
                        if not link_n or link_n in visited:
                            continue
                        if not host_allowed(link_n):
                            continue
                        if self._should_skip_url(link_n, skip_url_substrings=skip_url_substrings):
                            continue
                        q.append((link_n, d + 1))

        return out

    @staticmethod
    def _normalize_url(url: str) -> str:
        """Normalize URL for deduplication.

        Args:
            url (str): The remote endpoint URL.

        Returns:
            str: Normalized URL without its fragment, or empty for blank input.
        """
        url = (url or "").strip()
        if not url:
            return ""

        # Remove fragment
        u, _frag = urldefrag(url)
        if not u:
            return ""

        # Parse and normalize components
        parsed = urlparse(u)
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()

        # Remove default ports
        if ":" in netloc:
            host, port = netloc.rsplit(":", 1)
            if (scheme == "http" and port == "80") or (scheme == "https" and port == "443"):
                netloc = host

        # Normalize path: remove trailing slash (except root)
        path = parsed.path.rstrip("/") or "/"

        # Reconstruct URL
        normalized = f"{scheme}://{netloc}{path}"
        if parsed.query:
            normalized += f"?{parsed.query}"
        if parsed.params:
            normalized += f";{parsed.params}"

        return normalized.strip()

    @staticmethod
    def _should_skip_url(url: str, *, skip_url_substrings: list[str]) -> bool:
        """Skip configured URL substrings and common non-HTML asset suffixes.

        Args:
            url: Candidate URL; substring checks are case-insensitive.
            skip_url_substrings: Configured substrings that exclude a URL.

        Returns:
            True when the URL is excluded from crawling.
        """
        path = urlparse(url).path.lower()
        url_l = url.lower()
        for s in skip_url_substrings:
            if s and s.lower() in url_l:
                return True
        # Skip obvious non-HTML assets
        for ext in (
            ".pdf",
            ".jpg",
            ".jpeg",
            ".png",
            ".gif",
            ".webp",
            ".svg",
            ".css",
            ".js",
            ".ico",
            ".zip",
            ".mp4",
            ".mp3",
        ):
            if path.endswith(ext):
                return True
        return False

    @staticmethod
    def _extract_links(html: str, *, base_url: str) -> list[str]:
        """Resolve anchors while skipping mail, telephone, and script links.

        Args:
            html: HTML document containing anchors.
            base_url: Base used to resolve relative links.

        Returns:
            Resolved links, or an empty list if parsing fails.
        """
        try:
            soup = bs4_parse(html)
            links: list[str] = []
            for href in soup_anchor_hrefs(soup):
                if href.startswith(("mailto:", "tel:", "javascript:")):
                    continue
                links.append(urljoin(base_url, href))
            return links
        except Exception:
            return []

    class _WebUserAgentConfig(Protocol):
        user_agent: str

    @staticmethod
    def _get_user_agent(web_config: _WebUserAgentConfig) -> str:
        """Extract user agent from WebSection config.

        Args:
            web_config: The typed web configuration.

        Returns:
            str: Configured user agent, or the default ingestion bot agent.
        """
        ua = web_config.user_agent.strip()
        if ua:
            return ua
        # Non-empty default: prevents basic 403/robot blocks for many sites
        return "ContextbrainIngestionBot/1.0 (+https://example.com/bot)"

    @staticmethod
    def _download_html(url: str, *, user_agent: str, timeout_s: float = 20.0) -> tuple[str, str]:
        """Fetch UTF-8 HTML through the safe URL client.

        Args:
            url: Requested HTTP or HTTPS URL.
            user_agent: Value sent in the User-Agent header.
            timeout_s: Bound for the safe URL fetch.

        Returns:
            Decoded HTML and normalized requested URL.

        Raises:
            BrainValidationError: If the scheme is unsupported or the response
                is not valid UTF-8.
        """
        # Validate URL scheme for security - only allow HTTP/HTTPS
        parsed_url = urlparse(url)
        if parsed_url.scheme not in ("http", "https"):
            raise BrainValidationError(
                f"Unsupported URL scheme '{parsed_url.scheme}'. Only HTTP and HTTPS are allowed."
            )

        headers = {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        raw = fetch_safe_url_sync(url, timeout_s=timeout_s, headers=headers)
        charset = "utf-8"
        try:
            html = raw.decode(charset)
        except UnicodeDecodeError as exc:
            raise BrainValidationError("downloaded document is not valid UTF-8") from exc
        normalized_final_url = WebPlugin._normalize_url(url)
        return html, normalized_final_url

    @staticmethod
    def _extract_basic_metadata(html: str, url: str) -> tuple[str, str]:
        """Read HTML title and description, falling back to the URL path.

        Args:
            html (str): HTML document to parse.
            url (str): The remote endpoint URL.

        Returns:
            tuple[str, str]: Page title and description, which may be empty.
        """
        try:
            soup = bs4_parse(html)
            title = soup_title_text(soup)
            summary = soup_meta_content(soup, name="description")
            if not summary:
                summary = soup_meta_content(soup, prop="og:description")

            if not title:
                title = urlparse(url).path or url
            return title, summary
        except Exception:
            return urlparse(url).path or url, ""

    def _fetch_web_content(
        self, url: str, *, user_agent: str, timeout_s: float
    ) -> tuple[str, str, str, str]:
        """Fetch and clean web content, returning empty fields on failure.

        Args:
            url: Requested web page URL.
            user_agent: Value sent in the User-Agent header.
            timeout_s: Bound for the safe URL fetch.

        Returns:
            Cleaned content, title, summary, and normalized requested URL.
            Failed downloads return empty text fields and the original URL.
        """
        try:
            html, final_url = self._download_html(url, user_agent=user_agent, timeout_s=timeout_s)
        except Exception as e:
            # Treat as a normal skip (timeouts/blocked pages are common during crawling).
            logger.warning("HTTP fetch skipped for %s: %s", url, e)
            return "", "", "", url

        title, summary = self._extract_basic_metadata(html, final_url)

        # Prefer trafilatura for boilerplate removal when available
        try:
            content = trafilatura_extract(html)
            if content.strip():
                return (
                    _normalize_text(content),
                    _normalize_text(title),
                    _normalize_text(summary),
                    final_url,
                )
        except Exception as e:
            logger.warning("trafilatura extract failed for %s: %s", final_url, e)

        # Fallback: BeautifulSoup text extraction
        try:
            soup = bs4_parse(html)
            soup_decompose_tags(soup, ["script", "style", "noscript"])
            content = soup_plain_text(soup)
            return (
                _normalize_text(content),
                _normalize_text(title),
                _normalize_text(summary),
                final_url,
            )
        except Exception as e:
            logger.error("HTML text extraction failed for %s: %s", final_url, e)
            return "", "", "", final_url

    @override
    def transform(
        self,
        data: list[RawData],
        enrichment_func: Callable[[str], TaxonomyEnrichmentResult],
        taxonomy_path: Path | None = None,
        config: IngestionConfig | None = None,
        core_cfg: BrainConfig | None = None,
        **kwargs: object,
    ) -> list[ShadowRecord]:
        """Transform web data using standard text splitting with taxonomy keywords.

        Args:
            data (list[RawData]): Loaded web page records.
            enrichment_func (Callable[[str], TaxonomyEnrichmentResult]): Taxonomy enrichment callback.
            taxonomy_path (Path | None): Required taxonomy file for keyword matching.
            config (IngestionConfig | None): Passed to record creation for compatibility.
            core_cfg (BrainConfig | None): Brain settings for missing long-text summaries.
            kwargs: Extra options supplied through the common plugin interface.

        Returns:
            list[ShadowRecord]: Enriched records for paragraph groups.
        """
        shadow_records: list[ShadowRecord] = []

        _ = kwargs

        # Load taxonomy for keyword identification
        if taxonomy_path is None:
            raise BrainValidationError("WebPlugin.transform requires taxonomy_path")
        taxonomy = load_taxonomy(taxonomy_path)

        for raw in data:
            url = str(raw.metadata.get("url", ""))
            title = str(raw.metadata.get("title", "Web Content"))
            base_summary = str(raw.metadata.get("summary", ""))
            initial_keywords = as_str_list(raw.metadata.get("keywords", []))

            # Chunk by paragraphs (~1000 chars)
            paragraphs = [p.strip() for p in raw.content.split("\n\n") if p.strip()]
            current_chunk = ""

            for para in paragraphs:
                if len(current_chunk) + len(para) > 1000 and current_chunk:
                    record = self._create_web_record(
                        current_chunk,
                        url,
                        title,
                        base_summary,
                        initial_keywords,
                        enrichment_func,
                        taxonomy,
                        config=config,
                        core_cfg=core_cfg,
                    )
                    shadow_records.append(record)
                    current_chunk = para
                else:
                    current_chunk += "\n\n" + para if current_chunk else para

            # Handle remaining chunk
            if current_chunk:
                record = self._create_web_record(
                    current_chunk,
                    url,
                    title,
                    base_summary,
                    initial_keywords,
                    enrichment_func,
                    taxonomy,
                    config=config,
                    core_cfg=core_cfg,
                )
                shadow_records.append(record)

        return shadow_records

    def _create_web_record(
        self,
        chunk: str,
        url: str,
        title: str,
        base_summary: str,
        initial_keywords: list[str],
        enrichment_func: Callable[[str], TaxonomyEnrichmentResult],
        taxonomy: StructData | None,
        *,
        config: IngestionConfig | None,
        core_cfg: BrainConfig | None,
    ) -> ShadowRecord:
        """Create a ShadowRecord for a web content chunk.

        Args:
            chunk (str): Grouped paragraph text.
            url (str): The remote endpoint URL.
            title (str): Source page title.
            base_summary (str): Source description, when provided.
            initial_keywords (list[str]): Existing source keywords.
            enrichment_func (Callable[[str], TaxonomyEnrichmentResult]): Taxonomy enrichment callback.
            taxonomy (StructData | None): Loaded taxonomy for direct keyword matches.
            config: Ingestion settings supplied by the plugin interface.
            core_cfg: Optional Brain configuration required if a missing
                summary must be generated for a long chunk.

        Returns:
            ShadowRecord: Enriched input with page title, URL, summary, and quote.
        """
        _ = config

        # Taxonomy enrichment
        taxonomy_enrichment_keywords, enrichment_summary, parent_categories = (
            get_taxonomy_enrichment(text=chunk, enrichment_func=enrichment_func)
        )

        # Identify taxonomy keywords
        taxonomy_keywords = self._identify_taxonomy_keywords(chunk, taxonomy)

        # Combine all producer and taxonomy keywords, deduplicated.
        all_keywords = list(
            dict.fromkeys(initial_keywords + taxonomy_keywords + taxonomy_enrichment_keywords)
        )[:10]

        # Generate summary if missing
        summary = base_summary
        if not summary and len(chunk) > 200:
            summary = self._generate_summary(chunk, taxonomy, core_cfg=core_cfg)

        # Build enriched input_text with QA-style explicit format
        input_text = self._build_input_text(
            content=chunk,
            keywords=all_keywords,
            summary=enrichment_summary,
            parent_categories=parent_categories,
        )

        # Clean quote text
        clean_chunk = normalize_clean_text(chunk)

        record_id = generate_id(url, chunk[:50])

        struct_data: WebStructData = {
            "source_type": "web",
            "title": title,
            "url": url,
            "summary": summary,
            "quote": clean_chunk,
        }

        return ShadowRecord(
            id=record_id,
            input_text=input_text,
            struct_data=dict(struct_data) if struct_data else {},
            title=title,
            source_type="web",
        )

    def _identify_taxonomy_keywords(
        self,
        content: str,
        taxonomy: StructData | None,
        max_keywords: int = 3,
    ) -> list[str]:
        """Identify top taxonomy keywords from content.

        Args:
            content (str): Chunk text to scan, case insensitively.
            taxonomy (StructData | None): Mapping containing ``all_keywords``.
            max_keywords (int): Maximum number of matching terms to return.

        Returns:
            list[str]: Matching terms ordered by substring frequency.
        """
        if not taxonomy:
            return []

        all_keywords = taxonomy.get("all_keywords", [])
        if not all_keywords or not isinstance(all_keywords, list):
            return []

        # Simple case-insensitive matching
        content_lower = content.lower()
        matches: list[tuple[str, int]] = []

        for keyword in all_keywords:
            if not isinstance(keyword, str):
                continue
            keyword_lower = keyword.lower()
            count = content_lower.count(keyword_lower)
            if count > 0:
                matches.append((keyword, count))

        # Sort by frequency, return top N
        matches.sort(key=lambda x: x[1], reverse=True)
        return [m[0] for m in matches[:max_keywords]]

    def _generate_summary(
        self,
        content: str,
        taxonomy: StructData | None,
        *,
        core_cfg: BrainConfig | None,
    ) -> str:
        """Generate a short taxonomy-aligned summary for long content.

        Args:
            content: Source text; fewer than 200 characters yields no summary.
            taxonomy: Optional categories included in the summary prompt.
            core_cfg: Brain model configuration required for long content.

        Returns:
            Generated summary, or empty text when generation fails.

        Raises:
            ConfigurationError: If long content needs a summary and no Brain
                configuration was supplied.
        """
        if len(content) < 200:
            return ""
        if core_cfg is None:
            raise ConfigurationError(
                "WebPlugin summary generation requires core_cfg (contextunity.brain.core.config.BrainConfig)"
            )

        try:
            categories = None
            cats = taxonomy.get("categories") if taxonomy else None
            if isinstance(cats, dict):
                categories = [str(c).replace("_", " ").title() for c in list(cats.keys())[:10]]
            prompt = web_summary_prompt(content=content[:3000], categories=categories)

            result = llm_generate(
                core_cfg=core_cfg,
                prompt=prompt,
                model=core_cfg.models.ingestion.preprocess.model,
                max_tokens=256,
                temperature=0.3,
                parse_json=False,
            )

            if isinstance(result, str):
                return result.strip()[:500]
            return ""

        except Exception as e:
            logger.debug("Summary generation failed: %s", e)
            return ""

    def _build_input_text(
        self,
        content: str,
        keywords: list[str],
        summary: str | None = None,
        parent_categories: list[str] | None = None,
    ) -> str:
        """Build shadow context input_text with QA-style explicit enrichment format.

        Args:
            content: Web chunk content
            keywords: combined producer and taxonomy keywords
            summary: enrichment summary when supplied
            parent_categories: taxonomy categories matched by enrichment

        Returns:
            Formatted input_text string with explicit Categories: and Additional Knowledge: headers
        """
        parts = [content]

        # Add taxonomy categories from enrichment.
        if parent_categories:
            cats = [c for c in parent_categories if c.strip()]
            if cats:
                cat_str = ", ".join(cats[:5])
                parts.append(f"Categories: {cat_str}")

        # Add natural language enrichment for keywords (QA-style)
        if keywords:
            top_keywords = keywords[:10]
            if len(top_keywords) == 1:
                parts.append(f"Additional Knowledge: This text is related to {top_keywords[0]}.")
            elif len(top_keywords) <= 3:
                keywords_str = ", ".join(top_keywords[:-1])
                parts.append(
                    f"Additional Knowledge: This text is related to {keywords_str} and {top_keywords[-1]}."
                )
            else:
                keywords_str = ", ".join(top_keywords[:5])
                parts.append(
                    f"Additional Knowledge: This text is related to {keywords_str}, and other concepts."
                )

        # Add summary if available (graph relations or generated)
        if isinstance(summary, str) and summary.strip():
            parts.append(f"Additional Knowledge: {summary.strip()}")

        return "\n".join(parts)
