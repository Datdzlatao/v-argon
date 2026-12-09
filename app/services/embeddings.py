import logging
from typing import List, Optional

from app.config import get_settings

logger = logging.getLogger("smart_manager.embeddings")

try:
    from langchain_core.embeddings import Embeddings
except ImportError:
    class Embeddings:
        """Fallback base class when langchain_core is not installed."""
        def embed_documents(self, texts: List[str]) -> List[List[float]]:
            raise NotImplementedError

        def embed_query(self, text: str) -> List[float]:
            raise NotImplementedError


class CustomGeminiEmbeddings(Embeddings):
    """
    Custom Gemini Embeddings generator matching the stem RAG pipeline.
    Uses Google GenAI / GenerativeAI embedding models (gemini-embedding-2 / text-embedding-004)
    with configured output dimensionality (default: 1024).
    """

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None, dimension: Optional[int] = None):
        self.settings = get_settings()
        self.api_key = api_key or self.settings.GEMINI_API_KEY
        self.model = model or self.settings.EMBEDDING_MODEL
        self.dimension = dimension or self.settings.EMBEDDING_DIMENSION
        self._client = None
        self._configured = False

        if self.api_key and "your-gemini-api-key" not in self.api_key:
            try:
                from google import genai
                self._client = genai.Client(api_key=self.api_key)
                self._configured = True
            except Exception as e:
                logger.warning(f"Could not configure google-genai embeddings client: {e}")

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        if not self._configured or self._client is None:
            raise RuntimeError("Gemini Embeddings API key is not configured.")

        from google.genai import types
        res = self._client.models.embed_content(
            model=self.model,
            contents=texts,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_DOCUMENT",
                output_dimensionality=self.dimension,
            ),
        )
        vectors = [list(emb.values) for emb in (res.embeddings or []) if getattr(emb, "values", None)]
        if len(vectors) != len(texts):
            raise RuntimeError("Incomplete embeddings response from Gemini API.")
        return vectors

    def embed_query(self, text: str) -> List[float]:
        if not text or not text.strip():
            raise ValueError("Query text for embedding must not be empty.")

        if not self._configured or self._client is None:
            raise RuntimeError("Gemini Embeddings API key is not configured.")

        from google.genai import types
        res = self._client.models.embed_content(
            model=self.model,
            contents=text,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY",
                output_dimensionality=self.dimension,
            ),
        )
        if not res.embeddings or not getattr(res.embeddings[0], "values", None):
            raise RuntimeError("Empty query embedding returned by Gemini API.")
        return list(res.embeddings[0].values)


custom_embeddings = CustomGeminiEmbeddings()
