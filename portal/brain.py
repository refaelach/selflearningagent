"""One question to the model, one answer in a fixed shape. Used for writing a new employee's files and
for the nights; the conversations themselves go through Hermes."""
import json

from pydantic import BaseModel, ConfigDict, ValidationError

from portal.settings import Settings


class Shape(BaseModel):
    """Base of every answer's shape: all fields required, nothing extra (what the API's schema needs)."""
    model_config = ConfigDict(extra="forbid")


class BrainError(RuntimeError):
    """Carries a sentence a customer can read."""


class Brain:
    def __init__(self, settings: Settings, on_usage=None, settings_of=None):
        """settings_of: employee -> the settings of its company, when companies differ in their model."""
        self.settings, self.on_usage, self._client = settings, on_usage or (lambda *a: None), None
        self.settings_of = settings_of or (lambda employee: settings)

    def client(self):
        if self._client is None:
            from anthropic import AnthropicBedrock
            self._client = AnthropicBedrock(aws_region=self.settings.region)
        return self._client

    def ask(self, employee: str, kind: str, system: str, prompt: str, shape: type, effort: str = "medium"):
        s = self.settings_of(employee)
        if not s.model:
            raise BrainError("No model has been chosen yet.")
        if not s.claude:
            return self.ask_other(s, employee, kind, system, prompt, shape, effort)
        import anthropic
        try:
            with self.client().messages.stream(
                    model=s.model_id, max_tokens=32000, system=system, thinking={"type": "adaptive"},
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

    def ask_other(self, s: Settings, employee: str, kind: str, system: str, prompt: str, shape: type, effort: str):
        """The same question to a model that is not Claude. Bedrock doesn't hold these to a schema (asked
        for one, they answered with an empty list or a broken start), so the schema goes into the
        instructions, and an answer that doesn't fit gets one second try."""
        import boto3
        from botocore.config import Config
        from botocore.exceptions import BotoCoreError, ClientError
        client = boto3.client("bedrock-runtime", region_name=s.region, config=Config(read_timeout=600))
        system += ("\n\nAnswer with one JSON object that fits this JSON schema, and nothing else:\n"
                   + json.dumps(shape.model_json_schema()))
        for _ in range(2):
            try:
                r = client.converse(modelId=s.model_id, system=[{"text": system}],
                                    messages=[{"role": "user", "content": [{"text": prompt}]}],
                                    inferenceConfig={"maxTokens": 32000},
                                    additionalModelRequestFields={"reasoning_effort": effort})
            except (BotoCoreError, ClientError) as e:
                raise BrainError("The model returned an error.") from e
            self.on_usage(employee, kind, r["usage"]["inputTokens"], r["usage"]["outputTokens"])
            text = "".join(b.get("text", "") for b in r["output"]["message"]["content"])
            try:
                return shape.model_validate_json(text[text.find("{"):text.rfind("}") + 1])
            except ValidationError as e:
                wrong = e
        raise BrainError("The model's answer could not be read.") from wrong
