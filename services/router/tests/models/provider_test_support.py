"""Typed external-provider fakes shared by provider seam tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field

from contextunity.router.modules.models.llm.openai_boundary import OpenAIAsyncClient


@dataclass(frozen=True)
class OpenAIMessage:
    content: str | None


@dataclass(frozen=True)
class OpenAIChoice:
    message: OpenAIMessage


@dataclass(frozen=True)
class OpenAIUsage:
    prompt_tokens: object | None = None
    completion_tokens: object | None = None
    total_tokens: object | None = None


@dataclass(frozen=True)
class OpenAIUsageWithoutPromptTokens:
    """Provider usage shape intentionally lacking the prompt-token attribute."""

    completion_tokens: object | None = None
    total_tokens: object | None = None


@dataclass(frozen=True)
class OpenAIChatCompletion:
    choices: list[OpenAIChoice]
    usage: object | None = None
    model: object | None = None


@dataclass(frozen=True)
class OpenAIStreamDelta:
    content: str | None


@dataclass(frozen=True)
class OpenAIStreamChoice:
    delta: OpenAIStreamDelta


@dataclass(frozen=True)
class OpenAIStreamChunk:
    delta: str

    @property
    def choices(self) -> list[OpenAIStreamChoice]:
        return [OpenAIStreamChoice(delta=OpenAIStreamDelta(content=self.delta))]


@dataclass
class RecordingOpenAICompletions:
    completion: OpenAIChatCompletion
    stream_chunks: tuple[OpenAIStreamChunk, ...] = ()
    calls: list[dict[str, object]] = field(default_factory=list)

    async def create(
        self,
        *,
        model: str,
        messages: Sequence[Mapping[str, object]],
        **kwargs: object,
    ) -> object:
        call = {"model": model, "messages": list(messages), **kwargs}
        self.calls.append(call)
        if kwargs.get("stream") is True:
            return self._stream()
        return self.completion

    async def _stream(self) -> AsyncIterator[OpenAIStreamChunk]:
        for chunk in self.stream_chunks:
            yield chunk


@dataclass(frozen=True)
class RecordingOpenAIChat:
    completions: RecordingOpenAICompletions


class RecordingOpenAIClient:
    def __init__(
        self,
        completion: OpenAIChatCompletion,
        *,
        stream_chunks: tuple[OpenAIStreamChunk, ...] = (),
    ) -> None:
        self.completions = RecordingOpenAICompletions(completion, stream_chunks)
        self._chat = RecordingOpenAIChat(completions=self.completions)

    @property
    def chat(self) -> RecordingOpenAIChat:
        return self._chat

    def satisfies_openai_boundary(self) -> bool:
        return isinstance(self, OpenAIAsyncClient)


class AnthropicClientFake:
    def __init__(self, response: object, stream_chunks: tuple[object, ...] = ()) -> None:
        self._response = response
        self._stream_chunks = stream_chunks

    def bind(self, **_kwargs: object) -> AnthropicClientFake:
        return self

    async def ainvoke(self, _messages: object) -> object:
        return self._response

    async def astream(self, _messages: object) -> AsyncIterator[object]:
        for chunk in self._stream_chunks:
            yield chunk


class HFHubClientFake:
    def __init__(self, *, text: str) -> None:
        self._text = text

    async def chat_completion(
        self,
        *,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        stream: bool = False,
    ) -> object:
        del messages, max_tokens, temperature, stream
        return OpenAIChatCompletion(
            choices=[OpenAIChoice(message=OpenAIMessage(content=self._text))]
        )

    async def text_generation(
        self, prompt: str, *, max_new_tokens: int, temperature: float
    ) -> object:
        del prompt, max_new_tokens, temperature
        return self._text

    async def automatic_speech_recognition(self, data: bytes) -> object:
        del data
        return {"text": self._text}

    async def text_classification(self, prompt: str) -> object:
        del prompt
        return self._text

    async def visual_question_answering(self, image: bytes, question: str) -> object:
        del image, question
        return {"answer": self._text}

    async def image_to_text(self, image: bytes) -> object:
        del image
        return {"generated_text": self._text}
