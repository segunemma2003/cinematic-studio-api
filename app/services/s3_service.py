from __future__ import annotations

from uuid import uuid4

from botocore.exceptions import ClientError

from app.core.config import get_settings
from app.services.bedrock_client import s3_client


class S3Service:
    def __init__(self):
        self.settings = get_settings()

    def bucket_for(self, purpose: str) -> str:
        mapping = {
            "uploads": self.settings.s3_bucket_uploads,
            "frames": self.settings.s3_bucket_frames,
            "videos": self.settings.s3_bucket_videos,
            "exports": self.settings.s3_bucket_exports,
        }
        return mapping.get(purpose, self.settings.s3_bucket_uploads)

    def presign_upload(self, *, filename: str, content_type: str, purpose: str, project_id: str) -> dict:
        bucket = self.bucket_for(purpose)
        key = f"{purpose}/{project_id}/{uuid4()}-{filename}"
        try:
            client = s3_client()
            url = client.generate_presigned_url(
                "put_object",
                Params={"Bucket": bucket, "Key": key, "ContentType": content_type},
                ExpiresIn=3600,
            )
        except Exception:
            url = f"https://{bucket}.s3.amazonaws.com/{key}?mock-presign=1"
        return {
            "upload_url": url,
            "s3_uri": f"s3://{bucket}/{key}",
            "key": key,
            "bucket": bucket,
        }

    def put_bytes(self, *, bucket: str, key: str, body: bytes, content_type: str) -> str:
        try:
            s3_client().put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type)
        except ClientError:
            pass
        except Exception:
            pass
        return f"s3://{bucket}/{key}"
