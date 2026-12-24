"""One question to the model, one answer in a fixed shape. Used for writing a new employee's files and
for the nights; the conversations themselves go through Hermes."""
from pydantic import BaseModel, ConfigDict, ValidationError

from portal.settings import Settings


class Shape(BaseModel):
    """Base of every answer's shape: all fields required, nothing extra (what the API's schema needs)."""
    model_config = ConfigDict(extra="forbid")


class BrainError(RuntimeError):
    """Carries a sentence a customer can read."""


class Brain:
    def __init__(self, settings: Settings, on_usage=None):
        self.settings, self.on_usage, self._client = settings, on_usage or (lambda *a: None), None

    def client(self):
        if self._client is None:
            from anthropic import AnthropicBedrock
            self._client = AnthropicBedrock(aws_region=self.settings.region)
        return self._client

    def ask(self, employee: str, kind: str, system: str, prompt: str, shape: type, effort: str = "medium"):
        if not self.settings.model:
            raise BrainError("No model has been chosen yet.")
        import anthropic
        try:
            with self.client().messages.stream(
                    model=self.settings.model_id, max_tokens=32000, system=system,
                    messages=[{"role": "user", "content": prompt}],
                    output_config={"effort": effort, "format": {"type": "json_schema",
                                                                "schema": shape.model_json_schema()}}) as stream:
                r = stream.get_final_message()
        except anthropic.PermissionDeniedError as e:
            raise BrainError("Amazon Bedrock refused this model for the account (is a payment card set?).") from e
        except anthropic.RateLimitError as e:
            raise BrainError("The model is busy. Try again in a minute.") from e
        except anthropic.APIStatusError as e:
            raise BrainError(f"The model returned an error ({e.status_code}).") from e
        except anthropic.APIConnectionError as e:
            raise BrainError("The model could not be reached.") from e
        u = r.usage
        self.on_usage(employee, kind, (u.input_tokens or 0) + (u.cache_read_input_tokens or 0)
                      + (u.cache_creation_input_tokens or 0), u.output_tokens or 0)
        if r.stop_reason != "end_turn":
            raise BrainError("The model did not finish its answer." if r.stop_reason != "refusal"
                             else "The model declined this request.")
        text = next((b.text for b in reversed(r.content) if b.type == "text"), "")
        try:
            return shape.model_validate_json(text)
        except ValidationError as e:
            raise BrainError("The model's answer could not be read.") from e
