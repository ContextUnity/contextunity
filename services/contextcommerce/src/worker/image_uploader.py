"""
Image uploader service for Cloudflare R2.
Handles uploading product images from supplier URLs to our CDN.
"""

import hashlib
import logging
import mimetypes
from io import BytesIO
from pathlib import Path
from typing import Optional, Union
from urllib.parse import urlparse

import boto3
import requests
from botocore.config import Config
from django.conf import settings
from PIL import Image

logger = logging.getLogger(__name__)


class ImageUploader:
    """Upload images to Cloudflare R2 bucket with automatic High-Quality WebP conversion and Resizing."""

    def __init__(self):
        self.account_id = settings.CLOUDFLARE_R2_ACCOUNT_ID
        self.access_key = settings.CLOUDFLARE_R2_ACCESS_KEY_ID
        self.secret_key = settings.CLOUDFLARE_R2_SECRET_ACCESS_KEY
        self.bucket_name = settings.CLOUDFLARE_R2_BUCKET_NAME
        self.public_url = settings.CLOUDFLARE_R2_PUBLIC_URL

        # Determine endpoint URL
        if getattr(settings, "S3_API_URL", None):
            endpoint = settings.S3_API_URL
        else:
            endpoint = f"https://{self.account_id}.r2.cloudflarestorage.com"

        # Initialize S3 client for R2
        self.s3_client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            config=Config(signature_version="s3v4"),
            region_name="auto",
        )

    def upload_image(
        self,
        original_url: str,
        dealer_id: Union[str, int],
        timeout: int = 60,  # Increased timeout for large files
        max_size_mb: int = 50,  # Accept up to 50MB source files (we compress them anyway)
    ) -> Optional[str]:
        """
        Download -> Resize -> Convert to WebP -> Upload.

        Args:
            original_url: Original image URL from supplier
            dealer_id: Dealer ID

        Returns:
            CDN URL (WebP) if successful, None if failed
        """
        try:
            logger.info(f"Downloading image from {original_url}")
            user_agent = getattr(settings, "HARVESTER_USER_AGENT", "Mozilla/5.0 (compatible; ContextCommerceBot/1.0)")
            response = requests.get(
                original_url,
                timeout=timeout,
                stream=True,
                headers={"User-Agent": user_agent},
            )
            response.raise_for_status()

            # Check size
            content_length = response.headers.get("content-length")
            if content_length and int(content_length) > max_size_mb * 1024 * 1024:
                logger.warning(f"Image too large: {content_length} bytes (Limit: {max_size_mb}MB)")
                return None

            image_content = response.content

            # --- Processing Logic (Resize + WebP) ---
            try:
                with Image.open(BytesIO(image_content)) as img:
                    # Handle modes
                    if img.mode in ("CMYK", "P"):
                        img = img.convert("RGB")

                    # --- RESIZE LOGIC ---
                    # Limit max dimension to 2048px (Full HD+ quality)
                    MAX_SIZE = (2048, 2048)
                    if img.width > MAX_SIZE[0] or img.height > MAX_SIZE[1]:
                        logger.info(f"Resizing from {img.size} to max {MAX_SIZE}")
                        img.thumbnail(MAX_SIZE, Image.Resampling.LANCZOS)

                    output_buffer = BytesIO()

                    # Save as WebP (High Quality)
                    img.save(output_buffer, format="WEBP", quality=92, method=6)

                    output_buffer.seek(0)
                    final_content = output_buffer
                    content_type = "image/webp"
                    valid_extension = "webp"

                    # Log compression result
                    orig_size = len(image_content)
                    new_size = output_buffer.getbuffer().nbytes
                    saving = (1 - new_size / orig_size) * 100
                    logger.info(
                        f"Optimized: {orig_size / 1024:.0f}KB -> {new_size / 1024:.0f}KB ({saving:.1f}% savings)"
                    )

            except Exception as e:
                logger.warning(f"Image processing failed: {e}. Uploading original.")
                final_content = BytesIO(image_content)
                content_type = response.headers.get("content-type", "image/jpeg")
                valid_extension = self._get_extension(original_url, content_type)

            # --- Upload Logic ---
            filename = self._generate_filename(original_url, str(dealer_id), valid_extension)

            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=filename,
                Body=final_content,
                ContentType=content_type,
                CacheControl="public, max-age=31536000",
            )

            cdn_url = f"{self.public_url}/{filename}"
            logger.info(f"Successfully uploaded: {cdn_url}")
            return cdn_url

        except requests.exceptions.RequestException as e:
            logger.error(f"Download failed: {e}")
            return None
        except Exception as e:
            logger.error(f"Upload failed: {e}")
            return None

    def _generate_filename(self, url: str, dealer_id: str, extension: str) -> str:
        url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]
        return f"dealers/{dealer_id}/{url_hash}.{extension}"

    def _get_extension(self, url: str, content_type: str) -> str:
        parsed = urlparse(url)
        path = Path(parsed.path)
        if path.suffix:
            ext = path.suffix.lstrip(".")
            if ext.lower() in ["jpg", "jpeg", "png", "gif", "webp", "svg"]:
                return ext.lower()
        ext = mimetypes.guess_extension(content_type)
        if ext:
            return ext.lstrip(".")
        return "jpg"

    def delete_image(self, cdn_url: str) -> bool:
        try:
            key = cdn_url.replace(self.public_url + "/", "")
            self.s3_client.delete_object(Bucket=self.bucket_name, Key=key)
            return True
        except Exception:
            return False

    def image_exists(self, cdn_url: str) -> bool:
        try:
            key = cdn_url.replace(self.public_url + "/", "")
            self.s3_client.head_object(Bucket=self.bucket_name, Key=key)
            return True
        except Exception:
            return False
