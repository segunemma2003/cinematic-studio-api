from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Optional

import boto3

from app.core.config import get_settings


@lru_cache
def _session():
    settings = get_settings()
    kwargs: dict[str, Any] = {"region_name": settings.aws_region}
    if settings.aws_access_key_id and settings.aws_secret_access_key:
        kwargs["aws_access_key_id"] = settings.aws_access_key_id
        kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
    return boto3.Session(**kwargs)


def s3_client():
    return _session().client("s3")


def bedrock_runtime():
    return _session().client("bedrock-runtime")


def sfn_client():
    return _session().client("stepfunctions")


def mediaconvert_client(endpoint: Optional[str] = None):
    if endpoint:
        return _session().client("mediaconvert", endpoint_url=endpoint)
    return _session().client("mediaconvert")


class BedrockClient:
    """Thin wrapper around Bedrock Runtime for Nova text/image/video + Titan embeddings."""

    def __init__(self):
        self.settings = get_settings()
        self._client = None

    @property
    def client(self):
        if self._client is None:
            try:
                self._client = bedrock_runtime()
            except Exception:
                self._client = None
        return self._client

    def embed_text(self, text: str, dimensions: int = 1024) -> list[float]:
        if not self.client:
            # Deterministic local fallback for offline/dev without AWS
            seed = abs(hash(text)) % (10**8)
            return [((seed * (i + 1)) % 1000) / 1000.0 for i in range(dimensions)]

        body = {
            "inputText": text[:8000],
            "dimensions": dimensions,
            "normalize": True,
        }
        resp = self.client.invoke_model(
            modelId=self.settings.bedrock_embed_model_id,
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body),
        )
        payload = json.loads(resp["body"].read())
        return payload.get("embedding") or payload["embeddings"][0]

    def generate_text(self, system: str, user: str, max_tokens: int = 2048) -> str:
        if not self.client:
            return (
                f"[dev-mock] Based on your request:\n{user[:400]}\n\n"
                "Outline:\n1. Setup\n2. Conflict\n3. Climax\n4. Resolution"
            )

        body = {
            "schemaVersion": "messages-v1",
            "system": [{"text": system}],
            "messages": [{"role": "user", "content": [{"text": user}]}],
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": 0.6},
        }
        resp = self.client.invoke_model(
            modelId=self.settings.bedrock_text_model_id,
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body),
        )
        payload = json.loads(resp["body"].read())
        # Nova message response shapes vary slightly by model version
        try:
            return payload["output"]["message"]["content"][0]["text"]
        except Exception:
            return json.dumps(payload)

    def generate_image(self, prompt: str, width: int = 1280, height: int = 720) -> bytes:
        if not self.client:
            # Minimal 1x1 PNG
            import base64

            return base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
            )

        body = {
            "taskType": "TEXT_IMAGE",
            "textToImageParams": {"text": prompt[:1024]},
            "imageGenerationConfig": {
                "numberOfImages": 1,
                "height": height,
                "width": width,
                "quality": "standard",
            },
        }
        resp = self.client.invoke_model(
            modelId=self.settings.bedrock_image_model_id,
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body),
        )
        payload = json.loads(resp["body"].read())
        import base64

        b64 = payload["images"][0]
        return base64.b64decode(b64)

    def start_video_job(
        self,
        *,
        shots: list[dict[str, Any]],
        output_s3_uri: str,
    ) -> str:
        """Start Nova Reel async invoke. Returns invocation ARN."""
        if not self.client:
            return f"arn:aws:bedrock:us-east-1:000000000000:async-invoke/mock-{abs(hash(str(shots)))%10**8}"

        if len(shots) == 1 and not shots[0].get("image_s3_uri"):
            model_input = {
                "taskType": "TEXT_VIDEO",
                "textToVideoParams": {"text": shots[0]["text"][:512]},
                "videoGenerationConfig": {
                    "durationSeconds": 6,
                    "fps": 24,
                    "dimension": "1280x720",
                },
            }
        else:
            manual_shots = []
            for shot in shots:
                entry: dict[str, Any] = {"text": shot["text"][:512]}
                if shot.get("image_s3_uri"):
                    entry["image"] = {
                        "format": "png",
                        "source": {"s3Location": {"uri": shot["image_s3_uri"]}},
                    }
                manual_shots.append(entry)
            model_input = {
                "taskType": "MULTI_SHOT_MANUAL",
                "multiShotManualParams": {"shots": manual_shots},
                "videoGenerationConfig": {"fps": 24, "dimension": "1280x720"},
            }

        resp = self.client.start_async_invoke(
            modelId=self.settings.bedrock_video_model_id,
            modelInput=model_input,
            outputDataConfig={"s3OutputDataConfig": {"s3Uri": output_s3_uri}},
        )
        return resp["invocationArn"]

    def get_async_invoke(self, invocation_arn: str) -> dict[str, Any]:
        if not self.client or invocation_arn.startswith("arn:aws:bedrock:us-east-1:000000000000"):
            return {"status": "Completed", "outputDataConfig": {"s3OutputDataConfig": {"s3Uri": "s3://mock/video"}}}
        return self.client.get_async_invoke(invocationArn=invocation_arn)
